"""Each pass mark and each rule detail pinned on small hand-built inputs, so that a wrong
definition fails a test and does not just shift a number."""

import json
from datetime import date

import numpy as np
import pandas as pd
import pytest
from test_measure import DAYS, END, HOLDBACK, NY, START, jump, make_bars, make_filings

from idm import edgar, measure, store, study

PRE, WIN = measure.PRE_BARS, measure.WINDOW_BARS


def events(n_days=40, per_day=5, level=1.6, placebo=1.2, before=1.0, tail=None, day_swing=0.0, low_level=None):
    """Paths with a flat ``before``, ``level`` over [0, +30) and ``tail`` after, against a flat placebo."""
    n = n_days * per_day
    day = np.repeat(np.arange(n_days), per_day)
    half = np.where(np.arange(n) % 2 == 0, "high", "low")
    paths = np.full((n, PRE + measure.POST_BARS), placebo if tail is None else tail, dtype=float)
    paths[:, :PRE] = before
    paths[:, PRE:PRE + WIN] = level
    if low_level is not None:
        paths[half == "low", PRE:PRE + WIN] = low_level
    paths[:, PRE:PRE + WIN] += (day_swing * np.where(day % 2 == 0, 1.0, -1.0))[:, None]
    paths[:, :PRE + WIN] += np.random.default_rng(0).normal(0, 0.02, (n, PRE + WIN))  # so that a t statistic exists
    placebos = np.full_like(paths, placebo)
    stats = pd.DataFrame({"accession": [f"e{i}" for i in range(n)], "day": [DAYS[d % 60] if n_days <= 60 else d for d in day],
                          "half": half, "post30": paths[:, PRE:PRE + WIN].mean(axis=1), "placebo_post30": placebo,
                          "pre30": paths[:, PRE - WIN:PRE].mean(axis=1), "placebo_pre30": placebo, "full_post": True})
    return stats, paths, placebos


def verdict(sample="explore", **kwargs):
    return measure.summarise(*events(**kwargs), sample, measure.Marks(n_boot=20))


def test_thresholds_are_the_record_numbers():
    m = measure.Marks()
    assert (m.min_ratio, m.min_t, m.max_half_life_min) == (1.15, 2.0, 30.0)
    assert m.min_sample == {"explore": (150, 30), "holdback": (50, 12), "extension": (100, 30)}
    assert (measure.PRE_BARS, measure.POST_BARS, measure.WINDOW_BARS, measure.MIN_POOL, measure.OVERLAP_MIN) == (12, 24, 6, 10, 120)
    assert measure.ROUTINE_ITEMS == {"3.03", "5.03", "5.07", "9.01"}


def test_a_clean_reaction_passes_every_mark():
    out = verdict()
    assert out["verdict"] == "pass" and out["marks"]["fast"]["curve_half_life_min"] == 15


def test_mark_1_is_measured_against_the_placebo_not_against_1():
    out = verdict(level=1.3, placebo=1.25)  # 30% above the median, 4% above what ordinary days show
    assert out["verdict"] == "fail: no measurable reaction"
    assert out["marks"]["active"]["ratio_to_placebo"] == pytest.approx(1.04, abs=0.005)


def test_mark_1_needs_the_t_statistic_on_event_minus_placebo():
    out = verdict(level=1.5, placebo=1.25, day_swing=1.0)  # 20% above placebo, but days disagree wildly
    mark = out["marks"]["active"]
    assert mark["ratio_to_placebo"] >= 1.15 and 1.0 < mark["t"] < 2.0 and not mark["passed"]


def test_mark_1_ratio_threshold_is_115():
    assert verdict(level=1.2 * 1.16)["marks"]["active"]["passed"]
    assert not verdict(level=1.2 * 1.14)["marks"]["active"]["passed"]


def test_mark_2_compares_with_the_30_minutes_before():
    out = verdict(before=1.6)
    assert out["marks"]["active"]["passed"] and out["verdict"] == "fail: the news was public before the filing"


def test_mark_3_half_life_is_measured_on_the_excess_over_placebo():
    # ordinary bars sit at the placebo (1.3), well above 1: against 1.0 the two-hour tail would dominate
    stats, paths, placebos = events(level=1.3, placebo=1.3, tail=1.3)
    paths[:, PRE] = 3.1
    stats["post30"] = paths[:, PRE:PRE + WIN].mean(axis=1)
    out = measure.summarise(stats, paths, placebos, "explore", measure.Marks(n_boot=20))
    assert out["marks"]["fast"]["curve_half_life_min"] == 5 and out["verdict"] == "pass"
    slow = verdict(level=1.6, tail=1.6)
    assert slow["marks"]["fast"]["curve_half_life_min"] >= 55 and slow["verdict"] == "fail: slow reaction"


def test_mark_3_uses_only_events_with_the_full_two_hours():
    stats, paths, placebos = events()
    late = np.arange(len(stats)) % 4 == 0
    stats.loc[late, "full_post"] = False
    paths[late, PRE + WIN:] = 50.0  # nonsense where the session had ended
    out = measure.summarise(stats, paths, placebos, "explore", measure.Marks(n_boot=20))
    assert out["marks"]["fast"]["n"] == int((~late).sum()) and out["marks"]["fast"]["curve_half_life_min"] == 15


def test_mark_4_needs_both_halves_of_the_universe():
    out = verdict(level=2.6, low_level=1.0)
    assert all(out["marks"][m]["passed"] for m in ("active", "follows_filing", "fast"))
    assert out["verdict"] == "fail: not broad"


def test_mark_5_counts_events_and_days():
    assert verdict(n_days=10, per_day=30)["verdict"] == "too few events"  # 300 events on 10 days
    assert verdict(n_days=40, per_day=3)["verdict"] == "too few events"  # 120 events on 40 days
    assert verdict("holdback", n_days=12, per_day=5)["verdict"] == "pass"
    assert verdict("holdback", n_days=11, per_day=5)["verdict"] == "too few events"
    assert verdict("extension", n_days=30, per_day=3)["verdict"] == "too few events"


def test_standard_errors_are_clustered_by_trading_day():
    stats, paths, placebos = events(level=1.5, placebo=1.25, day_swing=1.0)
    out = measure.summarise(stats, paths, placebos, "explore", measure.Marks(n_boot=20))
    diff = (stats["post30"] - stats["placebo_post30"]).to_numpy()
    by_day = measure.clustered_test(diff, stats["day"].astype(str).to_numpy())["t"]
    by_event = measure.clustered_test(diff, stats["accession"].to_numpy())["t"]
    assert out["marks"]["active"]["t"] == pytest.approx(by_day) and by_event > 2 * by_day


def tiny_bars(closes: np.ndarray, first_open: float, volume: float = 100.0, days=DAYS) -> pd.DataFrame:
    """Full sessions with the given closes (days x 78); each bar opens at the previous close of its day."""
    index = pd.DatetimeIndex([pd.Timestamp(d, tz=NY) + pd.Timedelta(minutes=570 + 5 * b) for d in days[:len(closes)]
                              for b in range(78)]).tz_convert("UTC")
    opens = np.column_stack([np.full(len(closes), first_open), closes[:, :-1]])
    return pd.DataFrame({"open": opens.ravel(), "close": closes.ravel(), "volume": volume}, index=index)


def test_returns_are_net_of_spy_and_ignore_the_overnight_gap():
    rng = np.random.default_rng(0)
    spy = 100 * np.exp(np.cumsum(rng.normal(0, 0.001, (2, 78)), axis=1))
    stock = spy * 3.0  # the same return in every bar
    stock[1] *= 1.10  # and a 10% gap up overnight
    bars = {"SPY": tiny_bars(spy, 100.0), "AAA": tiny_bars(stock, 300.0)}
    bars["AAA"].iloc[78, bars["AAA"].columns.get_loc("open")] = 330.0
    panel = measure.build_panel(bars)
    assert np.abs(panel.values["abs_return"]["AAA"]).max() < 1e-12
    alone = measure.bar_frame(bars["AAA"])
    assert np.abs(alone["ret"]).max() < 0.02 and alone["ret"].abs().sum() > 0.01


def test_a_zero_volume_bar_is_missing_volume_but_keeps_its_price():
    bars = tiny_bars(np.full((1, 78), 50.0), 50.0)
    bars.iloc[5, bars.columns.get_loc("volume")] = 0.0
    frame = measure.bar_frame(bars)
    assert np.isnan(frame["volume"].iloc[5]) and frame["volume"].notna().sum() == 77 and frame["ret"].notna().all()


def one_stock_norms(values: np.ndarray, pool_days: np.ndarray) -> measure.Norms:
    n = len(values)
    matrix = np.repeat(values[:, None], 78, axis=1).astype(float)
    panel = measure.Panel(days=list(DAYS[:n]), values={"abs_return": {"AAA": matrix}, "volume": {"AAA": matrix}},
                          full_day=np.ones(n, dtype=bool), dollars={"AAA": np.ones(n)})
    return measure.normalise(panel, {"AAA": np.repeat(pool_days[:, None], 78, axis=1)})


def test_the_placebo_is_out_of_sample():
    values = np.array([1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0, 50.0, 99.0])
    pool = np.array([True] * 11 + [False])  # the last day is an event day
    norms = one_stock_norms(values, pool)
    pooled = values[:11]
    by_hand = np.mean([v / np.median(np.delete(pooled, i)) for i, v in enumerate(pooled)])
    in_sample = np.mean(pooled / np.median(pooled))
    assert norms.placebo["abs_return"]["AAA"][0] == pytest.approx(by_hand) and abs(by_hand - in_sample) > 0.05
    assert norms.ratio["abs_return"]["AAA"][11, 0] == pytest.approx(99.0 / np.median(pooled))  # event over pool median


def test_a_bar_needs_ten_pool_values():
    values = np.arange(1.0, 13.0)
    assert np.isnan(one_stock_norms(values, np.array([True] * 9 + [False] * 3)).ratio["abs_return"]["AAA"]).all()
    assert not np.isnan(one_stock_norms(values, np.array([True] * 10 + [False] * 2)).ratio["abs_return"]["AAA"]).any()


def test_windows_are_the_six_bars_from_the_filing_bar_and_the_six_before():
    by_bar = np.repeat(np.arange(78.0)[None, :], 3, axis=0)  # every bar's ratio is its own index
    norms = measure.Norms(ratio={"abs_return": {"AAA": by_bar}}, placebo={"abs_return": {"AAA": np.ones(78)}},
                          pool={}, full_day=np.ones(3, dtype=bool))
    ev = pd.DataFrame({"accession": ["a", "b", "c"], "ticker": "AAA", "day_idx": 1, "bar0": [30, 2, 60]})
    stats, paths, _ = measure.measure_events(ev, norms, "abs_return")
    a, b, c = stats.to_dict("records")
    assert (a["post30"], a["pre30"], a["full_post"]) == (32.5, 26.5, True)  # bars 30..35 and 24..29
    assert list(paths[0][[0, PRE, -1]]) == [18.0, 30.0, 53.0]
    assert (b["post30"], b["pre30"]) == (4.5, 0.5)  # only bars 0 and 1 exist before a 09:40 filing
    assert c["full_post"] is False and c["post30"] == 62.5  # the session ends before two hours are up


def test_liquidity_halves_ignore_event_days():
    n = 12
    quiet = np.array([True] * 10 + [False] * 2)
    panel = measure.Panel(days=list(DAYS[:n]), values={}, full_day=np.ones(n, dtype=bool),
                          dollars={"BIG": np.full(n, 10.0), "MID": np.full(n, 5.0), "SMALL": np.full(n, 1.0)})
    pool = {t: np.repeat(quiet[:, None], 78, axis=1) for t in panel.dollars}
    before = measure.liquidity_halves(panel, pool)
    panel.dollars["SMALL"][10:] = 1e6  # huge volume, but only on its event days
    assert measure.liquidity_halves(panel, pool) == before == {"BIG": "high", "MID": "low", "SMALL": "low"}


@pytest.fixture
def study_db(tmp_path, monkeypatch):
    """A database holding the synthetic window, with the study dates moved onto it."""
    filings = make_filings()
    bars = make_bars(filings, jump)
    for name, value in (("WINDOW_START", START), ("WINDOW_END", END), ("HOLDBACK_START", HOLDBACK),
                        ("FILINGS_START", date(2026, 2, 1))):
        monkeypatch.setattr(study, name, value)
    with store.connect(tmp_path / "t.sqlite") as con:
        con.executescript(edgar.SCHEMA)
        for ticker, frame in bars.items():
            con.execute("INSERT INTO universe VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (ticker, ticker, ticker, None, "1", "benchmark" if ticker == "SPY" else "member", "2026-05-22"))
            store.insert_bars(con, ticker, frame)
        con.executemany(
            "INSERT INTO filings VALUES (?, ?, '1', ?, ?, NULL, ?, NULL, ?, ?, '2026-05-23')",
            [(f.accession, f.ticker, f.form, f.t0.isoformat(timespec="seconds"), f.items,
              f.t0.tz_convert(NY).strftime("%Y%m%d%H%M%S"), "8-K,EX-99.1" if f.has_press_release else "8-K")
             for f in filings.itertuples()])
        con.execute("INSERT INTO universe VALUES ('NOBARS', 'NOBARS', 'x', NULL, '2', 'member', '2026-05-22')")
        con.execute("INSERT INTO filings VALUES ('z', 'NOBARS', '2', '8-K', ?, NULL, '8.01', NULL, NULL, NULL, '2026-05-23')",
                    (pd.Timestamp(f"{DAYS[5]} 11:00", tz=NY).tz_convert("UTC").isoformat(timespec="seconds"),))
        yield con, tmp_path / "results"


def test_every_sample_runs_once_end_to_end(study_db):
    con, results = study_db
    day = date(2026, 6, 1)
    counts = study.count_events(con)
    first = study.run(con, "explore", day, results)
    assert first["measures"]["abs_return"]["verdict"] == "pass"
    # the count made before any price was read is the count the run measured; a stock without bars is in neither
    assert counts.loc["explore", "included"] == first["measures"]["abs_return"]["n_events"]
    assert first["splits"]["press_release"].keys() == {"with_99.1", "without_99.1"}
    with pytest.raises(RuntimeError, match="already been used"):
        study.run(con, "explore", day, results)
    held = study.run(con, "holdback", day, results)
    assert held["measures"]["abs_return"]["verdict"] == "pass"
    assert pd.read_csv(results / "holdback_events.csv")["day"].min() >= str(HOLDBACK)
    assert pd.read_csv(results / "explore_events.csv")["day"].max() < str(HOLDBACK)
    with pytest.raises(RuntimeError, match="already been used"):
        study.run(con, "holdback", day, results)
    assert json.loads((results / "holdback.json").read_text())["code_hash"] == study.code_hash()


def test_the_hold_back_refuses_changed_data_and_locks_before_it_reads_prices(study_db, monkeypatch):
    con, results = study_db
    day = date(2026, 6, 1)
    study.run(con, "explore", day, results)
    con.execute("INSERT INTO filings VALUES ('late', 'S000', '1', '8-K', ?, NULL, '8.01', NULL, NULL, '8-K', '2026-06-01')",
                (pd.Timestamp(f"{DAYS[50]} 11:00", tz=NY).tz_convert("UTC").isoformat(timespec="seconds"),))
    with pytest.raises(RuntimeError, match="have changed"):
        study.run(con, "holdback", day, results)
    con.execute("DELETE FROM filings WHERE accession = 'late'")

    def crash(*_args, **_kwargs):
        raise OSError("disk full")
    monkeypatch.setattr(measure, "analyse", crash)
    with pytest.raises(OSError, match="disk full"):
        study.run(con, "holdback", day, results)
    monkeypatch.undo()
    with pytest.raises(RuntimeError, match="already been used"):
        study.check_allowed(con, "holdback", day, results)


def test_the_extension_needs_its_data_to_be_complete(study_db):
    con, results = study_db
    study.run(con, "explore", date(2026, 6, 1), results)
    with pytest.raises(RuntimeError, match="bars stop at"):
        study.check_allowed(con, "extension", date(2027, 2, 13), results)
