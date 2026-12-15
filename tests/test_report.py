"""The chart page is a build output of the results file and the template."""

import json

import pytest

from huang_diffusion import report
from huang_diffusion.settings import CONTEXT_PATH, MINUTE_PATH, REPORT_PATH, RESULTS_PATH, TEMPLATE_PATH

TEMPLATE = (
    "<script>const DATA = __DATA__; const CONTEXT = __CONTEXT__; const SPILLOVER = __SPILLOVER__; "
    "const S = __STRUCTURE__;</script>"
)


def test_render_places_the_results_and_the_context_in_the_template():
    page = report.render([{"key": "a", "move": 0.5}], {"windows": 3}, {"reading": "mixed"}, {"above_edge": 3}, TEMPLATE)
    assert page == (
        '<script>const DATA = [{"key":"a","move":0.5}]; const CONTEXT = {"windows":3}; '
        'const SPILLOVER = {"reading":"mixed"}; const S = {"above_edge":3};</script>'
    )


@pytest.mark.parametrize(
    "template",
    ["<p>no placeholder</p>", "__DATA__ __CONTEXT__", "__DATA__ __DATA__ __CONTEXT__ __SPILLOVER__ __STRUCTURE__"],
)
def test_render_refuses_a_template_without_each_placeholder_once(template):
    with pytest.raises(ValueError, match="exactly once"):
        report.render([], {}, {}, {}, template)


def test_the_committed_page_matches_the_committed_results():
    expected = report.render(*report.inputs(), TEMPLATE_PATH.read_text(encoding="utf-8"))
    assert REPORT_PATH.read_text(encoding="utf-8") == expected, "run: python -m huang_diffusion.report"


def test_the_context_covers_the_same_events_in_the_same_order():
    results = json.loads(RESULTS_PATH.read_text(encoding="utf-8"))
    context = json.loads(CONTEXT_PATH.read_text(encoding="utf-8"))
    assert [c["key"] for c in context["events"]] == [r["key"] for r in results]
    for c, r in zip(context["events"], results, strict=True):
        assert c["four_hour"] == pytest.approx(r["total_move"], abs=1e-6)
        assert c["sharpest"] == pytest.approx(r["sharpest"]["move"], abs=1e-6)


def test_the_one_minute_measurements_cover_the_same_events_and_agree_where_both_had_one_minute_bars():
    if not MINUTE_PATH.exists():
        pytest.skip("no 1-minute measurements stored")
    results = json.loads(RESULTS_PATH.read_text(encoding="utf-8"))
    minute = json.loads(MINUTE_PATH.read_text(encoding="utf-8"))
    assert [m["key"] for m in minute["events"]] == [r["key"] for r in results]
    assert [c["key"] for c in minute["context"]["events"]] == [r["key"] for r in results]
    for m, r in zip(minute["events"], results, strict=True):
        assert m["resolution"] == "1 minute"
        if r["resolution"] == "1 minute":
            assert m["total_move"] == pytest.approx(r["total_move"], abs=0.002)
