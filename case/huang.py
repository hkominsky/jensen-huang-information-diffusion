"""The Huang case study: how fast NVDA's price moved at each dated moment in ``case/events.json``.

The rule is in ``idea-huang-case-study.md``. This reads ``data/case-nvda.sqlite`` (1-minute and
5-minute bars with extended hours) and writes ``results/case-huang.json`` and ``report/huang.html``.

    python -m case.huang
"""

from __future__ import annotations

import json
import sqlite3
from datetime import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "case-nvda.sqlite"
NY = "America/New_York"
STOCK, MARKET, VARIANTS = "NVDA", "SPY", {"sector": "SMH", "peer": "AMD"}
DAY_OPEN, DAY_CLOSE = time(4, 0), time(20, 0)
BEFORE, AFTER = 60, 240          # minutes of trading time around the event
POINTS = (0.10, 0.50, 0.90)
MIN_MOVE = 0.01                  # a total move below 1% gets no speed reading
FAST_HALF, FAST_MOST, EARLY_SHARE = 5, 30, 0.10
NORMAL_DAYS = 10


def minute_closes(bars_1m: pd.DataFrame, bars_5m: pd.DataFrame) -> pd.Series:
    """Last traded price known at the end of each minute, indexed by the minute's start (UTC).

    A 1-minute bar gives the close of its own minute; a 5-minute bar gives the close of its fifth
    minute. Where both exist the 1-minute bar wins.
    """
    one = bars_1m["close"]
    five = bars_5m["close"].copy()
    five.index = five.index + pd.Timedelta(minutes=4)
    both = pd.concat([five[~five.index.isin(one.index)], one]).sort_index()
    return both[~both.index.duplicated(keep="last")]


def trading_minutes(days: list[pd.Timestamp]) -> pd.DatetimeIndex:
    """Every minute from 04:00 to 19:59 New York time on the given days, as UTC."""
    parts = [pd.date_range(pd.Timestamp.combine(d, DAY_OPEN), pd.Timestamp.combine(d, DAY_CLOSE), freq="1min",
                           inclusive="left", tz=NY) for d in days]
    return pd.DatetimeIndex(np.concatenate([p.tz_convert(None).to_numpy() for p in parts])).tz_localize("UTC")


def window(t0: pd.Timestamp, days: list) -> tuple[pd.DatetimeIndex, int]:
    """The minutes of the event window on the trading clock, and the position of minute 0.

    Minute 0 is the minute containing t0, or the first trading minute after it when t0 falls
    while the market is shut. Hours when the market is shut are skipped, not counted.
    """
    grid = trading_minutes(days)
    zero = int(grid.searchsorted(t0.tz_convert("UTC").floor("min")))
    if zero - BEFORE < 0 or zero + AFTER > len(grid):
        raise ValueError(f"not enough stored days around {t0}")
    return grid[zero - BEFORE: zero + AFTER], BEFORE


def on_grid(closes: pd.Series, grid: pd.DatetimeIndex) -> np.ndarray:
    """Price at the end of each grid minute, carrying the last trade forward."""
    joined = closes.reindex(closes.index.union(grid)).ffill()
    return joined.reindex(grid).to_numpy(dtype=float)


def reached(path: np.ndarray, total: float, share: float) -> int | None:
    """Minutes after the start of minute 0 by which ``share`` of the move was reached and held."""
    done = path / total >= share - 1e-9
    if not done[-1]:
        return None
    last_short = np.flatnonzero(~done)
    return int(last_short[-1] + 2) if len(last_short) else 1


def measure(stock: np.ndarray, market: np.ndarray, zero: int) -> dict:
    """The readings for one event from two price paths on the same grid."""
    base = zero - 1
    if np.isnan(stock[base]) or np.isnan(market[base]):
        raise ValueError("no price before the event")
    adjusted = np.log(stock / stock[base]) - np.log(market / market[base])
    after = adjusted[zero:]
    total = float(after[-1])
    first = zero - BEFORE
    out = {"total_move": total, "raw_move": float(np.log(stock[-1] / stock[base])),
           "path_pct": [None if np.isnan(v) else round(float(v) * 100, 3) for v in adjusted]}
    start = adjusted[first]
    out["before_move"] = None if np.isnan(start) else float(-start)
    if abs(total) < MIN_MOVE:
        return out | {"reading": "no clear move"}
    out["minutes_to"] = {f"{int(p * 100)}%": reached(after, total, p) for p in POINTS}
    out["before_share"] = None if out["before_move"] is None else out["before_move"] / total
    half, most = out["minutes_to"]["50%"], out["minutes_to"]["90%"]
    out["fast"] = bool(half is not None and most is not None and half <= FAST_HALF and most <= FAST_MOST)
    out["early"] = None if out["before_share"] is None else bool(out["before_share"] >= EARLY_SHARE)
    out["reading"] = ("fast" if out["fast"] else "not fast") + ("" if not out["early"] else ", moved early")
    return out


def sharpest(adjusted: np.ndarray, zero: int, span: int = 5) -> dict:
    """The ``span`` minutes with the largest adjusted move anywhere in the window. Added after the
    first run (see the record's amendments): a description, not one of the readings fixed in advance.

    ``starts`` is minutes from the start of minute 0 to the start of the span (negative: before)."""
    change = adjusted[span:] - adjusted[:-span]
    if np.all(np.isnan(change)):
        return {}
    k = int(np.nanargmax(np.abs(change)))          # the span covers minutes k+1 .. k+span
    steps = np.diff(adjusted[k: k + span + 1])
    return {"starts": k + 1 - zero, "position": k + 1, "move": float(change[k]),
            "biggest_minute": float(steps[int(np.nanargmax(np.abs(steps)))])}


def volume_ratio(bars_1m: pd.DataFrame, grid: pd.DatetimeIndex, event_days: set) -> list:
    """Shares per minute in the window over the median for the same clock minute on the nearest
    ``NORMAL_DAYS`` stored trading days that hold no event."""
    local = bars_1m.index.tz_convert(NY)
    frame = pd.DataFrame({"day": local.date, "clock": local.strftime("%H:%M"), "volume": bars_1m["volume"].to_numpy()})
    own = set(grid.tz_convert(NY).date)
    centre = min(own)
    others = sorted((d for d in set(frame["day"]) - event_days - own), key=lambda d: abs((d - centre).days))[:NORMAL_DAYS]
    normal = frame[frame["day"].isin(others)].pivot_table(index="clock", columns="day", values="volume", aggfunc="sum")
    median = normal.reindex(columns=others).fillna(0).median(axis=1)
    got = bars_1m["volume"].reindex(grid)
    clocks = grid.tz_convert(NY).strftime("%H:%M")
    out = []
    for v, c in zip(got.to_numpy(), clocks, strict=True):
        m = median.get(c, np.nan)
        out.append(None if np.isnan(v) or not m or np.isnan(m) else round(float(v / m), 2))
    return out


def load(con: sqlite3.Connection, table: str, ticker: str) -> pd.DataFrame:
    df = pd.read_sql_query(f"SELECT ts, close, volume FROM {table} WHERE ticker = ? ORDER BY ts", con, params=(ticker,))
    df.index = pd.to_datetime(df.pop("ts"), unit="s", utc=True)
    return df


def run(events: list[dict], db: Path = DB) -> list[dict]:
    con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    one = {t: load(con, "bars_1m_ext", t) for t in (STOCK, MARKET, *VARIANTS.values())}
    five = {t: load(con, "bars_5m_ext", t) for t in one}
    closes = {t: minute_closes(one[t], five[t]) for t in one}
    days = sorted(set(five[MARKET].index.tz_convert(NY).date))
    event_days = {pd.Timestamp(e["t0"]).date() for e in events}
    results = []
    for e in events:
        t0 = pd.Timestamp(e["t0"])
        if t0.tzinfo is None:
            t0 = t0.tz_localize(NY)
        grid, zero = window(t0, days)
        stock = on_grid(closes[STOCK], grid)
        market = on_grid(closes[MARKET], grid)
        r = measure(stock, market, zero)
        r["sharpest"] = sharpest(np.log(stock / stock[zero - 1]) - np.log(market / market[zero - 1]), zero)
        r["variants"] = {}
        for name, ticker in VARIANTS.items():
            other = on_grid(closes[ticker], grid)
            v = measure(stock, other, zero) if name == "sector" else measure(other, on_grid(closes[MARKET], grid), zero)
            r["variants"][name] = {k: v.get(k) for k in ("total_move", "minutes_to", "before_share", "reading", "path_pct")}
        local = grid.tz_convert(NY)
        one_min_from = one[STOCK].index.min()
        r.update(key=e["key"], title=e["title"], t0=t0.isoformat(), source=e["source"], note=e.get("note", ""),
                 minute0=local[zero].isoformat(), market_shut_at_t0=bool(grid[zero] > t0.tz_convert("UTC").floor("min")),
                 clock=[t.strftime("%m-%d %H:%M") for t in local],
                 resolution="1 minute" if grid[0] >= one_min_from else ("5 minutes" if grid[-1] < one_min_from else "5 minutes, then 1 minute"),
                 volume_ratio=volume_ratio(one[STOCK], grid, event_days) if grid[zero] >= one_min_from else None)
        results.append(r)
    return results


def main() -> None:
    events = json.loads((Path(__file__).parent / "events.json").read_text(encoding="utf-8"))
    results = run(events)
    out = ROOT / "results" / "case-huang.json"
    out.write_text(json.dumps(results, indent=1), encoding="utf-8")
    template = (ROOT / "report" / "huang_template.html").read_text(encoding="utf-8")
    (ROOT / "report" / "huang.html").write_text(template.replace("__DATA__", json.dumps(results, separators=(",", ":"))),
                                                encoding="utf-8", newline="\n")
    for r in results:
        print(f"{r['key']}: {r['reading']}; total {r['total_move'] * 100:+.1f}%, to 50%/90%: "
              f"{(r.get('minutes_to') or {}).get('50%')}/{(r.get('minutes_to') or {}).get('90%')} min")


if __name__ == "__main__":
    main()
