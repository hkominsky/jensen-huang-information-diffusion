# Information diffusion model

How quickly does a stock's price absorb new public information?

The clock is the second SEC EDGAR accepts an 8-K filing. For S&P 500 companies, the study measures
how unusual trading is in the two hours after that second, compared with the same stock at the same
time of day on days with no filing, and how long the unusual trading lasts.

**Status: no result yet.** Prices are stored and the measurement is built and tested on synthetic
data. Filings have not been downloaded, so nothing has been measured.

## The rule

`idea-filing-reaction-speed.md` is the source of truth: the hypothesis, the exact measurement, the
pass marks and what would count as failure, all written before any data was looked at. Changes are
dated amendments at the bottom of that file. `research-plan.md` is the order of work.

The sample is split in three so the result cannot be tuned:

| Sample | Dates | Runs |
|---|---|---|
| Explored | 2026-09-18 to 2026-11-18 | Once |
| Hold-back | 2026-11-19 to 2026-12-11 | Once |
| Extension | 2026-12-14 to 2027-02-12 | Once, after 2027-02-12 |

## Layout

| File | Job |
|---|---|
| `idm/universe.py` | The S&P 500 list, fixed on first download |
| `idm/bars.py` | 5-minute bars from Yahoo Finance, stored once and never overwritten |
| `idm/edgar.py` | 8-K filings: items, acceptance time, exhibits |
| `idm/measure.py` | The measurement and the pass marks |
| `idm/study.py` | The fixed dates, the event count and the run-once lock |

Data lives in `data/idm.sqlite`, which is not in git.

## Running it

```
python -m venv .venv
.venv\Scripts\python -m pip install -e .[dev]
.venv\Scripts\python -m pytest
```

| Command | What it does |
|---|---|
| `python -m idm universe` | Download the S&P 500 list (once) |
| `python -m idm bars --resume` | Store every 5-minute bar Yahoo still serves |
| `python -m idm filings` | Download 8-K filings from EDGAR |
| `python -m idm count` | Count events per sample without reading prices |
| `python -m idm run explore` | Measure the explored period (once) |
| `python -m idm status` | Show what is stored |

Yahoo serves 5-minute bars for the latest 60 trading days only. Run `bars --resume` every week or
two until 2027-02-12, or the extension sample is lost.

The SEC asks automated clients to identify themselves. Before `filings` will run, put one line with
a name and contact address in `data/sec_user_agent.txt`.

## Limits

- 5-minute bars cannot show anything faster than 5 minutes.
- An 8-K often follows a press release. If the news was already public, trading will be unusual
  before the filing too; the second pass mark tests for exactly that.
- Yahoo Finance data is unofficial. This is research only and produces no trading signal.
