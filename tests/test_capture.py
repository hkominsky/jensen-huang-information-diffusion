"""The case study's bar capture: the day it keeps, store-once, and which requests it makes."""

from itertools import pairwise

import pandas as pd

from event_reaction import capture


def raw(times, tz="America/New_York"):
    idx = pd.DatetimeIndex(times, tz=tz)
    return pd.DataFrame({"Open": 10.0, "High": 10.5, "Low": 9.5, "Close": 10.2, "Volume": 100.0}, index=idx)


def test_normalize_keeps_extended_hours_on_weekdays_only():
    df = capture.normalize(raw(["2026-12-10 03:59", "2026-12-10 04:00", "2026-12-10 12:00", "2026-12-10 19:59",
                                "2026-12-10 20:00", "2026-12-12 10:00"]))  # the 12th is a Saturday
    assert [t.strftime("%H:%M") for t in df.index.tz_convert("America/New_York")] == ["04:00", "12:00", "19:59"]


def test_normalize_drops_bad_prices():
    frame = raw(["2026-12-10 10:00", "2026-12-10 10:01"])
    frame.iloc[1, frame.columns.get_loc("Low")] = 11.0  # low above the close
    assert len(capture.normalize(frame)) == 1


def test_today_is_dropped_until_after_hours_ends():
    df = capture.normalize(raw(["2026-12-09 10:00", "2026-12-10 10:00"]))
    assert len(capture.drop_open_day(df, pd.Timestamp("2026-12-10 18:00", tz="America/New_York"))) == 1
    assert len(capture.drop_open_day(df, pd.Timestamp("2026-12-10 20:15", tz="America/New_York"))) == 2


def test_a_stored_bar_is_never_changed(tmp_path):
    with capture.connect(tmp_path / "x.sqlite") as con:
        first = capture.normalize(raw(["2026-12-10 10:00"]))
        assert capture.insert_bars(con, "1m", "AAA", first) == 1
        assert capture.insert_bars(con, "1m", "AAA", first.assign(close=99.0)) == 0
        assert con.execute("SELECT close FROM bars_1m_ext").fetchone()[0] == 10.2


def test_requests_reach_back_30_days_at_most_and_7_days_each():
    now = pd.Timestamp("2026-12-12 14:00", tz="UTC")
    spans = capture.requests_1m(now, None)
    assert spans[0][0] > now - pd.Timedelta(days=30) and spans[-1][1] == now
    assert all(end - start <= pd.Timedelta(days=7) for start, end in spans)
    assert all(a[1] == b[0] for a, b in pairwise(spans))


def test_requests_start_from_the_newest_stored_day():
    now = pd.Timestamp("2026-12-12 14:00", tz="UTC")
    spans = capture.requests_1m(now, pd.Timestamp("2026-12-09 20:30", tz="UTC"))
    assert spans == [(pd.Timestamp("2026-12-09", tz="UTC"), now)]
    old = capture.requests_1m(now, pd.Timestamp("2026-10-01", tz="UTC"))  # a long gap: only what is still served
    assert old[0][0] > now - pd.Timedelta(days=30)


def test_capture_stores_both_kinds_and_survives_a_failure(tmp_path):
    def fake(ticker, kind, start=None, end=None):
        if ticker == "BAD":
            raise RuntimeError("no data")
        return capture.normalize(raw(["2026-12-10 10:00"] if kind == "1m" else ["2026-12-10 10:00", "2026-12-10 10:05"]))

    with capture.connect(tmp_path / "x.sqlite") as con:
        now = pd.Timestamp("2026-12-12 14:00", tz="UTC")
        counts = capture.capture(con, ["AAA", "BAD"], pause_s=0, fetcher=fake, now=now)
        assert counts == {"AAA": 3, "BAD": -1}
        assert capture.capture(con, ["AAA"], pause_s=0, fetcher=fake, now=now) == {"AAA": 0}
