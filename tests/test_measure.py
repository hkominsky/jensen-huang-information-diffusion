"""The case study's readings, on made-up price paths."""

from datetime import date

import numpy as np
import pandas as pd
import pytest

from huang_diffusion import capture, measure
from huang_diffusion.settings import NY

ZERO = measure.BEFORE


def paths(jump_at: int, size: float, ramp: int = 1, before: float = 0.0) -> tuple[np.ndarray, np.ndarray]:
    """A stock that moves ``size`` (log) over ``ramp`` minutes starting ``jump_at`` minutes after
    minute 0, and ``before`` in the hour before; the market is flat."""
    n = measure.BEFORE + measure.AFTER
    log = np.zeros(n)
    log[:ZERO] = np.linspace(-before, 0, ZERO)
    for k in range(ramp):
        log[ZERO + jump_at + k :] += size / ramp
    return 100 * np.exp(log), np.full(n, 400.0)


def test_an_instant_move_is_fast():
    stock, market = paths(0, 0.08)
    r = measure.measure(stock, market, ZERO)
    assert r.minutes_to == {"10%": 1, "50%": 1, "90%": 1}
    assert r.fast is True
    assert r.early is False
    assert r.reading == "fast"
    assert r.total_move == pytest.approx(0.08)


def test_a_slow_move_is_not_fast_and_times_are_right():
    stock, market = paths(0, -0.10, ramp=100)
    r = measure.measure(stock, market, ZERO)
    assert r.minutes_to == {"10%": 10, "50%": 50, "90%": 90}
    assert r.fast is False
    assert r.reading == "not fast"


def test_a_move_before_the_news_is_early():
    stock, market = paths(0, 0.05, before=0.02)
    r = measure.measure(stock, market, ZERO)
    assert r.before_share == pytest.approx(0.4)
    assert r.early is True
    assert r.reading == "fast, moved early"


def test_a_small_move_gets_no_speed_reading():
    stock, market = paths(0, 0.004)
    r = measure.measure(stock, market, ZERO)
    assert r.reading == "no clear move"
    assert r.minutes_to is None
    assert r.fast is None


def test_the_market_is_taken_out():
    stock, market = paths(0, 0.06)
    market = market * (stock / stock[ZERO - 1])  # the market makes the same move
    assert measure.measure(stock, market, ZERO).reading == "no clear move"


def test_a_move_that_reverses_is_counted_from_when_it_held():
    stock, market = paths(0, 0.06)
    stock[ZERO + 10 : ZERO + 20] = stock[ZERO - 1]  # back to the start for 10 minutes
    r = measure.measure(stock, market, ZERO)
    assert r.minutes_to is not None
    assert r.minutes_to["50%"] == 21


def test_no_price_before_the_event_is_an_error():
    stock, market = paths(0, 0.06)
    stock[ZERO - 1] = np.nan
    with pytest.raises(ValueError, match="no price before the event"):
        measure.measure(stock, market, ZERO)


def test_window_skips_the_night_and_starts_at_the_open_when_shut():
    days = [date(2026, 11, 20), date(2026, 11, 23)]
    grid, zero = measure.window(pd.Timestamp("2026-11-22 15:00", tz=NY), days)  # a Sunday
    local = grid.tz_convert(NY)
    assert local[zero] == pd.Timestamp("2026-11-23 04:00", tz=NY)
    assert local[zero - 1] == pd.Timestamp("2026-11-20 19:59", tz=NY)


def test_window_puts_minute_zero_on_the_minute_holding_the_timestamp():
    days = [date(2026, 11, 20), date(2026, 11, 23)]
    grid, zero = measure.window(pd.Timestamp("2026-11-23 08:57:54", tz=NY), days)
    assert grid.tz_convert(NY)[zero] == pd.Timestamp("2026-11-23 08:57", tz=NY)


def test_window_needs_enough_days_around_the_event():
    with pytest.raises(ValueError, match="not enough stored days"):
        measure.window(pd.Timestamp("2026-11-23 04:10", tz=NY), [date(2026, 11, 23)])


def test_a_half_day_is_found_from_the_bars_and_ends_at_five():
    full = pd.date_range("2026-11-25 04:00", "2026-11-25 19:55", freq="5min", tz=NY)
    half = pd.date_range("2026-11-27 04:00", "2026-11-27 16:55", freq="5min", tz=NY)
    bars = pd.DataFrame({"close": 1.0}, index=full.append(half).tz_convert("UTC"))
    early = measure.early_close_days(bars)
    assert early == {date(2026, 11, 27)}
    days = [date(2026, 11, 27), date(2026, 11, 30)]
    grid, zero = measure.window(pd.Timestamp("2026-11-27 18:00", tz=NY), days, early)  # after the early close
    local = grid.tz_convert(NY)
    assert local[zero] == pd.Timestamp("2026-11-30 04:00", tz=NY)
    assert local[zero - 1] == pd.Timestamp("2026-11-27 16:59", tz=NY)


def test_minute_closes_prefers_one_minute_bars_and_places_five_minute_closes():
    t = pd.Timestamp("2026-11-12 13:40", tz="UTC")
    five = pd.DataFrame({"close": [10.0, 11.0]}, index=[t - pd.Timedelta(minutes=5), t])
    one = pd.DataFrame({"close": [10.5, 10.7]}, index=[t + pd.Timedelta(minutes=1), t + pd.Timedelta(minutes=4)])
    s = measure.minute_closes(one, five)
    assert s[t - pd.Timedelta(minutes=1)] == 10.0  # the earlier 5-minute bar closes at its fifth minute
    assert s[t + pd.Timedelta(minutes=4)] == 10.7  # the 1-minute bar wins over the 5-minute close
    grid = pd.date_range(t - pd.Timedelta(minutes=1), periods=6, freq="1min")
    assert list(measure.on_grid(s, grid)) == [10.0, 10.0, 10.5, 10.5, 10.5, 10.7]


def test_sharpest_finds_a_jump_before_the_timestamp():
    stock, market = paths(0, 0.02)
    stock[ZERO - 3 :] *= 1.10  # a 10% jump three minutes before minute 0
    found = measure.sharpest(measure.adjust(stock, market, ZERO), ZERO)
    assert found is not None
    assert found.starts <= -3 < found.starts + 5
    assert found.move == pytest.approx(np.log(1.10) + 0.02)


def test_sharpest_of_an_empty_path_is_nothing():
    assert measure.sharpest(np.full(300, np.nan), ZERO) is None


def store(path, jump: float) -> None:
    """Two days of 1-minute and 5-minute bars for the four tickers. NVDA jumps by ``jump`` (log)
    at 10:00 on the second day; the others stay flat."""
    minutes = pd.DatetimeIndex([])
    for day in ("2026-12-01", "2026-12-02"):
        minutes = minutes.append(pd.date_range(f"{day} 04:00", f"{day} 19:59", freq="1min", tz=NY))
    jumped = minutes >= pd.Timestamp("2026-12-02 10:00", tz=NY)
    with capture.connect(path) as con:
        for ticker in (measure.STOCK, measure.MARKET, measure.SECTOR, measure.PEER):
            price = np.where(jumped & (ticker == measure.STOCK), 100 * np.exp(jump), 100.0)
            bars = pd.DataFrame({c: price for c in ("open", "high", "low", "close")}, index=minutes.tz_convert("UTC"))
            bars["volume"] = 1000.0
            capture.insert_bars(con, "1m", ticker, bars)
            capture.insert_bars(con, "5m", ticker, bars[bars.index.minute % 5 == 0])


EVENT = {"key": "jump", "title": "A jump", "t0": "2026-12-02T10:00:30-05:00", "source": "made up"}


def test_run_measures_an_event_from_stored_bars(tmp_path):
    store(tmp_path / "bars.sqlite", 0.05)
    (result,) = measure.run([EVENT], tmp_path / "bars.sqlite")
    assert result.minute0 == "2026-12-02T10:00:00-05:00"
    assert result.market_shut_at_t0 is False
    assert result.resolution == "1 minute"
    assert len(result.clock) == measure.BEFORE + measure.AFTER
    assert result.main.reading == "fast"
    assert result.main.total_move == pytest.approx(0.05)
    assert result.variants["sector"]["reading"] == "fast"
    assert result.variants["peer"]["reading"] == "no clear move"
    assert result.sharpest is not None
    assert result.sharpest.move == pytest.approx(0.05)
    assert result.input["bars"][measure.STOCK] == measure.BEFORE + measure.AFTER


def test_result_is_flat_json_with_every_field_present(tmp_path):
    store(tmp_path / "bars.sqlite", 0.002)
    (result,) = measure.run([EVENT], tmp_path / "bars.sqlite")
    out = result.to_json()
    assert out["reading"] == "no clear move"
    assert out["minutes_to"] is None
    assert "main" not in out
    assert {"key", "t0", "total_move", "path_pct", "sharpest", "variants", "input"} <= set(out)


def test_the_fingerprint_changes_when_a_price_changes(tmp_path):
    store(tmp_path / "a.sqlite", 0.05)
    store(tmp_path / "b.sqlite", 0.051)
    (a,) = measure.run([EVENT], tmp_path / "a.sqlite")
    (again,) = measure.run([EVENT], tmp_path / "a.sqlite")
    (b,) = measure.run([EVENT], tmp_path / "b.sqlite")
    assert a.input["sha256"] == again.input["sha256"]
    assert a.input["sha256"] != b.input["sha256"]
