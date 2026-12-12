"""The ordinary-window comparison, on made-up prices."""

from datetime import date

import numpy as np
import pandas as pd
import pytest

from huang_diffusion import capture, context, measure
from huang_diffusion.settings import NY

DAYS = [date(2026, 12, d) for d in (1, 2, 3, 4)]
GRID = measure.trading_minutes(DAYS)


def test_a_price_that_jumps_and_comes_straight_back_is_found_and_removed():
    prices = np.full(len(GRID), 100.0)
    prices[500] = 93.0
    assert list(context.reverting_prints(prices, GRID)) == [500]
    cleaned, count = context.without_prints(prices, GRID)
    assert count == 1
    assert cleaned[500] == 100.0
    assert prices[500] == 93.0  # the input is left alone


def test_a_move_that_stays_is_not_a_bad_print():
    prices = np.full(len(GRID), 100.0)
    prices[500:] = 93.0
    assert len(context.reverting_prints(prices, GRID)) == 0


def test_a_jump_over_the_night_is_not_a_bad_print():
    prices = np.full(len(GRID), 100.0)
    prices[960] = 93.0  # the first minute of the second day: the move before it spans the night
    assert len(context.reverting_prints(prices, GRID)) == 0


def test_window_moves_match_the_measurement():
    adjusted = np.zeros(600)
    zero = 200
    adjusted[zero + 10 :] = 0.02
    adjusted[zero + 100 :] = -0.03
    four_hour, sharpest, half_hour = context.window_moves(adjusted, zero)
    assert four_hour == pytest.approx(0.03)
    assert sharpest == pytest.approx(0.05)
    assert half_hour == pytest.approx(0.02)


def test_ordinary_windows_leave_out_any_that_touch_an_event():
    adjusted = np.zeros(2000)
    taken = np.zeros(2000, dtype=bool)
    taken[900:1200] = True
    free = context.ordinary_windows(adjusted, np.zeros(2000, dtype=bool), 0)
    kept = context.ordinary_windows(adjusted, taken, 0)
    assert free.shape[1] == 3
    assert 0 < len(kept) < len(free)


def test_larger_share_counts_windows_at_least_as_large():
    assert context.larger_share(np.array([0.01, 0.02, 0.03, 0.04]), -0.03) == 0.5


def test_taking_the_stock_out_of_the_market_removes_its_own_weight():
    # the rest of the market is flat, so the fund moves only by the stock's weight in it
    stock = np.log(1.10)
    market = np.log(1 + 0.05 * 0.10)
    assert context.without_stock(stock, market, weight=0.05) == pytest.approx(stock)
    assert stock - market < stock  # the plain adjustment understates it


def store(path) -> None:
    """Four days of bars. NVDA jumps 5% at 10:00 on the third day and is otherwise twice as
    sensitive as a market that wobbles; SPY holds one bad print on the first day."""
    minutes = pd.DatetimeIndex([])
    for day in DAYS:
        minutes = minutes.append(pd.date_range(f"{day} 04:00", f"{day} 19:59", freq="1min", tz=NY))
    wobble = 0.001 * np.sin(np.arange(len(minutes)) / 7)
    jumped = minutes >= pd.Timestamp("2026-12-03 10:00", tz=NY)
    market = 400 * np.exp(wobble)
    stock = 100 * np.exp(2 * wobble + np.where(jumped, 0.05, 0.0))
    market[700] *= 0.93
    with capture.connect(path) as con:
        for ticker in (measure.STOCK, measure.MARKET, measure.SECTOR, measure.PEER):
            price = stock if ticker == measure.STOCK else market
            bars = pd.DataFrame({c: price for c in ("open", "high", "low", "close")}, index=minutes.tz_convert("UTC"))
            bars["volume"] = 1000.0
            capture.insert_bars(con, "1m", ticker, bars)
            capture.insert_bars(con, "5m", ticker, bars[bars.index.minute % 5 == 4])


EVENT = {"key": "jump", "title": "A jump", "t0": "2026-12-03T10:00:30-05:00", "source": "made up"}


def test_build_sets_an_event_against_ordinary_windows(tmp_path):
    store(tmp_path / "bars.sqlite")
    out = context.build([EVENT], tmp_path / "bars.sqlite")
    (event,) = out["events"]
    assert out["ordinary"]["windows"] > 20
    assert out["ordinary"]["prints_removed"] == {measure.STOCK: 0, measure.MARKET: 1}
    assert out["sensitivity"] == pytest.approx(2.0, abs=0.05)
    assert event["four_hour"] == pytest.approx(0.05, abs=0.005)
    assert event["four_hour_larger_share"] == 0.0
    assert event["sharpest_larger_share"] == 0.0
    assert event["closed_hours_skipped"] == 0.0
    assert event["lead_in_bars"] == measure.BEFORE
    assert event["suspect_prints"] == {measure.STOCK: 0, measure.MARKET: 0}


def test_build_stops_at_the_last_day_given(tmp_path):
    store(tmp_path / "bars.sqlite")
    whole = context.build([EVENT], tmp_path / "bars.sqlite")
    short = context.build([EVENT], tmp_path / "bars.sqlite", last_day=date(2026, 12, 3))
    assert short["ordinary"]["windows"] < whole["ordinary"]["windows"]
    assert short["ordinary"]["to"] == "2026-12-03 19:59"


def test_biggest_minute_is_the_largest_one_minute_move_with_its_sign_and_place():
    path = np.zeros(300)
    path[70:] = 0.02
    path[120:] = -0.04
    assert context.biggest_minute(path) == (120, pytest.approx(-0.06))
    assert context.biggest_minute(np.full(300, np.nan)) is None


def test_ordinary_minutes_cover_the_same_windows_as_ordinary_windows():
    adjusted = np.cumsum(np.random.default_rng(1).normal(0, 0.001, 2000))
    taken = np.zeros(2000, dtype=bool)
    taken[900:960] = True
    sizes = context.ordinary_minutes(adjusted, taken, 0)
    assert len(sizes) == len(context.ordinary_windows(adjusted, taken, 0))
    assert (sizes > 0).all()
