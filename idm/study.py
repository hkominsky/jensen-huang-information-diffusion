"""The study's fixed dates and the commands that count events and run each sample.

The dates were written on 2026-12-11, the day of the first bar download, and do not move. Yahoo
served 60 trading days that day, 2026-09-18 to 2026-12-11; one (2026-11-27) was a half day, which
leaves 59 full trading days. The hold-back is the last 15 of them and the explored period the 44
before.

Every sample runs once. A run writes ``results/<sample>.started`` before it reads a price and
``results/<sample>.json`` when it finishes; while either exists the run is refused. The hold-back
and the extension also refuse to run on code that differs from the code the explored period ran
on, and the hold-back refuses if the window's bars or filings have changed since then. These locks
guard against accidents: ``measure.analyse`` itself can be called on any sample.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from idm import bars as bars_mod
from idm import config, edgar, measure

WINDOW_START = date(2026, 9, 18)
WINDOW_END = date(2026, 12, 11)
HOLDBACK_START = date(2026, 11, 19)
EXTENSION_START = date(2026, 12, 14)
EXTENSION_END = date(2027, 2, 12)
FILINGS_START = date(2026, 9, 1)
RESULTS_DIR = config.ROOT / "results"


def block(sample: str) -> tuple[date, date]:
    return (EXTENSION_START, EXTENSION_END) if sample == "extension" else (WINDOW_START, WINDOW_END)


def code_hash() -> str:
    """One hash over the package source, so a run can be tied to the code that produced it."""
    digest = hashlib.sha256()
    for path in sorted(Path(__file__).parent.glob("*.py")):
        digest.update(path.name.encode())
        digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()[:16]


def load_block_bars(con: sqlite3.Connection, start: date, end: date) -> dict[str, pd.DataFrame]:
    """Bars for the block's dates only: nothing outside the block is read."""
    lo = int(pd.Timestamp(start, tz=config.NY).timestamp())
    hi = int((pd.Timestamp(end, tz=config.NY) + pd.Timedelta(days=1)).timestamp())
    df = pd.read_sql_query("SELECT ticker, ts, open, close, volume FROM bars WHERE ts >= ? AND ts < ? ORDER BY ticker, ts",
                           con, params=(lo, hi))
    df["ts"] = pd.to_datetime(df["ts"], unit="s", utc=True)
    return {t: g.drop(columns="ticker").set_index("ts") for t, g in df.groupby("ticker")}


def count_events(con: sqlite3.Connection, sample: str = "explore") -> pd.DataFrame:
    """Filing statuses per sample from filing times and the trading calendar alone. No price or
    volume is read, so the window-completeness check is left to the run itself."""
    start, end = block(sample)
    days = bars_mod.trading_days(con)
    days = days[(days.index >= start) & (days.index <= end)]
    filings = edgar.load_filings(con)
    with_bars = {r[0] for r in con.execute("SELECT DISTINCT ticker FROM bars")}
    filings = filings[filings["ticker"].isin(with_bars)]
    ev = measure.locate(filings, list(days.index), days["full"].to_numpy())
    ev = measure.select_events(ev[(ev["day"] >= start) & (ev["day"] <= end)])
    ev["sample"] = "extension" if sample == "extension" else np.where(ev["day"] >= HOLDBACK_START, "holdback", "explore")
    counts = ev.groupby(["sample", "status"]).size().unstack(fill_value=0)
    kept = ev[ev["status"] == "included"]
    counts["days_with_included"] = kept.groupby("sample")["day"].nunique()
    return counts.fillna(0).astype(int)


def fingerprint(con: sqlite3.Connection, start: date, end: date) -> dict:
    """What the block's data looked like: bar count, and filings near enough to touch its pool."""
    lo = int(pd.Timestamp(start, tz=config.NY).timestamp())
    hi = int((pd.Timestamp(end, tz=config.NY) + pd.Timedelta(days=1)).timestamp())
    bars = con.execute("SELECT COUNT(*) FROM bars WHERE ts >= ? AND ts < ?", (lo, hi)).fetchone()[0]
    reach = pd.Timedelta(days=6)
    filings = con.execute("SELECT COUNT(*), COUNT(exhibits) FROM filings WHERE accepted_utc >= ? AND accepted_utc < ?", (
        (pd.Timestamp(start, tz=config.NY) - reach).tz_convert("UTC").isoformat(timespec="seconds"),
        (pd.Timestamp(end, tz=config.NY) + reach).tz_convert("UTC").isoformat(timespec="seconds"))).fetchone()
    return {"bars": bars, "filings": filings[0], "filings_with_header": filings[1]}


def check_allowed(con: sqlite3.Connection | None, sample: str, today: date, results_dir: Path = RESULTS_DIR) -> None:
    """Raise unless ``sample`` may run now. ``con`` is needed for the data checks; without it only
    the file locks, the code hash and the date are checked."""
    for suffix in ("started", "json"):
        if (results_dir / f"{sample}.{suffix}").exists():
            raise RuntimeError(f"the {sample} run has already been used; every sample runs once")
    if sample == "explore":
        return
    explored = results_dir / "explore.json"
    if not explored.exists():
        raise RuntimeError("the explored period has not been run yet")
    first = json.loads(explored.read_text(encoding="utf-8"))
    if first["code_hash"] != code_hash():
        raise RuntimeError("the code has changed since the explored run; restore the code it ran on")
    if sample == "holdback":
        if con is not None and first["fingerprint"] != fingerprint(con, WINDOW_START, WINDOW_END):
            raise RuntimeError("bars or filings for the window have changed since the explored run")
        return
    if today <= EXTENSION_END:
        raise RuntimeError(f"the extension runs once, after {EXTENSION_END}")
    if con is not None:
        last_bar = bars_mod.trading_days(con).index[-1]
        last_filing_download = con.execute("SELECT MAX(downloaded_at) FROM filings").fetchone()[0] or ""
        if last_bar < EXTENSION_END:
            raise RuntimeError(f"bars stop at {last_bar}; download them up to {EXTENSION_END} first")
        if last_filing_download[:10] <= EXTENSION_END.isoformat():
            raise RuntimeError(f"filings were last downloaded on {last_filing_download[:10]}; download them again first")


def run(con: sqlite3.Connection, sample: str, today: date, results_dir: Path = RESULTS_DIR) -> dict:
    """Measure ``sample``, write its result files and return the summary."""
    check_allowed(con, sample, today, results_dir)
    start, end = block(sample)
    filings = edgar.load_filings(con)
    wrong = edgar.time_disagreements(filings)
    if len(wrong):
        raise RuntimeError(f"{len(wrong)} filings have a header time that differs from the API time; audit them first")
    results_dir.mkdir(parents=True, exist_ok=True)
    (results_dir / f"{sample}.started").write_text(f"{today.isoformat()} {code_hash()}\n", encoding="utf-8")
    result = measure.analyse(filings, load_block_bars(con, start, end), sample, start, end,
                             None if sample == "extension" else HOLDBACK_START)
    events, selection = result.pop("events"), result.pop("selection")
    result.update(code_hash=code_hash(), run_date=today.isoformat(), fingerprint=fingerprint(con, start, end))
    (results_dir / f"{sample}.json").write_text(json.dumps(result, indent=1, default=str), encoding="utf-8")
    events.to_csv(results_dir / f"{sample}_events.csv", index=False)
    selection[selection["sample"] == sample].to_csv(results_dir / f"{sample}_selection.csv", index=False)
    return result


def combined_verdict(explored: str, other: str, final: bool) -> str:
    """The record's verdict over two samples: the explored period with the hold-back (first,
    provisional) or with the extension (final)."""
    if "too few events" in (explored, other):
        return "too few events"
    if explored == "pass" and other == "pass":
        return "pass"
    if (explored == "pass") != (other == "pass"):
        return "not supported" if final else "unsettled"
    return "fail"
