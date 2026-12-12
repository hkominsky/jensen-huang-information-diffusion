"""The second study's bar capture: the day it keeps, store-once, and which 1-minute requests it makes."""

from datetime import date

import pandas as pd

from idm2 import capture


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
        again = first.assign(close=99.0)
        assert capture.insert_bars(con, "1m", "AAA", again) == 0
        assert con.execute("SELECT close FROM bars_1m_ext").fetchone()[0] == 10.2
        assert con.execute("SELECT COUNT(*) FROM bars_5m_ext").fetchone()[0] == 0


def test_plan_asks_for_days_around_a_filing_and_stops_at_today():
    today = date(2026, 12, 12)
    plan = capture.plan_1m([("a1", "AAA", date(2026, 12, 10)), ("a2", "BBB", date(2026, 12, 1))], {}, today)
    assert plan == [("a1", "AAA", date(2026, 12, 7), date(2026, 12, 12)),
                    ("a2", "BBB", date(2026, 11, 28), date(2026, 12, 5))]
    assert all((hi - lo).days < 8 for _, _, lo, hi in plan)


def test_plan_skips_what_yahoo_no_longer_serves_and_what_is_covered():
    today = date(2026, 12, 12)
    filings = [("old", "AAA", date(2026, 11, 1)), ("edge", "BBB", date(2026, 11, 14)), ("done", "CCC", date(2026, 12, 1)),
               ("part", "DDD", date(2026, 12, 10))]
    covered = {("done", "CCC"): date(2026, 12, 5), ("part", "DDD"): date(2026, 12, 11)}
    plan = capture.plan_1m(filings, covered, today)
    assert [p[0] for p in plan] == ["edge", "part"]
    assert plan[0][2] == date(2026, 11, 13)  # cut to the oldest day still served


def test_capture_1m_stores_and_records_cover(tmp_path):
    import sqlite3

    first = sqlite3.connect(tmp_path / "first.sqlite")
    first.executescript("""
        CREATE TABLE universe (ticker TEXT, yahoo TEXT, role TEXT);
        CREATE TABLE filings (accession TEXT, ticker TEXT, accepted_utc TEXT);
        INSERT INTO universe VALUES ('SPY', 'SPY', 'benchmark'), ('AAA', 'AAA', 'member');
        INSERT INTO filings VALUES ('a1', 'AAA', '2026-12-10T21:05:00+00:00');
    """)
    calls = []

    def fake(yahoo, kind, start=None, end=None):
        calls.append((yahoo, start, end))
        return capture.normalize(raw([f"{end} 10:00"]))

    today = date(2026, 12, 11)  # a Friday
    with capture.connect(tmp_path / "second.sqlite") as con:
        counts = capture.capture_1m(con, first, today, pause_s=0, fetcher=fake)
        assert counts["AAA"] == 1 and counts["SPY"] >= 1
        assert ("AAA", date(2026, 12, 7), date(2026, 12, 11)) in calls
        assert con.execute("SELECT covered_to FROM filing_cover").fetchone()[0] == "2026-12-11"
        calls.clear()
        capture.capture_1m(con, first, today, pause_s=0, fetcher=fake)
        assert not [c for c in calls if c[0] == "AAA"]  # reached its last day already
