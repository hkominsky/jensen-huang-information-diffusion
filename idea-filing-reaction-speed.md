# Idea: filing reaction speed
Date: 2026-12-11

## Hypothesis
For S&P 500 companies, in the 30 minutes after an 8-K is accepted by SEC EDGAR during US market
hours, the stock's absolute market-adjusted return is higher than the same stock's norm for that
time of day and higher than in the 30 minutes before, and at least half of the excess move seen over
the following 2 hours has happened within the first 30 minutes. Period: the 60 most recent full
trading days Yahoo Finance serves 5-minute bars for at the first download (from about 2026-09-17),
extended later with filings accepted after that window, up to 2027-02-12.

This is a measurement, not a trading rule. Nothing is bought or sold.

## Why it should exist
Large US stocks are watched by traders and algorithms that read filings the moment they appear, so
public information should be absorbed in minutes. Slow absorption would be easy money, which
competition removes.

## Prior evidence
Not checked by search. From memory, unverified: price moves after scheduled announcements complete
within minutes; many 8-Ks follow a press release that is already public, so the filing can lag the
news; EDGAR's public site has at times lagged its paid feed by seconds to minutes.

This project's earlier study (`idea-news-reaction-speed.md`) used the first article of a news story
as the clock and failed: trading was as active before the article as after. Those results were seen
before this record was written. No price or volume figure around any filing has been seen.

## The rule
- Universe: S&P 500 members as listed on the day the universe is first downloaded, fixed after that.
  Benchmark instrument SPY.
- Event: an original 8-K (not 8-K/A). Event time t0 = EDGAR acceptance time, exact to the second.
- Included: t0 on a full trading day between 09:30 and 15:30 New York time; at least one item other
  than 3.03, 5.03, 5.07 and 9.01 (routine or exhibit-only filings).
- Excluded: an event if a kept event of the same stock started in the previous 2 hours.
- Prices: 5-minute bars, regular session. Bar return = log close over previous close within the day;
  the 09:30 bar uses close over its own open. Abnormal return = stock minus SPY for the same bar.
- Per bar, from 60 minutes before t0 to 120 after: absolute abnormal return (and, as a variant,
  volume) divided by that stock's median for the same time-of-day bar over its non-event pool.
- Non-event pool: the stock's bars on days with no 8-K from that company on that day, the trading
  day before or the trading day after. A time-of-day bar with fewer than 10 pool values gets no ratio.
  The pool for the explored period and the hold-back spans the whole 60-day window and contains no
  bars around hold-back events; the extension uses a pool from its own days.
- Placebo: each pool value divided by the median of the other pool values; the placebo is the mean
  of those ratios. Every event is compared with its own placebo, never with 1.0.
- Bar 0 is the first bar starting at or after t0; the bar containing t0 counts as "before". An event
  needs all six bars of [0, +30 min].
- Half-life: on the averaged excess curve (mean event ratio minus mean placebo per bar, floored at
  0) over events with the full 120 minutes after bar 0, the first time by which half of the
  cumulative excess has accumulated. 90% interval from resampling trading days.
- Statistics: means across events, standard errors clustered by trading day.

## Data needed
- Filings: SEC EDGAR submissions data (form, items, acceptance time), free.
- Prices: Yahoo Finance 5-minute bars for about 500 stocks plus SPY, unadjusted, regular session.
  Yahoo serves only the latest 60 trading days, so bars must be downloaded and stored at once and
  again every week or two. Bars already stored: AMD, META, MSFT, NVDA, TSLA, SPY from 2026-09-17.
- The window: the 60 most recent full trading days with bars at the first download. Its dates are
  written into this record on the day of that download and do not move.
- Explored period: the first 45 trading days of the window.
- Hold-back: the last 15 trading days of the window. Run once, after the explored run, with nothing
  changed in between. This gives the first verdict.
- Extension: filings accepted from the first trading day after the window to 2027-02-12. Bars are
  downloaded and stored as the days pass, but no return or volume statistic is computed from them
  until one run after 2027-02-12, on the same rule. Further blocks may follow on the same terms:
  each at least 40 trading days, its end date written here before any of its bars are read, run once.

## Costs and frictions
Not applicable: no trades. The friction is measurement error: a filing may follow a press release,
and 5-minute bars cannot resolve anything faster than 5 minutes.

## Benchmark
The same stock at the same time of day on non-event days (the placebo), net of SPY. The 30 minutes
before t0 are the second benchmark: they show whether the move came before the filing.

## Pass marks
On the explored period, again on the hold-back, and again on each extension block, for absolute
abnormal return:
1. Trading is unusually active: mean event ratio over [0, +30 min] divided by mean placebo is at
   least 1.15, with a day-clustered t of at least 2.0 on the mean of (event minus placebo).
2. It follows the filing: the [0, +30] mean exceeds the [-30, 0) mean, t of at least 2.0 on the
   difference.
3. Fast: half-life of the averaged excess curve is 30 minutes or less.
4. Broad: (event minus placebo) is positive in both halves of the universe split at the median
   60-day dollar volume.
5. Sample: at least 150 included events on at least 30 trading days in the explored period, 50 on
   at least 12 in the hold-back, and 100 on at least 30 in an extension block. Below that the result
   is "too few events", not pass or fail.

Verdicts. First verdict: pass only if the explored period and the hold-back both pass. It is
provisional, because 15 trading days give rough day-clustered statistics. Final verdict, after the
extension: pass only if the explored period and the extension both pass. The hold-back is reported
beside them and never rerun.

## What would falsify it
- Mark 1 fails: no measurable reaction to 8-K filings at this resolution. Dropped.
- Mark 2 fails: the news was public before the filing, so EDGAR acceptance is not the arrival time.
  Dropped as a clock, and reported as that finding.
- Marks 1 and 2 met, mark 3 fails: the reaction is slow. Reported as that; not rescued by changing
  the window, the bar size or the event definition.
- The explored period and the hold-back disagree: the first verdict is "unsettled", not a pass, and
  the extension decides. If the explored period and the extension disagree, the final verdict is
  "not supported".

## Variants allowed
Four, fixed now:
1. Volume ratio in place of absolute return, same marks.
2. Split by 8-K item group (results 2.02; agreements and deals 1.01, 1.02, 2.01; people 5.02;
   disclosure 7.01, 8.01; everything else), descriptive only.
3. Filings with a press release exhibit (99.1) against those without, descriptive only.
4. If the explored event count is below 150 when filings are first counted, widen the universe once
   to the S&P 1500, before any price or volume figure is computed.

## Practical limits
- Research only. The study
  produces no signal and is not to be traded on.
- Free data only. 16 GB machine, often near full: downloads and processing run one at a time.
- The SEC asks automated clients to identify themselves with a contact address in the User-Agent.
  Hugh decides what is sent.

## Assumptions
- Chosen by Hugh on 2026-12-11: redo the project around how quickly news moves prices, using events
  with a known release time.
- Defaults filled in on his behalf: 8-K acceptance time as the clock (earnings calendars and
  newswires were the alternatives; free newswire timestamps are not available); the S&P 500
  universe; the excluded items; 5-minute bars; SPY adjustment; the 09:30 to 15:30 window; the
  30, 60 and 120 minute windows; the extension end date; every pass-mark number; the four variants.
- Chosen by Hugh on 2026-12-11, after the first draft of this record and before any data was
  downloaded: the 45 and 15 trading day split of the existing window for a first verdict, with a
  longer period added later. The sample minimums were reset to fit that split at the same time.
- The pass-mark thresholds and the measurement details are carried over from the earlier study's
  record and amendments, whose results on news articles had been seen. They were not tuned to any
  filing data.
- Expected sample, not checked: roughly 225 included events in the explored period and 75 in the
  hold-back. In the five
  original stocks only 4 of 88 stored 8-Ks fall in market hours, which is why the universe is wide.
- Yahoo's 60 trading day limit is from the earlier study. The EDGAR dissemination lag and the SEC's
  request limits are from memory and unverified.

## Amendments
2026-12-11, before any filing was downloaded and before any return or volume statistic was computed:

- Hugh accepted the defaults listed under Assumptions as they stand, and confirmed 8-K filings only
  for this study. News articles and press releases are left for a later study with its own record.
- The window. The first full download ran on 2026-12-11 after the close. Yahoo served 60 trading
  days, 2026-09-18 to 2026-12-11. One of them, 2026-11-27, was a half day, so the window holds 59
  full trading days, not 60. The hold-back keeps its 15 full trading days (2026-11-19 to
  2026-12-11) and the explored period is the 44 before it (2026-09-18 to 2026-11-18). The sample
  minimums in pass mark 5 are unchanged.
- The universe is the stock holdings of the SPDR S&P 500 ETF as published for 2026-12-10: 503
  tickers. Wikipedia's list refused the download. Three companies have two share classes in the
  list; each class is kept and gets its own copy of the company's filings.
- The non-event pool also leaves out days next to an 8-K/A, and a filing dated on a non-trading day
  blocks the trading day on each side of it. Half days are never in the pool, and a filing on a
  half day is not an event.
- An 8-K with items from more than one group in variant 2 goes to the first group it matches, in
  the order the groups are listed there.
- Storage is a single SQLite file in place of PostgreSQL, so no database server has to be running.
- The extension starts on 2026-12-14, the first trading day after the window.

2026-12-12, bar audit (data-auditor agent, before any filing was matched to a price):

- 2,330,730 bars for 502 members plus SPY. All bars sit on the 5-minute grid, 09:30 to 15:55 New
  York time, on both sides of the 2026-11-01 clock change. No duplicates, no non-positive prices,
  no high/low breaks, no splits inside the window.
- VYLR returned no data from Yahoo and is out of the study.
- 2026-11-27 (half day): SPY and about two thirds of the stocks stop at 12:45, missing the last two
  bars. The day is already outside the study (not a full day), so nothing changes.
- 2,295 bars have zero volume, mostly with a price change, 152 of them on 2026-10-12. The rule
  already treats a zero-volume bar as missing for the volume variant. Its price is still used.
- About 114 thinly traded stocks have missing bars (worst: ERIE, SKYD, GL, NVR). A return after a
  gap is measured from the bar's own open, and an event without all six bars after it is excluded,
  as the rule says. No stock is removed by hand.
- 2026-11-10 13:00: 43 stocks show a bad high or low. Only closes are used, so nothing changes.
- Known limits, not fixed: the universe is today's index applied to earlier days; volume has
  extreme one-bar spikes (200 bars above 100 times normal) that weigh on the mean-based volume
  variant; no second price source was available to cross-check Yahoo.

2026-12-12, code review (sceptic agent), before any return or volume statistic around a filing was
computed. The review ran the measurement on synthetic bars only.

- **Bar 0 is now the bar that contains t0.** The rule above counted that bar as "before". A filing
  lands on average 2.5 minutes before its bar ends, so a reaction that takes a couple of minutes,
  which is what the hypothesis expects, was being filed under "before": the review planted a
  reaction entirely in that bar and the old rule returned "no measurable reaction", or "the news
  was public before the filing" when part of it spilled into the next bar. From here on "after" is
  the bar containing t0 and the five after it, "before" is the six bars that closed before it, and
  the half-life is counted from the start of the bar containing t0. The cost: news that came out
  less than 5 minutes before the filing can no longer be told apart from the filing itself. With
  5-minute bars that cannot be resolved either way. Pass marks and thresholds are unchanged.
  Decided by Claude under Hugh's "whatever" on the defaults; Hugh has not reviewed it.
- Pass mark 4 splits the universe on mean daily dollar volume over each stock's non-event days, not
  all 60 days, so trading around hold-back filings cannot move a stock between halves in the
  explored run. An extension block uses its own days.
- A filing dated just outside a block blocks only the block day that is the weekday next to it.
- Variant 3 counts exhibits numbered EX-99, EX-99.1 and EX-99.01 as the press release exhibit (the
  same exhibit written three ways) and no longer counts EX-99.10 and up.
- The explored period runs once, like the other samples. Each run writes a lock before it reads a
  price, the hold-back refuses to run if the window's bars or filings changed after the explored
  run, and the extension refuses to run until bars reach 2027-02-12 and filings have been
  downloaded again after that date.
- Limits noted by the review and left as they are: an event in the first half hour has a short or
  missing "before" window and drops out of pass mark 2 if it has none; with about 15 days the
  day-clustered t statistic is too generous when a few days hold most events (a true 5% test ran
  near 6%); for a reaction only just above the pass mark 1 threshold, pass mark 3 can read "slow"
  about half the time in a sample the size of the hold-back, because noise alone gives a half-life
  near 65 minutes. A hold-back "slow" with a weak mark 1 should be read with that in mind.

2026-12-12, first event count (filing times and the trading calendar only; no price read):

- S&P 500 alone: 43 included events on 24 days in the explored period and 13 on 8 days in the
  hold-back. Of its 1,714 8-Ks since 2026-09-01, about 95% were accepted before 09:30 or after
  16:00 New York time. The "roughly 225" expected under Assumptions was wrong.
- Variant 4 applied, once: the universe is now the S&P 1500 (the holdings of the SPDR S&P 500,
  S&P MidCap 400 and Portfolio S&P 600 funds as of 2026-12-10), 1,503 tickers. Bars for the added
  1,000 were downloaded on 2026-12-12, a Saturday, so they cover the same 60 days. Every acceptance
  time in the API matches the time in the filing's own header (4,626 original 8-Ks, 0 differences).
- Count after widening: 123 included events on 37 days in the explored period (150 on 30 needed)
  and 33 on 15 days in the hold-back (50 on 12 needed). Both are short of pass mark 5. The
  minimums are not changed. Unless the run's own completeness check moves the counts, both samples
  will read "too few events" and the extension is the first sample that can give a verdict.

2026-12-12, outcome of the explored period and the hold-back. Each ran once, on the same code
(hash f014c5efdcea2385) and the same data, the hold-back straight after the explored period with
nothing changed in between. Full figures are in `results/`.

**First verdict: too few events.** Neither sample reaches pass mark 5, so neither is a pass or a
fail, and the extension is the first sample that can give a verdict. The marks below are reported
as they came out and are not a result.

- Sample. The run's completeness check (all six bars after the filing) removed 20 explored events
  and 7 hold-back events from the first count. Explored: 103 events on 37 days (150 on 30 needed).
  Hold-back: 26 events on 14 days (50 on 12 needed).

| Mark, absolute abnormal return | Explored | Hold-back |
|---|---|---|
| 1. Active: [0, +30] over placebo, t | 1.52, t 2.80, met | 1.65, t 1.57, not met |
| 2. Follows the filing: after minus before, t | 0.20, t 0.83, not met | 0.57, t 1.73, not met |
| 3. Fast: half-life, 90% interval | 55 min (50 to 65), not met | 65 min (45 to 90), not met |
| 4. Broad: both halves positive | met | met |

| Mark, volume (variant 1) | Explored | Hold-back |
|---|---|---|
| 1. Active | 2.17, t 3.07, met | 2.08, t 1.89, not met |
| 2. Follows the filing | 0.05, t 0.09, not met | 0.33, t 1.03, not met |
| 3. Fast | 45 min (35 to 55), not met | 45 min (15 to 70), not met |
| 4. Broad | met | met |

- What the explored curve looks like: the event ratio is already about 1.5 to 1.7 an hour before
  the filing against a placebo near 1.3, rises to about 2.4 in the bar containing the filing and
  the next one, and is still about 1.5 to 1.9 two hours later. Trading on these days is unusual
  before, during and after, with a short bump at the filing. That is why mark 2 is not met and the
  half-life sits near the middle of the two hours.
- Variant 2, explored, descriptive: results filings (item 2.02, 25 events) are the most active and
  are more active in the 30 minutes before the filing (3.34) than after (2.90), against a placebo
  of 1.33. Disclosure 52 events, 1.85 after and 1.49 before; people 15 events, 1.54 and 1.08; deals
  11 events, 1.37 and 0.87. The hold-back has 1 results filing, too few to say anything.
- Variant 3, explored, descriptive: with a press release exhibit (71 events) 2.29 after and 2.03
  before, placebo 1.32; without one (32 events) 1.37 after and 1.25 before, placebo 1.31.
- Nothing is changed in response: the rule, the pass marks, the minimums and the extension end
  date stay as written. The hold-back is used and is not rerun. Bars keep being stored for the
  extension, which runs once after 2027-02-12.

2026-12-12, a consequence of the outcome above, noted the same day. No rule is changed.

- The final verdict needs the explored period and the extension both to pass, and the explored
  period is "too few events". So the final verdict of this study will be "too few events" whatever
  the extension shows. The line in the first event count that called the extension "the first
  sample that can give a verdict" is true of the extension as a sample, not of the study.
- At the explored period's rate (103 events in 44 full days) the extension's 41 full days give
  about 96 events against 100 needed. It is still run once, as written.
