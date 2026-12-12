"""How the move in NVDA reached related companies and other sectors at the five big moments.

The rule is in ``idea-huang-spillover.md``. This reads the 5-minute bars in
``data/case-nvda.sqlite``, writes ``results/spillover.json`` and rebuilds the chart page.
When Polygon.io's 1-minute bars are stored (``huang_diffusion/polygon.py``), the same readings
are taken again at 1 minute and written beside the first, as a labeled addition.

    python -m huang_diffusion.spillover
"""

from __future__ import annotations

import itertools
import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from huang_diffusion import measure, report
from huang_diffusion.settings import DB_PATH, EVENTS_PATH, NY, POLYGON_TABLE, SPILLOVER_PATH, TABLES

BAR = 5  # minutes
SOURCE = "NVDA"
GROUPS = {
    "Chip designers": ["AMD", "AVGO", "INTC", "QCOM", "MRVL", "MU"],
    "Chip makers and equipment": ["TSM", "ASML", "AMAT", "LRCX", "KLAC"],
    "AI hardware partners": ["SMCI", "DELL", "ANET", "VRT"],
    "Big customers": ["MSFT", "META", "GOOGL", "AMZN", "ORCL"],
    "Other sectors": ["XLF", "XLV", "XLE", "XLI", "XLP", "XLU", "XLY", "XLB", "XLRE", "XLC"],
}
BIG = ("confirmed", "ouster-report", "resignation", "reinstatement", "delay-report")
BEFORE, AFTER = 12, 48  # bars: one hour before the timestamp's bar, four hours from it
SOON = 6  # bars from the timestamp's bar to the +30 minute reading
LATER = 12  # the same for the +60 minute variant
CLEAR = 2.0  # a clear response: this many standard deviations of the ordinary move
STORED_SHARE = 0.5  # a ticker needs this share of the window's bars stored to count
STEP = 3  # bars between ordinary windows
SPIKE, UNDONE = 0.01, 0.25  # a bar that jumps this much and keeps less than this share is a bad print
REACHED, FAR_LAG, AT_ONCE = 3, 10, 5
SLOT = 5  # minutes: a ticker's stored share is counted in slots of this length at any bar size


@dataclass(frozen=True)
class Clock:
    """A bar size, and the window and reading points counted in bars of that size."""

    bar: int  # minutes
    table: str
    source: str

    @property
    def before(self) -> int:
        return BEFORE * BAR // self.bar

    @property
    def after(self) -> int:
        return AFTER * BAR // self.bar

    @property
    def step(self) -> int:
        return STEP * BAR // self.bar

    def bars(self, five_minute_bars: int) -> int:
        return five_minute_bars * BAR // self.bar


FIVE = Clock(BAR, TABLES["5m"], "Yahoo Finance 5-minute bars")
ONE = Clock(1, POLYGON_TABLE, "Polygon.io 1-minute bars")


def bar_grid(days: list[Any], early: set[Any], clock: Clock = FIVE) -> pd.DatetimeIndex:
    """The start of every bar on the trading clock, as UTC."""
    grid: pd.DatetimeIndex = measure.trading_minutes(days, early)[:: clock.bar]
    return grid


def on_bars(closes: pd.Series, grid: pd.DatetimeIndex) -> tuple[np.ndarray, np.ndarray]:
    """Log price at the close of each bar, carrying the last trade forward, and which bars are stored."""
    stored = np.asarray(grid.isin(closes.index))
    joined = closes.reindex(closes.index.union(grid)).ffill()
    return np.log(np.asarray(joined.reindex(grid), dtype=float)), stored


def stored_share(stored: np.ndarray, clock: Clock = FIVE) -> float:
    """The share of a window's 5-minute slots that hold at least one stored bar."""
    return float(stored.reshape(-1, SLOT // clock.bar).any(axis=1).mean())


def without_prints(logs: np.ndarray, grid: pd.DatetimeIndex, clock: Clock = FIVE) -> np.ndarray:
    """Log prices with each bar that jumps and comes straight back replaced by the bar before."""
    step = np.diff(logs)
    joined = np.diff(grid.tz_convert(None).to_numpy()) == np.timedelta64(clock.bar, "m")
    first, second = step[:-1], step[1:]
    with np.errstate(invalid="ignore"):
        hit = (np.abs(first) > SPIKE) & (np.abs(first + second) < UNDONE * np.abs(first)) & joined[:-1] & joined[1:]
    out = logs.copy()
    at = np.flatnonzero(hit) + 1
    out[at] = out[at - 1]
    return out


def path(logs: np.ndarray, zero: int, clock: Clock = FIVE) -> np.ndarray:
    """Log return from the base (the close of the bar ending an hour before the timestamp's bar)
    at the close of each bar of the window. Index ``clock.before`` is the timestamp's own bar."""
    path: np.ndarray = logs[zero - clock.before : zero + clock.after] - logs[zero - clock.before - 1]
    return path


def average(paths: list[np.ndarray], clock: Clock = FIVE) -> np.ndarray:
    """The plain average of the members' paths."""
    mean: np.ndarray = np.mean(paths, axis=0) if paths else np.full(clock.before + clock.after, np.nan)
    return mean


def half_reached(path: np.ndarray, at: int) -> int | None:
    """The bar of the window by whose close half of the move to ``at`` was reached and held
    through ``at``, or None when there is no move."""
    total = path[at]
    if not np.isfinite(total) or total == 0:
        return None
    done = path[: at + 1] / total >= 0.5
    short = np.flatnonzero(~done)
    return int(short[-1] + 1) if len(short) else 0


def ordinary_spread(logs: np.ndarray, taken: np.ndarray, at: int, clock: Clock = FIVE) -> float:
    """Standard deviation of the move from the base to window bar ``at`` over ordinary windows."""
    before, after = clock.before, clock.after
    zeros = np.arange(before + 1, len(logs) - after, clock.step)
    zeros = zeros[[not taken[z - before - 1 : z + after].any() for z in zeros]]
    moves = logs[zeros - before + at] - logs[zeros - before - 1]
    return float(np.nanstd(moves, ddof=1))


def read(own: np.ndarray, source: np.ndarray, spread: float, at: int, clock: Clock = FIVE) -> dict[str, Any]:
    """The readings for one path (a group's or a ticker's) against NVDA's, with the "soon"
    reading point at window bar ``at``."""
    soon, lead = own[at], source[at]
    clear = bool(np.isfinite(soon) and abs(soon) >= CLEAR * spread)
    lag = None
    if clear:
        mine, theirs = half_reached(own, at), half_reached(source, at)
        lag = None if mine is None or theirs is None else (mine - theirs) * clock.bar
    return {
        "at_once": rounded(own[clock.before]),
        "soon": rounded(soon),
        "four_hours": rounded(own[-1]),
        "clear": clear,
        "pass_through": rounded(soon / lead) if lead else None,
        "lag": lag,
    }


def rounded(value: float) -> float | None:
    return None if not np.isfinite(value) else round(float(value), 6)


def across(events: list[dict[str, Any]], name: str, key: str) -> dict[str, Any]:
    """One group's readings over all the events: clear responses, pass-through and median lag."""
    rows = [e[key][name] for e in events]
    leads = [e["source"]["soon"] for e in events]
    signed = sum(np.sign(lead) * r["soon"] for r, lead in zip(rows, leads, strict=True) if r["soon"] is not None)
    lags = [r["lag"] for r in rows if r["lag"] is not None]
    return {
        "clear": sum(r["clear"] for r in rows),
        "pass_through": rounded(signed / sum(abs(lead) for lead in leads)),
        "median_lag": None if not lags else float(np.median(lags)),
    }


def reading(overall: dict[str, dict[str, Any]]) -> str:
    """The reading fixed in advance, from the groups' figures over the five events."""
    lags = [g["median_lag"] for g in overall.values() if g["clear"] >= REACHED and g["median_lag"] is not None]
    if not lags:
        return "no group reached"
    if all(lag <= AT_ONCE for lag in lags):
        return "spreads at once"
    if all(a <= b for a, b in itertools.pairwise(lags)) and lags[-1] >= FAR_LAG:
        return "spreads outward with delay"
    return "mixed"


def load(con: sqlite3.Connection, table: str, ticker: str) -> pd.Series:
    """One ticker's stored closes from a table, indexed by UTC bar start."""
    df = pd.read_sql_query(f"SELECT ts, close FROM {table} WHERE ticker = ? ORDER BY ts", con, params=(ticker,))
    closes: pd.Series = df.set_index(pd.to_datetime(df["ts"], unit="s", utc=True))["close"]
    return closes


def has_bars(clock: Clock, db: Path = DB_PATH) -> bool:
    """Whether the clock's table exists in the store and holds NVDA."""
    with closing(sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)) as con:
        if not con.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (clock.table,)).fetchone():
            return False
        return con.execute(f"SELECT 1 FROM {clock.table} WHERE ticker = ? LIMIT 1", (SOURCE,)).fetchone() is not None


def build(events: list[dict[str, str]], db: Path = DB_PATH, soon: int = SOON, clock: Clock = FIVE) -> dict[str, Any]:
    """Everything for one bar size and one choice of the "soon" reading point (in 5-minute bars
    after the timestamp's bar)."""
    tickers = [SOURCE, *(t for members in GROUPS.values() for t in members)]
    with closing(sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)) as con:
        closes = {t: load(con, clock.table, t) for t in [*tickers, measure.MARKET]}
    market = closes.pop(measure.MARKET)
    days = sorted(set(pd.DatetimeIndex(market.index).tz_convert(NY).date))
    grid = bar_grid(days, measure.early_close_days(market.to_frame()), clock)
    local = grid.tz_convert(NY)
    logs, stored = {}, {}
    for t in tickers:
        logs[t], stored[t] = on_bars(closes[t], grid)
    clean = {t: without_prints(logs[t], grid, clock) for t in tickers}

    before, after = clock.before, clock.after
    at = before + clock.bars(soon)
    taken = np.zeros(len(grid), dtype=bool)
    zeros = {}
    for event in events:
        zero = int(grid.searchsorted(pd.Timestamp(event["t0"]).tz_convert("UTC").floor(f"{clock.bar}min")))
        zeros[event["key"]] = zero
        taken[zero - before - 1 : zero + after] = True
    group_logs = {name: np.mean([clean[t] for t in members], axis=0) for name, members in GROUPS.items()}
    spread = {name: ordinary_spread(group_logs[name], taken, at, clock) for name in GROUPS}
    spread |= {t: ordinary_spread(clean[t], taken, at, clock) for t in tickers}

    out_events = []
    for event in events:
        if event["key"] not in BIG:
            continue
        zero = zeros[event["key"]]
        source = path(logs[SOURCE], zero, clock)
        share = {t: stored_share(stored[t][zero - before : zero + after], clock) for t in tickers[1:]}
        used = {name: [t for t in members if share[t] >= STORED_SHARE] for name, members in GROUPS.items()}
        group_paths = {name: average([path(logs[t], zero, clock) for t in used[name]], clock) for name in GROUPS}
        out_events.append(
            {
                "key": event["key"],
                "title": event["title"],
                "t0": event["t0"],
                "clock": [t.strftime("%m-%d %H:%M") for t in local[zero - before : zero + after]],
                "source": read(source, source, spread[SOURCE], at, clock) | {"path_pct": percent(source)},
                "groups": {
                    name: read(group_paths[name], source, spread[name], at, clock)
                    | {"path_pct": percent(group_paths[name]), "used": used[name], "of": len(GROUPS[name])}
                    for name in GROUPS
                },
                "tickers": {
                    t: read(path(logs[t], zero, clock), source, spread[t], at, clock)
                    | {"path_pct": percent(path(logs[t], zero, clock)), "stored_share": round(share[t], 3)}
                    for t in tickers[1:]
                },
            }
        )
    overall = {name: across(out_events, name, "groups") for name in GROUPS}
    return {
        "bar_minutes": clock.bar,
        "source": clock.source,
        "lead_bars": before,
        "soon_minutes": soon * BAR,
        "groups": GROUPS,
        "reading": reading(overall),
        "overall": overall,
        "tickers_overall": {t: across(out_events, t, "tickers") for t in tickers[1:]},
        "events": out_events,
    }


def percent(path: np.ndarray) -> list[float | None]:
    return [None if not np.isfinite(v) else round(float(v) * 100, 3) for v in path]


def main() -> None:
    events = json.loads(EVENTS_PATH.read_text(encoding="utf-8"))
    out = build(events)
    later = build(events, soon=LATER)
    out["variant_60_minutes"] = {"reading": later["reading"], "overall": later["overall"]}
    if has_bars(ONE):
        out["minute"] = build(events, clock=ONE)
        print(f"At 1 minute ({ONE.source}): {out['minute']['reading']}")
    SPILLOVER_PATH.write_text(json.dumps(out, indent=1), encoding="utf-8", newline="\n")
    report.build()
    print(f"Reading: {out['reading']} (at +60 minutes: {later['reading']})")
    for name, g in out["overall"].items():
        n = len(out["events"])
        print(f"{name}: clear in {g['clear']} of {n}, pass-through {g['pass_through']}, lag {g['median_lag']}")


if __name__ == "__main__":
    main()
