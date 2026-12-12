"""Stores 1-minute bars from Polygon.io for the spread to other companies.

Yahoo serves 1-minute bars for 30 days only, which was too late for the first three big events.
Polygon.io serves them for about two years. The bars go into their own table of
``data/case-nvda.sqlite``, so Yahoo's stored bars and every published reading stay as they are.

The API key is read from ``data/polygon_key.txt`` (a folder git ignores). It is sent only to
Polygon, in a header, and is never printed.

    python -m huang_diffusion.polygon
"""

from __future__ import annotations

import json
import logging
import sqlite3
import time as clock
import urllib.error
import urllib.request
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from huang_diffusion.capture import BAR_COLUMNS, SCHEMA, TICKERS, normalize
from huang_diffusion.settings import DB_PATH, POLYGON_KEY_PATHS, POLYGON_TABLE

log = logging.getLogger(__name__)

FIRST_DAY = date(2026, 11, 6)  # the Friday before the first big event
LAST_DAY = date(2026, 12, 11)
URL = "https://api.polygon.io/v2/aggs/ticker/{ticker}/range/1/minute/{first}/{last}?adjusted=false&sort=asc&limit=50000"
PAUSE_S = 13.0  # the free plan allows 5 requests a minute
RETRIES = 3


def read_key(paths: tuple[Path, ...] = POLYGON_KEY_PATHS) -> str:
    """The API key from the first key file that exists."""
    for path in paths:
        if path.exists():
            return path.read_text(encoding="utf-8-sig").strip()
    raise FileNotFoundError(f"put the Polygon.io key in {paths[0]}")


def get(url: str, key: str) -> dict[str, Any]:
    """One request, waiting and trying again when the rate limit is hit."""
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}", "User-Agent": "research-script"})
    for attempt in range(RETRIES):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                answer: dict[str, Any] = json.loads(response.read())
                return answer
        except urllib.error.HTTPError as error:
            if error.code != 429 or attempt == RETRIES - 1:
                raise
            clock.sleep(60)
    raise RuntimeError("unreachable")


def to_bars(results: list[dict[str, Any]], label: str = "") -> pd.DataFrame:
    """Polygon's rows as validated bars indexed by UTC bar start, 04:00 to 20:00 on weekdays."""
    if not results:
        return pd.DataFrame(columns=BAR_COLUMNS)
    raw = pd.DataFrame(results).rename(columns={"o": "Open", "h": "High", "l": "Low", "c": "Close", "v": "Volume"})
    raw.index = pd.to_datetime(raw.pop("t"), unit="ms", utc=True)
    return normalize(raw, label)


def fetch(
    ticker: str, key: str, first: date = FIRST_DAY, last: date = LAST_DAY, pause: float = PAUSE_S
) -> pd.DataFrame:
    """Every 1-minute bar Polygon serves for a ticker between two days, following its pages."""
    url: str | None = URL.format(ticker=ticker, first=first.isoformat(), last=last.isoformat())
    rows: list[dict[str, Any]] = []
    while url:
        answer = get(url, key)
        rows += answer.get("results") or []
        url = answer.get("next_url")
        clock.sleep(pause)
    return to_bars(rows, f"{ticker} Polygon 1m")


def store(con: sqlite3.Connection, ticker: str, bars: pd.DataFrame) -> int:
    """Store bars. A bar already stored is left as it is. Returns new rows."""
    con.executescript(SCHEMA.format(table=POLYGON_TABLE))
    stamp = datetime.now(UTC).isoformat(timespec="seconds")
    starts = pd.DatetimeIndex(bars.index)
    values = bars[BAR_COLUMNS].to_numpy(dtype=float)
    rows = [(ticker, int(ts.timestamp()), *map(float, row), stamp) for ts, row in zip(starts, values, strict=True)]
    before = con.total_changes
    con.executemany(f"INSERT OR IGNORE INTO {POLYGON_TABLE} VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows)
    con.commit()
    return con.total_changes - before


def stored_tickers(con: sqlite3.Connection) -> set[str]:
    con.executescript(SCHEMA.format(table=POLYGON_TABLE))
    return {row[0] for row in con.execute(f"SELECT DISTINCT ticker FROM {POLYGON_TABLE}")}


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    key = read_key()
    failed = []
    con = sqlite3.connect(DB_PATH)
    try:
        done = stored_tickers(con)
        for ticker in TICKERS:
            if ticker in done:
                continue
            try:
                bars = fetch(ticker, key)
                log.info("%s: %d bars served, %d new", ticker, len(bars), store(con, ticker, bars))
            except (urllib.error.URLError, TimeoutError, ValueError) as error:
                failed.append(ticker)
                log.info("PROBLEM: %s failed: %s", ticker, type(error).__name__)
    finally:
        con.close()
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
