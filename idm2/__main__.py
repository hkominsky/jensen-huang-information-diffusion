"""Command line: ``python -m idm2 capture`` and ``python -m idm2 status``."""

from __future__ import annotations

import argparse
import logging

import pandas as pd

from idm import config
from idm2 import capture


def summary(kind: str, counts: dict[str, int]) -> str:
    failed = sorted(t for t, n in counts.items() if n < 0)
    return (f"{kind}: {len(counts) - len(failed)} tickers stored, {sum(n for n in counts.values() if n > 0)} new bars, "
            f"{len(failed)} failed")


def cmd_capture(args) -> None:
    now = pd.Timestamp.now(tz=config.NY)
    today = now.date()
    # Today's bars are not stored until after-hours trading ends, so a filing's 1-minute bars are
    # only counted as fetched up to the last finished day.
    finished = today if now.time() >= capture.CLOSED_AFTER else today - pd.Timedelta(days=1).to_pytimedelta()
    with capture.connect() as con, capture.first_study() as first:
        if args.only in (None, "5m"):
            print(summary("5m", capture.capture_5m(con, first, today, tickers=args.tickers)))
        if args.only in (None, "1m"):
            print(summary("1m", capture.capture_1m(con, first, finished, tickers=args.tickers)))


def cmd_status(_args) -> None:
    with capture.connect() as con:
        print("\n".join(capture.status(con)))


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    parser = argparse.ArgumentParser(prog="idm2")
    sub = parser.add_subparsers(required=True)
    p = sub.add_parser("capture", help="store extended-hours 5-minute bars and 1-minute bars around filings")
    p.add_argument("--only", choices=["5m", "1m"], help="one kind of bar only")
    p.add_argument("--tickers", nargs="*", help="only these tickers")
    p.set_defaults(fn=cmd_capture)
    sub.add_parser("status", help="what is stored").set_defaults(fn=cmd_status)
    args = parser.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
