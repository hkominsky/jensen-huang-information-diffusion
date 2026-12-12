"""How fast NVDA's price moved at each dated moment in ``huang_diffusion/events.json``.

The rule is in ``idea-huang-case-study.md``. This reads ``data/case-nvda.sqlite`` (1-minute and
5-minute bars with extended hours), writes ``results/case-huang.json`` and rebuilds the chart page.

    python -m huang_diffusion.measure
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Collection
from contextlib import closing
from dataclasses import asdict, dataclass, replace
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from huang_diffusion import report
from huang_diffusion.settings import DAY_CLOSE, DAY_OPEN, DB_PATH, EARLY_CLOSE, EVENTS_PATH, NY, RESULTS_PATH, TABLES

STOCK = "NVDA"
MARKET = "SPY"
SECTOR = "SMH"
PEER = "AMD"
BEFORE, AFTER = 60, 240  # minutes of trading time around the event
POINTS = (0.10, 0.50, 0.90)
MIN_MOVE = 0.01  # a total move below 1% gets no speed reading
FAST_HALF, FAST_MOST, EARLY_SHARE = 5, 30, 0.10
SHARE_TOLERANCE = 1e-9  # floating-point slack when comparing a share of the move with a point


@dataclass(frozen=True)
class Measurement:
    """The readings for one price path against one comparison.

    Moves are log returns. The speed fields are None when the total move is below ``MIN_MOVE``.
    """

    total_move: float
    raw_move: float
    path_pct: list[float | None]
    before_move: float | None
    reading: str
    minutes_to: dict[str, int | None] | None = None
    before_share: float | None = None
    fast: bool | None = None
    early: bool | None = None

    def summary(self) -> dict[str, Any]:
        """The fields kept for a variant."""
        return {
            "total_move": self.total_move,
            "minutes_to": self.minutes_to,
            "before_share": self.before_share,
            "reading": self.reading,
            "path_pct": self.path_pct,
        }


@dataclass(frozen=True)
class Sharpest:
    """The five minutes with the largest adjusted move in a window."""

    starts: int  # minutes from the start of minute 0 to the start of the span (negative: before)
    position: int  # index of the span's first minute in the window
    move: float
    biggest_minute: float


@dataclass(frozen=True)
class EventResult:
    """Everything reported for one event."""

    key: str
    title: str
    t0: str
    source: str
    note: str
    minute0: str
    market_shut_at_t0: bool
    resolution: str
    clock: list[str]
    main: Measurement
    sharpest: Sharpest | None
    variants: dict[str, dict[str, Any]]
    input: dict[str, Any]

    def to_json(self) -> dict[str, Any]:
        """A flat dictionary: the main measurement's fields beside the event's own."""
        out: dict[str, Any] = asdict(self)
        main: dict[str, Any] = out.pop("main")
        return out | main


def minute_closes(bars_1m: pd.DataFrame, bars_5m: pd.DataFrame) -> pd.Series:
    """Last traded price known at the end of each minute, indexed by the minute's start (UTC).

    A 1-minute bar gives the close of its own minute; a 5-minute bar gives the close of its fifth
    minute. Where both exist the 1-minute bar wins.
    """
    one = bars_1m["close"]
    five = bars_5m["close"].copy()
    five.index = five.index + pd.Timedelta(minutes=4)
    both = pd.concat([five[~five.index.isin(one.index)], one]).sort_index()
    closes: pd.Series = both[~both.index.duplicated(keep="last")]
    return closes


def early_close_days(market_bars: pd.DataFrame) -> set[date]:
    """Days when after-hours trading ended early (a half-day), read from the market's own bars:
    a day whose last stored bar starts before ``EARLY_CLOSE``."""
    local = pd.DatetimeIndex(market_bars.index).tz_convert(NY)
    minute_of_day = pd.Series(local.hour * 60 + local.minute, index=local.date)
    last = minute_of_day.groupby(level=0).max()
    return set(last[last < EARLY_CLOSE.hour * 60 + EARLY_CLOSE.minute].index)


def trading_minutes(days: list[date], early: Collection[date] = ()) -> pd.DatetimeIndex:
    """Every minute from 04:00 to 19:59 New York time on the given days (to 16:59 on a day in
    ``early``), as UTC."""
    parts = [
        pd.date_range(
            pd.Timestamp.combine(d, DAY_OPEN),
            pd.Timestamp.combine(d, EARLY_CLOSE if d in early else DAY_CLOSE),
            freq="1min",
            inclusive="left",
            tz=NY,
        )
        for d in days
    ]
    return pd.DatetimeIndex(np.concatenate([p.tz_convert(None).to_numpy() for p in parts])).tz_localize("UTC")


def window(t0: pd.Timestamp, days: list[date], early: Collection[date] = ()) -> tuple[pd.DatetimeIndex, int]:
    """The minutes of the event window on the trading clock, and the position of minute 0.

    Minute 0 is the minute containing t0, or the first trading minute after it when t0 falls
    while the market is shut. Hours when the market is shut are skipped, not counted.
    """
    grid = trading_minutes(days, early)
    zero = int(grid.searchsorted(t0.tz_convert("UTC").floor("min")))
    if zero - BEFORE < 0 or zero + AFTER > len(grid):
        raise ValueError(f"not enough stored days around {t0}")
    return grid[zero - BEFORE : zero + AFTER], BEFORE


def on_grid(closes: pd.Series, grid: pd.DatetimeIndex) -> np.ndarray:
    """Price at the end of each grid minute, carrying the last trade forward."""
    joined = closes.reindex(closes.index.union(grid)).ffill()
    return np.asarray(joined.reindex(grid), dtype=float)


def adjust(prices: np.ndarray, comparison: np.ndarray, zero: int) -> np.ndarray:
    """Log return of ``prices`` minus that of ``comparison``, both from the last minute before minute 0."""
    base = zero - 1
    if np.isnan(prices[base]) or np.isnan(comparison[base]):
        raise ValueError("no price before the event")
    adjusted: np.ndarray = np.log(prices / prices[base]) - np.log(comparison / comparison[base])
    return adjusted


def reached(path: np.ndarray, total: float, share: float) -> int | None:
    """Minutes after the start of minute 0 by which ``share`` of the move was reached and held."""
    done = path / total >= share - SHARE_TOLERANCE
    if not done[-1]:
        return None
    last_short = np.flatnonzero(~done)
    return int(last_short[-1] + 2) if len(last_short) else 1


def measure(stock: np.ndarray, market: np.ndarray, zero: int) -> Measurement:
    """The readings for one event from two price paths on the same grid.

    ``before_move`` runs from the close of the window's first minute to the close of the last
    minute before minute 0: 59 minutes (see the record's amendments).
    """
    adjusted = adjust(stock, market, zero)
    after = adjusted[zero:]
    total = float(after[-1])
    start = adjusted[zero - BEFORE]
    before_move = None if np.isnan(start) else float(-start)
    unread = Measurement(
        total_move=total,
        raw_move=float(np.log(stock[-1] / stock[zero - 1])),
        path_pct=[None if np.isnan(v) else round(float(v) * 100, 3) for v in adjusted],
        before_move=before_move,
        reading="no clear move",
    )
    if abs(total) < MIN_MOVE:
        return unread
    minutes_to = {f"{int(p * 100)}%": reached(after, total, p) for p in POINTS}
    before_share = None if before_move is None else before_move / total
    half, most = minutes_to["50%"], minutes_to["90%"]
    fast = half is not None and most is not None and half <= FAST_HALF and most <= FAST_MOST
    early = None if before_share is None else bool(before_share >= EARLY_SHARE)
    reading = ("fast" if fast else "not fast") + (", moved early" if early else "")
    return replace(unread, reading=reading, minutes_to=minutes_to, before_share=before_share, fast=fast, early=early)


def sharpest(adjusted: np.ndarray, zero: int, span: int = 5) -> Sharpest | None:
    """The ``span`` minutes with the largest adjusted move anywhere in the window. Added after the
    first run (see the record's amendments): a description, not one of the readings fixed in advance.
    """
    change = adjusted[span:] - adjusted[:-span]
    if np.all(np.isnan(change)):
        return None
    k = int(np.nanargmax(np.abs(change)))  # the span covers minutes k+1 .. k+span
    steps = np.diff(adjusted[k : k + span + 1])
    return Sharpest(
        starts=k + 1 - zero,
        position=k + 1,
        move=float(change[k]),
        biggest_minute=float(steps[int(np.nanargmax(np.abs(steps)))]),
    )


def fingerprint(paths: dict[str, np.ndarray], closes: dict[str, pd.Series], grid: pd.DatetimeIndex) -> dict[str, Any]:
    """What ties a result to its input: a hash of the minute-by-minute prices the event was
    measured on, and how many stored closes fall inside the window for each ticker."""
    digest = hashlib.sha256()
    for ticker in sorted(paths):
        digest.update(ticker.encode())
        digest.update(np.ascontiguousarray(paths[ticker], dtype="<f8").tobytes())
    bars = {t: int(closes[t].loc[grid[0] : grid[-1]].size) for t in sorted(paths)}
    return {"sha256": digest.hexdigest(), "bars": bars}


def load(con: sqlite3.Connection, kind: str, ticker: str) -> pd.DataFrame:
    """One ticker's stored closes for a bar size (or from a named table), indexed by UTC bar start."""
    query = f"SELECT ts, close FROM {TABLES.get(kind, kind)} WHERE ticker = ? ORDER BY ts"
    df = pd.read_sql_query(query, con, params=(ticker,))
    df.index = pd.to_datetime(df.pop("ts"), unit="s", utc=True)
    return df


def resolution(grid: pd.DatetimeIndex, one_min_from: pd.Timestamp) -> str:
    """The bar size the window was read at, given when the stored 1-minute bars begin."""
    if grid[0] >= one_min_from:
        return "1 minute"
    return "5 minutes" if grid[-1] < one_min_from else "5 minutes, then 1 minute"


def measure_event(
    event: dict[str, str],
    closes: dict[str, pd.Series],
    days: list[date],
    early: Collection[date],
    one_min_from: pd.Timestamp,
) -> EventResult:
    """Every reading for one event, from the minute closes of the four tickers."""
    t0 = pd.Timestamp(event["t0"])
    if t0.tzinfo is None:
        t0 = t0.tz_localize(NY)
    grid, zero = window(t0, days, early)
    paths = {t: on_grid(closes[t], grid) for t in (STOCK, MARKET, SECTOR, PEER)}
    main = measure(paths[STOCK], paths[MARKET], zero)
    variants = {
        "sector": measure(paths[STOCK], paths[SECTOR], zero).summary(),
        "peer": measure(paths[PEER], paths[MARKET], zero).summary(),
    }
    local = grid.tz_convert(NY)
    return EventResult(
        key=event["key"],
        title=event["title"],
        t0=t0.isoformat(),
        source=event["source"],
        note=event.get("note", ""),
        minute0=local[zero].isoformat(),
        market_shut_at_t0=bool(grid[zero] > t0.tz_convert("UTC").floor("min")),
        resolution=resolution(grid, one_min_from),
        clock=[t.strftime("%m-%d %H:%M") for t in local],
        main=main,
        sharpest=sharpest(adjust(paths[STOCK], paths[MARKET], zero), zero),
        variants=variants,
        input=fingerprint(paths, closes, grid),
    )


@dataclass(frozen=True)
class Stored:
    """The stored bars as the measurement reads them."""

    closes: dict[str, pd.Series]  # minute closes for each ticker
    days: list[date]  # trading days, from the market's own 5-minute bars
    early: set[date]  # half-days among them
    one_min_from: pd.Timestamp  # start of the stored 1-minute bars


def stored(db: Path = DB_PATH, minute_table: str | None = None) -> Stored:
    """Read the bars in ``db``, which is opened read-only: Yahoo's 1-minute and 5-minute bars, or
    the 1-minute bars of ``minute_table`` alone."""
    tickers = (STOCK, MARKET, SECTOR, PEER)
    with closing(sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)) as con:
        if minute_table:
            bars = {t: load(con, minute_table, t) for t in tickers}
            return Stored(
                closes={t: bars[t]["close"] for t in tickers},
                days=sorted(set(pd.DatetimeIndex(bars[MARKET].index).tz_convert(NY).date)),
                early=early_close_days(bars[MARKET]),
                one_min_from=bars[STOCK].index.min(),
            )
        one = {t: load(con, "1m", t) for t in tickers}
        five = {t: load(con, "5m", t) for t in tickers}
    return Stored(
        closes={t: minute_closes(one[t], five[t]) for t in tickers},
        days=sorted(set(pd.DatetimeIndex(five[MARKET].index).tz_convert(NY).date)),
        early=early_close_days(five[MARKET]),
        one_min_from=one[STOCK].index.min(),
    )


def run(events: list[dict[str, str]], db: Path = DB_PATH, minute_table: str | None = None) -> list[EventResult]:
    """Measure every event against the bars stored in ``db``."""
    bars = stored(db, minute_table)
    return [measure_event(e, bars.closes, bars.days, bars.early, bars.one_min_from) for e in events]


def main() -> None:
    events = json.loads(EVENTS_PATH.read_text(encoding="utf-8"))
    results = [r.to_json() for r in run(events)]
    RESULTS_PATH.write_text(json.dumps(results, indent=1), encoding="utf-8", newline="\n")
    report.build()
    for r in results:
        minutes_to = r["minutes_to"] or {}
        print(
            f"{r['key']}: {r['reading']}; total {r['total_move'] * 100:+.1f}%, "
            f"to 50%/90%: {minutes_to.get('50%')}/{minutes_to.get('90%')} min"
        )


if __name__ == "__main__":
    main()
