import json
from datetime import date

import pandas as pd
import pytest

from idm import edgar, store, study

ARRAYS = {
    "accessionNumber": ["0000000001-26-000003", "0000000001-26-000002", "0000000001-26-000001", "0000000001-26-000000"],
    "filingDate": ["2026-10-30", "2026-10-29", "2026-10-01", "2026-08-15"],
    "acceptanceDateTime": ["2026-10-30T14:31:22.000Z", "2026-10-29T20:05:00.000Z", "2026-10-01T12:00:00.000Z",
                           "2026-08-15T12:00:00.000Z"],
    "form": ["8-K", "8-K/A", "10-Q", "8-K"],
    "items": ["2.02,9.01", "5.02", "", "8.01"],
    "primaryDocument": ["a.htm", "b.htm", "c.htm", "d.htm"],
}
HEADER = """<SEC-HEADER>0000000001-26-000003.hdr.sgml : 20261030
<ACCEPTANCE-DATETIME>20261030103122
<TYPE>8-K
<ITEMS>2.02
</SEC-HEADER>
<PRE>&lt;DOCUMENT&gt;
&lt;TYPE&gt;8-K
&lt;SEQUENCE&gt;1
&lt;/DOCUMENT&gt;
&lt;DOCUMENT&gt;
&lt;TYPE&gt;EX-99.1
&lt;SEQUENCE&gt;2
&lt;/DOCUMENT&gt;
"""


class FakeClient:
    def __init__(self, pages):
        self.pages, self.calls = pages, []

    def get(self, url):
        self.calls.append(url)
        body = next(v for k, v in self.pages.items() if url.endswith(k))

        class Resp:
            text = body if isinstance(body, str) else json.dumps(body)

            def json(self):
                return body
        return Resp()


@pytest.fixture
def con(tmp_path):
    with store.connect(tmp_path / "t.sqlite") as c:
        c.executemany("INSERT INTO universe VALUES (?, ?, ?, ?, ?, ?, ?)", [
            ("GOOG", "GOOG", "Alphabet C", "x", None, "member", "2026-12-11"),
            ("GOOGL", "GOOGL", "Alphabet A", "y", None, "member", "2026-12-11"),
            ("BRK.B", "BRK-B", "Berkshire", "z", None, "member", "2026-12-11"),
            ("SPY", "SPY", "SPY", None, None, "benchmark", "2026-12-11")])
        yield c


def test_parse_filings_keeps_8k_forms_since_the_start():
    rows = edgar.parse_filings(ARRAYS, date(2026, 9, 1))
    assert [r["accession"][-1] for r in rows] == ["3", "2"]
    assert rows[0]["accepted_utc"] == "2026-10-30T14:31:22+00:00" and rows[0]["items"] == "2.02,9.01"


def test_parse_header_reads_time_and_exhibits():
    accepted, types = edgar.parse_header(HEADER)
    assert accepted == "20261030103122" and types == ["8-K", "EX-99.1"]
    assert edgar.has_press_release("8-K,EX-99.1") and not edgar.has_press_release("8-K,EX-10.1")


def test_no_request_without_a_user_agent(tmp_path, monkeypatch):
    monkeypatch.delenv("IDM_SEC_USER_AGENT", raising=False)
    monkeypatch.setattr(edgar.config, "DATA_DIR", tmp_path)
    with pytest.raises(RuntimeError, match="no SEC User-Agent"):
        edgar.Client()
    (tmp_path / edgar.USER_AGENT_FILE).write_text("Someone someone@example.com\n", encoding="utf-8")
    assert edgar.user_agent() == "Someone someone@example.com"


def test_ingest_reads_older_lists_and_copies_filings_to_each_share_class(con):
    older = {k: v[:1] for k, v in ARRAYS.items()} | {"accessionNumber": ["0000000001-26-000009"]}
    payload = {"filings": {"recent": ARRAYS, "files": [
        {"name": "CIK0000000001-submissions-001.json", "filingTo": "2026-09-20"},
        {"name": "CIK0000000001-submissions-002.json", "filingTo": "2026-01-01"}]}}
    client = FakeClient({
        "company_tickers.json": {"0": {"cik_str": 1, "ticker": "GOOGL"}, "1": {"cik_str": 1, "ticker": "GOOG"},
                                 "2": {"cik_str": 2, "ticker": "BRK-B"}},
        "CIK0000000001.json": payload, "CIK0000000001-submissions-001.json": older,
        "CIK0000000002.json": {"filings": {"recent": {k: [] for k in ARRAYS}, "files": []}},
        "-index-headers.html": HEADER})
    assert edgar.fill_ciks(con, client) == []
    counts = edgar.ingest_filings(con, client, date(2026, 9, 1))
    assert counts == {"GOOG": 3, "GOOGL": 3, "BRK.B": 0}
    assert not any(u.endswith("submissions-002.json") for u in client.calls)
    assert edgar.ingest_filings(con, client, date(2026, 9, 1))["GOOG"] == 0  # nothing is stored twice
    assert edgar.ingest_headers(con, client) == 2  # two original 8-Ks; the amendment is skipped
    filings = edgar.load_filings(con)
    assert len(filings) == 6 and filings["accession"].is_unique
    assert filings.loc[filings["form"] == "8-K", "has_press_release"].all()


def test_header_time_is_checked_against_the_api_time():
    filings = pd.DataFrame({"t0": pd.to_datetime(["2026-10-30T14:31:22Z", "2026-11-03T15:00:00Z", "2026-11-03T15:00:00Z"]),
                            "header_accepted": ["20261030103122", "20261103100000", "20261103150000"]})
    wrong = edgar.time_disagreements(filings)  # the third is New York time mislabelled as UTC
    assert list(wrong.index) == [2]


def test_the_hold_back_runs_once_and_only_on_the_explored_code(tmp_path):
    with pytest.raises(RuntimeError, match="has not been run"):
        study.check_allowed("holdback", date(2026, 12, 20), tmp_path)
    (tmp_path / "explore.json").write_text(json.dumps({"code_hash": "something else"}))
    with pytest.raises(RuntimeError, match="code has changed"):
        study.check_allowed("holdback", date(2026, 12, 20), tmp_path)
    (tmp_path / "explore.json").write_text(json.dumps({"code_hash": study.code_hash()}))
    study.check_allowed("holdback", date(2026, 12, 20), tmp_path)
    with pytest.raises(RuntimeError, match=r"after 2027-02-12"):
        study.check_allowed("extension", date(2027, 2, 12), tmp_path)
    study.check_allowed("extension", date(2027, 2, 13), tmp_path)
    (tmp_path / "holdback.json").write_text("{}")
    with pytest.raises(RuntimeError, match="already been used"):
        study.check_allowed("holdback", date(2026, 12, 20), tmp_path)
    study.check_allowed("explore", date(2026, 12, 20), tmp_path)


def test_the_hold_back_is_the_last_15_full_days():
    assert study.WINDOW_START < study.HOLDBACK_START < study.WINDOW_END < study.EXTENSION_START < study.EXTENSION_END
