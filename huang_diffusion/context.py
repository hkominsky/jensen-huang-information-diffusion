"""What an ordinary window looks like, and what each event's window contains.

Added on 2026-12-12 after the outcome, following a review (see the record's amendments). Nothing
here is one of the readings fixed in advance and ``results/case-huang.json`` is not touched. This
reads the same stored bars and writes ``results/context.json``:

- the same four-hour move, sharpest five minutes and first half hour on every window that holds
  none of the events, so each event can be set against an ordinary one;
- each event's four-hour move against two other comparisons (SPY with NVDA taken out of it, and
  SPY scaled by NVDA's usual sensitivity to it);
- how many hours of closed market each window skips, whether any trade is stored in its lead-in,
  and whether it holds a price print that looks wrong.

    python -m huang_diffusion.context
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from huang_diffusion import measure, report, spillover
from huang_diffusion.settings import CONTEXT_PATH, DB_PATH, EVENTS_PATH, MINUTE_PATH, NY, POLYGON_TABLE

LAST_DAY = date(2026, 12, 11)  # ordinary windows stop here, so a later download does not change them
STEP = 15  # minutes between the starts of ordinary windows
SHORT = 30  # minutes in the short reading
SPAN = 5  # minutes in the sharpest move
NVDA_WEIGHT = 0.0499  # NVDA's share of SPY: State Street's holdings file dated 2026-12-11
SPIKE = 0.01  # a one-minute move this large...
UNDONE = 0.25  # ...followed by one that leaves less than this share of it is taken as a bad print
QUANTILES = (0.50, 0.90, 0.95)
REGULAR = (9 * 60 + 30, 16 * 60)  # the regular session, minutes of the day


def reverting_prints(prices: np.ndarray, grid: pd.DatetimeIndex) -> np.ndarray:
    """Positions of prices that jump by more than ``SPIKE`` and are undone the next minute, with
    all three minutes in one session. Yahoo's after-hours bars hold some: a single close several
    percent away from the minutes on both sides."""
    step = np.diff(np.log(prices))
    joined = np.diff(grid.tz_convert(None).to_numpy()) == np.timedelta64(1, "m")
    first, second = step[:-1], step[1:]
    with np.errstate(invalid="ignore"):
        hit = (np.abs(first) > SPIKE) & (np.abs(first + second) < UNDONE * np.abs(first)) & joined[:-1] & joined[1:]
    found: np.ndarray = np.flatnonzero(hit) + 1
    return found


def without_prints(prices: np.ndarray, grid: pd.DatetimeIndex) -> tuple[np.ndarray, int]:
    """The prices with each reverting print replaced by the minute before it, and how many there were."""
    at = reverting_prints(prices, grid)
    out = prices.copy()
    out[at] = out[at - 1]
    return out, len(at)


def window_moves(adjusted: np.ndarray, zero: int) -> tuple[float, float, float]:
    """Four-hour move, sharpest ``SPAN`` minutes and first ``SHORT`` minutes for the window whose
    minute 0 is at ``zero``, all as sizes. Same definitions as the measurement."""
    path = adjusted[zero - measure.BEFORE : zero + measure.AFTER] - adjusted[zero - 1]
    sharp = np.abs(path[SPAN:] - path[:-SPAN])
    return (
        abs(float(path[-1])),
        float(np.nanmax(sharp)) if np.isfinite(sharp).any() else float("nan"),
        abs(float(path[measure.BEFORE + SHORT - 1])),
    )


def biggest_minute(path: np.ndarray) -> tuple[int, float] | None:
    """The window position and signed size of the largest one-minute move in a window's path."""
    steps = np.diff(path)
    if not np.isfinite(steps).any():
        return None
    k = int(np.nanargmax(np.abs(steps)))
    return k + 1, float(steps[k])


def ordinary_minutes(adjusted: np.ndarray, taken: np.ndarray, first: int, step: int = STEP) -> np.ndarray:
    """The size of the largest one-minute move in each ordinary window, the same windows as
    ``ordinary_windows``."""
    sizes = []
    for zero in range(first + measure.BEFORE, len(adjusted) - measure.AFTER + 1, step):
        if (
            taken[zero - measure.BEFORE : zero + measure.AFTER].any()
            or not np.isfinite(window_moves(adjusted, zero)).all()
        ):
            continue
        found = biggest_minute(adjusted[zero - measure.BEFORE : zero + measure.AFTER])
        if found:
            sizes.append(abs(found[1]))
    return np.array(sizes, dtype=float)


def ordinary_windows(adjusted: np.ndarray, taken: np.ndarray, first: int, step: int = STEP) -> np.ndarray:
    """One row of ``window_moves`` for every window from ``first`` on, ``step`` minutes apart,
    that holds no minute marked in ``taken`` and has a price throughout."""
    rows = []
    for zero in range(first + measure.BEFORE, len(adjusted) - measure.AFTER + 1, step):
        if taken[zero - measure.BEFORE : zero + measure.AFTER].any():
            continue
        moves = window_moves(adjusted, zero)
        if np.isfinite(moves).all():
            rows.append(moves)
    return np.array(rows, dtype=float).reshape(-1, 3)


def larger_share(ordinary: np.ndarray, size: float) -> float:
    """Share of ordinary windows whose move was at least this large."""
    return float(np.mean(ordinary >= abs(size)))


def market_model(
    stock: np.ndarray, market: np.ndarray, local: pd.DatetimeIndex, taken: np.ndarray
) -> tuple[float, float]:
    """Intercept and slope of the stock's 5-minute log returns on the market's, regular session
    only, outside the event windows: the alpha (per 5 minutes) and beta of a market model."""
    minute = np.asarray(local.hour * 60 + local.minute)
    at = np.flatnonzero((minute >= REGULAR[0] + SPAN) & (minute < REGULAR[1]) & (minute % SPAN == SPAN - 1))
    own = np.log(stock[at] / stock[at - SPAN])
    other = np.log(market[at] / market[at - SPAN])
    keep = ~taken[at] & np.isfinite(own) & np.isfinite(other)
    slope, intercept = np.polyfit(other[keep], own[keep], 1)
    return float(intercept), float(slope)


def usual_sensitivity(stock: np.ndarray, market: np.ndarray, local: pd.DatetimeIndex, taken: np.ndarray) -> float:
    """How far the stock usually moves for a 1% move in the market (its beta): the slope of its
    5-minute returns on the market's, regular session only, outside the event windows."""
    return market_model(stock, market, local, taken)[1]


def without_stock(stock_move: float, market_move: float, weight: float = NVDA_WEIGHT) -> float:
    """The stock's log move minus that of the market with the stock taken out of it."""
    rest = (np.expm1(market_move) - weight * np.expm1(stock_move)) / (1 - weight)
    return float(stock_move - np.log1p(rest))


def rounded(value: float) -> float | None:
    return None if not np.isfinite(value) else round(float(value), 6)


@dataclass(frozen=True)
class Prepared:
    """NVDA and SPY on one trading clock, with the event windows marked."""

    bars: measure.Stored
    grid: pd.DatetimeIndex  # every trading minute up to the last day, UTC
    local: pd.DatetimeIndex  # the same minutes, New York time
    raw: dict[str, np.ndarray]  # prices as stored
    clean: dict[str, np.ndarray]  # prices with reverting prints replaced
    removed: dict[str, int]  # how many prints were replaced
    zeros: list[int]  # each event's minute 0 on the grid
    taken: np.ndarray  # True for every minute inside an event window
    first: int  # first grid minute that ordinary windows may use


def prepare(
    events: list[dict[str, str]], db: Path = DB_PATH, last_day: date = LAST_DAY, minute_table: str | None = None
) -> Prepared:
    """Read the stored bars and lay them on the trading clock that ``build`` measures on."""
    bars = measure.stored(db, minute_table)
    days = [d for d in bars.days if d <= last_day]
    grid = measure.trading_minutes(days, bars.early)
    raw = {t: measure.on_grid(bars.closes[t], grid) for t in (measure.STOCK, measure.MARKET)}
    clean, removed = {}, {}
    for ticker, prices in raw.items():
        clean[ticker], removed[ticker] = without_prints(prices, grid)
    zeros = []
    taken = np.zeros(len(grid), dtype=bool)
    for event in events:
        t0 = pd.Timestamp(event["t0"])
        zero = int(grid.searchsorted(t0.tz_convert("UTC").floor("min")))
        zeros.append(zero)
        taken[zero - measure.BEFORE : zero + measure.AFTER] = True
    return Prepared(
        bars=bars,
        grid=grid,
        local=grid.tz_convert(NY),
        raw=raw,
        clean=clean,
        removed=removed,
        zeros=zeros,
        taken=taken,
        first=int(grid.searchsorted(bars.one_min_from)),
    )


def build(
    events: list[dict[str, str]], db: Path = DB_PATH, last_day: date = LAST_DAY, minute_table: str | None = None
) -> dict[str, Any]:
    """Everything written to ``results/context.json``, or the same from one table of 1-minute bars."""
    p = prepare(events, db, last_day, minute_table)
    bars, grid, local, raw, clean, removed = p.bars, p.grid, p.local, p.raw, p.clean, p.removed
    zeros, taken, first = p.zeros, p.taken, p.first
    logs = {t: np.log(raw[t]) for t in raw}

    adjusted = np.log(clean[measure.STOCK]) - np.log(clean[measure.MARKET])
    ordinary = ordinary_windows(adjusted, taken, first)
    apart = ordinary_windows(adjusted, taken, first, step=measure.BEFORE + measure.AFTER)
    beta = usual_sensitivity(clean[measure.STOCK], clean[measure.MARKET], local, taken)
    names = ("four_hour", "sharpest", "half_hour")
    minutes = ordinary_minutes(adjusted, taken, first) if minute_table else None

    out_events = []
    for event, zero in zip(events, zeros, strict=True):
        lo, hi, base = zero - measure.BEFORE, zero + measure.AFTER, zero - 1
        path = measure.adjust(raw[measure.STOCK][lo:hi], raw[measure.MARKET][lo:hi], measure.BEFORE)
        main = measure.measure(raw[measure.STOCK][lo:hi], raw[measure.MARKET][lo:hi], measure.BEFORE)
        sharp = measure.sharpest(path, measure.BEFORE)
        sizes = (path[-1], sharp.move if sharp else float("nan"), path[measure.BEFORE + SHORT - 1])
        entry: dict[str, Any] = {"key": event["key"]}
        for name, size, column in zip(names, sizes, ordinary.T, strict=True):
            entry[name] = rounded(size)
            entry[f"{name}_larger_share"] = rounded(larger_share(column, size)) if np.isfinite(size) else None
        own = float(logs[measure.STOCK][hi - 1] - logs[measure.STOCK][base])
        other = float(logs[measure.MARKET][hi - 1] - logs[measure.MARKET][base])
        entry["four_hour_without_nvda_in_spy"] = rounded(without_stock(own, other))
        entry["four_hour_with_sensitivity"] = rounded(own - beta * other)
        if sharp:
            a, b = lo + sharp.position - 1, lo + sharp.position + SPAN - 1
            own5 = float(logs[measure.STOCK][b] - logs[measure.STOCK][a])
            other5 = float(logs[measure.MARKET][b] - logs[measure.MARKET][a])
            entry["sharpest_without_nvda_in_spy"] = rounded(without_stock(own5, other5))
            entry["sharpest_market_move"] = rounded(other5)
        open_minutes = (grid[hi - 1] - grid[base]) / pd.Timedelta(minutes=1)
        entry["closed_hours_skipped"] = round((open_minutes - measure.AFTER) / 60, 2)
        half = (main.minutes_to or {}).get("50%")
        entry["half_done_at"] = None if half is None else local[zero + half - 1].strftime("%a %m-%d %H:%M")
        entry["lead_in_bars"] = int(bars.closes[measure.STOCK].loc[grid[lo] : grid[base]].size)
        entry["suspect_prints"] = {
            t: int(np.sum((reverting_prints(raw[t], grid) >= lo) & (reverting_prints(raw[t], grid) < hi))) for t in raw
        }
        biggest = biggest_minute(path) if minutes is not None else None
        if biggest and minutes is not None:
            entry["minute"] = rounded(biggest[1])
            entry["minute_position"] = biggest[0]
            entry["minute_starts"] = biggest[0] - measure.BEFORE
            entry["minute_larger_share"] = rounded(larger_share(minutes, biggest[1]))
        out_events.append(entry)

    return {
        "note": "Added after the outcome. Descriptions, not readings fixed in advance.",
        "ordinary": {
            "from": local[first].strftime("%Y-%m-%d %H:%M"),
            "to": local[-1].strftime("%Y-%m-%d %H:%M"),
            "windows": len(ordinary),
            "windows_not_overlapping": len(apart),
            "minutes_apart": STEP,
            "prints_removed": removed,
            "share_over_floor": rounded(float(np.mean(ordinary[:, 0] >= measure.MIN_MOVE))),
            "quantiles": {
                name: {f"{int(q * 100)}%": rounded(float(np.quantile(column, q))) for q in QUANTILES}
                for name, column in zip(names, ordinary.T, strict=True)
            },
        },
        "sensitivity": rounded(beta),
        "nvda_weight_in_spy": NVDA_WEIGHT,
        "events": out_events,
    }


def minute(events: list[dict[str, str]], db: Path = DB_PATH) -> dict[str, Any]:
    """The case study's measurements and this context again, read from Polygon.io's 1-minute bars
    for all eight events. An addition: the published readings stay in ``results/case-huang.json``."""
    return {
        "note": "Added after the outcome, from 1-minute bars that reach all eight events. Not the published readings.",
        "source": spillover.ONE.source,
        "events": [r.to_json() for r in measure.run(events, db, POLYGON_TABLE)],
        "context": build(events, db, minute_table=POLYGON_TABLE),
    }


def main() -> None:
    events = json.loads(EVENTS_PATH.read_text(encoding="utf-8"))
    context = build(events)
    CONTEXT_PATH.write_text(json.dumps(context, indent=1), encoding="utf-8", newline="\n")
    if spillover.has_bars(spillover.ONE):
        MINUTE_PATH.write_text(json.dumps(minute(events), indent=1), encoding="utf-8", newline="\n")
    report.build()
    ordinary = context["ordinary"]
    print(f"{ordinary['windows']} ordinary windows ({ordinary['windows_not_overlapping']} not overlapping)")
    for e in context["events"]:
        print(
            f"{e['key']}: four hours {e['four_hour'] * 100:+.1f}% "
            f"(as large in {e['four_hour_larger_share'] * 100:.0f}% of ordinary windows), "
            f"sharpest {SPAN} minutes {e['sharpest'] * 100:+.1f}% ({e['sharpest_larger_share'] * 100:.0f}%)"
        )


if __name__ == "__main__":
    main()
