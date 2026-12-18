"""Forecasts of NVDA's next half hour of volatility, and how far the events exceeded them.

The rule is part 2 of ``idea-huang-extensions.md``. The target is the log of realized variance in
each half hour of the regular session. Two simple rules and a linear HAR regression are the
baselines for ridge regression and gradient-boosted trees, all scored walk-forward.

    python -m huang_diffusion.volatility
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from huang_diffusion import measure, panel, spillover
from huang_diffusion.panel import rounded
from huang_diffusion.settings import EVENTS_PATH, NY, VOLATILITY_PATH

HALF = 30  # minutes
SLOTS = (panel.CLOSE - panel.OPEN) // HALF
FLOOR = 1e-10  # keeps the log finite when a ticker does not trade for half an hour
TRAIN, TEST, GAP = 120, 21, 1  # sessions
INNER = 3  # walk-forward folds inside a training set
DRAWS = 10_000
SEED = 20261217
WORKERS = 6
HAR = ["last", "slot_1", "slot_5", "slot_22", "day_1", "day_5", "day_22"]

Model = Callable[[], Any]


class Column:
    """A baseline that forecasts one feature as it stands."""

    def __init__(self, name: str) -> None:
        self.name = name

    def fit(self, x: pd.DataFrame, y: np.ndarray) -> Column:
        return self

    def predict(self, x: pd.DataFrame) -> np.ndarray:
        return np.asarray(x[self.name], dtype=float)


class Har:
    """Linear regression on the variance averages, with a level for each half hour of the day."""

    def design(self, x: pd.DataFrame) -> np.ndarray:
        slots = np.eye(SLOTS)[np.asarray(x["slot"], dtype=int)]
        return np.column_stack([x[HAR].to_numpy(dtype=float), slots])

    def fit(self, x: pd.DataFrame, y: np.ndarray) -> Har:
        self.coefficients = np.linalg.lstsq(self.design(x), y, rcond=None)[0]
        return self

    def predict(self, x: pd.DataFrame) -> np.ndarray:
        out: np.ndarray = self.design(x) @ self.coefficients
        return out


class RidgeAll:
    """Ridge regression on every feature, with a level for each half hour of the day."""

    def __init__(self, alpha: float) -> None:
        self.model = make_pipeline(StandardScaler(), Ridge(alpha=alpha))

    def design(self, x: pd.DataFrame) -> np.ndarray:
        slots = np.eye(SLOTS)[np.asarray(x["slot"], dtype=int)]
        return np.column_stack([x.drop(columns="slot").to_numpy(dtype=float), slots])

    def fit(self, x: pd.DataFrame, y: np.ndarray) -> RidgeAll:
        self.model.fit(self.design(x), y)
        return self

    def predict(self, x: pd.DataFrame) -> np.ndarray:
        return np.asarray(self.model.predict(self.design(x)))


def trees(iterations: int, leaves: int) -> HistGradientBoostingRegressor:
    return HistGradientBoostingRegressor(
        learning_rate=0.05,
        max_iter=iterations,
        max_leaf_nodes=leaves,
        min_samples_leaf=50,
        early_stopping=False,
        random_state=SEED,
    )


# each model's settings, the first being the simplest
MODELS: dict[str, list[Model]] = {
    "persistence": [partial(Column, "last")],
    "same half hour": [partial(Column, "slot_22")],
    "HAR": [Har],
    "ridge": [partial(RidgeAll, a) for a in (1000.0, 100.0, 10.0, 1.0)],
    "trees": [partial(trees, i, n) for i in (75, 150, 300) for n in (4, 15)],
}


def variance(logs: np.ndarray, at: np.ndarray) -> np.ndarray:
    """Realized variance of the ``HALF`` minutes that start at each grid position."""
    steps = np.diff(logs, prepend=logs[0]) ** 2
    total = np.concatenate([[0.0], np.cumsum(np.nan_to_num(steps))])
    out: np.ndarray = total[at + HALF] - total[at]
    return np.asarray(np.maximum(out, FLOOR))


def trailing(table: np.ndarray, sessions: int) -> np.ndarray:
    """The average of each column over the ``sessions`` rows before each row."""
    return np.asarray(pd.DataFrame(table).rolling(sessions).mean().shift(1))


def features(p: panel.Panel) -> tuple[pd.DataFrame, np.ndarray, pd.DataFrame]:
    """Features, log realized variance, and each row's session and starting grid position. Every
    feature uses only minutes before the half hour starts."""
    days = np.array([s for s in range(len(p.days)) if p.full(s)])
    start = p.starts[days][:, None] + panel.OPEN - 4 * 60 + HALF * np.arange(SLOTS)[None]
    nvda = p.logs[measure.STOCK]
    target = np.log(variance(nvda, start))
    before = start - HALF  # for the first half hour, the last one of the pre-market
    night = np.log(variance_between(nvda, p.starts[days][:, None] + 1, start))
    day = np.log(np.exp(target).sum(axis=1))[:, None] * np.ones(SLOTS)
    traded = np.concatenate([[0.0], np.cumsum(p.volume[measure.STOCK])])
    volume = np.log1p(traded[start] - traded[before])
    moves = np.stack([p.logs[t][start - 1] - p.logs[t][before - 1] for t in panel.RELATED])
    peers = np.stack([np.log(variance(p.logs[t], before)) for t in panel.RELATED])
    columns = {
        "last": np.log(variance(nvda, before)),
        "today": night,
        **{f"slot_{n}": trailing(target, n) for n in (1, 5, 22)},
        **{f"day_{n}": trailing(day, n) for n in (1, 5, 22)},
        "volume": volume - trailing(volume, 22),
        "last_move": np.abs(nvda[start - 1] - nvda[before - 1]),
        "market": np.log(variance(p.logs[measure.MARKET], before)),
        "related": np.nanmean(peers, axis=0),
        "related_spread": np.nanstd(moves, axis=0),
        "slot": np.tile(np.arange(SLOTS), (len(days), 1)),
    }
    x = pd.DataFrame({k: v.ravel() for k, v in columns.items()})
    where = pd.DataFrame({"session": np.repeat(days, SLOTS), "start": start.ravel()})
    good = np.isfinite(x.to_numpy(dtype=float)).all(axis=1)
    return x[good].reset_index(drop=True), target.ravel()[good], where[good].reset_index(drop=True)


def variance_between(logs: np.ndarray, first: np.ndarray, last: np.ndarray) -> np.ndarray:
    """Realized variance of the minutes from ``first`` up to ``last``."""
    total = np.concatenate([[0.0], np.cumsum(np.nan_to_num(np.diff(logs, prepend=logs[0]) ** 2))])
    out: np.ndarray = np.maximum(total[last] - total[first], FLOOR)
    return out


def qlike(actual: np.ndarray, forecast: np.ndarray) -> np.ndarray:
    """The loss of each variance forecast: 0 when exact, and steeper for a forecast too low."""
    ratio = actual / forecast
    out: np.ndarray = ratio - np.log(ratio) - 1
    return out


def folds(days: np.ndarray, train: int, test: int = TEST, gap: int = GAP) -> Iterator[tuple[np.ndarray, np.ndarray]]:
    """Expanding walk-forward splits of the sorted sessions: training days, then test days after
    a gap."""
    for s in range(train, len(days) - gap, test):
        yield days[:s], days[s + gap : s + gap + test]


def tuned(x: pd.DataFrame, y: np.ndarray, session: np.ndarray, options: list[Model]) -> tuple[Any, float]:
    """The setting with the smallest QLIKE on the last ``INNER`` folds of the training sessions,
    fitted on all of them, with the factor that turns its exponentiated log forecast into a
    variance forecast. The factor also comes from those held-out folds."""
    days = np.unique(session)
    inner = list(folds(days, len(days) - GAP - INNER * TEST))[:INNER]
    best: tuple[float, float, Model] | None = None
    for option in options:
        ratios = []
        for train, test in inner:
            a, b = np.isin(session, train), np.isin(session, test)
            forecast = option().fit(x[a], y[a]).predict(x[b])
            ratios.append(np.exp(y[b] - forecast))
        ratio = np.concatenate(ratios)
        factor = float(ratio.mean())  # the factor with the smallest QLIKE
        score = float(qlike(ratio, np.full(len(ratio), factor)).mean())
        if best is None or score < best[0]:
            best = (score, factor, option)
    assert best is not None
    return best[2]().fit(x, y), best[1]


def one_fold(job: tuple[str, pd.DataFrame, np.ndarray, np.ndarray, np.ndarray, np.ndarray]) -> np.ndarray:
    """One model's variance forecasts for one test fold."""
    name, x, y, session, train, test = job
    a, b = np.isin(session, train), np.isin(session, test)
    model, factor = tuned(x[a], y[a], session[a], MODELS[name])
    out: np.ndarray = factor * np.exp(model.predict(x[b]))
    return out


def walk_forward(x: pd.DataFrame, y: np.ndarray, session: np.ndarray) -> tuple[dict[str, np.ndarray], np.ndarray]:
    """Every model's out-of-sample variance forecasts, and the rows they are for."""
    splits = list(folds(np.unique(session), TRAIN))
    rows = np.concatenate([np.flatnonzero(np.isin(session, test)) for _, test in splits])
    jobs = [(name, x, y, session, train, test) for name in MODELS for train, test in splits]
    with ProcessPoolExecutor(WORKERS) as pool:
        parts = list(pool.map(one_fold, jobs))
    n = len(splits)
    return {name: np.concatenate(parts[i * n : (i + 1) * n]) for i, name in enumerate(MODELS)}, rows


def by_session_interval(difference: np.ndarray, session: np.ndarray) -> tuple[float, float]:
    """95% interval of an average, resampling whole sessions."""
    _, number = np.unique(session, return_inverse=True)
    sums, counts = np.bincount(number, difference), np.bincount(number)
    picked = np.random.default_rng(SEED).integers(len(sums), size=(DRAWS, len(sums)))
    low, high = np.quantile(sums[picked].sum(axis=1) / counts[picked].sum(axis=1), [0.025, 0.975])
    return float(low), float(high)


def after_events(
    p: panel.Panel,
    events: list[dict[str, str]],
    x: pd.DataFrame,
    y: np.ndarray,
    where: pd.DataFrame,
    errors: dict[str, np.ndarray],
) -> list[dict[str, Any]]:
    """Realized over forecast volatility in the first full half hour after each event, from models
    fitted on the pre-story sessions, placed among their out-of-sample ratios."""
    session = where["session"].to_numpy()
    early = session < p.story
    fitted = {name: tuned(x[early], y[early], session[early], MODELS[name]) for name in errors}
    out = []
    for event in events:
        moment = pd.Timestamp(event["t0"]).tz_convert("UTC")
        zero = int(p.grid.searchsorted(moment))  # the first minute that starts at or after the news
        row = int(np.flatnonzero(where["start"].to_numpy() >= zero)[0])
        begins = p.grid[int(where["start"][row])]
        entry: dict[str, Any] = {
            "key": event["key"],
            "half_hour": begins.tz_convert(NY).isoformat(),
            "hours_after": round((begins - moment) / pd.Timedelta(hours=1), 2),
        }
        for name, (model, factor) in fitted.items():
            ratio = float(np.exp(y[row]) / (factor * np.exp(model.predict(x.iloc[[row]])[0])))
            entry[name] = {
                "volatility_ratio": rounded(np.sqrt(ratio), 3),
                "percentile": rounded(100 * float(np.mean(errors[name] < ratio)), 1),
            }
        out.append(entry)
    return out


def build(p: panel.Panel, events: list[dict[str, str]]) -> dict[str, Any]:
    """Everything in ``results/volatility.json``."""
    x, y, where = features(p)
    session = where["session"].to_numpy()
    early = session < p.story
    forecasts, rows = walk_forward(x[early], y[early], session[early])
    actual, days = np.exp(y[early][rows]), session[early][rows]
    losses = {name: qlike(actual, f) for name, f in forecasts.items()}
    spread = float(((y[early][rows] - y[early][rows].mean()) ** 2).mean())
    scores = {}
    for name, forecast in forecasts.items():
        entry: dict[str, Any] = {
            "qlike": rounded(losses[name].mean(), 4),
            "r_squared": rounded(1 - float(((np.log(actual) - np.log(forecast)) ** 2).mean()) / spread, 4),
        }
        if name != "HAR":
            difference = losses[name] - losses["HAR"]
            low, high = by_session_interval(difference, days)
            entry["less_har"] = {
                "value": rounded(difference.mean(), 4),
                "low": rounded(low, 4),
                "high": rounded(high, 4),
            }
        scores[name] = entry
    errors = {name: actual / forecasts[name] for name in ("HAR", "trees")}
    return {
        "note": "Rule: part 2 of idea-huang-extensions.md.",
        "features": list(x.columns),
        "related_tickers": sum(len(m) for m in spillover.GROUPS.values()),
        "half_hours": int(early.sum()),
        "scored": {
            "half_hours": len(rows),
            "sessions": len(np.unique(days)),
            "first": p.days[days[0]].isoformat(),
            "last": p.days[days[-1]].isoformat(),
        },
        "scores": scores,
        "trees_beat_har": bool(scores["trees"]["less_har"]["high"] < 0),
        "events": after_events(p, events, x, y, where, errors),
    }


def main() -> None:
    events = json.loads(EVENTS_PATH.read_text(encoding="utf-8"))
    out = build(panel.load(panel.TICKERS), events)
    VOLATILITY_PATH.write_text(json.dumps(out, indent=1), encoding="utf-8", newline="\n")
    print(out["scored"])
    for name, s in out["scores"].items():
        print(f"{name:15} QLIKE {s['qlike']:.4f} R2 {s['r_squared']:.3f} less HAR {s.get('less_har')}")
    for e in out["events"]:
        print(e)


if __name__ == "__main__":
    main()
