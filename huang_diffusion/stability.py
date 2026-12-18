"""Whether the components and clusters of ``structure.py`` are firm, and whether the story moved them.

The rule is part 4 of ``idea-huang-extensions.md``.

    python -m huang_diffusion.stability
"""

from __future__ import annotations

import json
from concurrent.futures import ProcessPoolExecutor
from typing import Any

import numpy as np

from huang_diffusion import panel, significance, spillover, structure
from huang_diffusion.panel import rounded
from huang_diffusion.settings import STABILITY_PATH

AXES = 3  # components in the compared space
SHUFFLES = 500
RESAMPLES = 200
SEED = 20261217
WORKERS = 10  # of 16 cores, so the machine stays usable


def session_sums(returns: np.ndarray, session: np.ndarray, count: int) -> np.ndarray:
    """For each session, the sum of outer products of (1, returns): everything a correlation
    matrix over any set of sessions needs."""
    wide = np.column_stack([np.ones(len(returns)), returns])
    return np.array([wide[session == s].T @ wide[session == s] for s in range(count)])


def pooled(sums: np.ndarray) -> np.ndarray:
    """The correlation matrix over the sessions whose sums are given."""
    total = sums.sum(axis=0)
    n, mean = total[0, 0], total[0, 1:] / total[0, 0]
    covariance = total[1:, 1:] / n - np.outer(mean, mean)
    scale = np.sqrt(np.diag(covariance))
    corr: np.ndarray = covariance / np.outer(scale, scale)
    return corr


def turn(a: np.ndarray, b: np.ndarray) -> float:
    """How far one space turned from another: 1 minus the mean squared cosine of the angles
    between them. Columns are orthonormal. 0 is the same space, 1 is fully apart."""
    return float(1 - ((a.T @ b) ** 2).sum() / a.shape[1])


def compare(block: np.ndarray, rest: np.ndarray) -> tuple[float, float]:
    """The first component's share in the block less its share in the rest, and the turn."""
    (va, a), (vb, b) = structure.components(pooled(block)), structure.components(pooled(rest))
    return float((va[0] - vb[0]) / len(va)), turn(a[:, :AXES], b[:, :AXES])


def clusters(corr: np.ndarray) -> np.ndarray:
    """``structure.py``'s clustering of a correlation matrix."""
    return structure.kmeans(structure.embedding(structure.residual(corr, *structure.components(corr))))


def agreement(labels: np.ndarray) -> tuple[float, list[bool]]:
    """Adjusted Rand index against the five groups over the related tickers, and whether each
    group comes out exactly (NVDA aside)."""
    found = labels[1:].tolist()
    hand = [name for name, members in spillover.GROUPS.items() for _ in members]
    sets = [{t for t, c in zip(panel.RELATED, found, strict=True) if c == j} for j in set(found)]
    return structure.adjusted_rand(hand, found), [set(m) in sets for m in spillover.GROUPS.values()]


def resampled(job: tuple[np.ndarray, int]) -> tuple[float, list[bool]]:
    """One bootstrap over sessions."""
    sums, seed = job
    picked = np.random.default_rng([SEED, seed]).integers(len(sums), size=len(sums))
    return agreement(clusters(pooled(sums[picked])))


def shuffled_edge(returns: np.ndarray, session: np.ndarray, shuffles: int = SHUFFLES) -> np.ndarray:
    """The 99% point of each ranked eigenvalue when every ticker's full sessions are shuffled
    separately. That keeps each ticker's own days whole and breaks the ties between tickers."""
    sizes = np.bincount(session)
    full = np.flatnonzero(sizes == sizes.max())
    blocks = np.stack([returns[session == s] for s in full])
    blocks = (blocks - blocks.mean(axis=(0, 1))) / blocks.std(axis=(0, 1))
    rng = np.random.default_rng(SEED)
    values = []
    for _ in range(shuffles):
        mixed = np.stack([blocks[rng.permutation(len(full)), :, j] for j in range(blocks.shape[2])], axis=-1)
        flat = mixed.reshape(-1, blocks.shape[2])
        values.append(np.linalg.eigvalsh(flat.T @ flat / len(flat))[::-1])
    edge: np.ndarray = np.quantile(values, 0.99, axis=0)
    return edge


def build(p: panel.Panel, resamples: int = RESAMPLES, shuffles: int = SHUFFLES) -> dict[str, Any]:
    """Everything in ``results/stability.json``."""
    returns, session = panel.bar_returns(p, panel.TICKERS)
    sums = session_sums(returns, session, len(p.days))
    before, story = sums[: p.story], sums[p.story :]
    length = len(story)
    share, turned = compare(story, before)
    moved = np.array(
        [
            compare(before[s : s + length], np.delete(before, np.s_[s : s + length], axis=0))
            for s in range(p.story - length + 1)
        ]
    )
    middle = float(np.median(moved[:, 0]))
    ps = [
        significance.empirical_p(np.abs(moved[:, 0] - middle), share - middle),
        significance.empirical_p(moved[:, 1], turned),
    ]
    holm = significance.holm(ps)
    apart = p.story // length

    corr = pooled(before)
    values = structure.components(corr)[0]
    early = session < p.story
    edge = shuffled_edge(returns[early], session[early], shuffles)
    labels = clusters(corr)
    rand, exact = agreement(labels)
    with ProcessPoolExecutor(WORKERS) as pool:
        results = list(pool.map(resampled, [(before, i) for i in range(resamples)], chunksize=5))
    rands = np.array([r[0] for r in results])
    hits = np.array([r[1] for r in results])
    story_rand, _ = agreement(clusters(pooled(story)))
    return {
        "note": "Rule: part 4 of idea-huang-extensions.md.",
        "pre_story_sessions": p.story,
        "story_sessions": length,
        "change": {
            "blocks": len(moved),
            "blocks_not_overlapping": apart,
            "smallest_p_not_overlapping": rounded(1 / (1 + apart), 4),
            "first_share_before": rounded(values[0] / len(values), 4),
            "first_share_story": rounded(structure.components(pooled(story))[0][0] / len(values), 4),
            "first_share_change": rounded(share, 4),
            "first_share_usual": [rounded(v, 4) for v in np.quantile(moved[:, 0], [0.025, 0.5, 0.975])],
            "first_share_p": rounded(ps[0]),
            "first_share_holm_p": rounded(holm[0]),
            "turn": rounded(turned, 4),
            "turn_usual": [rounded(v, 4) for v in np.quantile(moved[:, 1], [0.025, 0.5, 0.975])],
            "turn_p": rounded(ps[1]),
            "turn_holm_p": rounded(holm[1]),
        },
        "eigenvalues": [rounded(v, 3) for v in values[:8]],
        "shuffled_edge": [rounded(v, 3) for v in edge[:8]],
        "above_edge": int(np.argmin(values > edge)),
        "clusters": [[t for t, c in zip(panel.TICKERS, labels, strict=True) if c == j] for j in range(structure.K)],
        "adjusted_rand": rounded(rand, 4),
        "adjusted_rand_story": rounded(story_rand, 4),
        "exact": dict(zip(spillover.GROUPS, exact, strict=True)),
        "resamples": resamples,
        "adjusted_rand_range": [rounded(v, 4) for v in np.quantile(rands, [0.025, 0.5, 0.975])],
        "exact_share": {g: rounded(v, 3) for g, v in zip(spillover.GROUPS, hits.mean(axis=0), strict=True)},
        "exact_count_share": {str(k): rounded(float(np.mean(hits.sum(axis=1) == k)), 3) for k in range(6)},
    }


def main() -> None:
    out = build(panel.load(panel.TICKERS))
    STABILITY_PATH.write_text(json.dumps(out, indent=1), encoding="utf-8", newline="\n")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
