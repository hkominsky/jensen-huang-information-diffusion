"""The spillover readings, on made-up paths."""

from datetime import date

import numpy as np
import pytest

from huang_diffusion import spillover

N = spillover.BEFORE + spillover.AFTER
AT = spillover.BEFORE + spillover.SOON


def stepped(size: float, bar: int) -> np.ndarray:
    """A path that is flat, then moves ``size`` at window bar ``bar`` and stays."""
    out = np.zeros(N)
    out[bar:] = size
    return out


def test_the_grid_has_a_bar_every_five_minutes_of_the_trading_day():
    grid = spillover.bar_grid([date(2026, 12, 1), date(2026, 12, 2)], set())
    assert len(grid) == 2 * 16 * 12
    assert (grid[1] - grid[0]).total_seconds() == 300


def test_path_starts_from_the_close_an_hour_before_the_timestamps_bar():
    logs = np.arange(200) * 0.001
    found = spillover.path(logs, 100)
    assert len(found) == N
    assert found[0] == pytest.approx(0.001)
    assert found[spillover.BEFORE] == pytest.approx(0.013)


def test_half_reached_is_the_bar_from_which_half_the_move_held():
    assert spillover.half_reached(stepped(0.04, 12), AT) == 12
    wobble = stepped(0.04, 12)
    wobble[14] = 0.0
    assert spillover.half_reached(wobble, AT) == 15
    assert spillover.half_reached(np.zeros(N), AT) is None


def test_a_response_one_bar_later_has_a_five_minute_lag():
    source = stepped(0.10, 12)
    r = spillover.read(stepped(0.03, 13), source, spread=0.005, at=AT)
    assert r["clear"] is True
    assert r["lag"] == 5
    assert r["pass_through"] == pytest.approx(0.3)
    assert r["at_once"] == 0.0
    assert r["soon"] == pytest.approx(0.03)


def test_a_small_move_is_not_a_clear_response_and_has_no_lag():
    r = spillover.read(stepped(0.003, 13), stepped(0.10, 12), spread=0.005, at=AT)
    assert r["clear"] is False
    assert r["lag"] is None


def test_a_bar_that_jumps_and_comes_back_is_replaced():
    grid = spillover.bar_grid([date(2026, 12, 1)], set())
    logs = np.zeros(len(grid))
    logs[50] = -0.07
    assert spillover.without_prints(logs, grid)[50] == 0.0
    stays = np.zeros(len(grid))
    stays[50:] = -0.07
    assert spillover.without_prints(stays, grid)[50] == -0.07


def groups(lags: list[float | None], clear: int = 5) -> dict[str, dict[str, object]]:
    return {str(i): {"clear": clear, "median_lag": lag, "pass_through": 0.2} for i, lag in enumerate(lags)}


def test_readings_fixed_in_advance():
    assert spillover.reading(groups([0, 0, 5, 5, 0])) == "spreads at once"
    assert spillover.reading(groups([0, 5, 5, 10, 15])) == "spreads outward with delay"
    assert spillover.reading(groups([10, 0, 5, 0, 20])) == "mixed"
    assert spillover.reading(groups([0, 5, 10, 20, 30], clear=1)) == "no group reached"


def test_across_adds_up_pass_through_signed_by_nvdas_direction():
    events = [
        {"source": {"soon": 0.10}, "groups": {"g": {"soon": 0.02, "clear": True, "lag": 5}}},
        {"source": {"soon": -0.05}, "groups": {"g": {"soon": -0.01, "clear": False, "lag": None}}},
    ]
    out = spillover.across(events, "g", "groups")
    assert out == {"clear": 1, "pass_through": pytest.approx(0.2), "median_lag": 5.0}
