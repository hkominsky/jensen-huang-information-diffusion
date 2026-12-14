# Idea: Huang case study
Date: 2026-12-12

## Hypothesis
At each of three moments in the November 2026 Jensen Huang affair (the first report, his
resignation as Nvidia CEO, his reinstatement), at least half of NVDA's market-adjusted price move
over the following 4 hours happened within 5 minutes of the first public timestamp, and less than
10% of it in the hour before.

This is a description of three events, not a trading rule. Nothing is bought or sold.

## Why it should exist
NVDA is one of the most heavily traded stocks in the world and is watched around the clock, so a
headline about its CEO should be priced within minutes, including outside market hours. A slow or
early move would mean either thin pre-market trading or news that was out before the timestamp
used here.

## Prior evidence
Not checked for studies. Press coverage, read on 2026-12-12 before this record was written, gives
daily figures only: shares fell on the first reports, fell sharply on the resignation, and closed
up about 31% on the reinstatement. No intraday price around any of the three moments has been seen.

## The rule
- Events, fixed: (1) the first published report of the affair, around 2026-11-09 or 11-10;
  (2) the resignation, 8-K accepted by EDGAR on Thu 2026-11-12 08:52:41 New York time;
  (3) the reinstatement, 8-K accepted on Mon 2026-11-23 08:57:54. Both filings carry a press
  release and both landed before the market opened.
- Clock t0 for each event: the earliest public timestamp that can be verified, taken from the
  company's press release, the first news or wire report, and the EDGAR acceptance time. The three
  t0 values and their sources are written into this record before any intraday price is read. If
  no earlier time can be verified for events 2 and 3, t0 is the EDGAR acceptance time.
- Prices: NVDA, 1-minute bars including pre-market and after-hours (04:00 to 20:00). A minute with
  no trade carries the last price. Event 1 predates the stored 1-minute bars and uses 5-minute bars.
- Market adjustment: NVDA's log return minus SPY's over the same bar.
- Window: 60 minutes before t0 to 240 minutes after, across the pre-market open if it falls inside.
- Total move: cumulative adjusted return from the last bar before t0 to t0 + 240 minutes.
- Reported per event: minutes until 10%, 50% and 90% of the total move was first reached and
  stayed reached; the adjusted move in the hour before t0 as a share of the total; the size of
  the total move; volume per minute against the same clock time on the 10 trading days after
  (5 days for event 3 if fewer are clean). One chart per event.

## Data needed
- Stored on 2026-12-12 in `data/case-nvda.sqlite`, not yet looked at: 1-minute bars with extended
  hours for NVDA, SPY, QQQ, SMH and AMD from 2026-11-12 08:41 (11 minutes before the resignation
  filing; Yahoo serves 30 days) to 2026-12-11, and 5-minute bars with extended hours from
  2026-09-18. Yahoo Finance, unadjusted.
- Timestamps: EDGAR, the company's newsroom, and the earliest dated news reports.
- No hold-back is possible: three events, each seen once.

## Costs and frictions
Not applicable: no trades. The frictions are measurement ones: pre-market trading is thin, the
true first-public time may be earlier than any timestamp found, and event 1 has only 5-minute bars.

## Benchmark
SPY over the same minutes. NVDA is itself a large part of SPY, which pulls the adjusted move
slightly toward zero; this is noted, not corrected.

## Pass marks
Per event, written before any intraday price was seen:
- "Fast": 50% of the total move within 5 minutes of t0 and 90% within 30 minutes.
- "Not early": the hour before t0 holds less than 10% of the total move.
- An event with a total adjusted move smaller than 1% is reported as "no clear move" and gets no
  speed reading.
There is no overall statistical test. Three events cannot support one, and the write-up says so.

## What would falsify it
An event that is not fast, or is early, is reported as that. The timestamp, the window and the
thresholds are not changed afterward to make it read differently.

## Variants allowed
Three, fixed now:
1. SMH (semiconductor fund) in place of SPY as the adjustment, shown beside the main result.
2. AMD over the same windows, to show whether the news moved a close peer.
3. Up to two further moments on the same rule, if added to this record with their t0 before their
   prices are read: the congressional testimony and the report of the delayed quarterly filing.

## Practical limits
- Research only. It produces no signal and is not to be traded on.
- Free data only.
- The result describes these three events. It says nothing about how fast prices absorb news in
  general; the filing study is for that.

## Assumptions
- Chosen by Hugh on 2026-12-12: look at how fast the price changed at the first news, the
  resignation and the reinstatement.
- Defaults filled in on his behalf: SPY as the adjustment; the 60 minutes before and 240 after;
  the 10%, 50% and 90% points; the "fast" and "not early" thresholds; the 1% floor; the three
  variants; EDGAR acceptance as the fallback clock.
- Results already known when this was written: daily price moves as reported in the press (see
  Prior evidence). The direction and rough size of each move were therefore known; the timing
  within the day was not.
- Dates of the events are from press coverage and EDGAR. The date and time of the first report
  has not been pinned down yet.

## Amendments
2026-12-12, before any intraday price was read. The measurement had been run on made-up prices only.

- Hugh chose to include more moments as needed and to keep the study in the public repo.
- The events and their clocks, now fixed (New York time):

| Event | t0 | Source | Confidence |
|---|---|---|---|
| Affair confirmed, board opens investigation | Sun 2026-11-08 15:12 | CNBC, published time | medium |
| Report that the board was preparing to remove him | Wed 2026-11-11 17:40 | Wall Street Journal, time as cited by another outlet | medium, approximate |
| Resignation announced | Thu 2026-11-12 08:52:41 | EDGAR 8-K acceptance | high |
| Reinstated as CEO | Mon 2026-11-23 08:57:54 | EDGAR 8-K acceptance | high |
| Senate Banking Committee hearing | Thu 2026-12-03 10:00 | committee schedule | high for the start, but a hearing is not one moment |
| Report that the quarterly filing would be late | Fri 2026-12-04 08:58 | reporter's post on X, time from search results | medium |
| Company files its late-filing notice | Fri 2026-12-04 16:45:13 | EDGAR NT 10-Q acceptance | high |
| Delayed quarterly report filed | Wed 2026-12-09 16:39:34 | EDGAR 8-K acceptance | high |

- Left out, with the reason. The first report of all (New York Times, 2026-10-29) and the
  Financial Times report that the relationship was romantic (evening of Fri 2026-11-06): no
  publication time could be verified for either, so no speed can be measured. The Friday report
  is inside the weekend gap that the first event measures. The House Intelligence Committee
  hearing (2026-12-10): closed session, no verified start time.
- The story was public in stages. The resignation was reported the evening before the filing,
  and the late filing was reported the morning before the company's notice. Those two official
  moments are kept, and the "not early" reading is how that shows up.
- Minutes are counted on the trading clock, 04:00 to 20:00. Hours when trading is shut are
  skipped. When t0 falls while trading is shut, minute 0 is the first minute it reopens and the
  baseline is the last price before it shut.
- Normal volume for a minute is the median for that clock minute over the 10 nearest stored
  trading days with no event, before or after, in place of "the 10 trading days after": the later
  events do not have 10 days after them. Events before the stored 1-minute bars get no volume
  reading.
- 1-minute bars start 11 minutes before the resignation filing. Earlier minutes use 5-minute bars,
  so the first two events are read to the nearest 5 minutes.

2026-12-12, outcome. One run, after the event times above were committed. Figures are in
`results/case-huang.json` and charted in `report/huang.html`.

Readings as fixed in advance (NVDA against SPY, four hours from the timestamp):

| Event | Four-hour move | Half done | 90% done | Hour before, share of move | Reading |
|---|---|---|---|---|---|
| Affair confirmed (weekend) | -6.8% | 5 min | 135 min | 0% | not fast |
| Report of the ouster | +1.0% | | | | no clear move |
| Resignation announced | +4.4% | 82 min | 225 min | -44% | not fast |
| Reinstated | +5.7% | 45 min | 52 min | 210% | not fast, moved early |
| Senate hearing | +0.1% | | | | no clear move |
| Report of the late filing | -2.6% | 1 min | 182 min | 19% | not fast, moved early |
| Late-filing notice | -2.2% | 224 min | 240 min | -2% | not fast |
| Quarterly report filed | +1.0% | 221 min | 235 min | 136% | not fast, moved early |

No event reads "fast" on the rule as written. That is not because the price was slow. Looking at
the paths after the run shows two things the rule did not allow for:

- **The price moved before the timestamps.** Reinstatement: NVDA went from 136.0 to 149.7 in the
  single minute 08:55, and to 160.0 by 08:59, while the 8-K was accepted at 08:57:54. Resignation:
  the fall began at 08:49, about four minutes before the 8-K at 08:52:41. Ouster: the price fell
  from 174.6 to 158.8 between 16:50 and 17:30 in two steps, before the 17:40 used here. The
  announcements were public a few minutes before the filings, and the newspaper report earlier
  than the time another outlet cited. The timestamps are left as fixed.
- **A share of the four-hour move means little when the move reverses.** After the resignation the
  price fell about 5% by the open and then recovered all of it within 45 minutes, ending four
  hours higher than it started. "Half done at 82 minutes" describes the rebound, not the news.

Added after seeing the results, as a description and not a reading: the sharpest five minutes in
each window, shaded on the charts. Reinstatement +14.7% from 08:55 (against SPY, log), with +8.7%
in one minute. Report of the late filing -2.5% from 08:56, the post being timed 08:58. Weekend
news -5.3% in the first five minutes of Monday's pre-market, the whole gap at once.

What it shows, for these events only: when the news was a surprise, most of the move took one to
five minutes, in pre-market or after-hours trading as readily as in the regular session. The
official timestamps (EDGAR acceptance) ran a few minutes behind the price, the same weakness the
filing study found. Volume is not reported: Yahoo gives none outside 09:30 to 16:00.

2026-12-12, housekeeping, after the outcome. No reading is changed.

- At Hugh's choice this case study is now the whole project. The broader study of 8-K filings it
  sat beside ("the filing study" above) was removed from the repo and is in the git history.
- The charts moved to `report/index.html`.
- Minute bars for NVDA, SPY, QQQ, SMH and AMD keep being stored twice a week (`case/capture.py`),
  so a later turn in the story can be added. A new event goes into this record with its
  timestamp and source before its prices are read, and into `case/events.json`.

2026-12-12, engineering changes after a code review. No reading is changed: the measurement was
rerun on the same stored bars and every figure in `results/case-huang.json` is identical to the
outcome above.

- Renamed: the package `case` is now `huang_diffusion`, and `case/huang.py` is
  `huang_diffusion/measure.py`. The project is named "Jensen Huang information diffusion". Paths in the entries above are as they were
  when written.
- Correction to the wording of the rule, not to the code. "The hour before t0" has always been
  measured from the close of the window's first minute to the close of the last minute before
  minute 0, which is 59 minutes, not 60. The code is left as it ran.
- Volume is no longer computed or stored. It was never reported (Yahoo gives none outside 09:30
  to 16:00) and the chart for it was never drawn.
- Each event in the results now carries an `input` entry: a SHA-256 of the minute prices it was
  measured on and the number of stored bars in its window.
- A half-day is now read from the bars (a day whose last SPY bar starts before 17:00) and its
  trading clock ends at 17:00 in place of 20:00. Among the stored days that is 2026-11-27. No
  window of the eight events touches it. A later event near a half-day will be counted on the
  shorter clock.
- An event with no clear move now stores its speed fields as empty rather than leaving them out.

2026-12-12, additions and corrections after a review of the method. No reading is changed:
`results/case-huang.json` is identical, and the measurement was rerun to check it.

Notes on the readings above, from the stored bars:

- Four windows run across closed hours, and the minutes in the outcome table are trading minutes.
  The late-filing notice's window ends on Monday 04:44, so "half done at 224 min" is Monday 04:28,
  after a weekend. The quarterly report's half (221 min) is 04:19 the next morning. The ouster
  report's window ends at 05:39 the next morning.
- "Hour before, 0%" on the weekend event is no data, not no move: no NVDA bar is stored after
  18:55 on Friday 2026-11-06. On 27 of the 60 stored days the 5-minute bars end at 18:55.
- "The official timestamps ran a few minutes behind the price" holds for the two filings that
  carried a press release (resignation, reinstatement). On the late-filing notice (16:45:13) the
  fall began in the 16:45 bar, and on the quarterly report (16:39:34) the move came in the 16:40
  bar. Two of the four filing times were right to the minute.
- "Moved early" only catches a move in the same direction as the four-hour move. Before the
  resignation the price moved 2% the other way in the hour before and reads "not early".
- The README said the weekend news was "fully in the price at Monday's first pre-market trade".
  That was wrong and is corrected: the first trade was 181.00 against 188.08 on Friday (-3.8%),
  and the four-hour fall was 6.0% before the market is taken out.
- Two of the sharpest-five-minutes figures describe something other than the news. The
  resignation's is the rebound at the 09:30 open. The quarterly report's starts at the bottom of
  a one-minute dip (132.85, 128.89, 134.49 on consecutive closes).
- No split or dividend falls inside a window. NVDA went ex-dividend on 2026-12-02 ($0.25) and no
  window crosses that morning. The 5-minute close equals the last 1-minute close in every bar
  where both are stored.
- Yahoo's after-hours bars hold wrong prices: 12 SPY closes between 16:00 and 17:15, on 8 of the
  21 days with 1-minute bars, sit 1% to 7% from the minutes on both sides (689.14 between 739.68
  and 739.80 on 2026-11-16 at 16:58). The download's checks do not catch them. None is inside an
  event window. Stored bars are left as they are.

Added, as descriptions and not readings (`huang_diffusion/context.py`, `results/context.json`,
table at the foot of the chart page):

- Ordinary windows. The four-hour move, the sharpest five minutes and the first 30 minutes,
  measured the same way on every window from 2026-11-12 to 2026-12-11 that holds no minute of an
  event window, starting 15 minutes apart: 1,086 windows, 55 of which fit end to end. Prices that
  jump more than 1% and come back within a minute are replaced by the minute before (12 SPY, 3
  NVDA). Median four-hour move 1.1% (95th percentile 4.2%); sharpest five minutes 1.2% (2.7%);
  first 30 minutes 0.3% (1.4%). 55% of ordinary windows clear the 1% floor, so the floor does not
  separate a move from noise in these weeks.
- Share of ordinary windows with a move at least as large as the event's:

| Event | Four hours | Sharpest 5 minutes | First 30 minutes |
|---|---|---|---|
| Affair confirmed (weekend) | none | none | none |
| Report of the ouster | 55% | 2% | 3% |
| Resignation announced | 3% | none | 1% |
| Reinstated | under 1% | none | none |
| Senate hearing | 97% | 44% | 31% |
| Report of the late filing | 17% | 12% | 2% |
| Late-filing notice | 23% | 22% | 14% |
| Quarterly report filed | 54% | 3% | 7% |

- Two other comparisons for the four-hour move. With NVDA's own 4.99% weight taken out of SPY
  (State Street holdings, 2026-12-11) every move is about 5% larger. With SPY's move multiplied
  by 2.0 (the slope of NVDA's 5-minute returns on SPY's, regular session, outside the event
  windows) the signs are the same and the sizes shift by up to a point: late-filing report -1.6%
  in place of -2.6%, quarterly report +1.8% in place of +1.0%.
- Limits of the comparison: 20 trading days, from the same weeks as the story and so more
  volatile than usual for NVDA; windows overlap; the first two events are on 5-minute bars and the
  ordinary windows on 1-minute bars. The ordinary windows stop at 2026-12-11 so later downloads
  do not change them.

Not done: a second clock from better timestamps (the press release's own time, the article's
published time in the page source, the time encoded in a post's ID), a shorter window fixed in
advance for later events, and a test that picks the first abnormal minute from the prices. Each
would be a new addition with its own entry here.

2026-12-12, chart page redrawn. No reading is changed and neither result file is touched. The
page now opens with the eight events on one clock, each with its path, sharpest five minutes
and four-hour move; picking one shows its chart. The
readings fixed in advance and the other comparisons are two tables at the foot, followed by
three one-line findings taken from the outcome above.
The switch to the SMH comparison is gone from the charts; its four-hour figures are in the
second table.

2026-12-12, more tickers stored. No reading is changed. The download now also stores minute bars
for the 29 companies and sector funds of the spillover study (`idea-huang-spillover.md`). The
measurement here still reads only NVDA, SPY, SMH and AMD.

2026-12-12, one page. No reading is changed. The spread to other companies and sectors is now
part of `report/index.html`, under each event's chart, and its two findings are added to "What
it shows". A separate study of earnings announcements across about 1,500 companies, built the
same day by mistake, was removed with its record, code, results and page.

2026-12-12, two tables taken off the chart page. No reading is changed. The readings fixed in
advance and the four-hour moves against other comparisons are no longer shown on
`report/index.html`. They are in the outcome table above, in `results/case-huang.json` and in
`results/context.json`.

2026-12-12, the chart page reads every event at 1 minute. No reading is changed. Yahoo's 1-minute
bars began on 2026-11-12, so the first two events (and the start of the third) had been read from
5-minute bars, and their "sharpest five minutes" was a single bar. Polygon.io's 1-minute bars
reach all eight events. `python -m huang_diffusion.context` now also writes
`results/case-huang-minute.json`: the same measurements and the same ordinary-window comparison,
taken from those bars (1,271 ordinary windows from 2026-11-06). The chart page shows these. The
readings fixed in advance, and the figures above, stay in `results/case-huang.json` and
`results/context.json`.

What differs from the published figures:

| Event | Sharpest five minutes, published | From 1-minute bars |
|---|---|---|
| Affair confirmed (reopening) | -5.3% | -6.2% |
| Report of the ouster | -4.1% | -5.7% |

The other six events agree within 0.1 percentage point on the sharpest five minutes and the
four-hour move, and every reading fixed in advance comes out the same from these bars. The
reopening figure is larger because Polygon has NVDA trades up to 19:59 on the Friday, where Yahoo
had none after 18:55. In the ouster window one NVDA minute is flagged as a print that jumped and
came back, in thin after-hours trading, so its -5.7% is less sure than the rest.

2026-12-12, the biggest single minute. An addition; no reading is changed. With 1-minute bars for
every event, the chart page's headline figure is now the largest one-minute move in each window,
set against the largest one-minute move in each ordinary window, with the sharpest five minutes
kept beneath it. Both are in `results/case-huang-minute.json`. Like the sharpest five minutes it
was chosen after the outcome and is a description. One minute is easier for a single bad print to
create than five: the ouster report's -5.5% is the minute flagged above, and the late-filing
notice's largest minute (+1.5%) came over three hours after the filing.


2026-12-14, formal tests of the ordinary-window comparison. An addition; no reading is changed.
The comparison above gave, for each event, the share of ordinary windows that moved as much, and
the README read five of the eight as standing out by eye. `huang_diffusion/significance.py`
(`results/significance.json`) turns that into tests. Like the comparison, they were chosen after
the outcome.

- Randomization test. The null is that an event window is one more draw from the ordinary
  windows, so its p-value is (1 + ordinary windows at least as large) / (1 + ordinary windows).
  The smallest possible value is 1/1,272 = 0.0008 on Polygon's 1-minute bars (1,271 windows) and
  1/1,087 = 0.0009 on Yahoo's (1,086).
- Picking the measure afterwards is paid for. Each event is judged on the smallest of its three
  p-values, and that is set against the smallest of the three for every ordinary window.
- Eight events, so the eight resulting p-values are corrected with Holm's method (any false
  finding held to 5%) and with Benjamini-Hochberg (the share of false findings held to 5%). The
  two agree on every basis.
- Market taken out two ways: NVDA minus SPY, as published, and a market model, NVDA's log price
  less alpha and beta times SPY's. Alpha and beta come from a least-squares fit of 5-minute
  returns, regular session, outside the event windows (beta 2.11, alpha -0.006% per 5 minutes, on
  the 1-minute bars).
- A z-test on the signed four-hour move, scaled by the standard deviation of ordinary windows.
  6.5% of ordinary windows lie beyond 1.96, not 5%, so its normal p-values are a little too small.
- Each test is also run with the events read from prices with reverting prints replaced, as the
  ordinary windows are. No figure changes: the one such print in an event window (the ouster
  report, 04:07) is outside its sharpest five minutes.

P-values on 1-minute bars with the market model, and the Holm figure on the published basis
(Yahoo's bars, NVDA minus SPY):

| Event | Four hours | Sharpest 5 minutes | First 30 minutes | Most unusual of the three | After Holm | Four-hour z | Published basis, after Holm |
|---|---|---|---|---|---|---|---|
| Affair confirmed (weekend) | 0.0008 | 0.0008 | 0.0008 | 0.0008 | 0.0063 | -4.9 | 0.0074 |
| Report of the ouster | 0.416 | 0.0008 | 0.024 | 0.0008 | 0.0063 | +0.8 | 0.188 |
| Resignation announced | 0.025 | 0.0008 | 0.0016 | 0.0008 | 0.0063 | +2.4 | 0.0074 |
| Reinstated | 0.0008 | 0.0008 | 0.0008 | 0.0008 | 0.0063 | +3.1 | 0.0074 |
| Senate hearing | 0.987 | 0.413 | 0.255 | 0.507 | 0.616 | +0.0 | 0.622 |
| Report of the late filing | 0.436 | 0.093 | 0.020 | 0.051 | 0.167 | -0.7 | 0.156 |
| Late-filing notice | 0.184 | 0.181 | 0.136 | 0.308 | 0.616 | -1.3 | 0.622 |
| Quarterly report filed | 0.180 | 0.016 | 0.083 | 0.042 | 0.167 | +1.4 | 0.254 |

What it says:

- Four events survive the correction: the confirmed affair, the ouster report, the resignation and
  the reinstatement. The ouster report survives only on 1-minute bars. On Yahoo's bars its window
  is read at 5 minutes, its most unusual size has p = 0.047, and it does not survive (0.188).
- The "fifth" is not settled. Before the correction, five or six events clear 5% depending on the
  bars and the adjustment, and which one is fifth changes. It is the late-filing report on the
  published basis (0.031) and the quarterly report with the market model on 1-minute bars (0.042,
  with the late-filing report at 0.051). Neither survives Holm. The README's "five of the eight"
  is better read as four, with one or two at the edge.
- The Senate hearing and the late-filing notice are ordinary on every basis.
- Five or more of eight clearing 5% by chance would happen with probability 1.5e-5 if the eight
  were independent draws from the ordinary windows.
- Using only windows that do not overlap (66 on 1-minute bars) gives independent draws, but the
  smallest possible p is then 0.015, too coarse to survive a correction for eight events. The four
  events above all reach that floor.

Limits of the tests: the null treats an event window as exchangeable with ordinary windows from the
same four or five weeks. Seven of the eight begin in pre-market or after-hours trading, which is
thinner than the average ordinary window, so the tests lean toward finding a difference. The
events were picked because they were news, so the binomial figure says little beyond the four
individual results.
