"""SQLite storage. Bars are inserted once and never updated: Yahoo stops serving a 5-minute bar
after 60 trading days, so the stored copy is the only copy."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from idm import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS universe (
    ticker   TEXT PRIMARY KEY,
    yahoo    TEXT NOT NULL,
    name     TEXT,
    cusip    TEXT,
    cik      TEXT,                    -- filled in from EDGAR's ticker list
    role     TEXT NOT NULL,           -- 'member' or 'benchmark'
    added_on TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS bars (
    ticker        TEXT NOT NULL,
    ts            INTEGER NOT NULL,   -- bar start, seconds since the epoch, UTC
    open          REAL NOT NULL,
    high          REAL NOT NULL,
    low           REAL NOT NULL,
    close         REAL NOT NULL,
    volume        REAL NOT NULL,
    downloaded_at TEXT NOT NULL,
    PRIMARY KEY (ticker, ts)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS downloads (
    id          INTEGER PRIMARY KEY,
    run_date    TEXT NOT NULL,        -- New York date of the run
    ticker      TEXT NOT NULL,
    rows_served INTEGER,
    rows_new    INTEGER,
    first_ts    INTEGER,
    last_ts     INTEGER,
    error       TEXT
);
"""

BAR_COLUMNS = ["open", "high", "low", "close", "volume"]


def now_utc() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


@contextmanager
def connect(path: Path | None = None):
    path = Path(path or config.DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    try:
        con.executescript(SCHEMA)
        yield con
        con.commit()
    finally:
        con.close()


def insert_bars(con: sqlite3.Connection, ticker: str, bars: pd.DataFrame) -> int:
    """Store bars indexed by UTC bar start. A bar already stored is left as it is. Returns new rows."""
    stamp = now_utc()
    rows = [(ticker, int(ts.timestamp()), *(float(r[c]) for c in BAR_COLUMNS), stamp) for ts, r in bars.iterrows()]
    before = con.total_changes
    con.executemany("INSERT OR IGNORE INTO bars VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows)
    return con.total_changes - before


def load_bars(con: sqlite3.Connection, ticker: str) -> pd.DataFrame:
    df = pd.read_sql_query("SELECT ts, open, high, low, close, volume FROM bars WHERE ticker = ? ORDER BY ts", con,
                           params=(ticker,))
    df.index = pd.to_datetime(df.pop("ts"), unit="s", utc=True)
    return df
