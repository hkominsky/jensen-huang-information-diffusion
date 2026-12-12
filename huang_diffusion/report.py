"""Builds the chart page from the stored results. Needs no prices, only ``results/case-huang.json``.

    python -m huang_diffusion.report

``report/index.html`` is a build output: ``report/template.html`` with the results placed in it.
It is kept in git so the charts open without running anything, and a test checks it matches.
"""

from __future__ import annotations

import json
from typing import Any

from huang_diffusion.settings import REPORT_PATH, RESULTS_PATH, TEMPLATE_PATH

PLACEHOLDER = "__DATA__"


def render(results: list[dict[str, Any]], template: str) -> str:
    """The chart page for these results."""
    if template.count(PLACEHOLDER) != 1:
        raise ValueError(f"the template must contain {PLACEHOLDER} exactly once")
    return template.replace(PLACEHOLDER, json.dumps(results, separators=(",", ":")))


def build() -> None:
    """Rebuild ``report/index.html`` from the results file."""
    results = json.loads(RESULTS_PATH.read_text(encoding="utf-8"))
    page = render(results, TEMPLATE_PATH.read_text(encoding="utf-8"))
    REPORT_PATH.write_text(page, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    build()
