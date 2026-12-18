"""A vector autoregression of NVDA and its five groups: who helps predict whom, and how connected.

The rule is part 3 of ``idea-huang-extensions.md``. Granger tests use errors clustered by session;
the spillover index is Diebold and Yilmaz's (2012), from the generalized variance decomposition.

    python -m huang_diffusion.network
"""

from __future__ import annotations

import json
from typing import Any

import numpy as np
from scipy import stats

from huang_diffusion import measure, panel, significance, spillover, structure
from huang_diffusion.panel import rounded
from huang_diffusion.settings import EVENTS_PATH, NETWORK_PATH

NAMES = [spillover.SOURCE, *spillover.GROUPS]
MAX_LAGS = 6
STEPS = 12


def series(p: panel.Panel, less_market: bool = True) -> tuple[np.ndarray, np.ndarray]:
    """5-minute returns of NVDA and each group's plain average, and their sessions. With
    ``less_market``, each is less its pre-story beta times SPY's return."""
    returns, session = panel.bar_returns(p, [measure.MARKET, *panel.TICKERS])
    place = {t: i + 1 for i, t in enumerate(panel.TICKERS)}
    groups = [returns[:, [place[t] for t in members]].mean(axis=1) for members in spillover.GROUPS.values()]
    out = np.column_stack([returns[:, place[spillover.SOURCE]], *groups])
    if less_market:
        x, before = returns[:, 0], session < p.story
        z = x[before] - x[before].mean()
        out = out - np.outer(x, z @ out[before] / (z @ z))
    return out, session


def lagged(y: np.ndarray, session: np.ndarray, lags: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Targets, regressors (a constant, then every series at lag 1, lag 2, ...) and sessions, for
    the bars whose lags all lie in their own session."""
    at = np.arange(lags, len(y))
    at = at[session[at] == session[at - lags]]
    x = np.column_stack([np.ones(len(at)), *(y[at - k] for k in range(1, lags + 1))])
    return y[at], x, session[at]


def fit(y: np.ndarray, x: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Coefficients (regressors by series), residuals and their covariance."""
    coefficients = np.linalg.lstsq(x, y, rcond=None)[0]
    left = y - x @ coefficients
    return coefficients, left, left.T @ left / (len(y) - x.shape[1])


def choose_lags(y: np.ndarray, session: np.ndarray) -> int:
    """The lag count with the smallest BIC, all compared on the same bars."""
    full, x, _ = lagged(y, session, MAX_LAGS)
    scores = []
    for lags in range(1, MAX_LAGS + 1):
        used = x[:, : 1 + lags * y.shape[1]]
        _, left, _ = fit(full, used)
        size = np.linalg.slogdet(left.T @ left / len(full))[1]
        scores.append(size + np.log(len(full)) / len(full) * used.shape[1] * y.shape[1])
    return int(np.argmin(scores)) + 1


def granger(y: np.ndarray, session: np.ndarray, lags: int, cause: int, effect: int) -> dict[str, float]:
    """Wald test that no lag of ``cause`` helps predict ``effect``, clustered by session, with the
    sum of its coefficients."""
    target, x, days = lagged(y, session, lags)
    coefficients, left, _ = fit(target, x)
    which = [1 + k * y.shape[1] + cause for k in range(lags)]
    bread = np.linalg.inv(x.T @ x)
    score = x * left[:, [effect]]
    _, number = np.unique(days, return_inverse=True)
    clusters = int(number.max()) + 1
    sums = np.array([np.bincount(number, score[:, j], clusters) for j in range(x.shape[1])])
    variance = bread @ (sums @ sums.T) @ bread * clusters / (clusters - 1)
    b = coefficients[which, effect]
    f = float(b @ np.linalg.solve(variance[np.ix_(which, which)], b) / lags)
    return {"f": f, "p": float(stats.f.sf(f, lags, clusters - 1)), "sum": float(b.sum())}


def spillovers(coefficients: np.ndarray, covariance: np.ndarray, lags: int, steps: int = STEPS) -> np.ndarray:
    """The generalized variance decomposition, rows scaled to 1: entry (i, j) is the share of
    series i's forecast error variance that comes from shocks to series j."""
    n = len(covariance)
    blocks = [coefficients[1 + k * n : 1 + (k + 1) * n].T for k in range(lags)]
    moving = [np.eye(n)]
    for h in range(1, steps):
        moving.append(np.sum([blocks[k] @ moving[h - 1 - k] for k in range(min(h, lags))], axis=0))
    top = np.sum([(m @ covariance) ** 2 for m in moving], axis=0) / np.diag(covariance)
    bottom = np.sum([np.diag(m @ covariance @ m.T) for m in moving], axis=0)
    share = top / bottom[:, None]
    out: np.ndarray = share / share.sum(axis=1, keepdims=True)
    return out


def readings(y: np.ndarray, session: np.ndarray, lags: int) -> tuple[float, float]:
    """The total spillover index and NVDA's net spillover (given less received), in percent."""
    target, x, _ = lagged(y, session, lags)
    coefficients, _, covariance = fit(target, x)
    table = spillovers(coefficients, covariance, lags)
    off = table - np.diag(np.diag(table))
    return float(100 * off.sum() / len(table)), float(100 * (off[:, 0].sum() - off[0].sum()))


def analyze(p: panel.Panel, event_days: list[int], less_market: bool) -> dict[str, Any]:
    """Granger tests, the index and the event-day comparison for one version of the returns."""
    y, session = series(p, less_market)
    before = session < p.story
    early, days = y[before], session[before]
    lags = choose_lags(early, days)
    others = range(1, len(NAMES))
    pairs = [*((0, j) for j in others), *((j, 0) for j in others)]
    tests = [granger(early, days, lags, a, b) for a, b in pairs]
    adjusted = significance.holm([t["p"] for t in tests])
    target, x, _ = lagged(early, days, lags)
    coefficients, left, covariance = fit(target, x)
    table = spillovers(coefficients, covariance, lags)

    def pooled(chosen: np.ndarray) -> tuple[float, float]:
        keep = np.isin(session, chosen)
        return readings(y[keep], session[keep], lags)

    offsets = np.array(event_days) - event_days[0]
    moved = np.array([pooled(s + offsets) for s in range(p.story - offsets[-1])])
    total, net = pooled(np.array(event_days))
    middle = float(np.median(moved[:, 1]))
    ps = [
        float((1 + np.sum(moved[:, 0] >= total)) / (1 + len(moved))),  # more connected
        significance.empirical_p(np.abs(moved[:, 1] - middle), net - middle),  # either side
    ]
    holm = significance.holm(ps)
    index, nvda_net = readings(early, days, lags)
    return {
        "lags": lags,
        "bars": len(target),
        "sessions": int(p.story),
        "r_squared": {name: rounded(1 - left[:, i].var() / target[:, i].var(), 5) for i, name in enumerate(NAMES)},
        "granger": [
            {
                "from": NAMES[a],
                "to": NAMES[b],
                "f": rounded(t["f"], 3),
                "sum_of_coefficients": rounded(t["sum"], 4),
                "p": rounded(t["p"]),
                "holm_p": rounded(h),
            }
            for (a, b), t, h in zip(pairs, tests, adjusted, strict=True)
        ],
        "table": [[rounded(100 * v, 2) for v in row] for row in table],
        "index": rounded(index, 2),
        "nvda_net": rounded(nvda_net, 2),
        "event_days": {
            "sessions": [p.days[d].isoformat() for d in event_days],
            "placements": len(moved),
            "index": rounded(total, 2),
            "index_usual": [rounded(v, 2) for v in np.quantile(moved[:, 0], [0.025, 0.5, 0.975])],
            "index_p": rounded(ps[0]),
            "index_holm_p": rounded(holm[0]),
            "nvda_net": rounded(net, 2),
            "nvda_net_usual": [rounded(v, 2) for v in np.quantile(moved[:, 1], [0.025, 0.5, 0.975])],
            "nvda_net_p": rounded(ps[1]),
            "nvda_net_holm_p": rounded(holm[1]),
        },
    }


def build(p: panel.Panel, events: list[dict[str, str]]) -> dict[str, Any]:
    """Everything in ``results/network.json``."""
    days = sorted({p.days.index(d) for d in structure.event_sessions(events, p.days).values()})
    return {
        "note": "Rule: part 3 of idea-huang-extensions.md.",
        "names": NAMES,
        "less_market": analyze(p, days, True),
        "raw_returns": analyze(p, days, False),
    }


def main() -> None:
    events = json.loads(EVENTS_PATH.read_text(encoding="utf-8"))
    out = build(panel.load(panel.TICKERS), events)
    NETWORK_PATH.write_text(json.dumps(out, indent=1), encoding="utf-8", newline="\n")
    for name in ("less_market", "raw_returns"):
        a = out[name]
        print(f"{name}: {a['lags']} lags, index {a['index']}, NVDA net {a['nvda_net']}, R2 {a['r_squared']}")
        for g in a["granger"]:
            print(f"  {g['from']} -> {g['to']}: sum {g['sum_of_coefficients']:+.3f} F {g['f']} Holm {g['holm_p']:.4f}")
        print("  event days", a["event_days"])


if __name__ == "__main__":
    main()
