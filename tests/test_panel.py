"""The two-year history store and the arrays read from it, on made-up prices."""

import sqlite3

import numpy as np
import pandas as pd
import pytest

from huang_diffusion import history, panel

NY = "America/New_York"


def made_up(days: int = 130, last: str = "2026-11-20", seed: int = 5, beta: float = 2.0) -> panel.Panel:
    """Full days ending on ``last``: SPY a random walk, every other ticker ``beta`` times it plus noise."""
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range(end=last, periods=days)
    minutes = pd.DatetimeIndex(
        np.concatenate([pd.date_range(d + pd.Timedelta(hours=4), periods=960, freq="min") for d in dates])
    )
    index = minutes.tz_localize(NY).tz_convert("UTC")
    market = rng.normal(0, 2e-4, len(index))
    moves = {"SPY": market} | {t: beta * market + rng.normal(0, 3e-4, len(index)) for t in panel.TICKERS}
    closes = {t: pd.Series(100 * np.exp(np.cumsum(r)), index=index) for t, r in moves.items()}
    volumes = {t: pd.Series(rng.uniform(1, 2, len(index)), index=index) for t in closes}
    return panel.make(closes, volumes)


@pytest.fixture(scope="module")
def p() -> panel.Panel:
    return made_up()


def test_history_stores_once_and_resumes_from_the_last_day():
    con = sqlite3.connect(":memory:")
    con.executescript(history.SCHEMA)
    index = pd.DatetimeIndex(["2025-03-03 15:00", "2025-03-04 15:00"], tz="UTC")
    bars = pd.DataFrame(1.0, index=index, columns=["open", *history.COLUMNS])
    assert history.resume_day(con, "NVDA") == history.FIRST_DAY
    assert (history.store(con, "NVDA", bars), history.store(con, "NVDA", bars)) == (2, 0)
    assert history.resume_day(con, "NVDA").isoformat() == "2025-03-04"


def test_history_follows_pages_and_marks_the_ticker_finished(monkeypatch):
    con = sqlite3.connect(":memory:")
    con.executescript(history.SCHEMA)
    row = {"o": 1.0, "h": 1.0, "l": 1.0, "c": 1.0, "v": 1.0}
    times = [int(pd.Timestamp(f"2025-03-0{d} 10:00", tz=NY).timestamp() * 1000) for d in (3, 4)]
    pages = [{"results": [row | {"t": times[0]}], "next_url": "more"}, {"results": [row | {"t": times[1]}]}]
    monkeypatch.setattr(history.polygon, "get", lambda url, key: pages.pop(0))
    assert history.download(con, "NVDA", "key", pause=0) == 2
    assert con.execute("SELECT ticker FROM finished").fetchall() == [("NVDA",)]


def test_a_half_stored_history_is_refused(tmp_path):
    with sqlite3.connect(tmp_path / "h.sqlite") as con:
        con.executescript(history.SCHEMA)
    con.close()
    with pytest.raises(ValueError, match="not fully downloaded"):
        panel.load(["NVDA"], tmp_path / "h.sqlite")


def test_bar_returns_stay_inside_the_regular_session(p):
    returns, session = panel.bar_returns(p, ["NVDA"])
    assert (np.bincount(session) == 77).all()  # 78 bars, the first of which gives no return
    zero = p.at(3, 9 * 60 + 39)
    assert returns[3 * 77, 0] == pytest.approx(p.logs["NVDA"][zero] - p.logs["NVDA"][zero - 5])
