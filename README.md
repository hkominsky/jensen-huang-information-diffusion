# Information diffusion model

How quickly does a stock's price absorb new public information?

The clock is the second SEC EDGAR accepts an 8-K filing. For S&P 1500 companies, the study measures
how unusual trading is in the two hours after that second, compared with the same stock at the same
time of day on days with no filing, and how long the unusual trading lasts.

**Status: too few events, no verdict yet.** The explored period and the hold-back each ran once on
2026-12-12. Neither has enough filings in market hours to count as a pass or a fail: 103 events
where 150 were needed, and 26 where 50 were needed. About 95% of 8-Ks are accepted before the open
or after the close. Because the explored period is short, this study can no longer end in a pass:
its final verdict will be "too few events" whatever the extension sample shows. The extension still
runs once after 2027-02-12, as a sample of its own. `research-plan.md` section 9 has what comes
next: a second study with out-of-hours filings, a better clock and a steadier speed measure.

What the two short samples showed, for what it is worth:

| Pass mark (absolute return) | Explored | Hold-back |
|---|---|---|
| Trading is unusually active after the filing | met (1.52 times normal, t 2.80) | not met (1.65, t 1.57) |
| More active after the filing than before | not met (t 0.83) | not met (t 1.73) |
| Half of the reaction within 30 minutes | not met (55 minutes) | not met (65 minutes) |
| Seen in both large and small stocks | met | met |

Trading was already unusual an hour before the filing and still unusual two hours after, with a
short bump at the filing itself. Earnings filings were more active before the filing than after.
That fits an 8-K following a press release that is already public, but these samples are too small
to conclude it. The figures are in `results/`, the full outcome is in the record, and
`report/index.html` charts both samples (open it in a browser).

## Case study: one company, eight moments

`idea-huang-case-study.md` looks at single events instead of an average: how fast NVDA moved,
minute by minute, at each turn of the November 2026 story around its CEO. On the surprises the
price did most of its move in one to five minutes, pre-market included, and it moved a few minutes
before the SEC filing times. Eight events describe themselves and nothing more.
`report/huang.html` has the charts; `python -m case.huang` rebuilds them from
`data/case-nvda.sqlite`.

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

The explored and hold-back runs are used. Only the extension is left.

## Layout

| File | Job |
|---|---|
| `idm/universe.py` | The S&P 500 list, fixed on first download, widened once to the S&P 1500 |
| `idm/bars.py` | 5-minute bars from Yahoo Finance, stored once and never overwritten |
| `idm/edgar.py` | 8-K filings: items, acceptance time, exhibits |
| `idm/measure.py` | The measurement and the pass marks |
| `idm/study.py` | The fixed dates, the event count and the run-once lock |
| `idm2/capture.py` | Bar storage for a second study: extended hours and 1-minute bars. Stores only, measures nothing |
| `report/build_report.py` | Builds `report/index.html` from `results/` |
| `scripts/refresh-bars.ps1` | The scheduled download |

Data lives in `data/idm.sqlite` and `data/idm2.sqlite`, which are not in git. Each run's output and its run-once lock are
in `results/`, which is.

## Running it

```
python -m venv .venv
.venv\Scripts\python -m pip install -e .[dev]
.venv\Scripts\python -m pytest
```

| Command | What it does |
|---|---|
| `python -m idm universe` | Download the S&P 500 list (once) |
| `python -m idm widen` | Add the S&P 400 and 600 (once, already done) |
| `python -m idm bars --resume` | Store every 5-minute bar Yahoo still serves |
| `python -m idm filings` | Download 8-K filings from EDGAR |
| `python -m idm count` | Count events per sample without reading prices |
| `python -m idm run explore` | Measure the explored period (once, used) |
| `python -m idm run holdback` | Measure the hold-back (once, used) |
| `python -m idm run extension` | Measure the extension (once, after 2027-02-12) |
| `python -m idm status` | Show what is stored |
| `python -m idm2 capture` | Store extended-hours 5-minute bars, and 1-minute bars around recent filings |
| `python -m idm2 status` | Show what the second study has stored |
| `python report/build_report.py` | Rebuild the results page |

Yahoo serves 5-minute bars for the latest 60 trading days only. Run `bars --resume` every week or
two until 2027-02-12, or the extension sample is lost. After that date, run `filings` again and
then `run extension`. The extension refuses to run if anything under `idm/` has changed since the
explored run, so leave the code as it is until then.

On this machine the downloads are automated: the Windows scheduled task "IDM refresh bars" runs
`scripts/refresh-bars.ps1` every Wednesday and Saturday at 18:00 until 2027-06-30, and catches up
at the next sign-in if the PC was off. It runs `idm bars --resume`, `idm filings` and
`idm2 capture` in turn. Each run adds a line to `data/refresh.log`. If a run fails, or the newest
stored bar is more than 10 days old, a file named "IDM download needs attention" appears on the
Desktop and stays until a run succeeds.

Yahoo also limits what the second study can store: extended-hours 5-minute bars for 60 trading
days and 1-minute bars for 30 days, 8 days a request (checked 2026-12-12).

The SEC asks automated clients to identify themselves. Before `filings` will run, put one line with
a name and contact address in `data/sec_user_agent.txt`.

## Limits

- 5-minute bars cannot show anything faster than 5 minutes.
- An 8-K often follows a press release. If the news was already public, trading will be unusual
  before the filing too; the second pass mark tests for exactly that.
- Yahoo Finance data is unofficial. This is research only and produces no trading signal.
