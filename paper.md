# How fast did Nvidia's price absorb the news about its CEO, and did the news spread?

A case study of eight events, November and December 2026. Every number comes from the files in
`results/`. The rules are in `idea-huang-extensions.md`, written before these results.

## Summary

- Five of eight events moved NVDA more than the same clock time does on about 410 earlier days
  (Holm-adjusted p = 0.02 each). Together the eight are unusual at p = 0.003.
- On four of those five, half of the 30-minute move was in place within about a minute of the
  timestamp. Ninety percent took 13 to 28 minutes.
- Gradient-boosted trees forecast NVDA's next half hour of volatility slightly better than a
  standard linear benchmark. Ridge regression on the same features did better still.
- No evidence was found that NVDA's 5-minute returns help predict its related stocks' next returns,
  or the reverse.
- Three common components in 31 tickers hold up over two years and did not turn during the story.
  The clusters match the hand-picked industry groups only in part.

## 1. Motivation

When news about a company breaks, how long does its price take to absorb it, and do linked companies
follow at once or later? The Huang story offers dated moments, some stamped to the second by the SEC.
It is one story about one very heavily traded stock, so it can show how these events went, not how
news is absorbed in general.

An earlier version of this project tested the events against 1,271 windows from 24 days. Those
windows overlapped and were not matched on time of day, and beta was fitted on days that included the
story. This paper replaces those tests.

## 2. Data

Polygon.io 1-minute bars, 04:00 to 20:00 New York time, adjusted for splits, from 2024-12-20 to
2026-12-16: 498 sessions, 470 of them before the story began on 2026-11-06. Tickers: NVDA, SPY, 20
related companies in four groups, and 10 sector funds. Minutes without a trade carry the last price.
No quotes were available, so bid-ask spread and order imbalance are not used.

Event times come from SEC acceptance stamps (four events), press reports and a committee schedule.
Some press times are approximate, and some filings came minutes after the news was public.

## 3. Methods

**Event study.** The abnormal return is NVDA's log return less beta times SPY's. Beta is fitted on the
60 sessions before each day, separately for pre-market, regular and after-hours trading. The reading
is the size of the cumulative abnormal return (CAR) from 15 minutes before to 30 minutes after the
event. It is compared with the same clock window on every earlier session, one window a day, and
again after dividing by its recent typical size. An event stands out if its Holm-adjusted p-value is at
most 5% on both. A joint test moves the whole eight-event pattern through the earlier sessions.

**Volatility forecasts.** The target is the log of realized variance in each half hour of the regular
session. Fourteen features use only earlier minutes: past variance at several horizons, volume, SPY and
related-stock variance, and time of day. Ridge regression and gradient-boosted trees are compared with
persistence, the recent average of the same half hour, and HAR, a linear regression on past variance.
Scoring is walk-forward with a one-session gap and settings chosen inside each training set. The
measure is QLIKE, a standard loss for variance forecasts (lower is better). Intervals resample sessions.

**Spillover.** A vector autoregression on 5-minute returns of NVDA and the five groups, net of SPY.
Granger tests use errors clustered by session. The Diebold-Yilmaz index measures how much of each
series' forecast error comes from shocks to the others.

**Stability.** The 28 story sessions are compared with every 28-session block before them, on the first
component's share and on the space of the first three components. The noise threshold comes from
shuffling each ticker's sessions separately. Clusters are recomputed on 200 resamples of the sessions.

## 4. Results

### 4.1 Event study

| Event | CAR | 95% interval | Holm p | Scaled, Holm p | Stands out |
|---|---|---|---|---|---|
| Affair confirmed | -6.7% | -7.9% to -5.6% | 0.020 | 0.020 | yes |
| Report of the ouster | -3.2% | -3.5% to -2.7% | 0.020 | 0.020 | yes |
| Resignation | -4.7% | -5.1% to -4.2% | 0.020 | 0.020 | yes |
| Reinstatement | +15.7% | +15.3% to +16.3% | 0.020 | 0.020 | yes |
| Senate hearing | -0.6% | -2.0% to +0.6% | 0.399 | 0.354 | no |
| Report of the late filing | -2.5% | -3.1% to -1.9% | 0.020 | 0.020 | yes |
| Late-filing notice | -0.9% | -1.5% to -0.4% | 0.080 | 0.071 | no |
| Quarterly report | +1.1% | +0.3% to +1.5% | 0.080 | 0.053 | no |

Half of the move was in place within about a minute on four of the five events that stand out, and
after 19 minutes on the resignation. Of the five, only the first event and the reinstatement are still
unusual four hours later. The resignation reversed within the hour.

### 4.2 Volatility forecasts

4,199 half hours on 323 sessions, 2025-07-24 to 2026-11-05, all out of sample.

| Model | QLIKE | R-squared | QLIKE less HAR, 95% interval |
|---|---|---|---|
| Persistence | 0.553 | -0.04 | +0.358 to +0.424 |
| Same half hour, 22 sessions | 0.323 | 0.41 | +0.117 to +0.212 |
| HAR | 0.164 | 0.722 | |
| Ridge | 0.154 | 0.740 | -0.015 to -0.005 |
| Boosted trees | 0.158 | 0.734 | -0.010 to -0.001 |

The trees pass the mark set in advance, by about 3%. Ridge gains about 6%, so the added features help
more than the added flexibility.

Volatility after the events is not settled. The two models read for this, HAR and the trees, often
disagree: after the reinstatement, realized volatility was 0.7 times HAR's forecast and 1.7 times the
trees'. Four of the eight readings also start at a later market open, up to 65 hours after the news.

### 4.3 Spillover

None of the ten Granger tests is significant (smallest Holm p = 0.53), and lagged returns explain less
than 0.2% of any series. At five minutes, whatever passes between these stocks passes within the bar.

On event days NVDA gave less to the network, net of what it received, than usual (-13 against a usual
-4, Holm p = 0.04; 0.004 on raw returns). With lags this weak, the index mostly reflects same-bar
correlation, so this says NVDA moved more on its own, not that others led it. The total index was not
significantly higher (p = 0.08).

### 4.4 Stability

Three components exceed the shuffled threshold (eigenvalues 12.7, 3.9 and 2.0 against 1.13, 1.09 and
1.07). The first explains 41% of variance before the story. During the story its share was 52%,
within the usual range for a block that long (Holm p = 0.21), and the three-component space did not
turn (p = 0.94).

Agreement between the clusters and the five industry groups is moderate (adjusted Rand index 0.56, 95%
of resamples between 0.51 and 0.65). No group comes out exactly in 97.5% of resamples. The two chip
groups largely merge.

## 5. Limitations

- Eight linked events from one story. Nothing here generalizes to other companies or news.
- The events' price paths were known before the window and tests were chosen. Only the comparison
  days, forecasts and network results were unseen.
- The result depends on the window. To +60 minutes, the resignation and the late-filing report are no
  longer unusual.
- With about 410 comparison days, the smallest possible p-value is 0.0024, or 0.02 after correction for
  eight events. The five events sit at or next to that floor, so their p-values do not rank them.
- Comparison days are assumed to be like story days apart from the news. Scaling by recent size covers
  this only in part.
- The moved blocks in parts 3 and 4 overlap. In part 4 only 16 do not, which could support no p-value
  below 0.06, so a modest change in structure could have been missed.
- The speed readings are exploratory, and their intervals do not cover errors in the timestamps.
- Corrections are made within each study, not across the four.

## 6. Conclusion

The large surprises were priced quickly: half within about a minute, most within half an hour, with one
clear reversal. Related stocks moved in the same five minutes or not at all, as far as these data
show. Volatility can be forecast modestly better with more features, and a linear model was enough.

## References

- Corsi, F. (2009). A simple approximate long-memory model of realized volatility. *Journal of
  Financial Econometrics*, 7(2), 174-196.
- Diebold, F. X., and Yilmaz, K. (2012). Better to give than to receive: Predictive directional
  measurement of volatility spillovers. *International Journal of Forecasting*, 28(1), 57-66.
- MacKinlay, A. C. (1997). Event studies in economics and finance. *Journal of Economic Literature*,
  35(1), 13-39.
- Patton, A. J. (2011). Volatility forecast comparison using imperfect volatility proxies. *Journal of
  Econometrics*, 160(1), 246-256.
