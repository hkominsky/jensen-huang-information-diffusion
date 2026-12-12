# Jensen Huang information diffusion

How fast did Nvidia's share price move on each piece of the news about its CEO in November and
December 2026?

A case study of eight dated moments: the affair confirmed, the report that the board would remove
him, the resignation, the reinstatement, a Senate hearing, and three steps of a delayed quarterly
filing. For each one the price is followed minute by minute from an hour before to four hours
after, including pre-market and after-hours trading, with the overall market taken out.

**Open `report/index.html` in a browser for the charts.**

## What it found

- **On the surprises, most of the move took one to five minutes.** On the reinstatement the price
  went from 136.0 to 149.7 in a single pre-market minute (08:55 on 2026-11-23) and reached 160.0
  four minutes later. The report of the late filing took about three minutes. News that broke
  over a weekend was fully in the price at Monday's first pre-market trade.
- **The price moved before the official timestamps.** The reinstatement jump began about three
  minutes before the filing reached the SEC, and the fall on the resignation about four minutes
  before. The announcement was public before the filing was.
- **A fast move is not a final one.** After the resignation the price fell about 5% by the open,
  then recovered all of it within 45 minutes.
- **The readings fixed in advance all came out "not fast" or "no clear move".** The timestamps
  chosen before looking were a few minutes late, and the measure (the share of the four-hour move
  done by each minute) breaks down when a move reverses. They are reported as they came out. The
  "sharpest five minutes" on each chart was added after seeing the results and is labelled so.

Eight events describe themselves and nothing more. This says nothing about how fast prices absorb
news in general.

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
| `huang_diffusion/report.py` | Builds `report/index.html` from the results and `report/template.html` |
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
| `python -m huang_diffusion.capture` | Store the minute bars Yahoo still serves for NVDA, SPY, QQQ, SMH and AMD. Exits 1 if a ticker failed or the newest bar is more than 10 days old |
| `python -m huang_diffusion.measure` | Measure every event and rebuild the chart page (needs the stored prices) |
| `python -m huang_diffusion.report` | Rebuild the chart page from the results file alone |

Yahoo serves 1-minute bars for the latest 30 days and 5-minute bars for the latest 60 trading
days. On the machine this was built on, a Windows scheduled task runs `scripts/refresh-bars.ps1`
every Wednesday and Saturday so later events can be added; if a run fails, a file named "NVDA
download needs attention" appears on the Desktop.

To add an event: write its timestamp and source into the record first, then add it to
`huang_diffusion/events.json` and run `python -m huang_diffusion.measure`.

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
- The prices are not published, so nobody without the stored file can rerun the measurement.
- Research only. Nothing here is a trading signal.
