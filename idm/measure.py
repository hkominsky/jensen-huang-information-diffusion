"""The measurement: how unusual is trading around an 8-K, and how quickly does it die down?

The rule and its pass marks are fixed in ``idea-filing-reaction-speed.md``. In short:

* Event time ``t0`` is the second EDGAR accepted the filing. Bar 0 is the 5-minute bar that
  contains ``t0``, so "after" starts with the bar the filing landed in and "before" is the bars that
  had closed by then. (The record first counted the bar containing ``t0`` as "before", which files a
  reaction that takes two minutes under the wrong heading; see its amendment of 2026-12-12.)
* Per bar, the absolute market-adjusted return (stock log return minus the benchmark's) and the
  volume are divided by that stock's median for the same time-of-day bar over a pool of non-event
  days. The average of such a ratio is above 1 on ordinary days too (the mean of a right-skewed
  quantity over its median), so each event is compared with its placebo: the pool's own mean ratio
  at the same times of day, with every pool value divided by the median of the *other* pool values.
* Half-life: minutes after bar 0 by which half of the excess seen over the following 120 minutes
  has accumulated, read off the averaged curve (mean event ratio minus mean placebo, floored at 0).

Everything here is pure NumPy/pandas so it can be tested on synthetic bars. ``analyse`` reads
trading outcomes only for events in the sample it is asked for.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

import numpy as np
import pandas as pd

from idm import config

BAR_MIN = config.BAR_MIN
N_BARS = config.BARS_PER_DAY
OPEN_MIN = 9 * 60 + 30
PRE_BARS, POST_BARS, WINDOW_BARS = 12, 24, 6  # 60 minutes before, 120 after, 30-minute test windows
LAST_T0_MIN = 15 * 60 + 30
OVERLAP_MIN = 120
MIN_POOL = 10
MEASURES = ("abs_return", "volume")
OFFSETS_MIN = [BAR_MIN * j for j in range(-PRE_BARS, POST_BARS)]
SAMPLES = ("explore", "holdback", "extension")

ROUTINE_ITEMS = frozenset({"3.03", "5.03", "5.07", "9.01"})
# An 8-K with items from several groups goes to the first group listed here that it matches.
ITEM_GROUPS = (("results", {"2.02"}), ("deals", {"1.01", "1.02", "2.01"}), ("people", {"5.02"}),
               ("disclosure", {"7.01", "8.01"}))


@dataclass(frozen=True)
class Marks:
    min_ratio: float = 1.15
    min_t: float = 2.0
    max_half_life_min: float = 30.0
    # sample -> (included events, trading days with an included event)
    min_sample: dict = field(default_factory=lambda: {"explore": (150, 30), "holdback": (50, 12), "extension": (100, 30)})
    n_boot: int = 1000


# --------------------------------------------------------------------------- filings

def split_items(items: str | None) -> list[str]:
    return [c.strip() for c in (items or "").split(",") if c.strip()]


def is_routine(items: str | None) -> bool:
    """True when every item is routine or exhibit-only (or there are none)."""
    return not (set(split_items(items)) - ROUTINE_ITEMS)


def item_group(items: str | None) -> str:
    codes = set(split_items(items))
    for name, members in ITEM_GROUPS:
        if codes & members:
            return name
    return "other"


# --------------------------------------------------------------------------- bars -> panel

@dataclass
class Panel:
    """Day x time-of-day matrices per ticker. NaN marks a bar that does not exist or cannot be used."""

    days: list[date]
    values: dict[str, dict[str, np.ndarray]]  # measure -> ticker -> (n_days, N_BARS)
    full_day: np.ndarray  # False on early closes
    dollars: dict[str, np.ndarray]  # ticker -> (n_days,) dollar volume traded that day


def bar_frame(bars: pd.DataFrame) -> pd.DataFrame:
    """Add New York day, bar index and the within-session log return to bars indexed by UTC start time."""
    df = bars.sort_index()
    local = df.index.tz_convert(config.NY)
    out = pd.DataFrame({"day": local.date, "bar": (local.hour * 60 + local.minute - OPEN_MIN) // BAR_MIN,
                        "open": df["open"].to_numpy(), "close": df["close"].to_numpy(),
                        "volume": df["volume"].to_numpy()}, index=df.index)
    out = out[(out["bar"] >= 0) & (out["bar"] < N_BARS)]
    prev_close = out.groupby("day")["close"].shift(1)
    prev_bar = out.groupby("day")["bar"].shift(1)
    # the first bar of a day, or a bar after a gap, is measured from its own open
    base = prev_close.where(prev_bar == out["bar"] - 1, out["open"])
    out["ret"] = np.log(out["close"] / base)
    out["dollars"] = out["close"] * out["volume"]
    # a zero-volume bar with real prices is a vendor artefact, not a bar in which nothing traded
    out["volume"] = out["volume"].where(out["volume"] > 0)
    return out


def _matrix(frame: pd.DataFrame, col: str, days: list[date]) -> np.ndarray:
    m = frame.pivot(index="day", columns="bar", values=col)
    return m.reindex(index=days, columns=range(N_BARS)).to_numpy(dtype=float)


def build_panel(bars: dict[str, pd.DataFrame], benchmark: str = config.BENCHMARK) -> Panel:
    """``bars`` maps ticker -> OHLCV frame indexed by UTC bar start. The benchmark defines the calendar."""
    bench = bar_frame(bars[benchmark])
    days = sorted(bench["day"].unique())
    bench_ret = _matrix(bench, "ret", days)
    values: dict[str, dict[str, np.ndarray]] = {m: {} for m in MEASURES}
    dollars = {}
    for ticker, raw in bars.items():
        if ticker == benchmark:
            continue
        frame = bar_frame(raw)
        frame = frame[frame["day"].isin(set(days))]
        if frame.empty:
            continue
        values["abs_return"][ticker] = np.abs(_matrix(frame, "ret", days) - bench_ret)
        values["volume"][ticker] = _matrix(frame, "volume", days)
        dollars[ticker] = frame.groupby("day")["dollars"].sum().reindex(days, fill_value=0.0).to_numpy(dtype=float)
    # an early close leaves the benchmark's afternoon bars missing
    full_day = ~np.isnan(bench_ret).any(axis=1)
    return Panel(days=days, values=values, full_day=full_day, dollars=dollars)


def liquidity_halves(panel: Panel, pool: dict[str, np.ndarray]) -> dict[str, str]:
    """Split the universe at its median daily dollar volume. Only each stock's non-event days are
    counted, so trading around a filing, the hold-back's included, cannot move a stock between halves."""
    dollar_volume = {}
    for ticker, daily in panel.dollars.items():
        quiet = pool[ticker][:, 0]
        if quiet.any():
            dollar_volume[ticker] = float(daily[quiet].mean())
    median = float(np.median(list(dollar_volume.values()))) if dollar_volume else 0.0
    return {t: "high" if v > median else "low" for t, v in dollar_volume.items()}


# --------------------------------------------------------------------------- events

def locate(filings: pd.DataFrame, days: list[date], full_day: np.ndarray) -> pd.DataFrame:
    """Add the New York day, its calendar index, bar 0 and whether ``t0`` falls in the allowed hours."""
    ev = filings.copy()
    local = pd.DatetimeIndex(ev["t0"]).tz_convert(config.NY)
    secs = np.asarray(local.hour * 3600 + local.minute * 60 + local.second)
    ev["day"] = local.date
    index = {d: i for i, d in enumerate(days)}
    ev["day_idx"] = [index.get(d, -1) for d in ev["day"]]
    ev["bar0"] = np.floor((secs - OPEN_MIN * 60) / (BAR_MIN * 60)).astype(int)
    on_full_day = np.array([i >= 0 and bool(full_day[i]) for i in ev["day_idx"]], dtype=bool)
    ev["in_hours"] = on_full_day & (secs >= OPEN_MIN * 60) & (secs <= LAST_T0_MIN * 60)
    return ev


def blocked_days(filings: pd.DataFrame, days: list[date]) -> dict[str, np.ndarray]:
    """Per ticker, the trading days that cannot be in the non-event pool: any day the company filed
    an 8-K (amendments included, at any hour), the trading day before and the trading day after.
    A filing dated on a non-trading day blocks the trading days on either side of it."""
    n = len(days)
    arr = np.array(days, dtype="O")
    local = pd.DatetimeIndex(filings["t0"]).tz_convert(config.NY).date
    out: dict[str, np.ndarray] = {}
    for ticker, dates in pd.Series(local).groupby(filings["ticker"].to_numpy()):
        mask = np.zeros(n, dtype=bool)
        for d in set(dates):
            if not n or d < days[0] - timedelta(days=5) or d > days[-1] + timedelta(days=5):
                continue  # too far outside the calendar to be next to one of its days
            if days[0] <= d <= days[-1]:
                i = int(np.searchsorted(arr, d))  # first trading day on or after d
                near = (i - 1, i, i + 1) if days[i] == d else (i - 1, i)
                for j in near:
                    if 0 <= j < n:
                        mask[j] = True
            else:  # outside the calendar the neighbours are taken to be the nearest weekdays
                day64 = np.datetime64(d)
                before = np.busday_offset(day64, -1, roll="forward").astype(object)
                after = np.busday_offset(day64, 1, roll="backward").astype(object)
                mask[0] |= after == days[0]
                mask[-1] |= before == days[-1]
        out[ticker] = mask
    return out


def pool_masks(panel: Panel, blocked: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """Which bars are "non-event" for each ticker: every bar of a full day that is not blocked."""
    none = np.zeros(len(panel.days), dtype=bool)
    return {t: np.repeat((panel.full_day & ~blocked.get(t, none))[:, None], N_BARS, axis=1)
            for t in panel.values["abs_return"]}


@dataclass
class Norms:
    ratio: dict[str, dict[str, np.ndarray]]  # measure -> ticker -> (n_days, N_BARS) value / pool median
    placebo: dict[str, dict[str, np.ndarray]]  # measure -> ticker -> (N_BARS,) mean leave-one-out pool ratio
    pool: dict[str, np.ndarray]
    full_day: np.ndarray


def leave_one_out_ratio(column: np.ndarray) -> np.ndarray:
    """Each non-missing value divided by the median of the other non-missing values."""
    out = np.full(len(column), np.nan)
    idx = np.flatnonzero(~np.isnan(column))
    k = len(idx)
    if k < 2:
        return out
    v = column[idx]
    others = np.broadcast_to(v, (k, k))[~np.eye(k, dtype=bool)].reshape(k, k - 1)
    med = np.median(others, axis=1)
    ok = med > 0
    out[idx[ok]] = v[ok] / med[ok]
    return out


def normalise(panel: Panel, pool: dict[str, np.ndarray], min_pool: int = MIN_POOL) -> Norms:
    """An event bar is never in the pool, so its ratio is out of sample. The placebo has to be too:
    a pool value divided by a median that contains it is pulled towards 1, which would make every
    event look elevated."""
    ratio: dict[str, dict[str, np.ndarray]] = {m: {} for m in MEASURES}
    placebo: dict[str, dict[str, np.ndarray]] = {m: {} for m in MEASURES}
    for measure in MEASURES:
        for ticker, x in panel.values[measure].items():
            pooled = np.where(pool[ticker], x, np.nan)
            n = (~np.isnan(pooled)).sum(axis=0)
            with np.errstate(all="ignore"):
                median = np.nanmedian(pooled, axis=0) if len(pooled) else np.full(N_BARS, np.nan)
            enough = (n >= min_pool) & (median > 0)
            plc = np.full(N_BARS, np.nan)
            for b in np.flatnonzero(enough):
                plc[b] = np.nanmean(leave_one_out_ratio(pooled[:, b]))
            ratio[measure][ticker] = x / np.where(enough, median, np.nan)
            placebo[measure][ticker] = plc
    return Norms(ratio=ratio, placebo=placebo, pool=pool, full_day=panel.full_day)


def select_events(ev: pd.DataFrame, norms: Norms | None = None) -> pd.DataFrame:
    """Give every filing a ``status``; only ``included`` ones are measured.

    Order: amendment, routine items only, outside the allowed hours, reaction window incomplete,
    then overlap (in time order per stock, against events that were kept). Without ``norms`` the
    window check is skipped, which is enough to count events before any price is read.
    """
    ev = ev.sort_values(["t0", "accession"]).copy()
    status = []
    last_kept: dict[str, pd.Timestamp] = {}
    for r in ev.itertuples():
        if r.form != "8-K":
            status.append("amendment")
        elif is_routine(r.items):
            status.append("routine_items")
        elif not r.in_hours:
            status.append("outside_hours")
        elif norms is not None and not _window_complete(norms, r.ticker, r.day_idx, r.bar0):
            status.append("incomplete_window")
        elif r.ticker in last_kept and (r.t0 - last_kept[r.ticker]).total_seconds() < OVERLAP_MIN * 60:
            status.append("overlap")
        else:
            last_kept[r.ticker] = r.t0
            status.append("included")
    ev["status"] = status
    return ev


def _window_complete(norms: Norms, ticker: str, day_idx: int, bar0: int) -> bool:
    matrix = norms.ratio["abs_return"].get(ticker)
    if matrix is None or bar0 + WINDOW_BARS > N_BARS:
        return False
    return not np.isnan(matrix[day_idx, bar0:bar0 + WINDOW_BARS]).any()


# --------------------------------------------------------------------------- measurement

def half_life(ratios: np.ndarray) -> float:
    """Minutes after bar 0 by which half of the floored excess over the window has accumulated.

    A missing bar adds nothing. NaN if the window has no excess at all.
    """
    excess = np.clip(np.nan_to_num(ratios, nan=1.0) - 1.0, 0.0, None)
    total = excess.sum()
    if total <= 0:
        return float("nan")
    return float(BAR_MIN * (int(np.searchsorted(np.cumsum(excess), 0.5 * total)) + 1))


def event_path(matrix: np.ndarray, day_idx: int, bar0: int) -> np.ndarray:
    """Values for bars ``bar0 - PRE_BARS .. bar0 + POST_BARS - 1``; NaN outside the session."""
    out = np.full(PRE_BARS + POST_BARS, np.nan)
    lo, hi = bar0 - PRE_BARS, bar0 + POST_BARS
    a, b = max(lo, 0), min(hi, N_BARS)
    out[a - lo:b - lo] = matrix[day_idx, a:b]
    return out


STAT_COLUMNS = ["accession", "post30", "placebo_post30", "pre30", "placebo_pre30", "full_post"]


def measure_events(ev: pd.DataFrame, norms: Norms, measure: str) -> tuple[pd.DataFrame, np.ndarray, np.ndarray]:
    """Per-event statistics and the (events x offsets) ratio and placebo paths for included events."""
    rows, paths, placebos = [], [], []
    for r in ev.itertuples():
        path = event_path(norms.ratio[measure][r.ticker], r.day_idx, r.bar0)
        plc = event_path(norms.placebo[measure][r.ticker][None, :], 0, r.bar0)
        plc = np.where(np.isnan(path), np.nan, plc)  # compare like with like
        pre, plc_pre = path[PRE_BARS - WINDOW_BARS:PRE_BARS], plc[PRE_BARS - WINDOW_BARS:PRE_BARS]
        some_pre = not np.isnan(pre).all()
        rows.append({
            "accession": r.accession, "post30": float(path[PRE_BARS:PRE_BARS + WINDOW_BARS].mean()),
            "placebo_post30": float(plc[PRE_BARS:PRE_BARS + WINDOW_BARS].mean()),
            "pre30": float(np.nanmean(pre)) if some_pre else np.nan,
            "placebo_pre30": float(np.nanmean(plc_pre)) if some_pre else np.nan,
            "full_post": bool(r.bar0 + POST_BARS <= N_BARS and not np.isnan(path[PRE_BARS:]).any()),
        })
        paths.append(path)
        placebos.append(plc)
    shape = (0, PRE_BARS + POST_BARS)
    return (pd.DataFrame(rows, columns=STAT_COLUMNS),
            np.vstack(paths) if paths else np.empty(shape), np.vstack(placebos) if placebos else np.empty(shape))


def clustered_test(values: np.ndarray, clusters: np.ndarray) -> dict:
    """Mean with a standard error clustered by ``clusters`` (the usual G / (G - 1) correction)."""
    ok = ~np.isnan(values)
    values, clusters = values[ok], clusters[ok]
    n = len(values)
    out: dict = {"n": int(n), "mean": float(values.mean()) if n else None, "n_clusters": len(np.unique(clusters)),
                 "se": None, "t": None}
    g = out["n_clusters"]
    if n < 3 or g < 2:
        return out
    codes = pd.factorize(clusters)[0]
    sums = np.bincount(codes, weights=values - values.mean())
    se = float(np.sqrt(g / (g - 1) * (sums ** 2).sum()) / n)
    out.update(se=se, t=float(values.mean() / se) if se > 0 else None)
    return out


def curve(paths: np.ndarray, placebos: np.ndarray) -> dict:
    width = PRE_BARS + POST_BARS
    with np.errstate(all="ignore"):
        n = (~np.isnan(paths)).sum(axis=0)
        mean = np.nanmean(paths, axis=0) if len(paths) else np.full(width, np.nan)
        se = np.nanstd(paths, axis=0, ddof=1) / np.sqrt(n) if len(paths) > 1 else np.full(width, np.nan)
        plc = np.nanmean(placebos, axis=0) if len(placebos) else np.full(width, np.nan)
    return {"offsets_min": OFFSETS_MIN, "mean_ratio": mean.tolist(), "se_unclustered": se.tolist(), "placebo": plc.tolist(), "n": n.tolist()}


def curve_half_life(paths: np.ndarray, placebos: np.ndarray) -> float:
    """Half-life of the averaged curve: mean event ratio minus mean placebo per bar, floored at 0."""
    if not len(paths):
        return float("nan")
    with np.errstate(all="ignore"):
        excess = np.nanmean(paths[:, PRE_BARS:], axis=0) - np.nanmean(placebos[:, PRE_BARS:], axis=0)
    return half_life(1.0 + np.clip(np.nan_to_num(excess), 0.0, None))


def curve_half_life_interval(paths: np.ndarray, placebos: np.ndarray, days: np.ndarray, seed: int, n_boot: int) -> list:
    """5th and 95th percentile of the curve half-life when whole trading days are resampled."""
    rng = np.random.default_rng(seed)
    groups = [np.flatnonzero(days == d) for d in np.unique(days)]
    if len(groups) < 2:
        return [None, None]
    draws = []
    for _ in range(n_boot):
        idx = np.concatenate([groups[g] for g in rng.integers(0, len(groups), len(groups))])
        hl = curve_half_life(paths[idx], placebos[idx])
        if not np.isnan(hl):
            draws.append(hl)
    return [float(np.percentile(draws, 5)), float(np.percentile(draws, 95))] if draws else [None, None]


def summarise(stats: pd.DataFrame, paths: np.ndarray, placebos: np.ndarray, sample: str, marks: Marks, seed: int = 0) -> dict:
    """Pass marks for one measure. ``stats`` has one row per included event, in the row order of
    ``paths``, with ``day`` and ``half`` (the stock's liquidity half)."""
    usable = stats["post30"].notna().to_numpy()
    stats, paths, placebos = stats[usable], paths[usable], placebos[usable]
    n, n_days = len(stats), int(stats["day"].nunique())
    need_events, need_days = marks.min_sample[sample]
    out: dict = {"n_events": n, "n_days": n_days, "min_events": need_events, "min_days": need_days,
                 "curve": curve(paths, placebos)}
    if n < 3 or n_days < 2:
        out["verdict"] = "too few events"
        return out
    days = stats["day"].astype(str).to_numpy()
    post, plc, pre = (stats[c].to_numpy(dtype=float) for c in ("post30", "placebo_post30", "pre30"))
    vs_placebo = clustered_test(post - plc, days)
    vs_pre = clustered_test(post - pre, days)
    level = float(post.mean() / plc.mean())
    full = stats["full_post"].to_numpy(dtype=bool)
    hl = curve_half_life(paths[full], placebos[full])
    halves = {}
    for name in ("high", "low"):
        g = stats[stats["half"] == name]
        halves[name] = {"n": len(g),
                        "mean_event_minus_placebo": float((g["post30"] - g["placebo_post30"]).mean()) if len(g) else None}
    out["marks"] = {
        "active": {
            "mean_post30": float(post.mean()), "mean_placebo_post30": float(plc.mean()), "ratio_to_placebo": level,
            "t": vs_placebo["t"], "n_days": vs_placebo["n_clusters"],
            "passed": bool(level >= marks.min_ratio and (vs_placebo["t"] or 0) >= marks.min_t),
        },
        "follows_filing": {
            "n": vs_pre["n"], "mean_pre30": float(np.nanmean(pre)) if vs_pre["n"] else None,
            "mean_placebo_pre30": float(stats["placebo_pre30"].mean()) if vs_pre["n"] else None,
            "mean_difference": vs_pre["mean"], "t": vs_pre["t"],
            "passed": bool((vs_pre["mean"] or 0) > 0 and (vs_pre["t"] or 0) >= marks.min_t),
        },
        "fast": {
            "n": int(full.sum()), "curve_half_life_min": None if np.isnan(hl) else hl,
            "interval90": curve_half_life_interval(paths[full], placebos[full], days[full], seed, marks.n_boot),
            "passed": bool(not np.isnan(hl) and hl <= marks.max_half_life_min),
        },
        "broad": {
            "halves": halves,
            "passed": bool(all((h["mean_event_minus_placebo"] or 0) > 0 for h in halves.values())),
        },
    }
    m = out["marks"]
    if n < need_events or n_days < need_days:
        out["verdict"] = "too few events"
    elif not m["active"]["passed"]:
        out["verdict"] = "fail: no measurable reaction"
    elif not m["follows_filing"]["passed"]:
        out["verdict"] = "fail: the news was public before the filing"
    elif not m["fast"]["passed"]:
        out["verdict"] = "fail: slow reaction"
    elif not m["broad"]["passed"]:
        out["verdict"] = "fail: not broad"
    else:
        out["verdict"] = "pass"
    return out


def describe_split(stats: pd.DataFrame, col: str) -> dict:
    """Descriptive only: the first-window ratio against its placebo and the window before, by group."""
    out = {}
    for key, g in stats.groupby(col):
        test = clustered_test((g["post30"] - g["placebo_post30"]).to_numpy(dtype=float), g["day"].astype(str).to_numpy())
        out[str(key)] = {"n": len(g), "mean_post30": float(g["post30"].mean()),
                         "mean_placebo_post30": float(g["placebo_post30"].mean()),
                         "mean_pre30": float(g["pre30"].mean()) if g["pre30"].notna().any() else None,
                         "t_vs_placebo": test["t"]}
    return out


def analyse(filings: pd.DataFrame, bars: dict[str, pd.DataFrame], sample: str, start: date, end: date,
            holdback_start: date | None = None, marks: Marks | None = None, seed: int = 0) -> dict:
    """Run the whole measurement for ``sample``.

    ``filings`` needs ``accession``, ``ticker``, ``form``, ``t0`` (aware), ``items`` and
    ``has_press_release``. ``start`` .. ``end`` are the New York dates of the block the calendar and
    the non-event pool are built from: the fixed window for "explore" and "holdback" (which are
    divided at ``holdback_start``), the extension's own days for "extension". Event selection and
    the pool use filing *times* from the whole block; trading outcomes are read only for events in
    the requested sample.
    """
    if sample not in SAMPLES:
        raise ValueError(f"sample must be one of {SAMPLES}")
    if sample != "extension" and holdback_start is None:
        raise ValueError("the explored period and the hold-back need holdback_start")
    marks = marks or Marks()
    lo = pd.Timestamp(start, tz=config.NY).tz_convert("UTC")
    hi = (pd.Timestamp(end, tz=config.NY) + pd.Timedelta(days=1)).tz_convert("UTC")
    panel = build_panel({t: b[(b.index >= lo) & (b.index < hi)] for t, b in bars.items()})
    filings = filings[filings["ticker"].isin(panel.values["abs_return"])]  # a stock without bars has no events
    norms = normalise(panel, pool_masks(panel, blocked_days(filings, panel.days)))
    ev = locate(filings, panel.days, panel.full_day)
    ev = select_events(ev[(ev["day"] >= start) & (ev["day"] <= end)], norms)
    ev["sample"] = "extension" if sample == "extension" else np.where(ev["day"] >= holdback_start, "holdback", "explore")
    chosen = ev[(ev["sample"] == sample) & (ev["status"] == "included")].copy()
    halves = liquidity_halves(panel, norms.pool)
    chosen["half"] = chosen["ticker"].map(halves)
    chosen["item_group"] = chosen["items"].map(item_group)
    chosen["press_release"] = chosen["has_press_release"].map({True: "with_99.1", False: "without_99.1"}).fillna("unknown")
    pool_days = np.array([int(m[:, 0].sum()) for m in norms.pool.values()])
    result: dict = {
        "sample": sample, "block": [str(start), str(end)], "holdback_start": str(holdback_start) if holdback_start else None,
        "trading_days": len(panel.days), "full_days": int(panel.full_day.sum()), "stocks": len(halves),
        "status_counts": {name: {str(k): int(v) for k, v in g["status"].value_counts().items()}
                          for name, g in ev.groupby("sample")},
        "pool_days_per_stock": {"min": int(pool_days.min()), "median": float(np.median(pool_days))} if len(pool_days) else {},
        "measures": {}, "splits": {},
    }
    info = chosen[["accession", "ticker", "day", "t0", "bar0", "items", "item_group", "press_release", "half"]]
    frames = []
    for measure in MEASURES:
        stats, paths, placebos = measure_events(chosen, norms, measure)
        stats = info.merge(stats, on="accession", validate="one_to_one")
        result["measures"][measure] = summarise(stats, paths, placebos, sample, marks, seed)
        if measure == "abs_return" and len(stats):
            result["splits"] = {c: describe_split(stats, c) for c in ("item_group", "press_release")}
        frames.append(stats.assign(measure=measure))
    result["events"] = pd.concat(frames, ignore_index=True)
    result["selection"] = ev[["accession", "ticker", "form", "t0", "day", "bar0", "items", "status", "sample"]]
    return result
