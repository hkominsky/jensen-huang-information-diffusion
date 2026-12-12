"""The universe: S&P 500 members as listed on the day of the first download, fixed after that.

The list is the daily holdings file of the SPDR S&P 500 ETF (SPY), which holds every index member.
The file as fetched is saved next to the database so the list can be checked later. SEC company
numbers (CIK) are not in it; they are filled in from EDGAR's own ticker list.
"""

from __future__ import annotations

import io
import re
import sqlite3
from datetime import date

import httpx
import pandas as pd

from idm import config

URL = "https://www.ssga.com/us/en/intermediary/library-content/products/fund-data/etfs/us/holdings-daily-us-en-%s.xlsx"
# fund -> (index it holds, expected number of stocks). MDY and SPSM are the widening allowed by
# variant 4 of the record: with SPY they make up the S&P 1500.
FUNDS = {"spy": ("S&P 500", 500), "mdy": ("S&P MidCap 400", 400), "spsm": ("S&P SmallCap 600", 600)}
TICKER = re.compile(r"^[A-Z]{1,5}(\.[A-Z])?$")
CUSIP = re.compile(r"^[0-9A-Z]{9}$")


def yahoo_symbol(ticker: str) -> str:
    """Yahoo writes share classes with a dash: BRK.B is BRK-B."""
    return ticker.replace(".", "-")


def parse_holdings(content: bytes, expected: int = 500) -> tuple[pd.DataFrame, str]:
    """Stock rows of the holdings file and its "as of" line. Cash and futures rows are left out."""
    raw = pd.read_excel(io.BytesIO(content), header=None, dtype=str)
    as_of = str(raw.loc[raw[0].str.startswith("Holdings", na=False), 1].iloc[0])
    head = raw.index[raw[0] == "Name"][0]
    table = raw.iloc[head + 1:].set_axis(raw.iloc[head].tolist(), axis=1)
    table = table[table["Ticker"].notna() & table["Identifier"].notna()]
    ticker, cusip = table["Ticker"].str.strip(), table["Identifier"].str.strip()
    stock = ticker.str.match(TICKER) & cusip.str.match(CUSIP) & (table["Local Currency"] == "USD")
    out = pd.DataFrame({"ticker": ticker[stock], "name": table.loc[stock, "Name"].str.strip(), "cusip": cusip[stock]})
    if out["ticker"].duplicated().any():
        raise ValueError("duplicate tickers in the holdings file")
    if not 0.96 * expected <= len(out) <= 1.04 * expected:
        raise ValueError(f"expected about {expected} holdings, found {len(out)}")
    return out.sort_values("ticker").reset_index(drop=True), as_of


def fetch_holdings(fund: str = "spy") -> bytes:
    resp = httpx.get(URL % fund, headers={"User-Agent": config.GENERIC_USER_AGENT}, timeout=60, follow_redirects=True)
    resp.raise_for_status()
    return resp.content


def store_universe(con: sqlite3.Connection, members: pd.DataFrame, today: date) -> int:
    """Write the universe once. A second call is refused: the list is fixed at first download."""
    if con.execute("SELECT COUNT(*) FROM universe").fetchone()[0]:
        raise RuntimeError("the universe is already stored and is fixed; it is not downloaded twice")
    rows = [(r.ticker, yahoo_symbol(r.ticker), r.name, r.cusip, None, "member", today.isoformat())
            for r in members.itertuples()]
    rows.append((config.BENCHMARK, config.BENCHMARK, "SPDR S&P 500 ETF Trust", None, None, "benchmark", today.isoformat()))
    con.executemany("INSERT INTO universe VALUES (?, ?, ?, ?, ?, ?, ?)", rows)
    return len(rows)


def add_members(con: sqlite3.Connection, members: pd.DataFrame, today: date) -> int:
    """Add stocks that are not in the universe yet (the one widening the record allows). Returns how many."""
    before = con.total_changes
    con.executemany("INSERT OR IGNORE INTO universe VALUES (?, ?, ?, ?, ?, ?, ?)",
                    [(r.ticker, yahoo_symbol(r.ticker), r.name, r.cusip, None, "member", today.isoformat())
                     for r in members.itertuples()])
    return con.total_changes - before


def load_universe(con: sqlite3.Connection) -> pd.DataFrame:
    return pd.read_sql_query("SELECT * FROM universe ORDER BY role, ticker", con)
