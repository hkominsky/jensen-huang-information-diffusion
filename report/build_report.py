"""Builds report/index.html from results/*.json: the event curve against the placebo curve for each
sample that has run, with the pass marks beside it. Reads result files only, never a price.

    python report/build_report.py
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = [("explore", "Explored period"), ("holdback", "Hold-back"), ("extension", "Extension")]
KEEP = ("n_events", "n_days", "min_events", "min_days", "curve", "marks", "verdict")


def load() -> list[dict]:
    out = []
    for key, title in SAMPLES:
        path = ROOT / "results" / f"{key}.json"
        if not path.exists():
            continue
        raw = json.loads(path.read_text(encoding="utf-8"))
        start, end = raw["block"]
        if key == "explore":
            end = (date.fromisoformat(raw["holdback_start"]) - timedelta(days=1)).isoformat()  # the day before the hold-back
        elif key == "holdback":
            start = raw["holdback_start"]
        out.append({"key": key, "title": title, "dates": f"{start} to {end}", "run_date": raw["run_date"],
                    "measures": {m: {k: v[k] for k in KEEP} for m, v in raw["measures"].items()}})
    return out


def main() -> None:
    template = (Path(__file__).parent / "template.html").read_text(encoding="utf-8")
    html = template.replace("__DATA__", json.dumps(load(), separators=(",", ":")))
    (Path(__file__).parent / "index.html").write_text(html, encoding="utf-8", newline="\n")
    print("wrote report/index.html")


if __name__ == "__main__":
    main()
