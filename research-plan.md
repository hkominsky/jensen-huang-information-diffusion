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

Status on 2026-12-12: steps 1 to 8 are done. Both samples read "too few events". Step 9 is
open. What follows from that is in sections 9 and 10.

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

## 9. Next steps, written 2026-12-12 after the first verdict

### What the first verdict changed

- **Study 1 can no longer pass.** The record says a final pass needs the explored period and the
  extension both to pass, and the explored period read "too few events" (103 of 150). Whatever the
  extension shows, the final verdict of study 1 is "too few events". The extension is still run,
  as a stand-alone sample.
- **The extension will probably be short too.** The explored period gave 103 events in 44 full
  trading days. At that rate the 41 full days from 2026-12-14 to 2027-02-12 give about 96, against
  100 needed. Earnings season may lift it. Not checked against any price.
- **The sample is small because of when filings arrive.** In the window, 129 original 8-Ks with
  non-routine items landed between 09:30 and 15:30 New York time. About 1,420 landed between 04:00
  and 09:30 and about 2,270 between 16:00 and 20:00 (filing times only). Regular-session bars
  throw away about 96% of the events.
- **The clock is doubtful.** In both samples trading was unusual before the filing as well as
  after, most of all for earnings filings. That is a small-sample reading, but it is the reading
  the record said would mean the news was already public.
- **The speed measure is noisy.** The code review found that noise alone gives a half-life near 65
  minutes in a small sample. The two samples read 55 and 65.

So the improvement worth making is a second study with far more events, a better clock and a
steadier speed measure, on days nobody has looked at. Everything else is support for that.

### A. Protect what exists (now)

1. **Back up the database.** `data/idm.sqlite` is the only copy of bars Yahoo no longer serves
   after 60 trading days, and it sits in one file on one disk. Add a weekly copy (SQLite's own
   backup, not a file copy of a live database) to the scheduled script. Hugh picks where: needs
   about 1 to 3 GB somewhere other than this disk.
2. **Give the repo a remote.** The run-once locks and results are in git but only on this machine.
   Hugh creates an empty private GitHub repo; the push works from here.
3. **Make a failed download visible.** The scheduled task logs to a file nobody reads. Have the
   script leave a warning file on the Desktop when the newest stored bar is more than 10 days old
   or a run fails, and remove it when a run succeeds.
4. **Draw the result.** One static page, built by a script outside `idm/` from `results/*.json`:
   the event curve against the placebo curve from -60 to +120 minutes for both samples, with the
   marks beside it. This is the dashboard section 5 promised, reduced to what is needed.

### B. Finish study 1 (after 2027-02-12)

5. Run `python -m idm filings`, then `python -m idm run extension`, once. Append the outcome to
   the record. Report it as a stand-alone sample beside the other two.
6. Only after that run, change code under `idm/`: the all-empty-pool warning, the test suite's
   3 minute run time, anything the review listed as a known limit.

### C. Study 2, under its own record

Nothing here reads a price on or after 2026-12-14 until study 2's single run, and that run comes
after step 5 so study 1's extension is not read early.

7. **Capture more from the same free source, stored apart.** A new package (`idm2/`, so the code
   lock on `idm/` holds) writing to its own tables:
   - 5-minute bars including pre-market and after-hours (04:00 to 20:00). Yahoo keeps these for
     60 trading days, so capture has to start by early March 2027 to reach back to 2026-12-14.
     Start in December anyway.
   - 1-minute bars, so reactions faster than 5 minutes can be seen. Yahoo keeps these for a much
     shorter time (about 30 days, from memory, to be checked first), so this starts before
     mid January or the first weeks are lost. To keep it small: only for companies that filed an
     8-K in the days being downloaded, plus SPY.
   Both go into the scheduled task. Storing is not looking.
8. **Three checks before the record is written,** none of which reads a price near a fresh filing:
   - How thin extended-hours trading is, by company size, measured on the old window only
     (2026-09-18 to 2026-12-11, already seen). This decides which companies can be measured
     outside market hours at all.
   - Whether press release times can be had for free: the wire services' own feeds and the text
     of the EX-99.1 exhibit. The first plan assumed not, from memory.
   - How many events each pass mark needs, by simulation with the spread seen in the explored
     period. The minimums and the end date of study 2 come from this, not from a guess. The guess
     in study 1 (225 expected, 103 found) is what sank it.
9. **Write the record with `/idea-intake`.** Hugh decides; these are the recommendations:
   - Events: every non-routine 8-K accepted 04:00 to 20:00, reported by session (pre-market,
     regular, after-hours). Roughly 25 times the events.
   - Clock: the press release time where step 8 finds one, the EDGAR acceptance time otherwise,
     and the two reported apart. If no release times can be had, the question is restated as
     "how much of the move comes before the filing", which the data can answer.
   - Speed measure: the share of the total move from -60 to +120 minutes that has happened by
     each bar, using signed returns, in place of the half-life of a ratio curve. It is the
     standard measure for this question and does not read "slow" from noise.
   - Volume: medians or capped values, because the audit found one-bar spikes above 100 times
     normal.
   - Sample: days from 2026-12-14 on. The 59 days of the old window are named in the record as
     already seen and used only for design. One run, after an end date set by step 8.
   - Stated plainly: this record is written after seeing study 1's two samples.
10. **Before the run:** data-auditor on the new tables, sceptic on the new code with synthetic
    bars, as in study 1. Then one run, the write-up, and the portfolio page.

### D. One decision that would change the plan

**Free data only?** A paid intraday history (several vendors sell years of 1-minute bars with
extended hours) would give thousands of events at once, with an explored period and a hold-back
each large enough to pass or fail, and would end the dependence on Yahoo's 60-day limit. It is
the single largest improvement available and it is outside the plan because the record says free
data only. If Hugh lifts that limit, steps 7 and 8 shrink to a vendor check and study 2 can run
in weeks rather than months. Prices and terms not checked.

## 10. Considered and left out

| Change | Why it is not in the plan |
|---|---|
| Lower the minimums, or pool the three samples to reach them | The minimums were fixed before the data was seen. Moving them after seeing two samples makes any pass worthless. A pooled curve may be shown as a description, never as a verdict. |
| Rerun the explored period or the hold-back with a better measure | Both are used. A second look at the same days is tuning. The better measure goes into study 2 on fresh days. |
| Move the extension's end date, or widen its universe again | The record fixed the end date and allowed one widening, already used. |
| Fix or tidy code under `idm/` now | The extension refuses to run if that code changes. Waits for step 6. |
| Schedule the filing download too | EDGAR keeps filings for good. One download after 2027-02-12 gets all of them. |
| Run the bar download daily | Twice a week already leaves months of slack inside Yahoo's 60 days. |
| A free brokerage data feed (needs opening a brokerage account) | Opening a brokerage account only to get data is more than this study needs. |
| Scheduled economic releases as the clock (rate decisions, inflation prints) | Exact times, but about one or two a month and an index-level question. Too few events in any window this project can store. |
| Reading the filing text to score good or bad news | Adds choices to tune with a sample still in the hundreds. Signed returns in step 9 do the same job without it. Revisit when there are thousands of events. |
| Testing a trading rule on the reaction | The record is a measurement. |
| Rebuilding the web app, database server or dashboard of the first build | One static page (step 4) shows everything there is. More only when there is a result to show. |
| A second price source to cross-check Yahoo | None is free at 5 minutes for 1,500 stocks. Comes with section D if paid data is allowed. |
| Fixing the old repo's README | Still worth doing, but it does not improve this study. Left in section 8. |

