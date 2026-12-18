"""The event study against the same clock time on earlier days, on made-up prices."""

import numpy as np
import pytest
from test_panel import made_up

from huang_diffusion import event_study, panel


@pytest.fixture(scope="module")
def p() -> panel.Panel:
    return made_up()


def jump(p: panel.Panel, when: str, size: float) -> panel.Panel:
    """The same prices with NVDA moved by ``size`` from one minute on."""
    logs = dict(p.logs)
    logs["NVDA"] = logs["NVDA"] + size * (np.arange(len(p.grid)) >= event_study.event_zero(p, when))
    return panel.Panel(p.days, p.grid, p.minute, p.session, p.starts, logs, p.volume)


def test_betas_are_found_and_use_only_earlier_sessions(p):
    betas = event_study.trailing_betas(p).by_session
    assert np.isnan(betas[59]).all()
    assert betas[60:] == pytest.approx(2.0, abs=0.1)
    changed = jump(p, "2026-11-12T10:02:00-05:00", 0.5)
    day = [d.isoformat() for d in p.days].index("2026-11-12")
    again = event_study.trailing_betas(changed).by_session
    assert np.array_equal(again[: day + 1], betas[: day + 1], equal_nan=True)
    assert not np.array_equal(again[day + 1], betas[day + 1])


def test_a_jump_stands_out_and_a_quiet_moment_does_not(p):
    when = "2026-11-12T10:00:20-05:00"
    events = [
        {"key": "jump", "title": "", "t0": when},
        {"key": "quiet", "title": "", "t0": "2026-11-17T10:00:00-05:00"},
    ]
    out = event_study.build(jump(p, when, 0.10), events)
    first, second = out["events"]
    assert first["car"] == pytest.approx(0.10, abs=0.01)
    assert first["low"] < 0.10 < first["high"]
    assert first["p"] == pytest.approx(1 / (1 + first["days"]), abs=1e-6)
    assert (first["stands_out"], second["stands_out"], out["stand_out"]) == (True, False, 1)
    assert first["speed"]["50%"]["minute"] == 1
    assert second["speed"] is None


def test_event_study_p_values_are_fair_when_nothing_happens():
    """With no news at all, the share of days with p at or below 10% is about 10%."""
    p = made_up(days=260, seed=9)
    betas = event_study.trailing_betas(p)
    cars, _ = event_study.comparison(p, betas, 10 * 60, event_study.PRIMARY)
    sizes = np.abs(cars[np.isfinite(cars)])
    half = len(sizes) // 2
    ps = [event_study.significance.empirical_p(sizes[:half], s) for s in sizes[half:]]
    assert 0.02 < np.mean(np.array(ps) <= 0.10) < 0.20


def test_held_from_waits_out_a_reversal():
    assert event_study.held_from(np.array([0.0, 0.6, 0.2, 0.7, 1.0]), 0.5) == 3
    assert event_study.held_from(np.array([-0.0, -0.6, -1.0]), 0.5) == 1


def test_joint_compares_with_the_pattern_moved_as_a_block():
    ranks = np.tile(np.linspace(0, 0.5, 50), (2, 1))
    out = event_study.joint(ranks, np.array([60, 63]), np.array([1.0, 1.0]))
    assert out["placements"] == 47
    assert out["p"] == pytest.approx(1 / 48, abs=1e-6)
