"""8-K filings from SEC EDGAR: form, items, acceptance time and exhibit list.

Three public sources, all free:

* ``company_tickers.json`` maps a ticker to the company's SEC number (CIK).
* The submissions API lists each company's filings with ``acceptanceDateTime``, the second the
  filing became public. Companies that file very often (banks) have their list split over several
  files; every file that reaches back to the start date is read.
* Each filing's header page (`-index-headers.html`) repeats the acceptance time in New York time and lists the documents
  in the filing, which is where the press release exhibit (99.1) shows. The header time is stored
  beside the API time so the two can be checked against each other.

The SEC asks automated clients to say who they are, so nothing here runs until a User-Agent with a
contact address has been set (see ``user_agent``). Two share classes of one company (GOOG and
GOOGL) share a CIK, so each gets a copy of every filing.
"""

from __future__ import annotations

import html
import logging
import os
import re
import sqlite3
import time
from datetime import UTC, date, datetime

import httpx
import pandas as pd

from idm import config, store

log = logging.getLogger(__name__)
FORMS = ("8-K", "8-K/A")
TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/"
ARCHIVE_URL = "https://www.sec.gov/Archives/edgar/data/"
USER_AGENT_FILE = "sec_user_agent.txt"
MIN_INTERVAL_S = 0.25  # 4 requests a second; the SEC's stated ceiling is 10

SCHEMA = """
CREATE TABLE IF NOT EXISTS filings (
    accession         TEXT NOT NULL,
    ticker            TEXT NOT NULL,
    cik               TEXT NOT NULL,
    form              TEXT NOT NULL,
    accepted_utc      TEXT NOT NULL,   -- from the submissions API
    filing_date       TEXT,
    items             TEXT,
    primary_document  TEXT,
    header_accepted   TEXT,            -- from the filing header, New York wall time, YYYYMMDDHHMMSS
    exhibits          TEXT,            -- document types in the filing, comma separated
    downloaded_at     TEXT NOT NULL,
    PRIMARY KEY (accession, ticker)
);
"""


def user_agent() -> str:
    """The User-Agent sent to the SEC: ``IDM_SEC_USER_AGENT`` or the first line of
    ``data/sec_user_agent.txt`` (not in git). There is no default; the owner decides what is sent."""
    value = os.environ.get("IDM_SEC_USER_AGENT", "").strip()
    path = config.DATA_DIR / USER_AGENT_FILE
    if not value and path.exists():
        value = path.read_text(encoding="utf-8").strip().splitlines()[0].strip()
    if not value:
        raise RuntimeError(f"no SEC User-Agent set: put one line such as 'Your Name you@example.com' in {path}")
    return value


class Client:
    """Fixed User-Agent, a minimum gap between calls, retry with backoff."""

    def __init__(self, agent: str | None = None, min_interval_s: float = MIN_INTERVAL_S, max_retries: int = 5):
        self.min_interval_s, self.max_retries, self._last = min_interval_s, max_retries, 0.0
        self._http = httpx.Client(headers={"User-Agent": agent or user_agent()}, timeout=60, follow_redirects=True)

    def get(self, url: str) -> httpx.Response:
        delay = 5.0
        for attempt in range(self.max_retries):
            wait = self._last + self.min_interval_s - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            try:
                resp = self._http.get(url)
                self._last = time.monotonic()
                if resp.status_code not in (403, 429) and resp.status_code < 500:
                    resp.raise_for_status()
                    return resp
                problem = f"HTTP {resp.status_code}"
            except httpx.TransportError as exc:
                self._last, problem = time.monotonic(), repr(exc)
            delay *= 2
            log.warning("GET %s failed (%s); retry %d in %.0fs", url, problem, attempt + 1, delay)
            time.sleep(min(delay, 120))
        raise RuntimeError(f"GET {url} failed after {self.max_retries} attempts")


# --------------------------------------------------------------------------- parsing

def ticker_map(payload: dict) -> dict[str, str]:
    """``company_tickers.json`` -> ticker (EDGAR writes BRK-B) -> ten-digit CIK."""
    return {row["ticker"].upper(): f"{int(row['cik_str']):010d}" for row in payload.values()}


def parse_filings(arrays: dict, start: date) -> list[dict]:
    """8-Ks and their amendments accepted on or after ``start`` (UTC date) from one filings list."""
    out = []
    for i, form in enumerate(arrays["form"]):
        if form not in FORMS:
            continue
        accepted = datetime.fromisoformat(arrays["acceptanceDateTime"][i]).astimezone(UTC)
        if accepted.date() < start:
            continue
        out.append({"accession": arrays["accessionNumber"][i], "form": form,
                    "accepted_utc": accepted.isoformat(timespec="seconds"), "filing_date": arrays["filingDate"][i],
                    "items": arrays["items"][i] or "", "primary_document": arrays["primaryDocument"][i] or ""})
    return out


def older_files(payload: dict, start: date) -> list[str]:
    """Names of the extra filing lists that reach back to ``start``."""
    return [f["name"] for f in payload["filings"].get("files", []) if f.get("filingTo", "") >= start.isoformat()]


ACCEPTED = re.compile(r"<ACCEPTANCE-DATETIME>\s*(\d{14})")
DOC_TYPE = re.compile(r"<DOCUMENT>\s*<TYPE>\s*([^\s<]+)")


def parse_header(text: str) -> tuple[str | None, list[str]]:
    """Acceptance time (New York wall time, YYYYMMDDHHMMSS) and the document types of a filing."""
    text = html.unescape(text)  # the index page escapes the document list
    accepted = ACCEPTED.search(text)
    return (accepted.group(1) if accepted else None), [t.upper() for t in DOC_TYPE.findall(text)]


def header_url(cik: str, accession: str) -> str:
    return f"{ARCHIVE_URL}{int(cik)}/{accession.replace('-', '')}/{accession}-index-headers.html"


PRESS_RELEASE = re.compile(r"^EX-99(\.0?1)?$")  # EX-99, EX-99.1 and EX-99.01 are one exhibit number written three ways


def has_press_release(exhibits: str | None) -> bool | None:
    """None when the filing's header has not been read."""
    if not isinstance(exhibits, str):
        return None
    return any(PRESS_RELEASE.match(e) for e in exhibits.split(","))


# --------------------------------------------------------------------------- download and storage

def fill_ciks(con: sqlite3.Connection, client: Client) -> list[str]:
    """Write each member's CIK from EDGAR's ticker list. Returns the tickers it could not match."""
    mapping = ticker_map(client.get(TICKERS_URL).json())
    missing = []
    for ticker, yahoo in con.execute("SELECT ticker, yahoo FROM universe WHERE role = 'member' AND cik IS NULL").fetchall():
        cik = mapping.get(yahoo) or mapping.get(ticker)
        if cik:
            con.execute("UPDATE universe SET cik = ? WHERE ticker = ?", (cik, ticker))
        else:
            missing.append(ticker)
    return missing


def ingest_filings(con: sqlite3.Connection, client: Client, start: date) -> dict[str, int]:
    """Store every 8-K and 8-K/A since ``start`` for each member. Returns new filings per ticker."""
    con.executescript(SCHEMA)
    members = pd.read_sql_query("SELECT ticker, cik FROM universe WHERE role = 'member' AND cik IS NOT NULL ORDER BY ticker", con)
    counts = {}
    for cik, group in members.groupby("cik"):
        payload = client.get(f"{SUBMISSIONS_URL}CIK{cik}.json").json()
        rows = parse_filings(payload["filings"]["recent"], start)
        for name in older_files(payload, start):
            rows += parse_filings(client.get(SUBMISSIONS_URL + name).json(), start)
        stamp = store.now_utc()
        for ticker in group["ticker"]:
            before = con.total_changes
            con.executemany(
                "INSERT OR IGNORE INTO filings (accession, ticker, cik, form, accepted_utc, filing_date, items,"
                " primary_document, downloaded_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [(r["accession"], ticker, cik, r["form"], r["accepted_utc"], r["filing_date"], r["items"],
                  r["primary_document"], stamp) for r in rows])
            counts[ticker] = con.total_changes - before
        con.commit()
    return counts


def ingest_headers(con: sqlite3.Connection, client: Client) -> int:
    """Fetch the header of every original 8-K that does not have one yet. Returns headers stored."""
    todo = con.execute("SELECT DISTINCT accession, cik FROM filings WHERE form = '8-K' AND exhibits IS NULL").fetchall()
    for n, (accession, cik) in enumerate(todo, 1):
        accepted, types = parse_header(client.get(header_url(cik, accession)).text)
        if accepted is None or not types:
            raise RuntimeError(f"unexpected header format for {accession}")
        con.execute("UPDATE filings SET header_accepted = ?, exhibits = ? WHERE accession = ?",
                    (accepted, ",".join(types), accession))
        if n % 100 == 0:
            con.commit()
            log.info("headers: %d of %d", n, len(todo))
    return len(todo)


def load_filings(con: sqlite3.Connection) -> pd.DataFrame:
    """Filings in the shape the measurement takes."""
    con.executescript(SCHEMA)
    df = pd.read_sql_query("SELECT accession, ticker, form, accepted_utc, items, exhibits, header_accepted FROM filings", con)
    df["accession"] = df["accession"] + ":" + df["ticker"]  # one event per share class
    df["t0"] = pd.to_datetime(df.pop("accepted_utc"), utc=True)
    df["has_press_release"] = df["exhibits"].map(has_press_release)
    return df


def time_disagreements(filings: pd.DataFrame) -> pd.DataFrame:
    """Filings whose header time (New York) is not the API time (UTC). There should be none."""
    known = filings[filings["header_accepted"].notna()].copy()
    header = pd.to_datetime(known["header_accepted"], format="%Y%m%d%H%M%S").dt.tz_localize(config.NY).dt.tz_convert("UTC")
    known["header_utc"] = header
    return known[(header - known["t0"]).abs() > pd.Timedelta(seconds=1)]
