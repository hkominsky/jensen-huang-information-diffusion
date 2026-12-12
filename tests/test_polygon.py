"""The Polygon.io download, on made-up rows, and the spread readings at 1 minute."""

import numpy as np
import pandas as pd
import pytest

from huang_diffusion import polygon, spillover


def row(when: str, close: float = 100.0) -> dict[str, float]:
    ms = int(pd.Timestamp(when, tz="America/New_York").timestamp() * 1000)
    return {"t": ms, "o": close, "h": close + 1, "l": close - 1, "c": close, "v": 10.0, "n": 3}


def test_rows_become_bars_inside_the_trading_day():
    bars = polygon.to_bars(
        [row("2026-11-23 03:59"), row("2026-11-23 04:00"), row("2026-11-23 19:59"), row("2026-11-23 20:00")]
    )
    assert len(bars) == 2
    assert list(bars.columns) == ["open", "high", "low", "close", "volume"]
    assert str(bars.index.tz) == "UTC"


def test_no_rows_give_no_bars():
    assert polygon.to_bars([]).empty


def test_a_bar_with_an_impossible_price_is_dropped():
    bad = row("2026-11-23 10:00") | {"h": 50.0}
    assert len(polygon.to_bars([bad, row("2026-11-23 10:01")])) == 1


def test_the_key_is_read_from_the_first_file_that_exists(tmp_path):
    second = tmp_path / "key.txt.txt"
    second.write_text("\ufeffabc123\n", encoding="utf-8")
    assert polygon.read_key((tmp_path / "key.txt", second)) == "abc123"
    with pytest.raises(FileNotFoundError):
        polygon.read_key((tmp_path / "missing.txt",))


def test_the_one_minute_clock_keeps_every_length_in_minutes():
    one, five = spillover.ONE, spillover.FIVE
    assert (one.before, one.after, one.step, one.bars(spillover.SOON)) == (60, 240, 15, 30)
    assert (five.before, five.after, five.step, five.bars(spillover.SOON)) == (12, 48, 3, 6)


def test_a_lag_at_one_minute_is_counted_in_minutes():
    one = spillover.ONE
    source, own = np.zeros(300), np.zeros(300)
    source[60:], own[62:] = 0.10, 0.03
    r = spillover.read(own, source, spread=0.005, at=90, clock=one)
    assert r["lag"] == 2
    assert r["at_once"] == 0.0


def test_stored_share_counts_five_minute_slots_with_a_trade():
    stored = np.zeros(20, dtype=bool)
    stored[[0, 7]] = True
    assert spillover.stored_share(stored, spillover.ONE) == 0.5
    assert spillover.stored_share(np.array([True, False, False, False]), spillover.FIVE) == 0.25
