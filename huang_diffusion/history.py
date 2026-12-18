"""Stores about two years of 1-minute bars from Polygon.io, for the comparisons that need many days.

The case study's own store covers a few weeks, too few independent days to test eight events. These
bars go into a separate file, ``data/history.sqlite``, so nothing published reads them. They are
adjusted for splits, unlike the case study's, because they run across some.

Each page is stored as it arrives, and a rerun carries on from each ticker's last stored day.

    python -m huang_diffusion.history
"""

from __future__ import annotations

import logging
import sqlite3
import time as clock
import urllib.error
from datetime import date
from pathlib import Path

import pandas as pd

from huang_diffusion import measure, polygon, spillover
from huang_diffusion.settings import HISTORY_PATH, NY

log = logging.getLogger(__name__)

FIRST_DAY = date(2024, 12, 20)  # the free plan reaches back two years
LAST_DAY = date(2026, 12, 16)
TABLE = "bars"
TICKERS = [
    *(spillover.SOURCE, measure.MARKET, measure.SECTOR),
    *(t for members in spillover.GROUPS.values() for t in members),
]
COLUMNS = ["high", "low", "close", "volume"]
URL = "https://api.polygon.io/v2/aggs/ticker/{ticker}/range/1/minute/{first}/{last}?adjusted=true&sort=asc&limit=50000"
SCHEMA = f"""
CREATE TABLE IF NOT EXISTS {TABLE} (
    ticker TEXT NOT NULL,
    ts     INTEGER NOT NULL,   -- bar start, seconds since the epoch, UTC
    high   REAL NOT NULL,
    low    REAL NOT NULL,
    close  REAL NOT NULL,
    volume REAL NOT NULL,
    PRIMARY KEY (ticker, ts)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS finished (ticker TEXT PRIMARY KEY, last_day TEXT NOT NULL);
"""


def store(con: sqlite3.Connection, ticker: str, bars: pd.DataFrame) -> int:
    """Store bars. A bar already stored is left as it is. Returns new rows."""
    seconds = [int(t.timestamp()) for t in pd.DatetimeIndex(bars.index)]
    values = bars[COLUMNS].to_numpy(dtype=float).tolist()
    before = con.total_changes
    con.executemany(
        f"INSERT OR IGNORE INTO {TABLE} VALUES (?, ?, ?, ?, ?, ?)",
        [(ticker, ts, *row) for ts, row in zip(seconds, values, strict=True)],
    )
    con.commit()
    return con.total_changes - before


def resume_day(con: sqlite3.Connection, ticker: str) -> date:
    """The day to carry on from: the ticker's last stored day, or the first day wanted."""
    last = con.execute(f"SELECT max(ts) FROM {TABLE} WHERE ticker = ?", (ticker,)).fetchone()[0]
    return FIRST_DAY if last is None else pd.Timestamp(last, unit="s", tz="UTC").tz_convert(NY).date()


def download(con: sqlite3.Connection, ticker: str, key: str, pause: float = polygon.PAUSE_S) -> int:
    """Store every page Polygon serves for a ticker and mark it finished. Returns new rows."""
    url: str | None = URL.format(ticker=ticker, first=resume_day(con, ticker), last=LAST_DAY)
    new = 0
    while url:
        answer = polygon.get(url, key)
        new += store(con, ticker, polygon.to_bars(answer.get("results") or [], f"{ticker} history"))
        url = answer.get("next_url")
        clock.sleep(pause)
    con.execute("INSERT OR REPLACE INTO finished VALUES (?, ?)", (ticker, LAST_DAY.isoformat()))
    con.commit()
    return new


def main(path: Path = HISTORY_PATH) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    key = polygon.read_key()
    failed = []
    con = sqlite3.connect(path)
    try:
        con.execute("PRAGMA journal_mode=WAL")  # lets the analysis read while the download writes
        con.executescript(SCHEMA)
        done = {t for t, day in con.execute("SELECT ticker, last_day FROM finished") if day >= LAST_DAY.isoformat()}
        for ticker in TICKERS:
            if ticker in done:
                continue
            try:
                log.info("%s: %d new bars", ticker, download(con, ticker, key))
            except (urllib.error.URLError, TimeoutError, ValueError) as error:
                failed.append(ticker)
                log.info("PROBLEM: %s failed: %s", ticker, type(error).__name__)
    finally:
        con.close()
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
