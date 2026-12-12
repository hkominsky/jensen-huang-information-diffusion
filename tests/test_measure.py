"""The case study's readings, on made-up price paths."""

from datetime import date

import numpy as np
import pandas as pd

from event_reaction import measure


def paths(jump_at: int, size: float, ramp: int = 1, before: float = 0.0):
    """A stock that moves ``size`` (log) over ``ramp`` minutes starting ``jump_at`` minutes after
    minute 0, and ``before`` in the hour before; the market is flat."""
    n = measure.BEFORE + measure.AFTER
    log = np.zeros(n)
    log[: measure.BEFORE] = np.linspace(-before, 0, measure.BEFORE)
    for k in range(ramp):
        log[measure.BEFORE + jump_at + k:] += size / ramp
    return 100 * np.exp(log), np.full(n, 400.0)


def test_an_instant_move_is_fast():
    stock, market = paths(0, 0.08)
    r = measure.measure(stock, market, measure.BEFORE)
    assert r["minutes_to"] == {"10%": 1, "50%": 1, "90%": 1}
    assert r["fast"] and not r["early"] and r["reading"] == "fast"
    assert abs(r["total_move"] - 0.08) < 1e-9


def test_a_slow_move_is_not_fast_and_times_are_right():
    stock, market = paths(0, -0.10, ramp=100)
    r = measure.measure(stock, market, measure.BEFORE)
    assert r["minutes_to"]["50%"] == 50 and r["minutes_to"]["90%"] == 90
    assert not r["fast"] and r["reading"] == "not fast"


def test_a_move_before_the_news_is_early():
    stock, market = paths(0, 0.05, before=0.02)
    r = measure.measure(stock, market, measure.BEFORE)
    assert abs(r["before_share"] - 0.4) < 1e-6 and r["early"] and r["reading"] == "fast, moved early"


def test_a_small_move_gets_no_speed_reading():
    stock, market = paths(0, 0.004)
    r = measure.measure(stock, market, measure.BEFORE)
    assert r["reading"] == "no clear move" and "minutes_to" not in r


def test_the_market_is_taken_out():
    stock, market = paths(0, 0.06)
    market = market * (stock / stock[measure.BEFORE - 1])  # the market makes the same move
    assert measure.measure(stock, market, measure.BEFORE)["reading"] == "no clear move"


def test_a_move_that_reverses_is_counted_from_when_it_held():
    stock, market = paths(0, 0.06)
    stock[measure.BEFORE + 10: measure.BEFORE + 20] = stock[measure.BEFORE - 1]  # back to the start for 10 minutes
    assert measure.measure(stock, market, measure.BEFORE)["minutes_to"]["50%"] == 21


def test_window_skips_the_night_and_starts_at_the_open_when_shut():
    days = [date(2026, 11, 20), date(2026, 11, 23)]
    grid, zero = measure.window(pd.Timestamp("2026-11-22 15:00", tz=measure.NY), days)  # a Sunday
    local = grid.tz_convert(measure.NY)
    assert local[zero] == pd.Timestamp("2026-11-23 04:00", tz=measure.NY)
    assert local[zero - 1] == pd.Timestamp("2026-11-20 19:59", tz=measure.NY)
    grid, zero = measure.window(pd.Timestamp("2026-11-23 08:57:54", tz=measure.NY), days)
    assert grid.tz_convert(measure.NY)[zero] == pd.Timestamp("2026-11-23 08:57", tz=measure.NY)


def test_minute_closes_prefers_one_minute_bars_and_places_five_minute_closes():
    t = pd.Timestamp("2026-11-12 13:40", tz="UTC")
    five = pd.DataFrame({"close": [10.0, 11.0]}, index=[t - pd.Timedelta(minutes=5), t])
    one = pd.DataFrame({"close": [10.5, 10.7]}, index=[t + pd.Timedelta(minutes=1), t + pd.Timedelta(minutes=4)])
    s = measure.minute_closes(one, five)
    assert s[t - pd.Timedelta(minutes=1)] == 10.0       # the earlier 5-minute bar closes at its fifth minute
    assert s[t + pd.Timedelta(minutes=4)] == 10.7       # the 1-minute bar wins over the 5-minute close
    grid = pd.date_range(t - pd.Timedelta(minutes=1), periods=6, freq="1min")
    assert list(measure.on_grid(s, grid)) == [10.0, 10.0, 10.5, 10.5, 10.5, 10.7]


def test_sharpest_finds_a_jump_before_the_timestamp():
    stock, market = paths(0, 0.02)
    stock[measure.BEFORE - 3:] *= 1.10  # a 10% jump three minutes before minute 0
    adjusted = np.log(stock / stock[measure.BEFORE - 1]) - np.log(market / market[measure.BEFORE - 1])
    found = measure.sharpest(adjusted, measure.BEFORE)
    assert found["starts"] <= -3 < found["starts"] + 5
    assert abs(found["move"] - (np.log(1.10) + 0.02)) < 1e-9
