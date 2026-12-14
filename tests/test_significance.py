"""The formal tests, on made-up numbers and on the made-up bars of ``test_context``."""

import numpy as np
import pytest
from test_context import EVENT, store

from huang_diffusion import context, significance


def test_empirical_p_counts_the_event_as_one_more_draw():
    ordinary = np.array([0.01, 0.02, 0.03, 0.04])
    assert significance.empirical_p(ordinary, -0.03) == pytest.approx(3 / 5)
    assert significance.empirical_p(ordinary, 0.10) == pytest.approx(1 / 5)  # never zero


def test_own_p_ranks_each_ordinary_window_against_all_of_them():
    ordinary = np.array([[0.01, 0.4], [0.02, 0.3], [0.03, 0.2], [0.04, 0.1]])
    assert significance.own_p(ordinary)[:, 0].tolist() == [1.0, 0.75, 0.5, 0.25]
    assert significance.own_p(ordinary)[:, 1].tolist() == [0.25, 0.5, 0.75, 1.0]


def test_best_of_three_pays_for_picking_the_most_unusual_measure():
    rng = np.random.default_rng(3)
    ordinary = rng.normal(size=(999, 3)) ** 2
    # an event at the 5% point of one measure and unremarkable on the others
    event = [0.05, 0.5, 0.5]
    adjusted = significance.best_of_three(ordinary, event)
    assert 0.10 < adjusted < 0.20  # about 1 - 0.95 ** 3 for independent measures


def test_holm_matches_a_worked_example():
    assert significance.holm([0.01, 0.04, 0.03, 0.005]) == pytest.approx([0.03, 0.06, 0.06, 0.02])


def test_benjamini_hochberg_matches_a_worked_example():
    assert significance.benjamini_hochberg([0.01, 0.04, 0.03, 0.005]) == pytest.approx([0.02, 0.04, 0.04, 0.02])


def test_binomial_tail():
    assert significance.binomial_tail(0, 8, 0.05) == pytest.approx(1.0)
    assert significance.binomial_tail(8, 8, 0.5) == pytest.approx(0.5**8)
    assert significance.binomial_tail(1, 8, 0.05) == pytest.approx(1 - 0.95**8)


def test_normal_two_sided():
    assert significance.normal_two_sided(1.959964) == pytest.approx(0.05, abs=1e-6)
    assert significance.normal_two_sided(-1.959964) == pytest.approx(0.05, abs=1e-6)


def test_ordinary_zeros_are_the_ordinary_windows():
    adjusted = np.cumsum(np.random.default_rng(1).normal(0, 0.001, 2000))
    taken = np.zeros(2000, dtype=bool)
    taken[900:960] = True
    zeros = significance.ordinary_zeros(adjusted, taken, 0)
    rows = np.array([context.window_moves(adjusted, z) for z in zeros])
    assert np.array_equal(rows, context.ordinary_windows(adjusted, taken, 0))


def test_build_finds_the_made_up_jump(tmp_path):
    store(tmp_path / "bars.sqlite")
    out = significance.build([EVENT], tmp_path / "bars.sqlite")
    assert out["market_model"]["beta"] == pytest.approx(2.0, abs=0.05)
    for name in significance.ADJUSTMENTS:
        test = out[name]
        (event,) = test["events"]
        assert event["best_of_three_p"] == pytest.approx(test["smallest_possible_p"])
        assert event["holm_p"] == event["best_of_three_p"]  # one event: nothing to correct
        assert test["clear_at_level"] == 1
        assert event["four_hour_p_apart"] == pytest.approx(test["smallest_possible_p_apart"])
