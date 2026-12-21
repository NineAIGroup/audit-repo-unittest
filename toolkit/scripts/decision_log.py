#!/usr/bin/env python3
"""Append a row to a show-me-your-work decision log (TSV).

Port of the upstream shell helper behaviour, portable across platforms.
Usage: decision_log.py <logfile> <phase> <decision> <why> <evidence> <result>

Stamps ts in UTC, writes the header on first use, strips tabs, newlines
and carriage returns so cells stay on one line, and prefixes any cell
starting with =, +, -, or @ with a single quote so a spreadsheet cannot
turn log text into formula execution. Append only, never truncate.
"""
import sys
from datetime import datetime, timezone
from pathlib import Path

HEADER = "ts\tphase\tdecision\twhy\tevidence\tresult\n"


def clean(value):
    v = value.replace("\t", " ").replace("\n", " ").replace("\r", " ")
    if v[:1] in ("=", "+", "-", "@"):
        return "'" + v
    return v


def main():
    if len(sys.argv) != 7:
        print("usage: decision_log.py <logfile> <phase> <decision> <why> <evidence> <result>", file=sys.stderr)
        return 1
    logfile = Path(sys.argv[1])
    parent = logfile.parent
    if str(parent) not in ("", "."):
        parent.mkdir(parents=True, exist_ok=True)
    if not logfile.exists() or logfile.stat().st_size == 0:
        with open(logfile, "a", encoding="utf-8") as fh:
            fh.write(HEADER)
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    cells = [clean(c) for c in sys.argv[2:]]
    with open(logfile, "a", encoding="utf-8") as fh:
        fh.write(ts + "\t" + "\t".join(cells) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
