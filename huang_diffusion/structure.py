"""How NVDA and the 30 related tickers move together: principal components, clusters and the news.

Added on 2026-12-15; the rule is the last amendment of ``idea-huang-spillover.md``. This reads the
regular-hours 5-minute bars in ``data/case-nvda.sqlite`` writes ``results/structure.json`` and rebuilds the chart page.

- Principal components of the correlation matrix of 5-minute returns on ordinary sessions, with the
  Marchenko-Pastur edge that separates components from noise.
- Clusters drawn by the prices: the market component is taken out, and the signed graph of what is
  left is split by spectral clustering with the signed Laplacian and k-means. Agreement with the
  five hand-picked groups is the adjusted Rand index.
- For every session, the first component's share of variance (the absorption ratio) and NVDA's
  average correlation with the rest, with each event session placed among the ordinary ones.

    python -m huang_diffusion.structure
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import date, time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from huang_diffusion import measure, report, spillover
from huang_diffusion.settings import DB_PATH, EVENTS_PATH, NY, STRUCTURE_PATH, TABLES

TICKERS = [spillover.SOURCE, *(t for members in spillover.GROUPS.values() for t in members)]
FIRST, LAST = date(2026, 9, 18), date(2026, 12, 11)
OPEN, CLOSE, HALF_DAY_CLOSE = time(9, 30), time(16, 0), time(13, 0)
BAR = 5  # minutes
K = 5  # clusters, one for each hand-picked group
STARTS = 50  # k-means starts
SEED = 20261215
SHOWN = 6  # loadings shown for each of the first components
COMPONENTS = 3  # components whose loadings are kept


def session_grid(days: list[date], half_days: set[date]) -> tuple[pd.DatetimeIndex, np.ndarray]:
    """The start of every regular-hours 5-minute bar on the given days, as UTC, and each bar's session."""
    parts, labels = [], []
    for i, d in enumerate(days):
        bars = pd.date_range(
            pd.Timestamp.combine(d, OPEN),
            pd.Timestamp.combine(d, HALF_DAY_CLOSE if d in half_days else CLOSE),
            freq=f"{BAR}min",
            inclusive="left",
            tz=NY,
        )
        parts.append(bars.tz_convert("UTC"))
        labels.append(np.full(len(bars), i))
    grid = pd.DatetimeIndex(np.concatenate([p.tz_convert(None).to_numpy() for p in parts])).tz_localize("UTC")
    return grid, np.concatenate(labels)


def session_returns(logs: np.ndarray, sessions: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """5-minute log returns within each session (no return across a night), and each one's session.

    ``logs`` is bars by tickers."""
    same = sessions[1:] == sessions[:-1]
    returns: np.ndarray = np.diff(logs, axis=0)[same]
    return returns, sessions[1:][same]


def correlation(returns: np.ndarray) -> np.ndarray:
    """The correlation matrix of the columns of ``returns``."""
    z = (returns - returns.mean(axis=0)) / returns.std(axis=0, ddof=1)
    corr: np.ndarray = z.T @ z / (len(returns) - 1)
    return corr


def components(corr: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Eigenvalues from largest to smallest and their eigenvectors as columns. Each vector's sign is
    fixed so that its loadings sum to a positive number (the largest loading, if they sum to zero)."""
    values, vectors = np.linalg.eigh(corr)
    order = np.argsort(values)[::-1]
    values, vectors = values[order], vectors[:, order]
    for j in range(vectors.shape[1]):
        total = vectors[:, j].sum()
        pivot = total if abs(total) > 1e-12 else vectors[np.argmax(np.abs(vectors[:, j])), j]
        if pivot < 0:
            vectors[:, j] = -vectors[:, j]
    return values, vectors


def noise_edge(n: int, t: int) -> float:
    """The Marchenko-Pastur upper edge: the largest eigenvalue that ``n`` series of ``t``
    independent observations of pure noise would give, as ``t`` and ``n`` grow together."""
    return float((1 + np.sqrt(n / t)) ** 2)


def residual(corr: np.ndarray, values: np.ndarray, vectors: np.ndarray, drop: int = 1) -> np.ndarray:
    """The correlation left once the first ``drop`` components are taken out, rescaled so its
    diagonal is 1 again. Its entries can be negative."""
    left = corr - (vectors[:, :drop] * values[:drop]) @ vectors[:, :drop].T
    scale = np.sqrt(np.diag(left))
    out: np.ndarray = left / np.outer(scale, scale)
    return out


def signed_laplacian(weights: np.ndarray) -> np.ndarray:
    """D - W, with D the sum of absolute weights on each row and the diagonal of W ignored.

    It is positive semidefinite whatever the signs, and a small eigenvalue's eigenvector puts
    strongly positively linked nodes together and negatively linked ones apart."""
    w = weights - np.diag(np.diag(weights))
    laplacian: np.ndarray = np.diag(np.abs(w).sum(axis=1)) - w
    return laplacian


def embedding(weights: np.ndarray, k: int = K) -> np.ndarray:
    """Each node's row in the eigenvectors of the signed Laplacian's ``k`` smallest eigenvalues,
    scaled to length 1."""
    _, vectors = np.linalg.eigh(signed_laplacian(weights))
    rows: np.ndarray = vectors[:, :k]
    rows = rows / np.linalg.norm(rows, axis=1, keepdims=True)
    return rows


def within(points: np.ndarray, labels: np.ndarray, k: int = K) -> float:
    """The within-cluster sum of squares of a labeling."""
    return float(
        sum(
            ((points[labels == j] - points[labels == j].mean(axis=0)) ** 2).sum()
            for j in range(k)
            if (labels == j).any()
        )
    )


def lloyd(points: np.ndarray, center: np.ndarray, k: int = K) -> np.ndarray:
    """Lloyd's k-means steps from the given centers until the labels stop changing."""
    labels = np.full(len(points), -1)
    for _ in range(100):
        found = ((points[:, None, :] - center[None]) ** 2).sum(axis=2).argmin(axis=1)
        if (found == labels).all():
            break
        labels = found
        center = np.array([points[labels == j].mean(axis=0) if (labels == j).any() else center[j] for j in range(k)])
    return labels


def single_moves(points: np.ndarray, labels: np.ndarray, k: int = K) -> np.ndarray:
    """Move one point at a time to another cluster while that lowers the within-cluster sum of
    squares (no cluster is emptied). Lloyd's steps alone stop at many different local minima here."""
    labels, cost = labels.copy(), within(points, labels, k)
    improved = True
    while improved:
        improved = False
        for i in range(len(points)):
            if (labels == labels[i]).sum() == 1:
                continue
            for j in range(k):
                if j == labels[i]:
                    continue
                trial = labels.copy()
                trial[i] = j
                trial_cost = within(points, trial, k)
                if trial_cost < cost - 1e-12:
                    labels, cost, improved = trial, trial_cost, True
    return labels


def kmeans(points: np.ndarray, k: int = K, starts: int = STARTS, seed: int = SEED) -> np.ndarray:
    """Labels from k-means: k-means++ starts, Lloyd's steps, then single-point moves; the start with
    the smallest within-cluster sum of squares is kept. Labels are renumbered in order of first
    appearance."""
    rng = np.random.default_rng(seed)
    best, best_cost = np.zeros(len(points), dtype=int), np.inf
    for _ in range(starts):
        centers = [points[rng.integers(len(points))]]
        for _ in range(k - 1):
            far = np.min([((points - c) ** 2).sum(axis=1) for c in centers], axis=0)
            centers.append(points[rng.choice(len(points), p=far / far.sum())])
        labels = single_moves(points, lloyd(points, np.array(centers), k), k)
        cost = within(points, labels, k)
        if cost < best_cost - 1e-12:
            best, best_cost = labels, cost
    order = {old: new for new, old in enumerate(dict.fromkeys(best.tolist()))}
    return np.array([order[label] for label in best.tolist()])


def adjusted_rand(a: list[Any], b: list[Any]) -> float:
    """The adjusted Rand index of two labelings of the same items: 1 when they split the items the
    same way, about 0 when they agree no more than chance would."""

    def pairs(x: np.ndarray) -> float:
        return float((x * (x - 1) / 2).sum())

    _, ai = np.unique(a, return_inverse=True)
    _, bi = np.unique(b, return_inverse=True)
    table = np.zeros((ai.max() + 1, bi.max() + 1))
    np.add.at(table, (ai, bi), 1)
    both, rows, cols = pairs(table), pairs(table.sum(axis=1)), pairs(table.sum(axis=0))
    expected = rows * cols / pairs(np.array([len(a)]))
    top = (rows + cols) / 2
    return 1.0 if top == expected else (both - expected) / (top - expected)


def event_sessions(events: list[dict[str, str]], days: list[date]) -> dict[str, date]:
    """The first regular session at or after each event's timestamp."""
    out = {}
    for event in events:
        local = pd.Timestamp(event["t0"]).tz_convert(NY)
        day = local.date() if local.time() < CLOSE else date.fromordinal(local.date().toordinal() + 1)
        out[event["key"]] = next(d for d in days if d >= day)
    return out


def percentile(value: float, ordinary: np.ndarray) -> float:
    """The share of ordinary sessions with a smaller value, counting ties as half, in percent."""
    return float(100 * ((ordinary < value).mean() + 0.5 * (ordinary == value).mean()))


def by_session(returns: np.ndarray, sessions: np.ndarray, count: int) -> list[dict[str, float]]:
    """Each session's absorption ratio (first eigenvalue over the number of tickers) and NVDA's
    average correlation with the other tickers, from that session's own returns."""
    out = []
    for s in range(count):
        corr = correlation(returns[sessions == s])
        values = np.linalg.eigvalsh(corr)
        out.append({"absorption": float(values[-1] / len(corr)), "nvda_corr": float(corr[0, 1:].mean())})
    return out


def load_logs(days: list[date], grid: pd.DatetimeIndex, db: Path = DB_PATH) -> np.ndarray:
    """Log closes for every ticker on the regular-hours grid, bars by tickers, bad prints replaced."""
    clock = spillover.FIVE
    with closing(sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)) as con:
        closes = {t: spillover.load(con, TABLES["5m"], t) for t in TICKERS}
    columns = []
    for t in TICKERS:
        logs, _ = spillover.on_bars(closes[t], grid)
        columns.append(spillover.without_prints(logs, grid, clock))
    return np.column_stack(columns)


def stored_sessions(db: Path = DB_PATH) -> tuple[list[date], set[date]]:
    """The study's trading days, read from the market's own stored bars, and the half-days."""
    with closing(sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)) as con:
        market = spillover.load(con, TABLES["5m"], measure.MARKET)
    local = pd.DatetimeIndex(market.index).tz_convert(NY)
    days = [d for d in sorted(set(local.date)) if FIRST <= d <= LAST]
    return days, measure.early_close_days(market.to_frame())


def build(events: list[dict[str, str]], db: Path = DB_PATH) -> dict[str, Any]:
    """Everything in ``results/structure.json``."""
    days, half_days = stored_sessions(db)
    grid, labels = session_grid(days, half_days)
    returns, sessions = session_returns(load_logs(days, grid, db), labels)
    if not np.isfinite(returns).all():
        raise ValueError("a ticker has no stored close before one of the sessions")

    on = event_sessions(events, days)
    event_days = sorted(set(on.values()))
    ordinary = np.array([days[s] not in event_days for s in sessions])

    calm = returns[ordinary]
    corr = correlation(calm)
    values, vectors = components(corr)
    edge = noise_edge(len(TICKERS), len(calm))
    left = residual(corr, values, vectors)
    labels_found = kmeans(embedding(left))
    clusters = [[t for t, c in zip(TICKERS, labels_found, strict=True) if c == j] for j in range(K)]
    hand = {t: name for name, members in spillover.GROUPS.items() for t in members}
    found = dict(zip(TICKERS, labels_found.tolist(), strict=True))
    related = TICKERS[1:]

    daily = by_session(returns, sessions, len(days))
    plain = np.array([days[s] not in event_days for s in range(len(days))])
    absorption = np.array([d["absorption"] for d in daily])
    nvda = np.array([d["nvda_corr"] for d in daily])
    return {
        "source": "Yahoo Finance 5-minute bars, regular hours",
        "tickers": TICKERS,
        "groups": spillover.GROUPS,
        "sessions": {
            "first": FIRST.isoformat(),
            "last": LAST.isoformat(),
            "all": len(days),
            "ordinary": int(plain.sum()),
        },
        "returns": {"ordinary": len(calm), "all": len(returns)},
        "correlation": [[round(float(v), 4) for v in row] for row in corr],
        "eigenvalues": [round(float(v), 4) for v in values],
        "shares": [round(float(v / len(TICKERS)), 4) for v in values],
        "noise_edge": round(edge, 4),
        "above_edge": int((values > edge).sum()),
        "loadings": [
            {
                "all": [round(float(v), 4) for v in vectors[:, j]],
                "largest": [
                    {"ticker": TICKERS[i], "loading": round(float(vectors[i, j]), 4)}
                    for i in np.argsort(-np.abs(vectors[:, j]))[:SHOWN]
                ],
            }
            for j in range(COMPONENTS)
        ],
        "clusters": clusters,
        "strongest_link": {
            t: {"with": TICKERS[int(j)], "residual_corr": round(float(row[j]), 4)}
            for t, row in zip(TICKERS, left - np.eye(len(TICKERS)) * 2, strict=True)
            for j in [np.argmax(row)]
        },
        "nvda_cluster": int(found[spillover.SOURCE]),
        "adjusted_rand": round(adjusted_rand([hand[t] for t in related], [found[t] for t in related]), 4),
        "daily": [
            {
                "day": d.isoformat(),
                "event": d in event_days,
                "absorption": round(r["absorption"], 4),
                "nvda_corr": round(r["nvda_corr"], 4),
            }
            for d, r in zip(days, daily, strict=True)
        ],
        "events": [
            {
                "key": e["key"],
                "title": e["title"],
                "session": on[e["key"]].isoformat(),
                "absorption": round(float(absorption[days.index(on[e["key"]])]), 4),
                "absorption_percentile": round(percentile(absorption[days.index(on[e["key"]])], absorption[plain]), 1),
                "nvda_corr": round(float(nvda[days.index(on[e["key"]])]), 4),
                "nvda_corr_percentile": round(percentile(nvda[days.index(on[e["key"]])], nvda[plain]), 1),
            }
            for e in events
        ],
        "ordinary_median": {
            "absorption": round(float(np.median(absorption[plain])), 4),
            "nvda_corr": round(float(np.median(nvda[plain])), 4),
        },
    }


def main() -> None:
    events = json.loads(EVENTS_PATH.read_text(encoding="utf-8"))
    out = build(events)
    STRUCTURE_PATH.write_text(json.dumps(out, indent=1), encoding="utf-8", newline="\n")
    report.build()
    print(f"First component: {out['shares'][0]:.1%} of variance; {out['above_edge']} above the noise edge")
    print(f"Clusters: {out['clusters']}")
    print(f"Adjusted Rand index against the five groups: {out['adjusted_rand']}")
    for e in out["events"]:
        print(f"{e['key']}: absorption pct {e['absorption_percentile']}, NVDA corr pct {e['nvda_corr_percentile']}")


if __name__ == "__main__":
    main()
