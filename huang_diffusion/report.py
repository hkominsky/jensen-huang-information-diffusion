"""Builds the chart page from the stored results. Needs no prices, only ``results/case-huang.json``,
``results/context.json``, ``results/spillover.json`` and ``results/structure.json``.

    python -m huang_diffusion.report

``report/index.html`` is a build output: ``report/template.html`` with the result files placed in it.
It is kept in git so the charts open without running anything, and a test checks it matches.
"""

from __future__ import annotations

import json
from typing import Any

from huang_diffusion.settings import (
    CONTEXT_PATH,
    MINUTE_PATH,
    REPORT_PATH,
    RESULTS_PATH,
    SPILLOVER_PATH,
    STRUCTURE_PATH,
    TEMPLATE_PATH,
)

PLACEHOLDER = "__DATA__"
CONTEXT_PLACEHOLDER = "__CONTEXT__"
SPILLOVER_PLACEHOLDER = "__SPILLOVER__"
STRUCTURE_PLACEHOLDER = "__STRUCTURE__"


def render(
    results: list[dict[str, Any]],
    context: dict[str, Any],
    spillover: dict[str, Any],
    structure: dict[str, Any],
    template: str,
) -> str:
    """The chart page for the case study's results, their context, the spread to other companies and
    how the related tickers move together."""
    page = template
    placed = (
        (PLACEHOLDER, results),
        (CONTEXT_PLACEHOLDER, context),
        (SPILLOVER_PLACEHOLDER, spillover),
        (STRUCTURE_PLACEHOLDER, structure),
    )
    for placeholder, value in placed:
        if template.count(placeholder) != 1:
            raise ValueError(f"the template must contain {placeholder} exactly once")
        page = page.replace(placeholder, json.dumps(value, separators=(",", ":")))
    return page


def inputs() -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, Any], dict[str, Any]]:
    """What the page shows: the measurements, their context, the spread to other companies and how
    the related tickers move together.

    When ``results/case-huang-minute.json`` exists, the measurements and context come from it:
    the same measurements read from 1-minute bars that reach all eight events. The readings
    fixed in advance stay in ``results/case-huang.json``.
    """
    spillover = json.loads(SPILLOVER_PATH.read_text(encoding="utf-8"))
    structure = json.loads(STRUCTURE_PATH.read_text(encoding="utf-8"))
    if MINUTE_PATH.exists():
        minute = json.loads(MINUTE_PATH.read_text(encoding="utf-8"))
        return minute["events"], minute["context"] | {"price_source": minute["source"]}, spillover, structure
    results, context = (json.loads(path.read_text(encoding="utf-8")) for path in (RESULTS_PATH, CONTEXT_PATH))
    return results, context, spillover, structure


def build() -> None:
    """Rebuild ``report/index.html`` from the result files."""
    page = render(*inputs(), TEMPLATE_PATH.read_text(encoding="utf-8"))
    REPORT_PATH.write_text(page, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    build()
