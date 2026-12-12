"""Stores the bars a second study will need before Yahoo stops serving them.

Two kinds, both with pre-market and after-hours trading (04:00 to 20:00 New York time):

- 5-minute bars for the whole universe. Yahoo serves the latest 60 trading days.
- 1-minute bars for companies around their 8-K filings, plus the benchmark. Yahoo serves the
  latest 30 days, at most 8 days a request (checked on 2026-12-12).

Everything goes into ``data/idm2.sqlite``. The first study's database is opened read-only, for the
universe and the filing times. A stored bar is never changed. One ticker at a time.
"""

from __future__ import annotations

import logging
import sqlite3
import time as clock
from contextlib import contextmanager
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

import pandas as pd

from idm import config

log = logging.getLogger(__name__)

DB_PATH = config.DATA_DIR / "idm2.sqlite"
DAY_OPEN, DAY_CLOSE = time(4, 0), time(20, 0)
CLOSED_AFTER = time(20, 15)   # today's bars are kept only once after-hours trading has ended
ONE_MIN_KEPT_DAYS = 29        # Yahoo refuses 1-minute requests reaching back more than 30 days
DAYS_BEFORE, DAYS_AFTER = 3, 4  # calendar days of 1-minute bars around a filing; 8 days a request at most
BAR_COLUMNS = ["open", "high", "low", "close", "volume"]
KINDS = {"5m": "bars_5m_ext", "1m": "bars_1m_ext"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS {table} (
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
"""
SCHEMA_LOG = """
CREATE TABLE IF NOT EXISTS downloads (
    id          INTEGER PRIMARY KEY,
    run_date    TEXT NOT NULL,        -- New York date of the run
    kind        TEXT NOT NULL,        -- '5m' or '1m'
    ticker      TEXT NOT NULL,
    rows_served INTEGER,
    rows_new    INTEGER,
    first_ts    INTEGER,
    last_ts     INTEGER,
    error       TEXT
);
CREATE TABLE IF NOT EXISTS filing_cover (
    accession   TEXT NOT NULL,
    ticker      TEXT NOT NULL,
    covered_to  TEXT NOT NULL,        -- last New York date the 1-minute request reached
    PRIMARY KEY (accession, ticker)
);
"""


@contextmanager
def connect(path: Path | None = None):
    path = Path(path or DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    try:
        for table in KINDS.values():
            con.executescript(SCHEMA.format(table=table))
        con.executescript(SCHEMA_LOG)
        yield con
        con.commit()
    finally:
        con.close()


@contextmanager
def first_study(path: Path | None = None):
    """The first study's database, read-only."""
    con = sqlite3.connect(f"file:{Path(path or config.DB_PATH).as_posix()}?mode=ro", uri=True)
    try:
        yield con
    finally:
        con.close()


def normalize(raw: pd.DataFrame) -> pd.DataFrame:
    """Raw yfinance frame -> validated bars indexed by UTC bar start, 04:00 to 20:00 on weekdays."""
    df = raw.rename(columns={"Open": "open", "High": "high", "Low": "low", "Close": "close", "Volume": "volume"})
    df = df.set_axis(pd.to_datetime(df.index, utc=True))[BAR_COLUMNS].dropna()
    local = df.index.tz_convert(config.NY)
    df = df[(local.time >= DAY_OPEN) & (local.time < DAY_CLOSE) & (local.day_of_week < 5)]
    ok = (
        (df[["open", "high", "low", "close"]] > 0).all(axis=1)
        & (df["high"] >= df[["open", "close", "low"]].max(axis=1) - 1e-6)
        & (df["low"] <= df[["open", "close", "high"]].min(axis=1) + 1e-6)
        & (df["volume"] >= 0)
    )
    df = df[ok]
    return df[~df.index.duplicated(keep="first")].sort_index()


def drop_open_day(df: pd.DataFrame, now_ny: pd.Timestamp) -> pd.DataFrame:
    """Remove today's bars unless after-hours trading has ended: a live day is incomplete."""
    if now_ny.time() >= CLOSED_AFTER:
        return df
    return df[df.index.tz_convert(config.NY).date < now_ny.date()]


def insert_bars(con: sqlite3.Connection, kind: str, ticker: str, bars: pd.DataFrame) -> int:
    """Store bars. A bar already stored is left as it is. Returns new rows."""
    stamp = datetime.now(UTC).isoformat(timespec="seconds")
    rows = [(ticker, int(ts.timestamp()), *(float(r[c]) for c in BAR_COLUMNS), stamp) for ts, r in bars.iterrows()]
    before = con.total_changes
    con.executemany(f"INSERT OR IGNORE INTO {KINDS[kind]} VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows)
    return con.total_changes - before


def fetch(yahoo: str, kind: str, start: date | None = None, end: date | None = None) -> pd.DataFrame:
    """Bars from Yahoo. With no dates: everything served (60 days of 5-minute, 8 days of 1-minute).
    ``end`` is the last day wanted."""
    import yfinance as yf

    span = ({"start": start.isoformat(), "end": (end + timedelta(days=1)).isoformat()} if start
            else {"period": "60d" if kind == "5m" else "8d"})
    raw = yf.download(yahoo, interval=kind, auto_adjust=False, prepost=True, progress=False,
                      multi_level_index=False, threads=False, **span)
    if raw is None or raw.empty:
        raise RuntimeError("no intraday data returned")
    return drop_open_day(normalize(raw), pd.Timestamp.now(tz=config.NY))


def _store(con, kind, ticker, yahoo, run_date, fetcher, pause_s, attempts, **span) -> int:
    """Fetch and store one request. Returns new rows, or -1 on failure."""
    error, df = None, None
    for attempt in range(attempts):
        try:
            df = fetcher(yahoo, kind, **span)
            error = None
            break
        except Exception as exc:  # noqa: BLE001 - yfinance raises many types; the failure is logged and the run goes on
            error = f"{type(exc).__name__}: {exc}"[:500]
            clock.sleep(pause_s * 10 * (attempt + 1))
    if df is None or df.empty:
        con.execute("INSERT INTO downloads (run_date, kind, ticker, error) VALUES (?, ?, ?, ?)",
                    (run_date, kind, ticker, error or "no bars after cleaning"))
        con.commit()
        log.warning("%s %s failed: %s", kind, ticker, error)
        return -1
    new = insert_bars(con, kind, ticker, df)
    con.execute("INSERT INTO downloads (run_date, kind, ticker, rows_served, rows_new, first_ts, last_ts)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (run_date, kind, ticker, len(df), new, int(df.index[0].timestamp()), int(df.index[-1].timestamp())))
    con.commit()
    log.info("%s %s: %d served, %d new", kind, ticker, len(df), new)
    clock.sleep(pause_s)
    return new


def universe(first: sqlite3.Connection) -> list[tuple[str, str]]:
    return first.execute("SELECT ticker, yahoo FROM universe ORDER BY role, ticker").fetchall()


def capture_5m(con: sqlite3.Connection, first: sqlite3.Connection, today: date, tickers: list[str] | None = None,
               pause_s: float = 0.5, attempts: int = 3, fetcher=fetch) -> dict[str, int]:
    """5-minute bars with extended hours for the whole universe. Skips tickers already stored today."""
    done = {r[0] for r in con.execute(
        "SELECT ticker FROM downloads WHERE run_date = ? AND kind = '5m' AND error IS NULL", (today.isoformat(),))}
    counts = {}
    for ticker, yahoo in universe(first):
        if ticker in done or (tickers and ticker not in tickers):
            continue
        counts[ticker] = _store(con, "5m", ticker, yahoo, today.isoformat(), fetcher, pause_s, attempts)
    return counts


def plan_1m(filings: list[tuple[str, str, date]], covered: dict[tuple[str, str], date], today: date,
            ) -> list[tuple[str, str, date, date]]:
    """Which 1-minute requests to make: (accession, ticker, first day, last day).

    One request per filing made in the last ``ONE_MIN_KEPT_DAYS`` days, from ``DAYS_BEFORE`` days
    before it to ``DAYS_AFTER`` days after, cut to what Yahoo still serves and to today. A filing is
    asked for again until a request has reached its last day.
    """
    oldest = today - timedelta(days=ONE_MIN_KEPT_DAYS)
    plan = []
    for accession, ticker, filed in filings:
        if filed < oldest or filed > today:
            continue
        last = min(filed + timedelta(days=DAYS_AFTER), today)
        if covered.get((accession, ticker), date.min) >= last:
            continue
        plan.append((accession, ticker, max(filed - timedelta(days=DAYS_BEFORE), oldest), last))
    return plan


def recent_filings(first: sqlite3.Connection, today: date) -> list[tuple[str, str, date]]:
    """8-K filings (amendments too) accepted in the last 30 days: accession, ticker, New York date."""
    since = (pd.Timestamp(today) - pd.Timedelta(days=ONE_MIN_KEPT_DAYS + 2)).isoformat()
    rows = first.execute("SELECT accession, ticker, accepted_utc FROM filings WHERE accepted_utc >= ? ORDER BY accepted_utc",
                         (since,)).fetchall()
    return [(a, t, pd.Timestamp(ts).tz_convert(config.NY).date()) for a, t, ts in rows]


def capture_1m(con: sqlite3.Connection, first: sqlite3.Connection, today: date, tickers: list[str] | None = None,
               pause_s: float = 0.5, attempts: int = 3, fetcher=fetch) -> dict[str, int]:
    """1-minute bars around each recent filing, and the benchmark for the same days."""
    yahoo = dict(universe(first))
    run_date = today.isoformat()
    covered = {(a, t): date.fromisoformat(d) for a, t, d in con.execute("SELECT accession, ticker, covered_to FROM filing_cover")}
    plan = plan_1m(recent_filings(first, today), covered, today)
    if tickers:
        plan = [p for p in plan if p[1] in tickers]
    results: dict[str, list[int]] = {}
    # The benchmark: every day Yahoo still serves, in requests of 7 days.
    oldest = today - timedelta(days=ONE_MIN_KEPT_DAYS)
    start = oldest
    while start <= today and not tickers:
        end = min(start + timedelta(days=6), today)
        new = _store(con, "1m", config.BENCHMARK, yahoo[config.BENCHMARK], run_date, fetcher, pause_s, attempts,
                     start=start, end=end)
        results.setdefault(config.BENCHMARK, []).append(new)
        start = end + timedelta(days=1)
    fetched: dict[tuple[str, date, date], int] = {}
    for accession, ticker, lo, hi in plan:
        if ticker not in yahoo:
            continue
        key = (ticker, lo, hi)
        if key not in fetched:  # two filings by one company on one day share a request
            fetched[key] = _store(con, "1m", ticker, yahoo[ticker], run_date, fetcher, pause_s, attempts, start=lo, end=hi)
            results.setdefault(ticker, []).append(fetched[key])
        if fetched[key] >= 0:
            con.execute("INSERT OR REPLACE INTO filing_cover VALUES (?, ?, ?)", (accession, ticker, hi.isoformat()))
            con.commit()
    # New rows per ticker; -1 only when every request for it failed.
    return {t: -1 if max(r) < 0 else sum(n for n in r if n > 0) for t, r in results.items()}


def status(con: sqlite3.Connection) -> list[str]:
    lines = []
    for kind, table in KINDS.items():
        n, tickers, lo, hi = con.execute(f"SELECT COUNT(*), COUNT(DISTINCT ticker), MIN(ts), MAX(ts) FROM {table}").fetchone()
        span = ""
        if n:
            span = ", " + " .. ".join(str(pd.Timestamp(t, unit="s", tz="UTC").tz_convert(config.NY).date()) for t in (lo, hi))
        lines.append(f"{kind} bars with extended hours: {n} for {tickers} tickers{span}")
    lines.append(f"filings with 1-minute bars requested: {con.execute('SELECT COUNT(*) FROM filing_cover').fetchone()[0]}")
    return lines
