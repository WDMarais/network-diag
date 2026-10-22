#!/usr/bin/env python3
"""
netdiag — offline-first network diagnostic tool

Exit codes:
  0  connected or degraded (internet reachable)
  1  offline (useful for scripting: netdiag.py --fast || notify "network down")
"""

import argparse
import dataclasses
import json
import os
import pathlib
import sys
import time

from netutils import collect, diagnose, serve

_GLOSSARY = pathlib.Path(__file__).parent / "docs" / "glossary.md"


def _json_default(obj):
    """Fallback serialiser for types dataclasses.asdict() can't handle."""
    return str(obj)


def _run_once(args) -> int:
    report = diagnose.run(skip_scan=args.no_scan, fast=args.fast)

    if args.json:
        print(json.dumps(dataclasses.asdict(report), default=_json_default))
    else:
        diagnose.render(report)

    return 0 if report.status in ("connected", "degraded") else 1


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument(
        "--watch", "-w", type=int, metavar="SECONDS",
        help="re-run every N seconds (Ctrl-C to stop)",
    )
    ap.add_argument(
        "--no-scan", action="store_true",
        help="skip visible-networks scan (faster)",
    )
    ap.add_argument(
        "--fast", action="store_true",
        help="fewer ping packets — quicker but less accurate loss measurement",
    )
    ap.add_argument(
        "--json", action="store_true",
        help="emit a single JSON object instead of formatted output",
    )
    ap.add_argument(
        "--glossary", action="store_true",
        help="print networking term definitions and exit",
    )
    ap.add_argument(
        "--collect", action="store_true",
        help="record one sample of every layer to SQLite (with --interval: keep recording)",
    )
    ap.add_argument(
        "--interval", type=int, metavar="SECONDS",
        help="with --collect: take a sample every N seconds until Ctrl-C",
    )
    ap.add_argument(
        "--db", default=str(collect.DEFAULT_DB), metavar="PATH",
        help=f"with --collect: SQLite database (default {collect.DEFAULT_DB})",
    )
    ap.add_argument(
        "--location", metavar="NAME",
        help="with --collect: tag samples with this place (default: Wi-Fi name, else gateway)",
    )
    ap.add_argument(
        "--serve", action="store_true",
        help="serve a dashboard of collected samples (reads --db)",
    )
    ap.add_argument(
        "--port", type=int, default=8080,
        help="with --serve: port (default 8080)",
    )
    ap.add_argument(
        "--host", default="127.0.0.1",
        help="with --serve: bind address; 0.0.0.0 to reach it from other devices",
    )
    args = ap.parse_args()

    if args.serve:
        try:
            serve.run(args.db, args.host, args.port)
        except KeyboardInterrupt:
            print("\n  stopped.")
        sys.exit(0)

    if args.glossary:
        print(_GLOSSARY.read_text())
        sys.exit(0)

    if args.collect:
        try:
            collect.run(args.db, args.interval, args.location)
        except KeyboardInterrupt:
            print("\n  stopped.")
        sys.exit(0)

    if args.watch:
        if args.json:
            ap.error("--watch and --json cannot be combined")
        try:
            while True:
                if sys.stdout.isatty():
                    os.system("clear")
                exit_code = _run_once(args)
                print(f"  refreshing every {args.watch}s — Ctrl-C to stop\n")
                time.sleep(args.watch)
        except KeyboardInterrupt:
            print("\n  stopped.")
            sys.exit(0)
    else:
        sys.exit(_run_once(args))


if __name__ == "__main__":
    main()
