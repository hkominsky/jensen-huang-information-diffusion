# Jensen Huang information diffusion

How fast did Nvidia's share price move on each piece of the news about its CEO in November and
December 2026?

A case study of eight dated moments: the affair confirmed, the report that the board would remove
him, the resignation, the reinstatement, a Senate hearing, and three steps of a delayed quarterly
filing. For each one the price is followed minute by minute from an hour before to four hours
after, including pre-market and after-hours trading, with the overall market taken out.

**[See the charts](https://hughkominsky.com/jensen-huang-information-diffusion/)**, or open `report/index.html` in a browser.

## What it found

- **On the surprises, the sharpest move took one to five minutes.** On the reinstatement the price
  went from 136.0 to 149.7 in a single pre-market minute (08:55 on 2026-11-23) and reached 160.0
  four minutes later. The report of the late filing took about three minutes. News that broke
  over a weekend showed as a gap when trading reopened: Monday's first pre-market trade was 3.8%
  below Friday's last, about two-thirds of the fall measured four hours later.
- **The price moved before the official timestamps.** The reinstatement jump began about three
  minutes before the filing reached the SEC, and the fall on the resignation about four minutes
  before. The announcement was public before the filing was. The other two filings were on time:
  on the late-filing notice and on the quarterly report the price moved in the minute the filing
  was accepted or the one after.
- **A fast move is not a final one.** After the resignation the price fell about 5% by the open,
  then recovered all of it within 45 minutes.
- **The readings fixed in advance all came out "not fast" or "no clear move".** The timestamps
  chosen before looking were a few minutes late, and the measure (the share of the four-hour move
  done by each minute) breaks down when a move reverses. They are reported as they came out. The
  "sharpest five minutes" on each chart was added after seeing the results and is labeled so.

- **Against an ordinary window, five of the eight stand out.** Added after the results were seen:
  the same measurements on about a thousand windows from the same weeks that hold none of the
  events. An ordinary window moves 1.1% over four hours and 1.2% in its sharpest five minutes, so
  the 1% floor set in advance sits inside normal noise. The confirmed affair, the ouster report,
  the resignation and the reinstatement are far outside that range. So is the first half hour
  after the report of the late filing (2.4%, matched by 2% of ordinary windows). The late-filing
  notice and the quarterly report are not unusual in size; what marks them is that the move
  starts in the minute of the filing. The Senate hearing looks like any other morning. The chart
  page shows the comparison beside each event.
- **Tested formally, four of the eight hold up.** Also added after the results were seen
  (`huang_diffusion/significance.py`). Each event window is treated as one more draw from the
  ordinary windows (a randomization test). Its most unusual of the three sizes is set against
  the most unusual size of every ordinary window, so choosing the measure afterwards is paid for,
  and the eight p-values are corrected for multiple testing with Holm's method. On 1-minute bars,
  with a market model fitted outside the events (beta 2.1), the confirmed affair, the ouster
  report, the resignation and the reinstatement each have p = 0.0008, the smallest possible, and
  0.006 after the correction. The quarterly report (0.04) and the report of the late filing
  (0.05) sit at the edge of 5% and do not survive the correction. The fifth that "stands out"
  above is one of these two, depending on the bars and how the market is taken out. The ouster
  report survives only on 1-minute bars. The tables are in the record.

Eight events describe themselves and nothing more. This says nothing about how fast prices absorb
news in general.

## How the news spread to other companies and sectors

The information diffusion idea, applied to this story: did NVDA's move reach linked companies
first and unrelated sectors later? `huang_diffusion/spillover.py` follows five groups through the
five big moments in 5-minute steps: chip designers, chip makers, hardware partners,
customers, and ten sector funds for the rest of the market.

- **Only the reinstatement clearly reached every related group, and it did so in the same five
  minutes.** NVDA rose 17.2% in that bar; the related groups rose 2.2% to 6.7% in the same bar.
- **One event shows a delay.** On the report of the ouster, chip makers and hardware partners
  followed NVDA about 20 minutes later, in after-hours trading.
- **Closer companies matched more of the move, roughly.** Hardware partners matched 44% of NVDA's
  30-minute move across the five events, chip makers 30%, chip designers 25%, customers 8%.
  Other sectors did not move.
- **At one minute a short delay shows.** A later look with Polygon.io's 1-minute bars found the
  related groups 2 to 6 minutes behind NVDA on the reinstatement, which 5-minute bars had hidden.
- **The reading fixed in advance came out "no group reached"**: no group responded clearly in
  three of the five events.

It is the lower half of the same chart page, `report/index.html`. The rule and the outcome are in
`idea-huang-spillover.md`; `python -m huang_diffusion.spillover` reruns it from the stored bars.

## How the stocks move together

`huang_diffusion/structure.py` takes the correlation matrix of 5-minute returns for NVDA and the 30
other tickers over the 53 regular sessions without news, from 2026-09-18 to 2026-12-11, and splits
it into eigenvalues and eigenvectors.

- **Three components stand out from noise.** Their eigenvalues (13.4, 4.0, 2.1) lie above the
  Marchenko-Pastur edge of 1.18, the largest that random returns of this size would give. The
  first carries 43% of all variance and is the AI trade: every chip and hardware name loads on it
  about equally, the sector funds far less. The second sets the sector funds against the chip
  names, and the third sets the big platform companies apart.
- **The prices match the five groups only in part.** With the first component taken out, what is left
  is a signed graph, split by spectral clustering with the signed Laplacian and k-means. Chip
  designers and chip makers form one block, and hardware partners come out as picked, customers
  (with XLC, without ORCL) and the sector funds nearly so. NVDA lands with AVGO, QCOM, ORCL and XLE, the tickers with no
  remaining correlation above 0.16. Adjusted Rand index against the hand-picked groups: 0.58.
- **On the news days NVDA first moved alone, then with the rest.** Its average correlation with
  the other 30 was in the 21st to 26th percentile of ordinary days on the first three days of the
  story, and the 85th and 93rd on the late-filing report and the delayed quarterly report.

The clustering and the adjusted Rand index are written by hand on NumPy, and the tests check them
against SciPy and scikit-learn: the components match scikit-learn's PCA, the index matches its
`adjusted_rand_score`, and its `KMeans` with 500 starts finds no tighter split of these tickers.

The prices behind this are close to complete. `huang_diffusion/coverage.sql` counts, with window
functions, each ticker's stored share of the bars that should exist, its least complete session and
its longest gap. No ticker is missing more than 2 of 4,644 bars.

The rule is the dated amendment of 2026-12-15 in `idea-huang-spillover.md`.

## Tested against two years of days

Added on 2026-12-17 after a review found the tests above too generous: their windows overlap, come from
24 days and are not matched on time of day. `paper.md` has the methods, results and limits.

- **Five of the eight events stand out** from the same clock time on about 410 earlier days, with beta
  fitted only on days before the story (Holm-adjusted p = 0.02 each, 0.003 for the eight together).
  This replaces the "four of the eight" and its p = 0.006.
- **Half of the 30-minute move came within about a minute** on four of those five. Ninety percent took
  13 to 28 minutes.
- **Volatility can be forecast a little better with more features.** Boosted trees beat the standard
  linear benchmark (HAR) by about 3% out of sample, and ridge regression by about 6%.
- **No lead or lag at five minutes.** NVDA's returns do not help predict its groups' next returns.
- **The components hold, the groups only in part.** Three components stand out over 470 sessions and did
  not change with the story. No hand-picked group comes out exactly in 97.5% of resamples.

## The record

`idea-huang-case-study.md` is the source of truth: what would be measured, the timestamp and
source for each event, and what "fast" would mean, written and committed before any minute-level
price was read, with the outcome and later changes as dated amendments.

## Layout

| File | Job |
|---|---|
| `idea-huang-case-study.md` | The rule, the event times and the outcome |
| `huang_diffusion/events.json` | The events and their timestamps |
| `huang_diffusion/measure.py` | The measurement; writes `results/case-huang.json` |
| `huang_diffusion/context.py` | The ordinary-window comparison and the notes on each window, added after the outcome; writes `results/context.json` |
| `huang_diffusion/significance.py` | Formal tests of each event against the ordinary windows, added after the outcome; writes `results/significance.json` |
| `huang_diffusion/spillover.py` | How the move reached other companies and sectors; writes `results/spillover.json` |
| `huang_diffusion/structure.py` | Principal components and clusters of the 31 tickers' returns, and each news day against ordinary days; writes `results/structure.json` |
| `huang_diffusion/coverage.py`, `coverage.sql` | How completely the regular-hours bars are stored, counted in SQL; writes `results/coverage.json` |
| `paper.md`, `idea-huang-extensions.md` | The write-up of the four later studies, and their rule and outcomes |
| `huang_diffusion/history.py`, `panel.py` | Two years of 1-minute bars in `data/history.sqlite`, and the arrays the four studies read |
| `huang_diffusion/event_study.py` | Abnormal returns against the same clock time on earlier days; writes `results/event-study.json` |
| `huang_diffusion/volatility.py` | Walk-forward volatility forecasts; writes `results/volatility.json` |
| `huang_diffusion/network.py` | Granger tests and the spillover index; writes `results/network.json` |
| `huang_diffusion/stability.py` | How firm the components and clusters are; writes `results/stability.json` |
| `huang_diffusion/report.py` | Builds `report/index.html` from the result files and `report/template.html` |
| `huang_diffusion/capture.py` | Stores minute bars from Yahoo Finance before they age out |
| `huang_diffusion/settings.py` | Paths and trading hours shared by the above |
| `scripts/refresh-bars.ps1` | The scheduled download |
| `requirements-lock.txt` | The exact package versions the results were produced with |

Prices live in `data/case-nvda.sqlite`, which is not in git: Yahoo's data is not ours to
republish. Each event in `results/case-huang.json` carries an `input` entry instead, a SHA-256 of
the minute-by-minute prices it was measured on and the number of stored bars in its window, so a
rerun can be checked against the published one.

`report/index.html` is a build output kept in git so the charts open without running anything. A
test fails if it no longer matches the results file.

## Running it

```
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-lock.txt
.venv\Scripts\python -m pip install --no-deps -e .
```

| Command | What it does |
|---|---|
| `python -m huang_diffusion.capture` | Store the minute bars Yahoo still serves for NVDA, SPY, QQQ, SMH, AMD and the 29 tickers of the spillover study. Exits 1 if a ticker failed or the newest bar is more than 10 days old |
| `python -m huang_diffusion.measure` | Measure every event and rebuild the chart page (needs the stored prices) |
| `python -m huang_diffusion.context` | Measure the ordinary windows and rebuild the chart page (needs the stored prices). With Polygon bars stored, also writes the 1-minute measurements the page shows |
| `python -m huang_diffusion.significance` | Run the formal tests on Yahoo's bars and, if stored, Polygon's (needs the stored prices) |
| `python -m huang_diffusion.polygon` | Store Polygon.io 1-minute bars for the 34 tickers (needs a free key in `data/polygon_key.txt`) |
| `python -m huang_diffusion.spillover` | Measure the spread to other companies and rebuild the chart page (needs the stored prices) |
| `python -m huang_diffusion.structure` | Principal components and clusters of the 31 tickers, and rebuild the chart page (needs the stored prices) |
| `python -m huang_diffusion.coverage` | Count missing regular-hours bars per ticker (needs the stored prices) |
| `python -m huang_diffusion.history` | Download two years of 1-minute bars from Polygon.io. About an hour on the free plan; a rerun carries on where it stopped |
| `python -m huang_diffusion.event_study` (or `volatility`, `network`, `stability`) | Run one of the four later studies (needs the two-year history) |
| `python -m huang_diffusion.report` | Rebuild the chart page from the result files alone |

Yahoo serves 1-minute bars for the latest 30 days and 5-minute bars for the latest 60 trading
days. On the machine this was built on, a Windows scheduled task runs `scripts/refresh-bars.ps1`
every Wednesday and Saturday so later events can be added; if a run fails, a file named "NVDA
download needs attention" appears on the Desktop.

To add an event: write its timestamp and source into the record first, then add it to
`huang_diffusion/events.json` and run `python -m huang_diffusion.measure`, then
`python -m huang_diffusion.context`.

## Checks

```
ruff check .
ruff format --check .
mypy
pytest
```

GitHub Actions runs the same four on every push (`.github/workflows/checks.yml`).

## Limits

- One minute is the finest free data. The first two events are older than the 1-minute bars and
  are read to the nearest five minutes.
- Only the SEC filing times are exact to the second. Press and social-media times are to the
  minute at best, and two are approximate.
- Yahoo Finance data is unofficial and gives no volume outside 09:30 to 16:00, so volume is not
  measured.
- Minutes are counted only while trading is open (04:00 to 20:00). Four of the windows run across
  a night or a weekend, so "224 minutes" on the late-filing notice ends on Monday morning. The
  chart page says which.
- Yahoo shows no trading between 20:00 and 04:00, though some venues trade NVDA overnight. The
  first pre-market price is not necessarily the first price after evening or weekend news.
- Yahoo's after-hours bars hold wrong prices now and then: 12 SPY closes in the stored month sit
  1% to 7% away from the minutes on both sides. None is inside an event window. They are removed
  from the ordinary windows and counted, not deleted from the store.
- The ordinary windows come from 20 trading days in the same turbulent weeks and overlap each
  other, so the shares are rough.
- The formal tests assume an event window is like an ordinary one from the same weeks. Seven of
  the eight events begin in thin pre-market or after-hours trading, so the tests lean toward
  finding a difference.
- The prices are not published, so nobody without the stored file can rerun the measurement.
- Research only. Nothing here is a trading signal.
