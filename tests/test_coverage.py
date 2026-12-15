"""The coverage query, on a small made-up store."""

import sqlite3

import pytest

from huang_diffusion import coverage
from huang_diffusion.capture import SCHEMA

EXPECTED = [("day 1", 0), ("day 1", 1), ("day 1", 2), ("day 1", 3), ("day 2", 10), ("day 2", 11)]


@pytest.fixture
def rows():
    con = sqlite3.connect(":memory:")
    con.executescript(SCHEMA.format(table="bars"))
    stored = {"FULL": [0, 1, 2, 3, 10, 11], "GAPS": [0, 3, 11], "TAIL": [0, 1, 2, 11, 99]}
    for ticker, starts in stored.items():
        con.executemany("INSERT INTO bars VALUES (?, ?, 1, 1, 1, 1, 0, '')", [(ticker, ts) for ts in starts])
    yield {row["ticker"]: row for row in coverage.coverage(con, "bars", EXPECTED)}
    con.close()


def test_the_least_complete_ticker_comes_first(rows):
    assert list(rows) == ["GAPS", "TAIL", "FULL"]


def test_a_complete_ticker_has_no_gap(rows):
    assert rows["FULL"]["share"] == 1.0
    assert rows["FULL"]["longest_gap_bars"] == 0
    assert rows["FULL"]["gap_start"] is None


def test_the_longest_gap_and_the_least_complete_session(rows):
    row = rows["GAPS"]
    assert (row["stored"], row["expected"]) == (3, 6)
    assert (row["longest_gap_bars"], row["gap_start"]) == (2, 1)
    assert (row["worst_session"], row["worst_share"]) == ("day 1", 0.5)


def test_a_gap_does_not_run_across_a_night_and_bars_outside_the_list_are_ignored(rows):
    row = rows["TAIL"]  # missing the last bar of day 1 and the first of day 2
    assert row["stored"] == 4
    assert (row["longest_gap_bars"], row["gap_start"]) == (1, 3)
