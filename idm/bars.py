"""5-minute bars from Yahoo Finance through yfinance (unofficial access; research use only).

Yahoo serves 5-minute bars for the latest 60 trading days only, so every run stores whatever is
served and never changes a bar that is already stored. Prices are unadjusted, regular session
only, keyed by bar start in UTC. One ticker at a time: the machine is short of memory.
"""

from __future__ import annotations

import logging
import sqlite3
import time as clock
from datetime import time

import pandas as pd

from idm import config, store

log = logging.getLogger(__name__)
SESSION_OPEN, SESSION_CLOSE = time(9, 30), time(16, 0)


def normalize(raw: pd.DataFrame) -> pd.DataFrame:
    """Raw yfinance frame -> validated bars indexed by UTC bar start, regular session only."""
    df = raw.rename(columns={"Open": "open", "High": "high", "Low": "low", "Close": "close", "Volume": "volume"})
    idx = pd.to_datetime(df.index, utc=True)
    df = df.set_axis(idx)[store.BAR_COLUMNS].dropna()
    local = df.index.tz_convert(config.NY)
    df = df[(local.time >= SESSION_OPEN) & (local.time < SESSION_CLOSE) & (local.day_of_week < 5)]
    ok = (
        (df[["open", "high", "low", "close"]] > 0).all(axis=1)
        & (df["high"] >= df[["open", "close", "low"]].max(axis=1) - 1e-6)
        & (df["low"] <= df[["open", "close", "high"]].min(axis=1) + 1e-6)
        & (df["volume"] >= 0)
    )
    if (~ok).any():
        log.warning("dropping %d bars that fail the price and volume checks", int((~ok).sum()))
    df = df[ok]
    if df.index.has_duplicates:
        raise ValueError("duplicate timestamps in intraday data")
    return df.sort_index()


def drop_open_session(df: pd.DataFrame, now_ny: pd.Timestamp) -> pd.DataFrame:
    """Remove today's bars unless the session has closed: the latest bar of a live session is partial."""
    if now_ny.hour > 16 or (now_ny.hour == 16 and now_ny.minute >= 30):
        return df
    return df[df.index.tz_convert(config.NY).date < now_ny.date()]


def download(yahoo: str) -> pd.DataFrame:
    import yfinance as yf

    raw = yf.download(yahoo, period="60d", interval=f"{config.BAR_MIN}m", auto_adjust=False, prepost=False,
                      progress=False, multi_level_index=False, threads=False)
    if raw is None or raw.empty:
        raise RuntimeError("no intraday data returned")
    return drop_open_session(normalize(raw), pd.Timestamp.now(tz=config.NY))


def ingest(con: sqlite3.Connection, tickers: list[str] | None = None, resume: bool = False, pause_s: float = 0.5,
           attempts: int = 3, fetch=download) -> dict[str, int]:
    """Store bars for the universe (benchmark first). Returns new rows per ticker; -1 marks a failure.

    ``resume`` skips tickers that already have a successful download logged today (New York date).
    """
    run_date = pd.Timestamp.now(tz=config.NY).date().isoformat()
    rows = con.execute("SELECT ticker, yahoo FROM universe ORDER BY role, ticker").fetchall()
    if tickers:
        rows = [r for r in rows if r[0] in set(tickers)]
    done = {r[0] for r in con.execute(
        "SELECT ticker FROM downloads WHERE run_date = ? AND error IS NULL", (run_date,))} if resume else set()
    counts: dict[str, int] = {}
    for ticker, yahoo in rows:
        if ticker in done:
            continue
        error, df = None, None
        for attempt in range(attempts):
            try:
                df = fetch(yahoo)
                error = None
                break
            except Exception as exc:  # noqa: BLE001 - yfinance raises many types; the failure is logged and the run goes on
                error = f"{type(exc).__name__}: {exc}"[:500]
                clock.sleep(pause_s * 10 * (attempt + 1))
        if df is None or df.empty:
            con.execute("INSERT INTO downloads (run_date, ticker, error) VALUES (?, ?, ?)",
                        (run_date, ticker, error or "no bars after cleaning"))
            counts[ticker] = -1
            log.warning("%s failed: %s", ticker, error)
        else:
            new = store.insert_bars(con, ticker, df)
            con.execute(
                "INSERT INTO downloads (run_date, ticker, rows_served, rows_new, first_ts, last_ts) VALUES (?, ?, ?, ?, ?, ?)",
                (run_date, ticker, len(df), new, int(df.index[0].timestamp()), int(df.index[-1].timestamp())))
            counts[ticker] = new
            log.info("%s: %d served, %d new, %s .. %s", ticker, len(df), new, df.index[0], df.index[-1])
        con.commit()
        clock.sleep(pause_s)
    return counts


def trading_days(con: sqlite3.Connection) -> pd.DataFrame:
    """One row per New York date with benchmark bars: bar count and whether it is a full session."""
    spy = store.load_bars(con, config.BENCHMARK)
    days = pd.Series(spy.index.tz_convert(config.NY).date, name="day")
    out = days.value_counts().sort_index().rename("bars").to_frame()
    out["full"] = out["bars"] == config.BARS_PER_DAY
    return out
