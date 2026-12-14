"""Formal tests of whether each event's move is larger than an ordinary window's.

Added on 2026-12-14, after the outcome (see the record's amendments). ``context.py`` describes each
event by the share of ordinary windows that moved as much; this turns that into tests with stated
null hypotheses and corrections for testing many things at once. Nothing published is changed. It
writes ``results/significance.json``.

For each event and each of the three sizes (four-hour move, sharpest five minutes, first 30
minutes), under two ways of taking the market out (NVDA minus SPY, and a market model with an
intercept and a beta fitted outside the event windows):

- a randomization test: the null is that the event window is one more draw from the ordinary
  windows, so its p-value is (1 + ordinary windows at least as large) / (1 + ordinary windows);
- the same with only windows that do not overlap, which are independent but far fewer;
- a z-test on the signed four-hour move, scaled by the spread of ordinary windows, with the share
  of ordinary windows beyond 1.96 reported so the normal tail can be checked;
- one p-value per event for "its most unusual size": the smallest of its three p-values, set
  against the smallest of the three for every ordinary window, so picking the best measure after
  the fact is paid for;
- Holm and Benjamini-Hochberg corrections of those across the eight events, and a binomial test of
  how many events clear 5% against the 5% of eight expected by chance.

Every test is run with the events read from the stored prices, as the published figures are, and
again from prices with reverting prints replaced, as the ordinary windows are.

    python -m huang_diffusion.significance
"""

from __future__ import annotations

import json
import math
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np

from huang_diffusion import context, measure, spillover
from huang_diffusion.settings import DB_PATH, EVENTS_PATH, POLYGON_TABLE, SIGNIFICANCE_PATH

LEVEL = 0.05  # the significance level the counts are read at
NAMES = ("four_hour", "sharpest", "half_hour")
ADJUSTMENTS = (
    "nvda_less_spy",
    "market_model_adjusted",
    "nvda_less_spy_events_cleaned",
    "market_model_adjusted_events_cleaned",
)
WIDTH = measure.BEFORE + measure.AFTER  # minutes in a window, and the step that keeps windows apart


def ordinary_zeros(adjusted: np.ndarray, taken: np.ndarray, first: int, step: int = context.STEP) -> list[int]:
    """Minute 0 of every ordinary window: the same windows as ``context.ordinary_windows``."""
    return [
        zero
        for zero in range(first + measure.BEFORE, len(adjusted) - measure.AFTER + 1, step)
        if not taken[zero - measure.BEFORE : zero + measure.AFTER].any()
        and np.isfinite(context.window_moves(adjusted, zero)).all()
    ]


def signed_four_hour(adjusted: np.ndarray, zero: int) -> float:
    """The four-hour move with its sign, from the last minute before minute 0."""
    return float(adjusted[zero + measure.AFTER - 1] - adjusted[zero - 1])


def empirical_p(ordinary: np.ndarray, size: float) -> float:
    """Randomization p-value: (1 + ordinary sizes at least ``|size|``) / (1 + ordinary sizes). Exact
    if the event window is exchangeable with the ordinary ones; never below 1 / (1 + n)."""
    return float((1 + np.sum(ordinary >= abs(size))) / (1 + len(ordinary)))


def own_p(ordinary: np.ndarray) -> np.ndarray:
    """Each ordinary window's p-value on each size, set against all ordinary windows (itself
    included, which is the leave-one-out version of ``empirical_p``)."""
    n = len(ordinary)
    out = np.empty_like(ordinary, dtype=float)
    for j in range(ordinary.shape[1]):
        ranked = np.sort(ordinary[:, j])
        out[:, j] = (n - np.searchsorted(ranked, ordinary[:, j], side="left")) / n
    return out


def best_of_three(ordinary: np.ndarray, event_p: list[float]) -> float:
    """P-value for an event's smallest p across the sizes: the share of ordinary windows whose own
    smallest p is at least as small, by the same randomization rule."""
    smallest = own_p(ordinary).min(axis=1)
    return float((1 + np.sum(smallest <= min(event_p))) / (1 + len(smallest)))


def holm(pvalues: list[float]) -> list[float]:
    """Holm's step-down adjusted p-values, which hold the chance of any false finding to the level."""
    m = len(pvalues)
    order = np.argsort(pvalues)
    adjusted = np.empty(m)
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (m - rank) * pvalues[i]))
        adjusted[i] = running
    return [float(a) for a in adjusted]


def benjamini_hochberg(pvalues: list[float]) -> list[float]:
    """Benjamini-Hochberg adjusted p-values (q-values), which hold the expected share of false
    findings among those reported to the level."""
    m = len(pvalues)
    order = np.argsort(pvalues)[::-1]
    adjusted = np.empty(m)
    running = 1.0
    for back, i in enumerate(order):
        running = min(running, pvalues[i] * m / (m - back))
        adjusted[i] = running
    return [float(a) for a in adjusted]


def binomial_tail(k: int, n: int, p: float) -> float:
    """Chance of ``k`` or more successes in ``n`` independent tries with chance ``p`` each."""
    return float(sum(math.comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(k, n + 1)))


def normal_two_sided(z: float) -> float:
    """Two-sided p-value of a standard normal z."""
    return math.erfc(abs(z) / math.sqrt(2))


def rounded(value: float) -> float:
    return round(float(value), 6)


def adjustment(raw: np.ndarray, clean: np.ndarray, p: context.Prepared) -> dict[str, Any]:
    """Every test for one way of taking the market out. ``raw`` and ``clean`` are the adjusted log
    price on the grid, from stored prices and from prices with reverting prints replaced: events
    are read from the first, ordinary windows from the second, as in ``context.build``."""
    zeros = ordinary_zeros(clean, p.taken, p.first)
    ordinary = np.array([context.window_moves(clean, z) for z in zeros], dtype=float).reshape(-1, 3)
    apart = np.array(
        [context.window_moves(clean, z) for z in ordinary_zeros(clean, p.taken, p.first, step=WIDTH)], dtype=float
    ).reshape(-1, 3)
    signed = np.array([signed_four_hour(clean, z) for z in zeros])
    center, spread = float(signed.mean()), float(signed.std(ddof=1))
    beyond = float(np.mean(np.abs((signed - center) / spread) > 1.96))

    events: list[dict[str, Any]] = []
    best: list[float] = []
    for zero in p.zeros:
        sizes = context.window_moves(raw, zero)
        pv = [empirical_p(ordinary[:, j], s) for j, s in enumerate(sizes)]
        z = (signed_four_hour(raw, zero) - center) / spread
        best.append(best_of_three(ordinary, pv))
        events.append(
            {
                **{name: rounded(s) for name, s in zip(NAMES, sizes, strict=True)},
                **{f"{name}_p": rounded(v) for name, v in zip(NAMES, pv, strict=True)},
                **{
                    f"{name}_p_apart": rounded(empirical_p(apart[:, j], s))
                    for j, (name, s) in enumerate(zip(NAMES, sizes, strict=True))
                },
                "four_hour_z": rounded(z),
                "four_hour_z_p": rounded(normal_two_sided(z)),
                "best_measure": NAMES[int(np.argmin(pv))],
                "best_of_three_p": rounded(best[-1]),
            }
        )
    holm_p, bh_q = holm(best), benjamini_hochberg(best)
    for e, h, q in zip(events, holm_p, bh_q, strict=True):
        e["holm_p"], e["bh_q"] = rounded(h), rounded(q)
    clear = sum(b <= LEVEL for b in best)
    return {
        "ordinary_windows": len(ordinary),
        "ordinary_windows_apart": len(apart),
        "smallest_possible_p": rounded(1 / (1 + len(ordinary))),
        "smallest_possible_p_apart": rounded(1 / (1 + len(apart))),
        "four_hour_spread": rounded(spread),
        "share_beyond_1_96": rounded(beyond),
        "events": events,
        "clear_at_level": clear,
        "clear_after_holm": sum(h <= LEVEL for h in holm_p),
        "clear_after_bh": sum(q <= LEVEL for q in bh_q),
        "chance_of_that_many": float(f"{binomial_tail(clear, len(events), LEVEL):.3g}"),
    }


def build(
    events: list[dict[str, str]],
    db: Path = DB_PATH,
    last_day: date = context.LAST_DAY,
    minute_table: str | None = None,
) -> dict[str, Any]:
    """Both adjustments for one source of bars, with the events read from stored prices (as in
    ``context.build``) and again from prices with reverting prints replaced, as the ordinary windows are."""
    p = context.prepare(events, db, last_day, minute_table)
    s, m = measure.STOCK, measure.MARKET
    alpha, beta = context.market_model(p.clean[s], p.clean[m], p.local, p.taken)
    drift = alpha / context.SPAN * np.arange(len(p.grid))

    def model(prices: dict[str, np.ndarray]) -> np.ndarray:
        out: np.ndarray = np.log(prices[s]) - beta * np.log(prices[m]) - drift
        return out

    def less_spy(prices: dict[str, np.ndarray]) -> np.ndarray:
        out: np.ndarray = np.log(prices[s]) - np.log(prices[m])
        return out

    return {
        "market_model": {"alpha_per_5_min": rounded(alpha), "beta": rounded(beta)},
        "events": [e["key"] for e in events],
        "nvda_less_spy": adjustment(less_spy(p.raw), less_spy(p.clean), p),
        "market_model_adjusted": adjustment(model(p.raw), model(p.clean), p),
        "nvda_less_spy_events_cleaned": adjustment(less_spy(p.clean), less_spy(p.clean), p),
        "market_model_adjusted_events_cleaned": adjustment(model(p.clean), model(p.clean), p),
    }


def main() -> None:
    events = json.loads(EVENTS_PATH.read_text(encoding="utf-8"))
    out: dict[str, Any] = {
        "note": "Added after the outcome, 2026-12-14. Tests of the ordinary-window comparison, not readings fixed "
        "in advance.",
        "level": LEVEL,
        "yahoo": build(events),
    }
    if spillover.has_bars(spillover.ONE):
        out["polygon_1_minute"] = build(events, minute_table=POLYGON_TABLE)
    SIGNIFICANCE_PATH.write_text(json.dumps(out, indent=1), encoding="utf-8", newline="\n")
    for source in ("yahoo", "polygon_1_minute"):
        if source not in out:
            continue
        for name in ADJUSTMENTS:
            a = out[source][name]
            print(
                f"{source}, {name}: {a['clear_at_level']} of {len(a['events'])} at {LEVEL:.0%}, "
                f"{a['clear_after_holm']} after Holm, {a['clear_after_bh']} after BH "
                f"(chance of that many: {a['chance_of_that_many']:.1e})"
            )
            for key, e in zip(out[source]["events"], a["events"], strict=True):
                print(
                    f"  {key:14} best {e['best_measure']:9} p={e['best_of_three_p']:.4f} "
                    f"Holm={e['holm_p']:.4f} z={e['four_hour_z']:+.2f}"
                )


if __name__ == "__main__":
    main()
