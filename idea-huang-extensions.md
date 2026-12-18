# Idea: four extensions of the Huang case study
Date: 2026-12-17

Written before any figure below was computed, and before the two-year price history was read. It
follows a review that found the published tests too generous: their 1,271 comparison windows
overlap and come from 24 days, they are not matched on time of day, and beta was fitted on days
before, between and after the events.

## What was already known
This is not a blind study. The eight events' price paths, their sharpest five minutes, the earlier
p-values and the November and December correlations had all been seen. The choices below were made
knowing them. What had not been seen is how the same readings look on the other days since December
2024, any pre-story beta from this history, any forecast, any VAR, and any before-and-after
comparison. The tests are therefore confirmatory about the comparison, not about the events.

## Data
- Polygon.io 1-minute bars, 04:00 to 20:00 New York time, adjusted for splits, 2024-12-20 to
  2026-12-16: NVDA, SPY, SMH and the 30 related tickers. Stored in `data/history.sqlite`.
- A minute with no trade carries the last price. A one-minute jump of more than 1% that is undone
  in the next minute is replaced, the same rule as `context.py`, for events and comparisons alike.
- The story period starts with the session of 2026-11-06 (the first report came out after that
  day's close). "Pre-story" means sessions up to 2026-11-05.
- No quotes are stored, so bid-ask spread and order imbalance are not used anywhere.

## 1. Event study (`event_study.py`)
Question: is each event's abnormal move larger than the same clock window on other days?

- Abnormal return: NVDA's log return less beta times SPY's. Beta is the least-squares slope of
  5-minute returns within a session, fitted separately for pre-market, regular hours and
  after-hours on the 60 sessions before the day in question. A return across a night uses the
  regular-hours beta. The intercept is taken as zero. All eight events use the 60 sessions ending
  2026-11-05, so no story day enters any beta.
- Primary reading: the size of the cumulative abnormal return (CAR) from 15 minutes before the
  event's minute to 30 minutes after it, on the trading clock. The 15 minutes allow for timestamps
  known to be late.
- Comparison: the same reading at the same clock time on every pre-story session with 60 earlier
  sessions. One window a day. Earnings days stay in. The p-value is (1 + days at least as large) /
  (1 + days), corrected over the eight events with Holm's method.
- Scaled reading: the same, with each reading divided by the median of the same reading over the 20
  sessions before it, because the story may fall in a more volatile spell. Events are scaled by the
  20 sessions ending 2026-11-05.
- An event **stands out** only if its Holm p-value is 5% or less on both readings.
- Joint test: the eight readings' average percentile, against the same eight-event pattern moved
  as a block to every other place in the pre-story sessions, with its spacing in sessions kept.
- Intervals: the CAR less the 97.5% and 2.5% points of the signed comparison CARs. The average size
  over the eight events gets a bootstrap interval over events, which with eight is only rough.
- Other windows, reported but not used for the verdict: -15 to +5, -15 to +60, -15 to +240, 0 to
  +30; for the weekend event, Mondays only.
- Speed, exploratory: for events that stand out, the minute from which half and 90% of the CAR at
  +30 is reached and held. The comparison days' paths are added to the event's path one at a time
  and the middle 95% of the readings is the interval.

## 2. Volatility forecasts (`volatility.py`)
Question: can NVDA's next 30 minutes of volatility be forecast better than by simple rules, and how
far did volatility after each event exceed the forecast?

- Target: the log of realized variance (the sum of squared 1-minute log returns) in each of the 13
  half hours of a regular session. Half-days are left out. Direction is not modeled: eight events
  cannot train it.
- Features, all known when the half hour starts: realized variance of the last half hour, today so
  far, the same half hour yesterday and over 5 and 22 sessions, and the last 1, 5 and 22 sessions;
  volume against its usual level; NVDA's last absolute return; SPY's and the related tickers'
  realized variance and the spread of the related tickers' returns; the half hour of the day.
- Baselines: the last half hour (persistence), the 22-session average of the same half hour, and
  HAR, a linear regression on the variance averages and the half hour.
- Models: ridge regression and gradient-boosted trees on all features.
- Validation: walk-forward. At least 120 sessions of training, test folds of 21 sessions, one
  session left out between them. Settings are chosen inside each training set by the same scheme.
- Score: QLIKE (primary; a standard loss for variance forecasts) and out-of-sample R-squared of the
  log target. Pre-story sessions only.
- Pass mark: the trees beat HAR if the 95% interval of the QLIKE difference, from a bootstrap over
  sessions, excludes zero.
- Story period: models fitted once on the pre-story sessions. For each event, realized over
  forecast volatility in the first full half hour that starts after it, as a percentile of the
  pre-story out-of-sample errors. Where that half hour is the next open, this is said.

## 3. Spillover (`network.py`)
Question: do NVDA's returns help predict its groups' next returns, and was the network more
connected on the event days?

- Series: regular-hours 5-minute returns, less pre-story beta times SPY, of NVDA and the plain
  average of each of the five groups. Lags do not cross a night.
- Model: a vector autoregression on pre-story sessions, with 1 to 6 lags chosen by BIC.
- Granger tests: NVDA to each group and each group to NVDA, ten Wald tests with standard errors
  clustered by session, corrected together with Holm.
- Spillover index: Diebold and Yilmaz (2012), generalized variance decomposition, 12 steps ahead.
- Event days: the index and NVDA's net spillover on the seven event sessions pooled, against the
  same pattern of seven sessions moved through the pre-story period. Two readings, Holm-corrected.
- Variant: raw returns, without taking SPY out.
- Granger tests are about prediction in time, not cause.

## 4. Stability of the components and clusters (`stability.py`)
Question: did the structure change with the story, and how firm are the clusters?

- Regular-hours 5-minute returns of the 31 tickers, with `structure.py`'s own functions.
- Story block: every session from 2026-11-06 to 2026-12-16. Comparison: every block of the same
  length in the pre-story sessions, each against the pre-story sessions outside it.
- Two readings: the share of the first component, and how far the space of the first three
  components turned (one minus the mean squared cosine of the angles between the spaces). Two-sided
  for the first, one-sided for the second, Holm-corrected together. Blocks overlap, so the number
  that do not overlap is reported, with the smallest p-value it could support.
- Noise edge: 99% point of each ranked eigenvalue when every ticker's sessions are shuffled
  separately, in place of the Marchenko-Pastur edge.
- Clusters: pre-story sessions are resampled 200 times. Reported: the 95% range of the adjusted Rand index
  against the five groups, and how often each group comes out exactly.

## What would count as a negative result
Fewer than four events standing out; the trees not beating HAR; no Granger link from NVDA; no change
in structure. Each is reported as it comes out, and the rules are not changed to alter it.

## Limits known now
- Eight events from one story, several of them linked. Nothing here generalizes to other news.
- The comparison assumes story days would otherwise have looked like earlier days. The scaled
  reading and the block-moved pattern address this only in part.
- Four separate questions are asked. Corrections are made within each, not across them.
- Research only. Nothing here is a trading signal.

## Amendments
2026-12-17, details settled before the first run. The scaled reading needs 15 of its 20 earlier
readings, so its comparison starts a few weeks later than the plain one. On the event days, "more
connected" is tested on one side and NVDA's net spillover on both sides of the moved blocks' median.

2026-12-17, outcome of part 1. One run, in `results/event-study.json`. History: 498 sessions, 470 of
them pre-story, 407 to 410 usable as comparisons. Pre-story beta: 1.61 pre-market (standard error
0.07), 1.85 regular hours (0.08), 2.11 after-hours (0.32).

| Event | CAR, -15 to +30 | 95% interval | Holm p | Scaled, Holm p | Stands out |
|---|---|---|---|---|---|
| Affair confirmed (weekend) | -6.7% | -7.9% to -5.6% | 0.020 | 0.020 | yes |
| Report of the ouster | -3.2% | -3.5% to -2.7% | 0.020 | 0.020 | yes |
| Resignation announced | -4.7% | -5.1% to -4.2% | 0.020 | 0.020 | yes |
| Reinstated | +15.7% | +15.3% to +16.3% | 0.020 | 0.020 | yes |
| Senate hearing | -0.6% | -2.0% to +0.6% | 0.399 | 0.354 | no |
| Report of the late filing | -2.5% | -3.1% to -1.9% | 0.020 | 0.020 | yes |
| Late-filing notice | -0.9% | -1.5% to -0.4% | 0.080 | 0.071 | no |
| Quarterly report filed | +1.1% | +0.3% to +1.5% | 0.080 | 0.053 | no |

- Five of eight stand out. Together the eight are larger than the same pattern placed anywhere
  else in the pre-story sessions (386 places, p = 0.003).
- The choice of window matters. Out to +60 minutes the resignation (0.17 before correction) and the
  late-filing report (0.06) are no longer unusual, and out to +240 neither they nor the ouster report
  is. Of the five, only the weekend and the reinstatement are unusual on every window. The resignation reversed.
- Speed, exploratory: half of the 30-minute CAR was in place within about a minute of the timestamp
  on four of the five, and after 19 minutes on the resignation. Ninety percent took 13 to 28 minutes.
- The interval is the spread of ordinary days around the CAR. It does not cover doubt about the
  timestamps.

2026-12-17, history checked before parts 2 to 4 were run. No ticker has an unadjusted split, and
regular-hours coverage is close to complete (at worst, KLAC has no trade in 9.5% of single minutes). XLE
and XLB hold a few wrong prices before 08:00 on 2025-12-05, the day of their split. No study reads a
related ticker before 09:00, so they were left in.

2026-12-17, outcome of part 2. One run, in `results/volatility.json`: 4,199 half hours on 323 sessions.
The trees beat HAR (QLIKE 0.158 against 0.164, interval of the difference -0.010 to -0.001), so the pass
mark is met, by about 3%. Ridge did better than the trees (0.154). After the events, HAR and the trees
disagree on whether volatility exceeded the forecast, so no reading is drawn from that part.

2026-12-17, outcome of part 3. One run, in `results/network.json`. BIC chose one lag. None of the ten
Granger tests is significant (smallest Holm p = 0.53; 0.33 on raw returns). On the event days the index
was not significantly higher (0.085), and NVDA's net spillover was lower than usual (-13.1 against a
median of -3.8, Holm p = 0.040; 0.004 on raw returns).

2026-12-17, outcome of part 4. One run, in `results/stability.json`. Three components clear the shuffled
edge. Neither the first component's share (Holm p = 0.21) nor the space of the first three (0.94)
changed with the story. Adjusted Rand index 0.56, 0.51 to 0.65 over resamples; no group comes out exactly
in 97.5% of them. The earlier statement that prices "draw three of the five groups" was too strong: on
53 sessions only the hardware partners came out exactly, and on 470 sessions none does.
