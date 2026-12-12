"""Builds the chart page from the stored results. Needs no prices, only ``results/case-huang.json``
``results/context.json`` and ``results/spillover.json``.

    python -m huang_diffusion.report

``report/index.html`` is a build output: ``report/template.html`` with the three result files placed in it.
It is kept in git so the charts open without running anything, and a test checks it matches.
"""

from __future__ import annotations

import json
from typing import Any

from huang_diffusion.settings import CONTEXT_PATH, REPORT_PATH, RESULTS_PATH, SPILLOVER_PATH, TEMPLATE_PATH

PLACEHOLDER = "__DATA__"
CONTEXT_PLACEHOLDER = "__CONTEXT__"
SPILLOVER_PLACEHOLDER = "__SPILLOVER__"


def render(results: list[dict[str, Any]], context: dict[str, Any], spillover: dict[str, Any], template: str) -> str:
    """The chart page for the case study's results, their context and the spread to other companies."""
    page = template
    placed = ((PLACEHOLDER, results), (CONTEXT_PLACEHOLDER, context), (SPILLOVER_PLACEHOLDER, spillover))
    for placeholder, value in placed:
        if template.count(placeholder) != 1:
            raise ValueError(f"the template must contain {placeholder} exactly once")
        page = page.replace(placeholder, json.dumps(value, separators=(",", ":")))
    return page


def build() -> None:
    """Rebuild ``report/index.html`` from the three result files."""
    results, context, spillover = (
        json.loads(path.read_text(encoding="utf-8")) for path in (RESULTS_PATH, CONTEXT_PATH, SPILLOVER_PATH)
    )
    page = render(results, context, spillover, TEMPLATE_PATH.read_text(encoding="utf-8"))
    REPORT_PATH.write_text(page, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    build()
