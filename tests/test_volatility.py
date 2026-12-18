"""The volatility forecasts, on made-up prices and series whose answers are known."""

import numpy as np
import pandas as pd
import pytest
from test_panel import made_up

from huang_diffusion import panel, volatility


@pytest.fixture(scope="module")
def p() -> panel.Panel:
    return made_up()


def test_features_never_look_ahead(p):
    """Changing every price from one half hour's start on leaves that row's features alone."""
    x, _, where = volatility.features(p)
    row = len(x) - 7
    start = int(where["start"][row])
    rng = np.random.default_rng(0)
    noise = np.cumsum(rng.normal(0, 0.01, len(p.grid)) * (np.arange(len(p.grid)) >= start))
    changed = panel.Panel(
        p.days,
        p.grid,
        p.minute,
        p.session,
        p.starts,
        {t: v + noise for t, v in p.logs.items()},
        {t: v * np.where(np.arange(len(v)) >= start, 9.0, 1.0) for t, v in p.volume.items()},
    )
    again, _, _ = volatility.features(changed)
    pd.testing.assert_frame_equal(again.iloc[: row + 1], x.iloc[: row + 1], rtol=1e-6)
    assert not np.allclose(again.iloc[row + 1]["last"], x.iloc[row + 1]["last"])


def test_folds_leave_a_gap_and_never_train_on_the_future():
    splits = list(volatility.folds(np.arange(200), 120))
    for train, test in splits:
        assert test.min() - train.max() == 2
    assert np.concatenate([t for _, t in splits]).tolist() == list(range(121, 200))


def test_qlike_is_zero_when_exact_and_steeper_below():
    actual = np.array([1.0, 1.0, 1.0])
    exact, low, high = volatility.qlike(actual, np.array([1.0, 0.5, 2.0]))
    assert exact == 0
    assert low > high > 0


def test_every_model_learns_a_persistent_variance():
    rng = np.random.default_rng(1)
    n = 120 * volatility.SLOTS
    x = pd.DataFrame(rng.normal(size=(n, 6)), columns=["last", "slot_1", "slot_5", "slot_22", "day_1", "volume"])
    x["day_5"], x["day_22"], x["slot"] = x["day_1"], x["day_1"], np.tile(np.arange(volatility.SLOTS), 120)
    y = x["last"].to_numpy() + rng.normal(0, 0.3, n)
    session = np.repeat(np.arange(120), volatility.SLOTS)
    for name in ("persistence", "HAR", "ridge"):
        model, factor = volatility.tuned(x, y, session, volatility.MODELS[name])
        assert np.corrcoef(model.predict(x), y)[0, 1] > 0.9
        assert factor == pytest.approx(np.exp(0.3**2 / 2), rel=0.1)
