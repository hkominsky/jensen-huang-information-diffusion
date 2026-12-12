"""Stores the bars the case study needs before Yahoo stops serving them.

Yahoo Finance serves 1-minute bars for the latest 30 days (8 days a request) and 5-minute bars for
the latest 60 trading days, both with pre-market and after-hours trading (checked 2026-12-12).
Everything goes into ``data/case-nvda.sqlite``. A stored bar is never changed.

    python -m event_reaction.capture
"""

from __future__ import annotations

import logging
import sqlite3
import time as clock
from contextlib import contextmanager
from datetime import UTC, datetime, time
from pathlib import Path

import pandas as pd

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "case-nvda.sqlite"
NY = "America/New_York"
TICKERS = ["NVDA", "SPY", "QQQ", "SMH", "AMD"]
DAY_OPEN, DAY_CLOSE = time(4, 0), time(20, 0)
CLOSED_AFTER = time(20, 15)     # today's bars are kept only once after-hours trading has ended
ONE_MIN_KEPT_DAYS = 30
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


@contextmanager
def connect(path: Path | None = None):
    path = Path(path or DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    try:
        for table in KINDS.values():
            con.executescript(SCHEMA.format(table=table))
        yield con
        con.commit()
    finally:
        con.close()


def normalize(raw: pd.DataFrame) -> pd.DataFrame:
    """Raw yfinance frame -> validated bars indexed by UTC bar start, 04:00 to 20:00 on weekdays."""
    df = raw.rename(columns={"Open": "open", "High": "high", "Low": "low", "Close": "close", "Volume": "volume"})
    df = df.set_axis(pd.to_datetime(df.index, utc=True))[BAR_COLUMNS].dropna()
    local = df.index.tz_convert(NY)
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
    return df[df.index.tz_convert(NY).date < now_ny.date()]


def insert_bars(con: sqlite3.Connection, kind: str, ticker: str, bars: pd.DataFrame) -> int:
    """Store bars. A bar already stored is left as it is. Returns new rows."""
    stamp = datetime.now(UTC).isoformat(timespec="seconds")
    rows = [(ticker, int(ts.timestamp()), *(float(r[c]) for c in BAR_COLUMNS), stamp) for ts, r in bars.iterrows()]
    before = con.total_changes
    con.executemany(f"INSERT OR IGNORE INTO {KINDS[kind]} VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows)
    return con.total_changes - before


def requests_1m(now: pd.Timestamp, newest: pd.Timestamp | None) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """The 1-minute requests to make: 7 days each, from just after the newest stored bar (or as
    far back as Yahoo serves) up to now."""
    oldest = now - pd.Timedelta(days=ONE_MIN_KEPT_DAYS) + pd.Timedelta(minutes=5)
    start = max(oldest, newest.floor("D")) if newest is not None else oldest
    spans = []
    while start < now:
        end = min(start + pd.Timedelta(days=7), now)
        spans.append((start, end))
        start = end
    return spans


def fetch(ticker: str, kind: str, start: pd.Timestamp | None = None, end: pd.Timestamp | None = None) -> pd.DataFrame:
    import yfinance as yf

    span = {"start": start.to_pydatetime(), "end": end.to_pydatetime()} if start is not None else {"period": "60d"}
    raw = yf.download(ticker, interval=kind, auto_adjust=False, prepost=True, progress=False,
                      multi_level_index=False, threads=False, **span)
    if raw is None or raw.empty:
        return pd.DataFrame(columns=BAR_COLUMNS)
    return drop_open_day(normalize(raw), pd.Timestamp.now(tz=NY))


def capture(con: sqlite3.Connection, tickers: list[str] | None = None, pause_s: float = 0.6, fetcher=fetch,
            now: pd.Timestamp | None = None) -> dict[str, int]:
    """Store what Yahoo serves for each ticker. Returns new rows per ticker; -1 marks a failure."""
    now = now or pd.Timestamp.now(tz="UTC")
    counts = {}
    for ticker in tickers or TICKERS:
        try:
            newest = con.execute("SELECT MAX(ts) FROM bars_1m_ext WHERE ticker = ?", (ticker,)).fetchone()[0]
            newest = pd.Timestamp(newest, unit="s", tz="UTC") if newest else None
            new = 0
            for start, end in requests_1m(now, newest):
                new += insert_bars(con, "1m", ticker, fetcher(ticker, "1m", start, end))
                con.commit()
                clock.sleep(pause_s)
            new += insert_bars(con, "5m", ticker, fetcher(ticker, "5m"))
            con.commit()
            counts[ticker] = new
            log.info("%s: %d new bars", ticker, new)
        except Exception as exc:  # noqa: BLE001 - yfinance raises many types; the failure is logged and the run goes on
            counts[ticker] = -1
            log.warning("%s failed: %s: %s", ticker, type(exc).__name__, exc)
        clock.sleep(pause_s)
    return counts


def status(con: sqlite3.Connection) -> list[str]:
    lines = []
    for kind, table in KINDS.items():
        for ticker, n, lo, hi in con.execute(f"SELECT ticker, COUNT(*), MIN(ts), MAX(ts) FROM {table} GROUP BY ticker ORDER BY ticker"):
            span = " .. ".join(pd.Timestamp(t, unit="s", tz="UTC").tz_convert(NY).strftime("%Y-%m-%d %H:%M") for t in (lo, hi))
            lines.append(f"{kind} {ticker}: {n} bars, {span}")
    return lines


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    with connect() as con:
        counts = capture(con)
        failed = sorted(t for t, n in counts.items() if n < 0)
        print(f"{len(counts) - len(failed)} tickers stored, {sum(n for n in counts.values() if n > 0)} new bars, "
              f"{len(failed)} failed{': ' + ', '.join(failed) if failed else ''}")
        print("\n".join(status(con)))
        newest = con.execute("SELECT MAX(ts) FROM bars_1m_ext WHERE ticker = ?", (TICKERS[0],)).fetchone()[0]
        if newest:  # read by the scheduled script
            print(f"newest {TICKERS[0]} minute bar is {(datetime.now(UTC).timestamp() - newest) / 86400:.1f} days old")


if __name__ == "__main__":
    main()
