"""The two-year history as arrays on one trading clock, shared by the four extensions.

The rule is in ``idea-huang-extensions.md``. Nothing here writes a file.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from huang_diffusion import context, history, measure, spillover
from huang_diffusion.settings import HISTORY_PATH, NY

STORY_START = date(2026, 11, 6)  # the first report came out after this day's close
OPEN, CLOSE = context.REGULAR  # the regular session, minutes of the day
HALF_DAY_CLOSE = 13 * 60
FULL_DAY = 16 * 60  # trading minutes in a full day, 04:00 to 20:00
BAR = 5  # minutes in a return for betas and correlations
RELATED = [t for members in spillover.GROUPS.values() for t in members]
TICKERS = [spillover.SOURCE, *RELATED]


@dataclass(frozen=True)
class Panel:
    """Log prices and volumes on every trading minute. ``session`` numbers the days from 0."""

    days: list[date]
    grid: pd.DatetimeIndex  # minute starts, UTC
    minute: np.ndarray  # minute of the New York day
    session: np.ndarray  # each minute's day, as a position in ``days``
    starts: np.ndarray  # the grid position of each day's first minute, then the grid's length
    logs: dict[str, np.ndarray]
    volume: dict[str, np.ndarray]

    @property
    def story(self) -> int:
        """The position in ``days`` of the first story session."""
        return next(i for i, d in enumerate(self.days) if d >= STORY_START)

    def full(self, session: int) -> bool:
        """Whether a day traded its full hours."""
        return bool(self.starts[session + 1] - self.starts[session] == FULL_DAY)

    def at(self, session: int, minute: int) -> int | None:
        """The grid position of a clock minute on a day, or None if that day had closed."""
        place = int(self.starts[session]) + minute - int(self.minute[self.starts[session]])
        return place if place < self.starts[session + 1] else None


def make(closes: dict[str, pd.Series], volumes: dict[str, pd.Series]) -> Panel:
    """Lay closes and volumes (indexed by UTC minute) on the trading clock read from SPY's bars."""
    market = closes[measure.MARKET]
    days = sorted(set(pd.DatetimeIndex(market.index).tz_convert(NY).date))
    grid = measure.trading_minutes(days, measure.early_close_days(market.to_frame()))
    local = grid.tz_convert(NY)
    number = {d: i for i, d in enumerate(days)}
    session = np.array([number[d] for d in local.date])
    logs = {t: np.log(context.without_prints(measure.on_grid(c, grid), grid)[0]) for t, c in closes.items()}
    volume = {t: np.asarray(v.reindex(grid, fill_value=0.0), dtype=float) for t, v in volumes.items()}
    starts = np.append(np.flatnonzero(np.diff(session, prepend=-1)), len(grid))
    return Panel(days, grid, np.asarray(local.hour * 60 + local.minute), session, starts, logs, volume)


def load(tickers: list[str], path: Path = HISTORY_PATH) -> Panel:
    """Read the named tickers (and SPY) from the history store. A ticker whose download has not
    finished is an error, so a half-stored history cannot give a result."""
    wanted = list(dict.fromkeys([measure.MARKET, *tickers]))
    query = f"SELECT ts, close, volume FROM {history.TABLE} WHERE ticker = ? ORDER BY ts"
    closes, volumes = {}, {}
    with closing(sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)) as con:
        missing = set(wanted) - {row[0] for row in con.execute("SELECT ticker FROM finished")}
        if missing:
            raise ValueError(f"not fully downloaded: {', '.join(sorted(missing))}")
        for t in wanted:
            rows = np.array(con.execute(query, (t,)).fetchall())
            index = pd.to_datetime(rows[:, 0].astype("int64"), unit="s", utc=True)
            closes[t], volumes[t] = pd.Series(rows[:, 1], index=index), pd.Series(rows[:, 2], index=index)
    return make(closes, volumes)


def bar_returns(p: Panel, tickers: list[str], first: int = OPEN, last: int = CLOSE) -> tuple[np.ndarray, np.ndarray]:
    """``BAR``-minute log returns between two clock minutes, as bars by tickers, and each one's
    session. The day's first bar gives no return, so none crosses a night."""
    ends = np.flatnonzero((p.minute >= first + 2 * BAR - 1) & (p.minute < last) & ((p.minute - first) % BAR == BAR - 1))
    if first == OPEN:  # a half-day's regular session ends at 13:00
        short = np.diff(p.starts)[p.session[ends]] < FULL_DAY
        ends = ends[~(short & (p.minute[ends] >= HALF_DAY_CLOSE))]
    returns = np.column_stack([p.logs[t][ends] - p.logs[t][ends - BAR] for t in tickers])
    good = np.isfinite(returns).all(axis=1)  # a ticker has no price before its first stored trade
    return returns[good], p.session[ends][good]


def rounded(value: float, digits: int = 6) -> float | None:
    return round(float(value), digits) if np.isfinite(value) else None
