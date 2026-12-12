# Research plan: how quickly do prices absorb news?

Written 2026-12-11 as the brief for a fresh session. Read this file and
`idea-filing-reaction-speed.md` (same folder) before doing anything. The idea record is the single
source of truth for what is measured and what counts as a pass. This file says how to build it.

## 1. The question

How quickly does new public information show up in a stock's price? That was the project's intended
question from the start.

## 2. What the existing project did instead, and why it is being redone

The existing repo (`diffusion-placeholder`) read "information diffusion" as how a
story spreads between news outlets. It groups headlines into stories, maps who followed whom, and
tests whether that spread pattern predicts next-day returns. Result: null (`docs/results.md`).

A second study did ask the intended question, using the first article of a multi-article news story
as the clock (`idea-news-reaction-speed.md`). It failed for a reason that matters here: trading was
as active in the 30 minutes before the first article as after it. Those stories are mostly written
about a move that has already started, so an article timestamp does not mark when the news arrived.
That study says the clock was bad. It does not say prices react slowly.

The redo keeps the question and replaces the clock with one that is exact: the time SEC EDGAR
accepted an 8-K filing.

## 3. What is known before starting

- The five original stocks cannot carry this study. Of 88 stored 8-Ks for them, 4 were accepted
  between 09:30 and 15:30 New York time. The universe has to be hundreds of companies.
- Yahoo Finance serves 5-minute bars for the latest 60 trading days only. Each day of delay loses a
  day from the start of the sample. Downloading and storing bars is the first job.
- An 8-K often follows a press release. If the news is already public, the test will show activity
  before the filing. The record treats that as a finding, not a bug to engineer around.
- The earlier study's code review found three measurement traps, all fixed in the record's rule:
  comparing against 1.0 instead of a placebo, in-sample placebo medians, and per-event half-lives
  dominated by noise. Do not reintroduce them.

## 4. Order of work

Each step is finished and checked before the next starts. No return or volume statistic around any
filing is computed before step 5.

1. **Confirm the record.** Hugh reads `idea-filing-reaction-speed.md` and accepts or changes the
   assumptions. Any change is made now, in the record, with the date. After step 4 begins the pass
   marks do not move.
2. **Download and store bars.** S&P 500 members plus SPY, 5-minute, everything Yahoo still serves.
   Stored bars are never overwritten. Write the window's dates (the 60 most recent full trading
   days served) into the record that day. Repeat the download every week or two until 2027-02-12
   so the extension days are captured. One worker; the machine has 16 GB.
3. **Download filings.** For each universe member: every 8-K since 2026-09-01 with form, items,
   exhibit list and acceptance time, from EDGAR. Ask Hugh what User-Agent contact to send before the
   first request, and check the SEC's current fair-access limits.
4. **Count and audit, no outcomes.** Run the data-auditor agent on the bars and filings: gaps,
   duplicates, zero-volume bars, half days, timezones, acceptance times that fall outside the filing
   date. Count included events per the rule. If the explored count is under 150, apply variant 4
   (widen to the S&P 1500) now. Record integrity findings as dated amendments to the record.
5. **Build the measurement on synthetic bars.** Tests must show that a planted jump in bar 0 passes,
   that events landing on busy days fail mark 2, and that pure noise fails mark 1. Then have the
   sceptic agent review the code against the record before it touches real prices.
6. **Run the explored period once.** The first 45 trading days of the window. Report every mark,
   pass or fail, with the placebo curve next to the event curve.
7. **Hold-back.** One run on the last 15 trading days of the window, with nothing changed since
   step 6. The command refuses to run a second time. This gives the first, provisional verdict.
8. **Write up.** Outcome appended to the record. README with the result first, including a null one.
9. **Extension.** After 2027-02-12, one run on filings accepted after the window, same rule, same
   code. This gives the final verdict and is appended to the record. The extension command is
   locked the same way as the hold-back, and nothing reads extension prices or volume before it.
   Later blocks of at least 40 trading days can be added on the same terms.

## 5. What to build

A new, small repo. Not a refactor of the old one: about three quarters of the old code serves the
outlet-spread question and is not needed.

Carry over from `diffusion-placeholder\backend\infodiff`, reading each before reuse:

| File | Use |
|---|---|
| `research/reaction.py` | The reaction measurement, placebo comparison and one-time hold-back lock. Closest thing to the new core; its event source changes from stories to filings. |
| `ingest/intraday.py` | 5-minute bar download and storage. |
| `ingest/edgar.py`, `ingest/http.py` | EDGAR submissions download. Needs exhibit lists added and a much larger company list. |
| `research/calendar.py` | Trading calendar. |
| `ingest/quality.py` | Data quality report. |
| `db/models.py`, `db/session.py` | Only the company, intraday bar and filing-like tables. |

Leave behind: embeddings, clustering, narratives, diffusion graphs, source influence, daily
regressions, walk-forward prediction, GDELT and Hacker News ingestion.

Dashboard: one page showing the average event curve against the placebo curve from -60 to +120
minutes, with the pass marks beside it, and a table of events. The old `frontend` has a reaction
speed page that can be adapted. Build it after step 6, not before.

## 6. Machine and working rules

- Windows 11, PowerShell. Node, Docker and system PostgreSQL are not installed. Portable Node 24 and
  PostgreSQL 17 are in `info-diffusion\.tools`; the database starts with
  `scripts\dev-db.ps1 start` (port 5433). It is stopped as of this writing.
- A new study needs its own database, not `infodiff`, so the old results stay reproducible.
- Long jobs run single-worker. Background jobs have been killed for memory before.
- Commits: no Claude attribution, no `feat()` prefixes, small commits that each work alone.
- Research only. Nothing here
  is a signal.
- Free data only.

## 7. Open decisions for Hugh

1. Is 8-K acceptance time the right clock, given the press-release caveat? The record's default is
   yes, with the before-and-after comparison as the check.
2. Decided 2026-12-11: first verdict from a 45 and 15 trading day split of the existing window,
   final verdict from an extension to 2027-02-12.
3. What contact address goes in the SEC User-Agent?
4. Name and location of the new repo.

## 8. What happens to the old repo

Nothing in it is deleted. Its README is out of date in two places: it says the reaction speed study
has not been run (it was, and failed, on 2026-12-11), and it describes five stocks while the code
now lists eight. Fix those or archive the repo as it stands; either way it is the record of the
first two studies.
