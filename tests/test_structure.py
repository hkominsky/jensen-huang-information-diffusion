"""Principal components, clustering and the session readings, on made-up returns."""

from datetime import date

import numpy as np
import pytest

from huang_diffusion import structure


def blocks(sizes: list[int], within: float = 0.6, n_obs: int = 4000, seed: int = 0) -> np.ndarray:
    """Returns with a common factor plus one factor per block, so tickers in a block correlate more."""
    rng = np.random.default_rng(seed)
    market = rng.normal(size=(n_obs, 1))
    cols = []
    for size in sizes:
        own = rng.normal(size=(n_obs, 1))
        cols.append(0.5 * market + within * own + 0.5 * rng.normal(size=(n_obs, size)))
    out: np.ndarray = np.hstack(cols)
    return out


def test_correlation_matches_numpy():
    r = blocks([3, 3])
    assert structure.correlation(r) == pytest.approx(np.corrcoef(r, rowvar=False))


def test_components_are_sorted_orthonormal_and_rebuild_the_matrix():
    corr = structure.correlation(blocks([4, 4, 4]))
    values, vectors = structure.components(corr)
    assert list(values) == sorted(values, reverse=True)
    assert vectors.T @ vectors == pytest.approx(np.eye(len(corr)), abs=1e-10)
    assert (vectors * values) @ vectors.T == pytest.approx(corr, abs=1e-10)
    assert vectors[:, 0].sum() > 0


def test_noise_has_no_eigenvalue_far_above_the_edge_and_blocks_do():
    rng = np.random.default_rng(1)
    noise = rng.normal(size=(4000, 30))
    values, _ = structure.components(structure.correlation(noise))
    assert values[0] < structure.noise_edge(30, 4000) * 1.05
    values, _ = structure.components(structure.correlation(blocks([10, 10, 10])))
    assert (values > structure.noise_edge(30, 4000)).sum() == 3


def test_residual_has_a_unit_diagonal_and_drops_the_common_factor():
    corr = structure.correlation(blocks([5, 5]))
    values, vectors = structure.components(corr)
    left = structure.residual(corr, values, vectors)
    assert np.diag(left) == pytest.approx(np.ones(10))
    assert left[0, 7] < corr[0, 7]


def test_signed_laplacian_is_positive_semidefinite_with_negative_weights():
    w = np.array([[1.0, 0.5, -0.4], [0.5, 1.0, -0.2], [-0.4, -0.2, 1.0]])
    lap = structure.signed_laplacian(w)
    assert np.linalg.eigvalsh(lap).min() >= -1e-12
    assert lap[0, 0] == pytest.approx(0.9)


def test_spectral_clustering_finds_planted_blocks():
    sizes = [4, 5, 6, 3, 5]
    corr = structure.correlation(blocks(sizes))
    values, vectors = structure.components(corr)
    labels = structure.kmeans(structure.embedding(structure.residual(corr, values, vectors)))
    truth = np.repeat(np.arange(len(sizes)), sizes)
    assert structure.adjusted_rand(truth.tolist(), labels.tolist()) == pytest.approx(1.0)


def test_kmeans_gives_the_same_split_for_any_seed():
    corr = structure.correlation(blocks([4, 5, 6, 3, 5], within=0.3))
    values, vectors = structure.components(corr)
    points = structure.embedding(structure.residual(corr, values, vectors))
    splits = {tuple(structure.kmeans(points, seed=seed, starts=20)) for seed in range(4)}
    assert len(splits) == 1


def test_adjusted_rand():
    assert structure.adjusted_rand([0, 0, 1, 1], ["b", "b", "a", "a"]) == pytest.approx(1.0)
    assert structure.adjusted_rand([0, 0, 1, 1], [0, 1, 0, 1]) == pytest.approx(-0.5)


def test_session_returns_skip_the_night():
    logs = np.array([[0.0], [0.1], [0.3], [1.0], [1.2]])
    sessions = np.array([0, 0, 0, 1, 1])
    returns, labels = structure.session_returns(logs, sessions)
    assert returns[:, 0] == pytest.approx([0.1, 0.2, 0.2])
    assert labels.tolist() == [0, 0, 1]


def test_session_grid_has_78_bars_and_42_on_a_half_day():
    grid, labels = structure.session_grid([date(2026, 11, 27), date(2026, 11, 30)], {date(2026, 11, 27)})
    assert (labels == 0).sum() == 42
    assert (labels == 1).sum() == 78
    assert grid[42].tz_convert("America/New_York").strftime("%H:%M") == "09:30"


def test_an_event_after_the_close_falls_on_the_next_session():
    days = [date(2026, 11, 11), date(2026, 11, 12), date(2026, 12, 4), date(2026, 12, 7)]
    events = [
        {"key": "a", "t0": "2026-11-11T17:40:00-05:00"},
        {"key": "b", "t0": "2026-12-04T08:58:00-05:00"},
        {"key": "c", "t0": "2026-12-04T16:45:13-05:00"},
    ]
    assert structure.event_sessions(events, days) == {
        "a": date(2026, 11, 12),
        "b": date(2026, 12, 4),
        "c": date(2026, 12, 7),
    }


def test_percentile_counts_ties_as_half():
    assert structure.percentile(3.0, np.array([1.0, 2.0, 3.0, 4.0])) == pytest.approx(62.5)
