"""How completely the regular-hours 5-minute bars behind ``structure.py`` are stored.

The counting is done in SQL (``coverage.sql``): each ticker's share of the bars that should exist,
its least complete session and its longest run of missing bars. This only supplies the list of bars
that should exist. It reads ``data/case-nvda.sqlite`` and writes ``results/coverage.json``.

    python -m huang_diffusion.coverage
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

import pandas as pd

from huang_diffusion import structure
from huang_diffusion.settings import COVERAGE_PATH, DB_PATH, NY, TABLES

QUERY = (Path(__file__).parent / "coverage.sql").read_text(encoding="utf-8")


def coverage(con: sqlite3.Connection, table: str, expected: list[tuple[str, int]]) -> list[dict[str, Any]]:
    """One row per ticker in ``table``, least complete first, against the ``expected`` bars given as
    (session, bar start in epoch seconds)."""
    con.execute("CREATE TEMP TABLE expected (session TEXT NOT NULL, ts INTEGER PRIMARY KEY)")
    try:
        con.executemany("INSERT INTO expected VALUES (?, ?)", expected)
        found = con.execute(QUERY.format(table=table))
        names = [column[0] for column in found.description]
        return [dict(zip(names, row, strict=True)) for row in found]
    finally:
        con.execute("DROP TABLE expected")


def build(db: Path = DB_PATH) -> dict[str, Any]:
    """Everything in ``results/coverage.json``."""
    days, half_days = structure.stored_sessions(db)
    grid, labels = structure.session_grid(days, half_days)
    expected = [(days[s].isoformat(), int(ts.timestamp())) for ts, s in zip(grid, labels, strict=True)]
    with closing(sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)) as con:
        rows = coverage(con, TABLES["5m"], expected)
    for row in rows:
        start = row.pop("gap_start")
        local = None if start is None else pd.Timestamp(start, unit="s", tz="UTC").tz_convert(NY)
        row["longest_gap_start"] = None if local is None else local.strftime("%Y-%m-%d %H:%M")
        row["share"], row["worst_share"] = round(row["share"], 4), round(row["worst_share"], 4)
    return {
        "bar_minutes": structure.BAR,
        "sessions": len(days),
        "first": days[0].isoformat(),
        "last": days[-1].isoformat(),
        "tickers": rows,
    }


def main() -> None:
    out = build()
    COVERAGE_PATH.write_text(json.dumps(out, indent=1), encoding="utf-8", newline="\n")
    for row in out["tickers"]:
        gap = row["longest_gap_bars"] * out["bar_minutes"]
        where = f", longest gap {gap} min from {row['longest_gap_start']}" if gap else ""
        print(f"{row['ticker']}: {row['stored']} of {row['expected']} bars ({row['share']:.2%}){where}")


if __name__ == "__main__":
    main()
