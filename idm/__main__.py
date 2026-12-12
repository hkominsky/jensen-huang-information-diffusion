"""Command line: ``python -m idm <command>``."""

from __future__ import annotations

import argparse
import logging

import pandas as pd

from idm import bars, config, store, universe


def cmd_universe(_args) -> None:
    content = universe.fetch_holdings()
    members, as_of = universe.parse_holdings(content)
    today = pd.Timestamp.now(tz=config.NY).date()
    config.RAW_DIR.mkdir(parents=True, exist_ok=True)
    (config.RAW_DIR / f"spy_holdings_{today}.xlsx").write_bytes(content)
    with store.connect() as con:
        n = universe.store_universe(con, members, today)
    print(f"stored {n} tickers (members plus {config.BENCHMARK}) on {today}; holdings file: {as_of}")


def cmd_bars(args) -> None:
    with store.connect() as con:
        counts = bars.ingest(con, tickers=args.tickers, resume=args.resume)
    failed = sorted(t for t, n in counts.items() if n < 0)
    print(f"{len(counts) - len(failed)} tickers stored, {sum(n for n in counts.values() if n > 0)} new bars, "
          f"{len(failed)} failed{': ' + ', '.join(failed) if failed else ''}")


def cmd_status(_args) -> None:
    with store.connect() as con:
        members = con.execute("SELECT COUNT(*) FROM universe WHERE role = 'member'").fetchone()[0]
        with_bars, n_bars = con.execute("SELECT COUNT(DISTINCT ticker), COUNT(*) FROM bars").fetchone()
        print(f"universe: {members} members; bars: {n_bars} for {with_bars} tickers")
        if n_bars:
            days = bars.trading_days(con)
            full = days[days["full"]]
            print(f"benchmark days: {len(days)} ({days.index[0]} .. {days.index[-1]}), {len(full)} full sessions")
            short = days[~days["full"]]
            if len(short):
                print("short sessions: " + ", ".join(f"{d} ({n} bars)" for d, n in short["bars"].items()))


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    parser = argparse.ArgumentParser(prog="idm")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("universe", help="download and fix the S&P 500 list (once)").set_defaults(fn=cmd_universe)
    p = sub.add_parser("bars", help="store every 5-minute bar Yahoo still serves")
    p.add_argument("--resume", action="store_true", help="skip tickers already downloaded today")
    p.add_argument("--tickers", nargs="*", help="only these tickers")
    p.set_defaults(fn=cmd_bars)
    sub.add_parser("status", help="what is stored").set_defaults(fn=cmd_status)
    args = parser.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
