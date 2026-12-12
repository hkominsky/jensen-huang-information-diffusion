"""Stores the bars the case study needs before Yahoo stops serving them.

Yahoo Finance serves 1-minute bars for the latest 30 days (8 days a request) and 5-minute bars for
the latest 60 trading days, both with pre-market and after-hours trading (checked 2026-12-12).
Everything goes into ``data/case-nvda.sqlite``. A stored bar is never changed.

    python -m huang_diffusion.capture

Exits 0 when every ticker was stored and the newest bar is recent, 1 otherwise. Each problem is
printed on a line starting ``PROBLEM:``.
"""

from __future__ import annotations

import logging
import sqlite3
import time as clock
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, time
from pathlib import Path

import pandas as pd
import yfinance as yf

from huang_diffusion.settings import DAY_CLOSE, DAY_OPEN, DB_PATH, NY, TABLES

log = logging.getLogger(__name__)

# The case study's own five, then the companies and sector funds of the spillover study
# (``idea-huang-spillover.md``), in the groups it uses.
TICKERS = [
    *("NVDA", "SPY", "QQQ", "SMH", "AMD"),
    *("AVGO", "INTC", "QCOM", "MRVL", "MU"),  # chip designers, with AMD
    *("TSM", "ASML", "AMAT", "LRCX", "KLAC"),  # chip makers and equipment
    *("SMCI", "DELL", "ANET", "VRT"),  # AI hardware partners
    *("MSFT", "META", "GOOGL", "AMZN", "ORCL"),  # big customers
    *("XLF", "XLV", "XLE", "XLI", "XLP", "XLU", "XLY", "XLB", "XLRE", "XLC"),  # other sectors
]
CLOSED_AFTER = time(20, 15)  # today's bars are kept only once after-hours trading has ended
ONE_MIN_KEPT_DAYS = 30
MAX_AGE_DAYS = 10  # a newest 1-minute bar older than this is a problem
BAD_SHARE_WARNING = 0.01  # warn when more than this share of a download fails validation
PRICE_TOLERANCE = 1e-6  # rounding allowed when checking high and low against the other prices
BAR_COLUMNS = ["open", "high", "low", "close", "volume"]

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

Fetcher = Callable[..., pd.DataFrame]


@contextmanager
def connect(path: Path | None = None) -> Iterator[sqlite3.Connection]:
    """Open the bar store, creating the tables if needed. Commits on a clean exit."""
    path = Path(path or DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    try:
        for table in TABLES.values():
            con.executescript(SCHEMA.format(table=table))
        yield con
        con.commit()
    finally:
        con.close()


def normalize(raw: pd.DataFrame, label: str = "") -> pd.DataFrame:
    """Raw yfinance frame -> validated bars indexed by UTC bar start, 04:00 to 20:00 on weekdays.

    Rows with a missing value, an impossible price or a repeated timestamp are dropped, and the
    number dropped for each reason is logged.
    """
    df = raw.rename(columns={"Open": "open", "High": "high", "Low": "low", "Close": "close", "Volume": "volume"})
    df = df.set_axis(pd.to_datetime(df.index, utc=True))[BAR_COLUMNS]
    received = len(df)
    df = df.dropna()
    missing = received - len(df)
    local = pd.DatetimeIndex(df.index).tz_convert(NY)
    df = df[(local.time >= DAY_OPEN) & (local.time < DAY_CLOSE) & (local.day_of_week < 5)]
    in_hours = len(df)
    ok = (
        (df[["open", "high", "low", "close"]] > 0).all(axis=1)
        & (df["high"] >= df[["open", "close", "low"]].max(axis=1) - PRICE_TOLERANCE)
        & (df["low"] <= df[["open", "close", "high"]].min(axis=1) + PRICE_TOLERANCE)
        & (df["volume"] >= 0)
    )
    df = df[ok]
    invalid = in_hours - len(df)
    df = df[~df.index.duplicated(keep="first")].sort_index()
    repeated = in_hours - invalid - len(df)
    dropped = missing + invalid + repeated
    if dropped:
        level = logging.WARNING if dropped > BAD_SHARE_WARNING * received else logging.INFO
        log.log(
            level,
            "%s: dropped %d of %d bars (%d with a missing value, %d with an impossible price, %d repeated)",
            label or "bars",
            dropped,
            received,
            missing,
            invalid,
            repeated,
        )
    return df


def drop_open_day(df: pd.DataFrame, now_ny: pd.Timestamp) -> pd.DataFrame:
    """Remove today's bars unless after-hours trading has ended: a live day is incomplete."""
    if now_ny.time() >= CLOSED_AFTER:
        return df
    return df[pd.DatetimeIndex(df.index).tz_convert(NY).date < now_ny.date()]


def insert_bars(con: sqlite3.Connection, kind: str, ticker: str, bars: pd.DataFrame) -> int:
    """Store bars. A bar already stored is left as it is. Returns new rows."""
    stamp = datetime.now(UTC).isoformat(timespec="seconds")
    starts = pd.DatetimeIndex(bars.index)
    values = bars[BAR_COLUMNS].to_numpy(dtype=float)
    rows = [(ticker, int(ts.timestamp()), *map(float, row), stamp) for ts, row in zip(starts, values, strict=True)]
    before = con.total_changes
    con.executemany(f"INSERT OR IGNORE INTO {TABLES[kind]} VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows)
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
    """Download one ticker's bars from Yahoo: the given span, or the latest 60 days without one."""
    if start is not None and end is not None:
        span: dict[str, object] = {"start": start.to_pydatetime(), "end": end.to_pydatetime()}
    else:
        span = {"period": "60d"}
    raw = yf.download(
        ticker,
        interval=kind,
        auto_adjust=False,
        prepost=True,
        progress=False,
        multi_level_index=False,
        threads=False,
        **span,
    )
    if raw is None or raw.empty:
        return pd.DataFrame(columns=BAR_COLUMNS)
    return drop_open_day(normalize(raw, f"{ticker} {kind}"), pd.Timestamp.now(tz=NY))


def newest_1m(con: sqlite3.Connection, ticker: str) -> pd.Timestamp | None:
    """Start of the newest stored 1-minute bar for a ticker."""
    ts = con.execute(f"SELECT MAX(ts) FROM {TABLES['1m']} WHERE ticker = ?", (ticker,)).fetchone()[0]
    return pd.Timestamp(ts, unit="s", tz="UTC") if ts else None


def capture(
    con: sqlite3.Connection,
    tickers: list[str] | None = None,
    pause_s: float = 0.6,
    fetcher: Fetcher | None = None,
    now: pd.Timestamp | None = None,
) -> tuple[dict[str, int], list[str]]:
    """Store what Yahoo serves for each ticker. Returns new rows per stored ticker, and the
    tickers that failed."""
    now = now or pd.Timestamp.now(tz="UTC")
    fetcher = fetcher or fetch
    counts: dict[str, int] = {}
    failed: list[str] = []
    for ticker in tickers or TICKERS:
        try:
            new = 0
            for start, end in requests_1m(now, newest_1m(con, ticker)):
                new += insert_bars(con, "1m", ticker, fetcher(ticker, "1m", start, end))
                con.commit()
                clock.sleep(pause_s)
            new += insert_bars(con, "5m", ticker, fetcher(ticker, "5m"))
            con.commit()
            counts[ticker] = new
            log.info("%s: %d new bars", ticker, new)
        except Exception:
            # yfinance raises many types. One ticker failing must not stop the others; the
            # failure is reported through the return value and the exit code.
            failed.append(ticker)
            log.exception("%s failed", ticker)
        clock.sleep(pause_s)
    return counts, failed


def problems(con: sqlite3.Connection, failed: list[str], now: pd.Timestamp) -> list[str]:
    """What is wrong after a run, in plain words. Empty when the run was clean."""
    found = []
    if failed:
        found.append(f"{len(failed)} tickers failed: {', '.join(sorted(failed))}.")
    newest = newest_1m(con, TICKERS[0])
    if newest is None:
        found.append(f"No {TICKERS[0]} minute bars are stored.")
    else:
        age_days = (now - newest) / pd.Timedelta(days=1)
        if age_days > MAX_AGE_DAYS:
            found.append(f"The newest {TICKERS[0]} minute bar is {age_days:.1f} days old.")
    return found


def status(con: sqlite3.Connection) -> list[str]:
    """One line per ticker and bar size: how many bars are stored and the span they cover."""
    lines = []
    for kind, table in TABLES.items():
        query = f"SELECT ticker, COUNT(*), MIN(ts), MAX(ts) FROM {table} GROUP BY ticker ORDER BY ticker"
        for ticker, n, lo, hi in con.execute(query):
            first, last = (
                pd.Timestamp(t, unit="s", tz="UTC").tz_convert(NY).strftime("%Y-%m-%d %H:%M") for t in (lo, hi)
            )
            lines.append(f"{kind} {ticker}: {n} bars, {first} .. {last}")
    return lines


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    with connect() as con:
        counts, failed = capture(con)
        print(f"{len(counts)} tickers stored, {sum(counts.values())} new bars, {len(failed)} failed")
        print("\n".join(status(con)))
        found = problems(con, failed, pd.Timestamp.now(tz="UTC"))
    for problem in found:
        print(f"PROBLEM: {problem}")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
