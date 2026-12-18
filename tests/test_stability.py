"""How firm the components and clusters are, on made-up prices and spaces."""

import numpy as np
import pytest
from test_panel import made_up

from huang_diffusion import panel, spillover, stability, structure


@pytest.fixture(scope="module")
def p() -> panel.Panel:
    return made_up()


def test_session_sums_give_the_same_correlation_as_numpy(p):
    returns, session = panel.bar_returns(p, panel.TICKERS[:5])
    sums = stability.session_sums(returns, session, len(p.days))
    keep = (session >= 10) & (session < 30)
    assert stability.pooled(sums[10:30]) == pytest.approx(np.corrcoef(returns[keep].T))


def test_turn_is_zero_for_the_same_space_and_one_for_a_separate_one():
    axes = np.eye(6)
    swapped = axes[:, [1, 0, 2]]
    assert stability.turn(axes[:, :3], swapped) == pytest.approx(0)
    assert stability.turn(axes[:, :3], axes[:, 3:]) == pytest.approx(1)


def test_agreement_sees_exact_groups():
    labels = np.array([0] + [i for i, m in enumerate(spillover.GROUPS.values()) for _ in m])
    assert stability.agreement(labels) == (pytest.approx(1.0), [True] * 5)
    labels[-1] = 0  # the last sector fund goes to the first group
    rand, exact = stability.agreement(labels)
    assert rand < 1
    assert exact == [False, True, True, True, False]


def test_shuffled_edge_sits_near_one_for_unrelated_tickers_and_below_a_real_factor():
    rng = np.random.default_rng(4)
    session = np.repeat(np.arange(60), 77)
    noise = rng.normal(size=(len(session), 8))
    edge = stability.shuffled_edge(noise, session, 50)
    assert 1.0 < edge[0] < 1.2
    together = noise + rng.normal(size=(len(session), 1))
    assert structure.components(structure.correlation(together))[0][0] > edge[0]
