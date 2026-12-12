"""The study's fixed dates and the commands that count events and run each sample.

The dates were written on 2026-12-11, the day of the first bar download, and do not move. Yahoo
served 60 trading days that day, 2026-09-18 to 2026-12-11; one (2026-11-27) was a half day, which
leaves 59 full trading days. The hold-back is the last 15 of them and the explored period the 44
before.

The hold-back and the extension each run once. A finished run leaves ``results/<sample>.json``;
while that file exists the run is refused. Both also refuse to run on code that differs from the
code the explored period ran on.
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
    ev = measure.locate(edgar.load_filings(con), list(days.index), days["full"].to_numpy())
    ev = measure.select_events(ev[(ev["day"] >= start) & (ev["day"] <= end)])
    ev["sample"] = "extension" if sample == "extension" else np.where(ev["day"] >= HOLDBACK_START, "holdback", "explore")
    counts = ev.groupby(["sample", "status"]).size().unstack(fill_value=0)
    kept = ev[ev["status"] == "included"]
    counts["days_with_included"] = kept.groupby("sample")["day"].nunique()
    return counts.fillna(0).astype(int)


def check_allowed(sample: str, today: date, results_dir: Path = RESULTS_DIR) -> None:
    """Raise unless ``sample`` may run now."""
    if sample == "explore":
        return
    if (results_dir / f"{sample}.json").exists():
        raise RuntimeError(f"the {sample} run has already been used; it runs once")
    explored = results_dir / "explore.json"
    if not explored.exists():
        raise RuntimeError("the explored period has not been run yet")
    if json.loads(explored.read_text(encoding="utf-8"))["code_hash"] != code_hash():
        raise RuntimeError("the code has changed since the explored run; rerun the explored period first or restore the code")
    if sample == "extension" and today <= EXTENSION_END:
        raise RuntimeError(f"the extension runs once, after {EXTENSION_END}")


def run(con: sqlite3.Connection, sample: str, today: date, results_dir: Path = RESULTS_DIR) -> dict:
    """Measure ``sample``, write its result files and return the summary."""
    check_allowed(sample, today, results_dir)
    start, end = block(sample)
    filings = edgar.load_filings(con)
    wrong = edgar.time_disagreements(filings)
    if len(wrong):
        raise RuntimeError(f"{len(wrong)} filings have a header time that differs from the API time; audit them first")
    result = measure.analyse(filings, load_block_bars(con, start, end), sample, start, end,
                             None if sample == "extension" else HOLDBACK_START)
    events, selection = result.pop("events"), result.pop("selection")
    result.update(code_hash=code_hash(), run_date=today.isoformat())
    results_dir.mkdir(parents=True, exist_ok=True)
    events.to_csv(results_dir / f"{sample}_events.csv", index=False)
    selection[selection["sample"] == sample].to_csv(results_dir / f"{sample}_selection.csv", index=False)
    (results_dir / f"{sample}.json").write_text(json.dumps(result, indent=1, default=str), encoding="utf-8")
    return result
