"""The vector autoregression, on series with a planted lead."""

import numpy as np
import pytest

from huang_diffusion import network


def simulated(n: int = 6000) -> tuple[np.ndarray, np.ndarray]:
    """Three series in sessions of 60 bars; the first leads the second by one bar."""
    rng = np.random.default_rng(2)
    y = rng.normal(size=(n, 3))
    y[1:, 1] += 0.3 * y[:-1, 0]
    return y, np.repeat(np.arange(n // 60), 60)


def test_granger_finds_the_planted_lead_and_only_that():
    y, session = simulated()
    assert network.choose_lags(y, session) == 1
    lead = network.granger(y, session, 1, 0, 1)
    assert lead["p"] < 1e-6
    assert lead["sum"] == pytest.approx(0.3, abs=0.05)
    assert network.granger(y, session, 1, 1, 0)["p"] > 0.01
    assert network.granger(y, session, 1, 2, 1)["p"] > 0.01


def test_lags_do_not_cross_sessions():
    y = np.arange(12.0).reshape(6, 2)
    target, x, _ = network.lagged(y, np.array([0, 0, 0, 1, 1, 1]), 2)
    assert target.tolist() == [[4.0, 5.0], [10.0, 11.0]]
    assert x[0].tolist() == [1.0, 2.0, 3.0, 0.0, 1.0]


def test_spillovers_match_a_worked_example():
    """With no lags that matter and independent shocks nothing spills over; with correlated shocks
    the one-step shares are the squared correlations over their row sum."""
    none = np.zeros((3, 2))
    assert network.spillovers(none, np.eye(2), 1) == pytest.approx(np.eye(2))
    table = network.spillovers(none, np.array([[1.0, 0.5], [0.5, 1.0]]), 1)
    assert table == pytest.approx(np.array([[0.8, 0.2], [0.2, 0.8]]))
