"""The chart page is a build output of the results file and the template."""

import json

import pytest

from huang_diffusion import report
from huang_diffusion.settings import REPORT_PATH, RESULTS_PATH, TEMPLATE_PATH


def test_render_places_the_results_in_the_template():
    page = report.render([{"key": "a", "move": 0.5}], "<script>const DATA = __DATA__;</script>")
    assert page == '<script>const DATA = [{"key":"a","move":0.5}];</script>'


def test_render_refuses_a_template_without_one_placeholder():
    with pytest.raises(ValueError, match="exactly once"):
        report.render([], "<p>no placeholder</p>")


def test_the_committed_page_matches_the_committed_results():
    results = json.loads(RESULTS_PATH.read_text(encoding="utf-8"))
    expected = report.render(results, TEMPLATE_PATH.read_text(encoding="utf-8"))
    assert REPORT_PATH.read_text(encoding="utf-8") == expected, "run: python -m huang_diffusion.report"
