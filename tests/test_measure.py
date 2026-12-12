"""The measurement on synthetic bars: it must find a planted reaction and must not find one in noise."""

from datetime import date

import numpy as np
import pandas as pd
import pytest

from idm import measure

NY = "America/New_York"
DAYS = pd.bdate_range("2026-03-02", periods=60).date
START, END, HOLDBACK = DAYS[0], DAYS[-1], DAYS[45]
N_STOCKS, FILINGS_EACH = 60, 5


def make_filings(seed: int = 1) -> pd.DataFrame:
    """Five 8-Ks per stock, on days at least four apart, between 10:35 and 13:25 New York time."""
    rng = np.random.default_rng(seed)
    rows = []
    for s in range(N_STOCKS):
        for k, d in enumerate(rng.choice(np.arange(2 + s % 4, 58, 4), FILINGS_EACH, replace=False)):
            secs = int(rng.integers(10 * 3600 + 35 * 60, 13 * 3600 + 25 * 60))
            t0 = pd.Timestamp(DAYS[d], tz=NY) + pd.Timedelta(seconds=secs)
            rows.append({"accession": f"{s:03d}-{k}", "ticker": f"S{s:03d}", "form": "8-K", "t0": t0.tz_convert("UTC"),
                         "items": "8.01,9.01", "has_press_release": bool(k % 2)})
    return pd.DataFrame(rows)


def make_bars(filings: pd.DataFrame, effect, seed: int = 2) -> dict[str, pd.DataFrame]:
    """Noise bars for every stock and SPY. ``effect(day_idx, bar0)`` returns, per filing, a list of
    (day_idx, bar, multiplier) applied to that stock's return and volume."""
    rng = np.random.default_rng(seed)
    index = pd.DatetimeIndex([pd.Timestamp(d, tz=NY) + pd.Timedelta(minutes=570 + 5 * b) for d in DAYS
                              for b in range(78)]).tz_convert("UTC")
    day_of = {d: i for i, d in enumerate(DAYS)}

    def frame(ret: np.ndarray, vol: np.ndarray) -> pd.DataFrame:
        close = 100 * np.exp(np.cumsum(ret.ravel()))
        open_ = np.concatenate([[100.0], close[:-1]])
        return pd.DataFrame({"open": open_, "high": np.maximum(open_, close), "low": np.minimum(open_, close),
                             "close": close, "volume": vol.ravel()}, index=index)

    bars = {"SPY": frame(rng.normal(0, 0.0003, (60, 78)), rng.lognormal(12, 0.3, (60, 78)))}
    for s in range(N_STOCKS):
        ticker = f"S{s:03d}"
        ret, vol = rng.normal(0, 0.001, (60, 78)), rng.lognormal(10 + s / 20, 0.3, (60, 78))
        for f in filings[filings["ticker"] == ticker].itertuples():
            day = day_of[f.t0.tz_convert(NY).date()]
            # the bar the filing landed in, found from the bar timestamps and not from the code's formula
            bar0 = int(index[day * 78:(day + 1) * 78].searchsorted(f.t0, side="right")) - 1
            for d, b, mult in effect(day, bar0):
                if 0 <= b < 78:
                    ret[d, b] *= mult
                    vol[d, b] *= mult
        bars[ticker] = frame(ret, vol)
    return bars


def run(effect, sample="explore", seed=2):
    filings = make_filings()
    marks = measure.Marks(n_boot=100)
    return measure.analyse(filings, make_bars(filings, effect, seed), sample, START, END, HOLDBACK, marks)


def jump(d, bar0):
    return [(d, bar0, 8.0), (d, bar0 + 1, 3.0)]


def busy_day(d, _bar0):
    return [(d, b, 3.0) for b in range(78)]


def slow(d, bar0):
    return [(d, bar0 + j, 2.5) for j in range(24)]


def nothing(_d, _bar0):
    return []


def inside_filing_bar(d, bar0):
    return [(d, bar0, 10.0)]


def just_before(d, bar0):
    return [(d, bar0 - j, 6.0) for j in (1, 2, 3)]


def test_a_reaction_inside_the_bar_the_filing_landed_in_counts_as_after():
    m = run(inside_filing_bar)["measures"]["abs_return"]
    assert m["verdict"] == "pass", m["marks"]
    assert m["marks"]["fast"]["curve_half_life_min"] == 5


def test_a_move_in_the_bars_before_the_filing_is_not_a_reaction():
    m = run(just_before)["measures"]["abs_return"]
    assert not m["marks"]["active"]["passed"]
    assert m["marks"]["follows_filing"]["mean_difference"] < 0 and not m["marks"]["follows_filing"]["passed"]


@pytest.mark.parametrize("sample", ["explore", "holdback"])
def test_a_planted_jump_passes(sample):
    result = run(jump, sample)
    for name in measure.MEASURES:
        m = result["measures"][name]
        assert m["verdict"] == "pass", (name, m["marks"])
        assert m["marks"]["fast"]["curve_half_life_min"] <= 10


def test_pure_noise_fails_the_first_mark():
    for seed in (2, 3, 4):
        m = run(nothing, seed=seed)["measures"]["abs_return"]
        assert m["verdict"] == "fail: no measurable reaction"
        assert 0.9 < m["marks"]["active"]["ratio_to_placebo"] < 1.1


def test_busy_days_fail_the_second_mark():
    m = run(busy_day)["measures"]["abs_return"]
    assert m["marks"]["active"]["passed"]
    assert m["verdict"] == "fail: the news was public before the filing"


def test_a_drawn_out_reaction_fails_the_third_mark():
    m = run(slow)["measures"]["abs_return"]
    assert m["marks"]["active"]["passed"] and m["marks"]["follows_filing"]["passed"]
    assert m["verdict"] == "fail: slow reaction"
    assert m["marks"]["fast"]["curve_half_life_min"] >= 50


def test_too_few_events_is_not_a_verdict_on_the_hypothesis():
    filings = make_filings()
    few = filings[filings["ticker"] < "S010"]
    result = measure.analyse(few, make_bars(filings, jump), "explore", START, END, HOLDBACK, measure.Marks(n_boot=50))
    assert result["measures"]["abs_return"]["verdict"] == "too few events"


def test_the_explored_result_does_not_read_hold_back_reactions():
    filings = make_filings()
    marks = measure.Marks(n_boot=50)
    late = filings[pd.DatetimeIndex(filings["t0"]).tz_convert(NY).date >= HOLDBACK]
    assert len(late) > 20

    def only_explored(effect):
        def f(d, bar0):
            return effect(d, bar0) if DAYS[d] < HOLDBACK else []
        return f

    a = measure.analyse(filings, make_bars(filings, jump), "explore", START, END, HOLDBACK, marks)
    b = measure.analyse(filings, make_bars(filings, only_explored(jump)), "explore", START, END, HOLDBACK, marks)
    pd.testing.assert_frame_equal(a["events"], b["events"])


def test_selection_statuses():
    t = lambda s: pd.Timestamp(s, tz=NY).tz_convert("UTC")
    day = str(DAYS[10])
    filings = pd.DataFrame([
        {"accession": "a", "form": "8-K", "t0": t(f"{day} 10:00:01"), "items": "2.02,9.01"},
        {"accession": "b", "form": "8-K", "t0": t(f"{day} 11:30:00"), "items": "8.01"},  # within 2 hours of a
        {"accession": "c", "form": "8-K", "t0": t(f"{day} 12:00:02"), "items": "7.01"},  # 2 hours after a
        {"accession": "d", "form": "8-K/A", "t0": t(f"{day} 14:30:00"), "items": "2.02"},
        {"accession": "e", "form": "8-K", "t0": t(f"{day} 14:40:00"), "items": "5.07,9.01"},
        {"accession": "f", "form": "8-K", "t0": t(f"{day} 15:30:01"), "items": "8.01"},
        {"accession": "g", "form": "8-K", "t0": t(f"{day} 09:29:59"), "items": "8.01"},
        {"accession": "h", "form": "8-K", "t0": t(f"{day} 15:30:00"), "items": "1.01"},
    ]).assign(ticker="S000", has_press_release=False)
    ev = measure.locate(filings, list(DAYS), np.ones(60, dtype=bool))
    out = measure.select_events(ev).set_index("accession")
    assert out["status"].to_dict() == {"a": "included", "b": "overlap", "c": "included", "d": "amendment",
                                       "e": "routine_items", "f": "outside_hours", "g": "outside_hours", "h": "included"}
    assert out.loc["a", "bar0"] == 6  # 10:00:01 falls in the 10:00 bar, which is bar 0
    assert out.loc["h", "bar0"] == 72


def test_events_on_short_sessions_are_outside_hours():
    full = np.ones(60, dtype=bool)
    full[10] = False
    filings = pd.DataFrame([{"accession": "a", "ticker": "S000", "form": "8-K", "items": "8.01", "has_press_release": False,
                             "t0": pd.Timestamp(f"{DAYS[10]} 10:00", tz=NY).tz_convert("UTC")}])
    out = measure.select_events(measure.locate(filings, list(DAYS), full))
    assert out["status"].item() == "outside_hours"


def test_blocked_days_cover_the_day_before_and_after():
    t0 = [pd.Timestamp(f"{DAYS[10]} 18:00", tz=NY), pd.Timestamp("2026-03-07 12:00", tz=NY)]  # a weekday evening, a Saturday
    filings = pd.DataFrame({"ticker": ["S000", "S001"], "t0": [x.tz_convert("UTC") for x in t0]})
    blocked = measure.blocked_days(filings, list(DAYS))
    assert list(np.flatnonzero(blocked["S000"])) == [9, 10, 11]
    assert [DAYS[i] for i in np.flatnonzero(blocked["S001"])] == [date(2026, 3, 6), date(2026, 3, 9)]


def test_filings_outside_the_calendar_block_only_the_day_next_to_them():
    assert DAYS[0] == date(2026, 3, 2) and DAYS[-1] == date(2026, 5, 22)  # a Monday and a Friday
    outside = {"fri": "2026-02-27", "thu": "2026-02-26", "sun": "2026-03-01",  # before the first day
               "sat": "2026-05-23", "mon": "2026-05-25", "tue": "2026-05-26"}  # after the last day
    filings = pd.DataFrame({"ticker": list(outside),
                            "t0": [pd.Timestamp(f"{d} 12:00", tz=NY).tz_convert("UTC") for d in outside.values()]})
    hit = {t: list(np.flatnonzero(m)) for t, m in measure.blocked_days(filings, list(DAYS)).items()}
    assert hit == {"fri": [0], "thu": [], "sun": [0], "sat": [59], "mon": [59], "tue": []}


def test_leave_one_out_ratio_and_half_life():
    out = measure.leave_one_out_ratio(np.array([1.0, np.nan, 2.0, 3.0]))
    assert np.allclose(out[[0, 2, 3]], [1 / 2.5, 2 / 2.0, 3 / 1.5]) and np.isnan(out[1])
    assert measure.half_life(np.array([3.0, 1.0, 1.0, 1.0])) == 5.0
    assert measure.half_life(np.array([1.0, 1.0, 2.0, 2.0])) == 15.0
    assert np.isnan(measure.half_life(np.ones(4)))


def test_clustered_test_matches_a_hand_calculation():
    values = np.array([1.0, 2.0, 3.0, 6.0])
    out = measure.clustered_test(values, np.array(["a", "a", "b", "b"]))
    # deviations from the mean 3: (-2, -1) and (0, 3); cluster sums -3 and 3; se = sqrt(2 * 18) / 4
    assert out["mean"] == 3.0 and out["se"] == pytest.approx(1.5) and out["t"] == pytest.approx(2.0)


def test_item_groups():
    assert measure.item_group("2.02,7.01,9.01") == "results"
    assert measure.item_group("5.02,8.01") == "people"
    assert measure.item_group("2.03") == "other"
    assert measure.is_routine("5.07, 9.01") and measure.is_routine("") and not measure.is_routine("9.01,8.01")
