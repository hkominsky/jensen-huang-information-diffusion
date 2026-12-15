"""The hand-written linear algebra and clustering, checked against SciPy and scikit-learn.

Both libraries are used here only. The real case uses the correlation matrix stored in
``results/structure.json``, so it runs without the prices."""

import json

import numpy as np
import pytest
from scipy.linalg import eigh
from scipy.sparse.csgraph import laplacian
from sklearn.cluster import KMeans
from sklearn.decomposition import PCA
from sklearn.metrics import adjusted_rand_score
from sklearn.preprocessing import StandardScaler

from huang_diffusion import structure
from huang_diffusion.settings import STRUCTURE_PATH


@pytest.fixture(scope="module")
def stored() -> dict:
    return json.loads(STRUCTURE_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def points(stored) -> np.ndarray:
    corr = np.array(stored["correlation"])
    return structure.embedding(structure.residual(corr, *structure.components(corr)))


def test_components_match_scikit_learns_pca():
    rng = np.random.default_rng(3)
    returns = rng.normal(size=(500, 8)) @ rng.normal(size=(8, 8))
    values, vectors = structure.components(structure.correlation(returns))
    pca = PCA().fit(StandardScaler().fit_transform(returns))
    assert values / values.sum() == pytest.approx(pca.explained_variance_ratio_)
    assert np.abs((vectors * pca.components_.T).sum(axis=0)) == pytest.approx(np.ones(8))  # the same axes, up to sign


def test_stored_eigenvalues_match_scipys(stored):
    expected = eigh(np.array(stored["correlation"]), eigvals_only=True)[::-1]
    assert stored["eigenvalues"] == pytest.approx(expected, abs=2e-3)  # the stored matrix is rounded to 4 places


def test_laplacian_matches_scipys_when_no_weight_is_negative():
    half = np.triu(np.random.default_rng(4).random((6, 6)), 1)
    weights = half + half.T
    assert structure.signed_laplacian(weights) == pytest.approx(laplacian(weights))


def test_adjusted_rand_matches_scikit_learns():
    rng = np.random.default_rng(5)
    for _ in range(50):
        a, b = rng.integers(0, 5, 31).tolist(), rng.integers(0, 4, 31).tolist()
        assert structure.adjusted_rand(a, b) == pytest.approx(adjusted_rand_score(a, b))


def test_kmeans_is_at_least_as_tight_as_scikit_learns(points):
    ours = structure.within(points, structure.kmeans(points))
    theirs = KMeans(n_clusters=structure.K, n_init=500, random_state=0).fit(points)
    assert ours <= theirs.inertia_ + 1e-9


def test_scikit_learn_started_from_the_published_clusters_stays_there(stored, points):
    cluster = {t: j for j, members in enumerate(stored["clusters"]) for t in members}
    labels = np.array([cluster[t] for t in stored["tickers"]])
    centers = np.array([points[labels == j].mean(axis=0) for j in range(structure.K)])
    theirs = KMeans(n_clusters=structure.K, init=centers, n_init=1).fit(points)
    assert adjusted_rand_score(labels, theirs.labels_) == pytest.approx(1.0)
