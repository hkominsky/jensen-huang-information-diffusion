"""Abnormal returns of the eight events against the same clock time on hundreds of earlier days.

The rule is part 1 of ``idea-huang-extensions.md``. Nothing published is changed. Beta comes only
from sessions before the story, each comparison is one window a day at the event's own clock time,
and the eight events are also tested together with their spacing kept.

    python -m huang_diffusion.event_study
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from huang_diffusion import measure, panel, significance
from huang_diffusion.panel import rounded
from huang_diffusion.settings import EVENT_STUDY_PATH, EVENTS_PATH, NY

PRIMARY = (-15, 30)  # minutes around the event's minute
OTHERS = ((-15, 5), (-15, 60), (-15, 240), (0, 30))
BETA_SESSIONS = 60
SCALE_SESSIONS = 20
SCALE_NEEDED = 15  # readings that must exist among those sessions
LEVEL = 0.05
SEED = 20261217
DRAWS = 10_000
SEGMENTS = ((4 * 60, panel.OPEN), (panel.OPEN, panel.CLOSE), (panel.CLOSE, 20 * 60))  # pre, regular, after


@dataclass(frozen=True)
class Betas:
    """One beta a segment for each session, from the ``BETA_SESSIONS`` sessions before it."""

    by_session: np.ndarray  # sessions by segments; NaN where too few sessions came before
    errors: np.ndarray  # the pre-story betas' standard errors, clustered by session


def trailing_betas(p: panel.Panel) -> Betas:
    """Least-squares slopes of NVDA's returns on SPY's over the sessions before each one."""
    count = len(p.days)
    out = np.full((count + 1, len(SEGMENTS)), np.nan)
    errors = np.full(len(SEGMENTS), np.nan)
    for j, (first, last) in enumerate(SEGMENTS):
        returns, session = panel.bar_returns(p, [measure.STOCK, measure.MARKET], first, last)
        y, x = returns.T
        # sums of 1, x, y, xx and xy for every session, then over the sessions before each one
        sums = np.array([np.bincount(session, v, count) for v in (np.ones_like(x), x, y, x * x, x * y)])
        total = np.concatenate([np.zeros((5, 1)), sums.cumsum(axis=1)], axis=1)
        n, sx, sy, sxx, sxy = total[:, BETA_SESSIONS:] - total[:, :-BETA_SESSIONS]
        out[BETA_SESSIONS:, j] = (n * sxy - sx * sy) / (n * sxx - sx**2)
        used = (session < p.story) & (session >= p.story - BETA_SESSIONS)
        errors[j] = clustered_error(x[used], y[used], session[used])
    return Betas(out[:count], errors)


def clustered_error(x: np.ndarray, y: np.ndarray, session: np.ndarray) -> float:
    """The slope's standard error when returns within a session may be related."""
    z = x - x.mean()
    slope = (z @ y) / (z @ z)
    score = z * (y - y.mean() - slope * z)
    sums = np.bincount(session - session.min(), score)
    return float(np.sqrt((sums**2).sum()) / (z @ z))


def abnormal_path(p: panel.Panel, zero: int, window: tuple[int, int], beta: np.ndarray) -> np.ndarray:
    """Cumulative abnormal log return at the close of each minute from ``window[0]`` to
    ``window[1]`` around ``zero``. A return into a day's first minute takes the regular beta."""
    at = np.arange(zero + window[0], zero + window[1])
    segment = np.searchsorted([panel.OPEN, panel.CLOSE], p.minute[at], side="right")
    segment[p.session[at] != p.session[at - 1]] = 1
    own, other = (p.logs[t][at] - p.logs[t][at - 1] for t in (measure.STOCK, measure.MARKET))
    path: np.ndarray = np.cumsum(own - beta[segment] * other)
    return path


def event_zero(p: panel.Panel, t0: str) -> int:
    """The grid minute holding the timestamp, or the first trading minute after it."""
    return int(p.grid.searchsorted(pd.Timestamp(t0).tz_convert("UTC").floor("min")))


def comparison(p: panel.Panel, betas: Betas, minute: int, window: tuple[int, int]) -> tuple[np.ndarray, np.ndarray]:
    """The signed CAR at one clock time on every pre-story session (NaN where it cannot be read),
    and each one's whole path."""
    cars = np.full(p.story, np.nan)
    paths = np.full((p.story, window[1] - window[0]), np.nan)
    for s in range(BETA_SESSIONS, p.story):
        zero = p.at(s, minute)
        if zero is None or zero + window[1] > p.starts[p.story]:
            continue
        paths[s] = abnormal_path(p, zero, window, betas.by_session[s])
        cars[s] = paths[s, -1]
    return cars, paths


def scales(cars: np.ndarray) -> np.ndarray:
    """The median size over the ``SCALE_SESSIONS`` sessions before each session, and before the
    one after the last."""
    sizes = np.abs(cars)
    out = np.full(len(cars) + 1, np.nan)
    for s in range(SCALE_SESSIONS, len(cars) + 1):
        earlier = sizes[s - SCALE_SESSIONS : s]
        if np.isfinite(earlier).sum() >= SCALE_NEEDED:
            out[s] = np.nanmedian(earlier)
    return out


def held_from(path: np.ndarray, share: float) -> int:
    """The position from which ``share`` of the path's final value is reached and held."""
    short = np.flatnonzero(path / path[-1] < share - measure.SHARE_TOLERANCE)
    return int(short[-1] + 1) if len(short) else 0


def speed(path: np.ndarray, others: np.ndarray, start: int) -> dict[str, Any]:
    """Minutes from the event's minute to half and 90% of the CAR, with the middle 95% of the same
    reading after adding each comparison day's path."""
    out: dict[str, Any] = {}
    for share in (0.5, 0.9):
        noisy = np.array([held_from(path + o, share) + start for o in others])
        low, high = np.quantile(noisy, [0.025, 0.975])
        out[f"{int(share * 100)}%"] = {"minute": held_from(path, share) + start, "low": float(low), "high": float(high)}
    return out


def joint(ranks: np.ndarray, sessions: np.ndarray, event_ranks: np.ndarray) -> dict[str, Any]:
    """The events' average percentile against the same pattern of sessions moved as a block.
    ``ranks`` is events by pre-story sessions."""
    offsets = sessions - sessions[0]
    moved = []
    for s in range(ranks.shape[1] - offsets[-1]):
        values = ranks[np.arange(len(offsets)), s + offsets]
        if np.isfinite(values).all():
            moved.append(float(values.mean()))
    own = float(event_ranks.mean())
    return {
        "average_percentile": rounded(100 * own, 2),
        "placements": len(moved),
        "largest_moved": rounded(100 * max(moved), 2),
        "p": rounded((1 + np.sum(np.array(moved) >= own)) / (1 + len(moved))),
    }


def build(p: panel.Panel, events: list[dict[str, str]]) -> dict[str, Any]:
    """Everything in ``results/event-study.json``."""
    betas = trailing_betas(p)
    beta = betas.by_session[p.story]
    rows: list[dict[str, Any]] = []
    plain: list[float] = []
    scaled: list[float] = []
    ranks, event_ranks, sessions, kept = [], [], [], []
    for event in events:
        zero = event_zero(p, event["t0"])
        minute = int(p.minute[zero])
        cars, paths = comparison(p, betas, minute, PRIMARY)
        path = abnormal_path(p, zero, PRIMARY, beta)
        car = float(path[-1])
        good = np.isfinite(cars)
        sizes = np.abs(cars[good])
        scale = scales(cars)
        ratio = np.abs(cars) / scale[:-1]
        usable = np.isfinite(ratio)
        plain.append(significance.empirical_p(sizes, car))
        scaled.append(significance.empirical_p(ratio[usable], car / scale[-1]))
        low, high = np.quantile(cars[good], [0.025, 0.975])

        rank = np.full(len(cars), np.nan)
        rank[good] = np.searchsorted(np.sort(sizes), sizes, side="left") / len(sizes)
        ranks.append(rank)
        event_ranks.append(float(np.mean(sizes < abs(car))))
        sessions.append(int(p.session[zero]))
        kept.append((path, paths[good]))

        others = {}
        for window in OTHERS:
            c, _ = comparison(p, betas, minute, window)
            own = float(abnormal_path(p, zero, window, beta)[-1])
            others[f"{window[0]} to {window[1]}"] = {
                "car": rounded(own),
                "p": rounded(significance.empirical_p(np.abs(c[np.isfinite(c)]), own)),
            }
        row: dict[str, Any] = {
            "key": event["key"],
            "title": event["title"],
            "minute0": p.grid[zero].tz_convert(NY).isoformat(),
            "car": rounded(car),
            "low": rounded(car - high),
            "high": rounded(car - low),
            "days": int(good.sum()),
            "typical_size": rounded(float(np.median(sizes))),
            "p": rounded(plain[-1]),
            "scaled": rounded(car / scale[-1], 3),
            "scaled_days": int(usable.sum()),
            "scaled_p": rounded(scaled[-1]),
            "other_windows": others,
        }
        if p.days[sessions[-1]].weekday() == 0 and minute == int(p.minute[0]):
            monday = good & np.array([d.weekday() == 0 for d in p.days[: p.story]])
            p_monday = significance.empirical_p(np.abs(cars[monday]), car)
            row["mondays"] = {"days": int(monday.sum()), "p": rounded(p_monday)}
        rows.append(row)

    for row, h, sh, (path, noise) in zip(rows, significance.holm(plain), significance.holm(scaled), kept, strict=True):
        row["holm_p"], row["scaled_holm_p"] = rounded(h), rounded(sh)
        row["stands_out"] = bool(h <= LEVEL and sh <= LEVEL)
        row["speed"] = speed(path, noise, PRIMARY[0] + 1) if row["stands_out"] else None
    size = np.array([abs(r["car"]) for r in rows])
    draws = np.random.default_rng(SEED).choice(size, (DRAWS, len(size))).mean(axis=1)
    return {
        "note": "Rule: part 1 of idea-huang-extensions.md.",
        "pre_story": {"first": p.days[0].isoformat(), "last": p.days[p.story - 1].isoformat(), "sessions": p.story},
        "beta": {
            name: {"beta": rounded(b, 3), "error": rounded(e, 3)}
            for name, b, e in zip(("pre_market", "regular", "after_hours"), beta, betas.errors, strict=True)
        },
        "events": rows,
        "stand_out": sum(r["stands_out"] for r in rows),
        "joint": joint(np.array(ranks), np.array(sessions), np.array(event_ranks)),
        "average_size": {
            "value": rounded(size.mean()),
            "low": rounded(np.quantile(draws, 0.025)),
            "high": rounded(np.quantile(draws, 0.975)),
        },
    }


def main() -> None:
    events = json.loads(EVENTS_PATH.read_text(encoding="utf-8"))
    out = build(panel.load([measure.STOCK]), events)
    EVENT_STUDY_PATH.write_text(json.dumps(out, indent=1), encoding="utf-8", newline="\n")
    print(out["pre_story"], out["beta"])
    for r in out["events"]:
        print(
            f"{r['key']:14} CAR {r['car']:+.2%} [{r['low']:+.2%}, {r['high']:+.2%}] Holm {r['holm_p']:.4f} "
            f"scaled {r['scaled_holm_p']:.4f} {'stands out' if r['stands_out'] else ''} {r['speed'] or ''}"
        )
    print(out["joint"], out["average_size"])


if __name__ == "__main__":
    main()
