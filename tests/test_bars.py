import io

import numpy as np
import pandas as pd
import pytest

from idm import bars, store, universe


def raw_frame(start: str, n: int, price: float = 100.0) -> pd.DataFrame:
    idx = pd.date_range(start, periods=n, freq="5min", tz="America/New_York")
    return pd.DataFrame({"Open": price, "High": price + 1, "Low": price - 1, "Close": price, "Volume": 1000.0}, index=idx)


@pytest.fixture
def con(tmp_path):
    with store.connect(tmp_path / "t.sqlite") as c:
        yield c


def seed(con, tickers=("AAA",)):
    members = pd.DataFrame({"ticker": list(tickers), "name": "x", "cusip": "000000001"})
    universe.store_universe(con, members, pd.Timestamp("2026-12-11").date())


def test_normalize_keeps_only_the_regular_session():
    raw = raw_frame("2026-12-10 09:00", 100)  # 09:00 .. 17:15
    out = bars.normalize(raw)
    local = out.index.tz_convert("America/New_York")
    assert len(out) == 78
    assert str(local[0].time()) == "09:30:00" and str(local[-1].time()) == "15:55:00"
    assert str(out.index.tz) == "UTC"


def test_normalize_drops_impossible_bars():
    raw = raw_frame("2026-12-10 09:30", 3)
    raw.iloc[1, raw.columns.get_loc("High")] = 50.0  # high below the close
    raw.iloc[2, raw.columns.get_loc("Close")] = np.nan
    assert len(bars.normalize(raw)) == 1


def test_open_session_is_dropped_until_after_the_close():
    df = bars.normalize(pd.concat([raw_frame("2026-12-09 09:30", 78), raw_frame("2026-12-10 09:30", 40)]))
    during = bars.drop_open_session(df, pd.Timestamp("2026-12-10 12:50", tz="America/New_York"))
    after = bars.drop_open_session(df, pd.Timestamp("2026-12-10 16:30", tz="America/New_York"))
    assert len(during) == 78 and len(after) == 118


def test_stored_bars_are_never_overwritten(con):
    first = bars.normalize(raw_frame("2026-12-10 09:30", 78, price=100.0))
    again = bars.normalize(raw_frame("2026-12-10 09:30", 78, price=200.0))
    assert store.insert_bars(con, "AAA", first) == 78
    assert store.insert_bars(con, "AAA", again) == 0
    assert (store.load_bars(con, "AAA")["close"] == 100.0).all()


def test_ingest_logs_failures_and_resumes(con):
    seed(con, ("AAA", "BBB"))
    calls = []

    def fetch(yahoo):
        calls.append(yahoo)
        if yahoo == "BBB":
            raise RuntimeError("no intraday data returned")
        return bars.normalize(raw_frame("2026-12-10 09:30", 78))

    counts = bars.ingest(con, pause_s=0, attempts=1, fetch=fetch)
    assert counts == {"SPY": 78, "AAA": 78, "BBB": -1}
    assert calls[0] == "SPY"  # the benchmark defines the calendar, so it goes first
    calls.clear()
    assert bars.ingest(con, resume=True, pause_s=0, attempts=1, fetch=fetch) == {"BBB": -1}
    assert calls == ["BBB"]
    days = bars.trading_days(con)
    assert list(days["bars"]) == [78] and bool(days["full"].iloc[0])


def test_universe_is_fixed_after_the_first_download(con):
    seed(con)
    with pytest.raises(RuntimeError):
        seed(con)


def test_widening_adds_only_new_stocks(con):
    seed(con, ("AAA", "BBB"))
    more = pd.DataFrame({"ticker": ["BBB", "CCC"], "name": "y", "cusip": "000000002"})
    assert universe.add_members(con, more, pd.Timestamp("2026-12-12").date()) == 1
    stored = universe.load_universe(con).set_index("ticker")
    assert stored.loc["BBB", "added_on"] == "2026-12-11" and stored.loc["CCC", "added_on"] == "2026-12-12"


def test_yahoo_symbol_and_holdings_parse():
    assert universe.yahoo_symbol("BRK.B") == "BRK-B"
    head = [["Fund Name:", "x"], ["Ticker Symbol:", "SPY"], ["Holdings:", "As of 10-Dec-2026"], [None, None],
            ["Name", "Ticker", "Identifier", "SEDOL", "Weight", "Sector", "Shares Held", "Local Currency"]]
    stocks = [[f"NAME {i}", "BRK.B" if i == 0 else "T" + chr(65 + i // 26) + chr(65 + i % 26), f"{i:09d}", "1", "0.2", "-",
               "10", "USD"] for i in range(500)]
    other = [["US DOLLAR", "-", "999999999", "1", "0.1", "-", "5", "USD"], ["S+P500 EMINI FUT", "ESH7", "-", "1", "0", "-", "1", "USD"],
             [None] * 8, ["Distributor: someone"] + [None] * 7]
    buf = io.BytesIO()
    pd.DataFrame([r + [None] * (8 - len(r)) for r in head + stocks + other]).to_excel(buf, header=False, index=False)
    out, as_of = universe.parse_holdings(buf.getvalue())
    assert as_of == "As of 10-Dec-2026"
    assert len(out) == 500 and "BRK.B" in set(out["ticker"]) and "ESH7" not in set(out["ticker"])
