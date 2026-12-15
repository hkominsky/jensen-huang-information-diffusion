# Idea: Huang news spillover
Date: 2026-12-12

## Hypothesis
At the five big moments of the Huang news, the move in NVDA reached related companies and then
other sectors with a delay that grows with distance from NVDA: chip designers respond in the same
five minutes, suppliers, hardware partners and big customers later, and other sectors last and
least, measured over the 30 minutes after each timestamp.

This is a description of five events. It is not a trading rule and nothing is bought or sold.

## Why it should exist
Gradual information diffusion across linked companies: investors who follow NVDA react first, and
those who follow its suppliers, customers and unrelated sectors work out what the news means for
them later (Hong and Stein, 1999; Cohen and Frazzini, 2008, on customer and supplier links;
Menzly and Ozbas, 2010, across industries). Those studies found delays of days to weeks in
monthly data. Against that: index funds and arbitrage link these prices within seconds.

## Prior evidence
From memory, not searched for this record. Already seen in this repo: AMD's and SMH's four-hour
moves in each NVDA window (in `results/case-huang.json`), and that SPY rose about 0.9% in the
same minute as NVDA on the reinstatement. No price of any other company or sector fund in these
windows has been looked at; the bars were downloaded today and only counted.

## The rule
- Events: the five whose NVDA move stood out against ordinary windows in the case study: affair
  confirmed (reopening Mon 2026-11-09 04:00), report of the ouster (Wed 11-11 17:40), resignation
  (Thu 11-12 08:52:41), reinstatement (Mon 11-23 08:57:54), report of the late filing (Fri 12-04
  08:58). Timestamps as fixed in `huang_diffusion/events.json`.
- Groups, by distance from NVDA, fixed now:
  1. Chip designers: AMD, AVGO, INTC, QCOM, MRVL, MU
  2. Chip makers and equipment: TSM, ASML, AMAT, LRCX, KLAC
  3. AI hardware partners: SMCI, DELL, ANET, VRT
  4. Big customers: MSFT, META, GOOGL, AMZN, ORCL
  5. Other sectors (funds): XLF, XLV, XLE, XLI, XLP, XLU, XLY, XLB, XLRE, XLC
- Prices: Yahoo Finance 5-minute bars with pre-market and after-hours trading, for every event
  and ticker (1-minute bars for the new tickers start too late for the first three events). The
  last close is carried through a bar with no trade. Trading clock 04:00 to 20:00 as in the case
  study.
- Returns: plain log returns, with no market taken out, because SPY holds NVDA and most of these
  companies.
- Window: from the close of the bar ending 60 minutes before the timestamp's bar (the base) to
  4 hours after. Reading points: the close of the timestamp's own 5-minute bar ("at once"), 30
  minutes later, and 4 hours later.
- A ticker is in its group's average for an event only if at least half of the window's 5-minute
  bars are stored for it. The group move is the plain average of its members.
- Clear response: the group's move from the base to +30 minutes is at least twice the standard
  deviation of the same 90-minute move over ordinary windows (every third bar from 2026-09-18 to
  2026-12-11, leaving out any window that touches one of the case study's eight event windows;
  bars that jump more than 1% and come back in the next bar are replaced first).
- Reported for each event and group: the move at the three reading points; whether the response
  is clear; pass-through, the group's +30 move as a share of NVDA's; and for clear responses the
  lag, minutes from when NVDA reached and held half of its +30 move to when the group did.
- Across the five events: how many clear responses each group had, its pass-through (sum of
  moves signed by NVDA's direction, divided by the sum of NVDA's), and its median lag.

## Data needed
Stored today in `data/case-nvda.sqlite`: 5-minute bars from 2026-09-18 for the 29 new tickers,
beside the five already there. Yahoo keeps 5-minute bars for 60 trading days, so this could not
wait. No hold-back: five events, each seen once.

## Costs and frictions
Not applicable: no trades. Measurement frictions: four of the five events fall before 09:30 or
after 16:00, when sector funds and some stocks barely trade, and a price that has not traded
looks like a slow response. The half-of-bars rule and the count of members used are there to
show this.

## Benchmark
NVDA itself: each group's size and timing is set against NVDA's in the same window.

## Pass marks
Written before any of the new prices was read.
- "Reached": a group has a clear response in at least 3 of the 5 events.
- "Spreads outward with delay": median lag does not fall from group 1 to group 5 among the
  groups reached, and the furthest group reached lags NVDA by at least 10 minutes.
- "Spreads at once": every group reached has a median lag of 5 minutes or less.
- "Mixed": anything else.

## What would falsify it
Every group reached responding within the same 5-minute bar as NVDA, or no group beyond chip
designers being reached. Either is reported as that.

## Variants allowed
Two, fixed now: (1) the same readings on each ticker alone, shown beside its group;
(2) reading points at +60 minutes in place of +30.

## Practical limits
- Research only. It produces no signal and is not to be traded on.
- Free data only. Five minutes is the finest bar that covers all five events.
- It describes five events in one story.

## Assumptions
- Asked for by Hugh on 2026-12-12: show how the Huang news diffused to other companies and
  sectors after the news broke, for the big events.
- Defaults filled in on his behalf: which five events count as big; the groups and tickers; plain
  returns; the base an hour before; the reading points; the clear-response threshold; the lag
  measure; the pass marks; the two variants.
- Results already known when this was written: see Prior evidence.

## Amendments
2026-12-12, outcome. One run. Figures are in `results/spillover.json` and charted in
the lower half of `report/index.html`.

Clear responses and timing over the five events (30 minutes after the timestamp):

| Group | Clear responses | Share of NVDA's move | Typical delay behind NVDA |
|---|---|---|---|
| Chip designers | 1 of 5 | 25% | same 5 minutes |
| Chip makers and equipment | 2 of 5 | 30% | 10 minutes |
| AI hardware partners | 2 of 5 | 44% | 12.5 minutes |
| Big customers | 1 of 5 | 8% | same 5 minutes |
| Other sectors | 0 of 5 | -1% | none |

No group had a clear response in 3 of the 5 events, so the reading fixed in advance is **no group
reached**, and the +60 minute variant reads the same.

What it shows, for these five events:

- Only the reinstatement clearly reached every related group. NVDA rose 17.2% in the timestamp's
  5-minute bar; chip designers rose 4.7%, chip makers 6.7%, hardware partners 5.2% and big
  customers 2.2% in the same bar. Hardware partners took one more bar to reach half of their
  move. That is spread within five minutes, not gradual diffusion.
- On the report of the ouster, chip makers and hardware partners responded clearly and about 20
  minutes behind NVDA, in after-hours trading. This is the one case that looks like a delay.
- The other three events did not clear the bar in any group, though hardware partners moved
  about 45% as far as NVDA on the resignation.
- Size fell with distance only roughly: hardware partners matched the most of NVDA's move, then
  chip makers, chip designers and big customers. Other sectors did not move at all.

Limits found in the run: the clear-response bar is strict, because the ordinary windows it is
drawn from include ones that run across a night; on the weekend and the ouster events only one of
the ten sector funds had enough bars stored to count; and a 5-minute bar cannot show a delay
shorter than itself.

2026-12-12, each company's path stored. No reading is changed. `results/spillover.json` now also
holds each ticker's price path (variant 1), so the chart page can open a group into its
companies. The group and ticker readings are identical to the first run.

2026-12-12, a closer look at 1 minute. An addition; no reading above is changed. Hugh supplied a
Polygon.io key, and `huang_diffusion/polygon.py` stored 1-minute bars with pre-market and
after-hours trading for all 34 tickers from 2026-11-06 to 2026-12-11, in their own table. Where
Yahoo's 1-minute bars overlap, 98% to 99.9% of closes agree within 0.1% (NVDA, AMD and XLF
checked). The same rule was run on these bars with every length kept in minutes: the base an hour
before the timestamp's minute, readings at the timestamp's own minute, +30 minutes and +4 hours,
and ordinary windows 15 minutes apart. A ticker counts when half of the window's 5-minute slots
hold a trade. The results are under `minute` in `results/spillover.json`, and the chart page
switches between the two.

- The reading by the pass marks is again **no group reached**: no group had a clear response in 3
  of the 5 events.
- On the reinstatement, where 5-minute bars showed every related group moving in the same bar,
  1-minute bars show a delay of 2 to 6 minutes: chip makers 2, chip designers and big customers
  3, hardware partners 6. NVDA rose 14.1% in the timestamp's minute; the groups rose 1.6% to 4.3%.
- On the report of the ouster, chip makers and hardware partners followed by 17 and 15 minutes
  (20 at 5 minutes).
- Share of NVDA's 30-minute move matched across the five events: hardware partners 50%, chip
  makers 31%, chip designers 26%, big customers 8%, other sectors none.

This was looked at after the 5-minute results were known, so it is a description, not a test. A
price that has not traded in a minute is carried forward, which can itself look like a short delay
in pre-market trading.

2026-12-12, the chart page shows 1 minute only. No reading is changed. The switch between the two
bar sizes was taken off the page at Hugh's request. The 5-minute results, on which the rule and
its outcome above rest, stay in `results/spillover.json` beside the 1-minute ones.


2026-12-12, three groups renamed. No reading is changed. At Hugh's request the code, the result
file and the chart page now say "Chip makers" for "Chip makers and equipment", "Hardware partners"
for "AI hardware partners" and "Customers" for "Big customers". The tickers in each group are the
same, and the record above keeps the names it was written with.

2026-12-15, how the 31 tickers move together. An addition, written before any of its figures was
computed. No reading above is changed. Asked for by Hugh: principal component analysis and
correlation clustering on NVDA and the 30 related tickers, to see how many common forces drive
them, whether the five groups above are the ones the prices themselves draw, and whether the Huang
news changed how tightly they move together. Code in `huang_diffusion/structure.py`, results in
`results/structure.json`, shown on the chart page.

- Prices: Yahoo Finance 5-minute bars, regular hours only (09:30 to 16:00), when every one of the
  31 tickers trades; stored coverage there is 99.3% or more for each. Sessions 2026-09-18 to
  2026-12-11 (60). Returns are 5-minute log returns within a session (the overnight return into
  the first bar is dropped), on the last close carried through a bar with no trade, after the same
  bad-print rule as above.
- Event sessions: the first regular session at or after each of the eight timestamps: 11-09,
  11-12, 11-23, 12-03, 12-04, 12-07, 12-10 (seven, since the ouster report and the resignation
  share 11-12). Every other session is ordinary (53).
- Principal components: the 31 by 31 correlation matrix of the ordinary sessions' returns, split
  into eigenvalues and eigenvectors. Reported: each component's share of the total variance, the
  largest loadings of the first three, and how many eigenvalues lie above the Marchenko-Pastur
  edge (1 + sqrt(31 / T))^2, the largest eigenvalue that pure noise of this size would give.
- Clusters: the first component (the market) is taken out and the rest rescaled to a residual
  correlation matrix, whose entries can be negative. That signed graph is split by spectral
  clustering with the signed Laplacian (degree from absolute weights; Kunegis et al., 2010,
  and Gallier's notes on signed graphs): the eigenvectors of its five smallest eigenvalues, rows
  scaled to length 1, grouped by k-means (k = 5, to match the five groups, 50 fixed-seed starts,
  the tightest kept). NVDA is clustered with the rest. Agreement with the five groups is the
  adjusted Rand index over the 30 related tickers (1 is the same split, about 0 is chance).
- The news: for each of the 60 sessions, the first component's share of variance in that
  session's own correlation matrix (the absorption ratio), and NVDA's average correlation with
  the other 30. Each event session is placed as a percentile of the 53 ordinary sessions.
- A description, not a test: there is no hold-back and nothing is traded.

2026-12-15, two corrections made on the first run, before any figure was written up. (1) The
count: the groups hold 30 tickers, not 29, so the matrix is 31 by 31 with NVDA; the text above is
corrected. (2) The clustering: with Lloyd's k-means steps alone, the tightest of 50 starts was a
different split for different seeds, because the five-dimensional embedding has many local minima
of nearly the same cost. Each start now also moves one ticker at a time to another cluster while
that lowers the within-cluster sum of squares; with that, ten different seeds gave the same split.
The principal components and the event readings did not change.

2026-12-15, outcome. Figures in `results/structure.json`; 4,045 returns on 53 ordinary sessions.

- Three components stand out from noise: eigenvalues 13.4, 4.0 and 2.1 lie above the noise edge
  of 1.18, and the fourth (0.99) does not. The first explains 43% of the variance and is the AI
  trade more than the whole market: every chip and hardware name, NVDA included, loads 0.19 to
  0.24 on it, the sector funds 0.18 or less (XLP slightly negative). The second sets the sector
  funds against the chip and hardware names, and the third sets the big platform companies (META,
  GOOGL, AMZN, XLC, MSFT) against the rest. The record above calls the first component "the
  market"; it is this AI-trade component that is taken out before clustering.
- With the first component taken out, the prices draw three of the five hand-picked groups and merge the other two: one semiconductor
  block (chip designers and chip makers together: AMD, INTC, MRVL, MU, TSM, ASML, AMAT, LRCX,
  KLAC), the hardware partners (SMCI, DELL, ANET, VRT), the platform companies with XLC, and the
  sector funds. The fifth cluster is NVDA with AVGO, QCOM, ORCL and XLE: tickers whose strongest
  remaining correlation with any other is 0.16 or less, so it gathers what has no strong tie rather
  than a group of its own. Adjusted Rand index against the five groups: 0.58.
- The news did not make the 31 move as one by much. On the seven event sessions the first
  component's share was at the 40th to 96th percentile of ordinary sessions, highest on the day
  after the quarterly report. NVDA's average correlation with the other 30 was low on the first
  three days of the story (21st to 26th percentile: it moved on its own news) and high on the
  sessions of the delay report and after the quarterly report (85th and 93rd).

2026-12-15, stored coverage recounted. No reading is changed. The "99.3% or more" above expected
bars on the afternoon of the 11-27 half-day, when the market was shut. Counted against the bars that
should exist (`huang_diffusion/coverage.sql`), no ticker is missing more than 2 of 4,644, all of them
on 11-27.
