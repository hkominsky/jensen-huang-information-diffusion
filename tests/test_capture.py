"""The case study's bar capture: the day it keeps, store-once, which requests it makes, and how
a problem is reported."""

import logging
from itertools import pairwise

import pandas as pd

from huang_diffusion import capture
from huang_diffusion.settings import NY

NOW = pd.Timestamp("2026-12-12 14:00", tz="UTC")


def raw(times: list[str]) -> pd.DataFrame:
    idx = pd.DatetimeIndex(times, tz=NY)
    return pd.DataFrame({"Open": 10.0, "High": 10.5, "Low": 9.5, "Close": 10.2, "Volume": 100.0}, index=idx)


def fake_fetch(ticker: str, kind: str, start=None, end=None) -> pd.DataFrame:
    if ticker == "BAD":
        raise RuntimeError("no data")
    times = ["2026-12-10 10:00"] if kind == "1m" else ["2026-12-10 10:00", "2026-12-10 10:05"]
    return capture.normalize(raw(times))


def test_normalize_keeps_extended_hours_on_weekdays_only():
    times = ["2026-12-10 03:59", "2026-12-10 04:00", "2026-12-10 12:00", "2026-12-10 19:59", "2026-12-10 20:00"]
    df = capture.normalize(raw([*times, "2026-12-12 10:00"]))  # the 12th is a Saturday
    assert [t.strftime("%H:%M") for t in df.index.tz_convert(NY)] == ["04:00", "12:00", "19:59"]


def test_normalize_drops_bad_prices_and_says_so(caplog):
    frame = raw(["2026-12-10 10:00", "2026-12-10 10:01"])
    frame.iloc[1, frame.columns.get_loc("Low")] = 11.0  # low above the close
    with caplog.at_level(logging.INFO, logger=capture.log.name):
        kept = capture.normalize(frame, "AAA 1m")
    assert len(kept) == 1
    assert "AAA 1m: dropped 1 of 2 bars" in caplog.text
    assert "1 with an impossible price" in caplog.text
    assert caplog.records[-1].levelno == logging.WARNING  # half the download is far above the warning share


def test_normalize_is_quiet_when_nothing_is_dropped(caplog):
    with caplog.at_level(logging.INFO, logger=capture.log.name):
        capture.normalize(raw(["2026-12-10 10:00"]))
    assert caplog.records == []


def test_today_is_dropped_until_after_hours_ends():
    df = capture.normalize(raw(["2026-12-09 10:00", "2026-12-10 10:00"]))
    assert len(capture.drop_open_day(df, pd.Timestamp("2026-12-10 18:00", tz=NY))) == 1
    assert len(capture.drop_open_day(df, pd.Timestamp("2026-12-10 20:15", tz=NY))) == 2


def test_a_stored_bar_is_never_changed(tmp_path):
    with capture.connect(tmp_path / "x.sqlite") as con:
        first = capture.normalize(raw(["2026-12-10 10:00"]))
        assert capture.insert_bars(con, "1m", "AAA", first) == 1
        assert capture.insert_bars(con, "1m", "AAA", first.assign(close=99.0)) == 0
        assert con.execute("SELECT close FROM bars_1m_ext").fetchone()[0] == 10.2


def test_requests_reach_back_30_days_at_most_and_7_days_each():
    spans = capture.requests_1m(NOW, None)
    assert spans[0][0] > NOW - pd.Timedelta(days=30)
    assert spans[-1][1] == NOW
    assert all(end - start <= pd.Timedelta(days=7) for start, end in spans)
    assert all(a[1] == b[0] for a, b in pairwise(spans))


def test_requests_start_from_the_newest_stored_day():
    spans = capture.requests_1m(NOW, pd.Timestamp("2026-12-09 20:30", tz="UTC"))
    assert spans == [(pd.Timestamp("2026-12-09", tz="UTC"), NOW)]


def test_requests_after_a_long_gap_ask_only_for_what_is_still_served():
    spans = capture.requests_1m(NOW, pd.Timestamp("2026-10-01", tz="UTC"))
    assert spans[0][0] > NOW - pd.Timedelta(days=30)


def test_capture_stores_both_kinds_and_survives_a_failure(tmp_path):
    with capture.connect(tmp_path / "x.sqlite") as con:
        counts, failed = capture.capture(con, ["AAA", "BAD"], pause_s=0, fetcher=fake_fetch, now=NOW)
        assert counts == {"AAA": 3}
        assert failed == ["BAD"]


def test_capture_stores_nothing_twice(tmp_path):
    with capture.connect(tmp_path / "x.sqlite") as con:
        capture.capture(con, ["AAA"], pause_s=0, fetcher=fake_fetch, now=NOW)
        assert capture.capture(con, ["AAA"], pause_s=0, fetcher=fake_fetch, now=NOW) == ({"AAA": 0}, [])


def test_a_clean_run_has_no_problems(tmp_path):
    with capture.connect(tmp_path / "x.sqlite") as con:
        capture.insert_bars(con, "1m", capture.TICKERS[0], capture.normalize(raw(["2026-12-10 10:00"])))
        assert capture.problems(con, [], NOW) == []


def test_a_failed_ticker_is_a_problem(tmp_path):
    with capture.connect(tmp_path / "x.sqlite") as con:
        capture.insert_bars(con, "1m", capture.TICKERS[0], capture.normalize(raw(["2026-12-10 10:00"])))
        assert capture.problems(con, ["SPY"], NOW) == ["1 tickers failed: SPY."]


def test_an_old_newest_bar_is_a_problem(tmp_path):
    with capture.connect(tmp_path / "x.sqlite") as con:
        capture.insert_bars(con, "1m", capture.TICKERS[0], capture.normalize(raw(["2026-11-20 10:00"])))
        (problem,) = capture.problems(con, [], NOW)
        assert "minute bar is 22.0 days old" in problem


def test_an_empty_store_is_a_problem(tmp_path):
    with capture.connect(tmp_path / "x.sqlite") as con:
        assert capture.problems(con, [], NOW) == [f"No {capture.TICKERS[0]} minute bars are stored."]


def test_main_exits_nonzero_when_a_ticker_fails(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(capture, "DB_PATH", tmp_path / "x.sqlite")
    monkeypatch.setattr(capture, "TICKERS", ["BAD"])
    monkeypatch.setattr(capture, "fetch", fake_fetch)
    monkeypatch.setattr(capture.clock, "sleep", lambda _: None)
    assert capture.main() == 1
    assert "PROBLEM: 1 tickers failed: BAD." in capsys.readouterr().out
