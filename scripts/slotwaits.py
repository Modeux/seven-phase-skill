# -*- coding: utf-8 -*-
"""Add up how long sessions and subagents queued for a test slot, from what gate.py printed in their transcripts.

Usage:
  python3 slotwaits.py --days 7 --all-worktrees
  python3 slotwaits.py --since 2026-12-14 --until 2026-12-28 --all-worktrees

One row per pool of dockerslot.py: `docker` (Go integration runs, one package or all), `fe` (whole frontend runs),
`fe-narrow` (--include runs and builds). `gave_up` rows are the SLOT-TIMEOUT runs: they waited and then did not run. A wait is counted once however
often its output was read again (same pool, seconds and day).

First stdout line: `SLOTWAITS hours=<h> waits=<n> gave_up=<g> days=<d> per_day=<h/d>`; hours include the give-ups.
Filters: --days N (default 14) | --since YYYY-MM-DD, --until YYYY-MM-DD (exclusive), --all-worktrees.
Location (tests): --checkout PATH, --projects-root DIR. Exit: 0 ok (zero rows included), 2 bad arguments.

WHY: the wait shows on one line of each run and nobody adds them up; 30 h in 14 days went unseen until 12-28.
"""
import argparse
import collections
import datetime
import json
import pathlib
import re
import statistics
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from _usage import project_dirs  # noqa: E402
from tx import _text  # noqa: E402

# INVARIANT: the wording of gate.py _slot_wait_lines and _hold_slot.
WAITED = re.compile(r"\b(docker|fe) slot: waited (\d+(?:\.\d+)?)s")
GAVE_UP = re.compile(r"gave up after (\d+(?:\.\d+)?)s waiting for (?:every|a) (docker|fe-narrow|fe) slot")


def scan(path, since, until, seen, rows):
    commands = {}
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if '"tool_use"' not in line and " slot" not in line:
                continue
            try:
                entry = json.loads(line)
                when = datetime.datetime.fromisoformat(entry["timestamp"].replace("Z", "+00:00")).astimezone()
            except (ValueError, KeyError, AttributeError, TypeError):
                continue
            content = (entry.get("message") or {}).get("content")
            for b in content if isinstance(content, list) else []:
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "tool_use":
                    commands[b.get("id")] = str((b.get("input") or {}).get("command", ""))
                if b.get("type") != "tool_result" or not since <= when.date() < until:
                    continue
                text, command = _text(b.get("content")), commands.get(b.get("tool_use_id"), "")
                # WHY the command: gate.py prints `fe slot:` for both frontend pools.
                narrow = "--include" in command or "fe-build" in command
                found = [("fe-narrow" if m[1] == "fe" and narrow else m[1], float(m[2]), False)
                         for m in WAITED.finditer(text)]
                found += [(m[2], float(m[1]), True) for m in GAVE_UP.finditer(text)]
                for pool, seconds, gave_up in found:
                    key = (pool, seconds, gave_up, when.date())
                    if key not in seen:
                        seen.add(key)
                        rows[pool + (" gave_up" if gave_up else "")].append(seconds)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--since", type=datetime.date.fromisoformat)
    ap.add_argument("--until", type=datetime.date.fromisoformat)
    ap.add_argument("--all-worktrees", action="store_true")
    ap.add_argument("--checkout")
    ap.add_argument("--projects-root")
    a = ap.parse_args()
    until = a.until or datetime.date.today() + datetime.timedelta(days=1)
    since = a.since or until - datetime.timedelta(days=a.days)
    if since >= until:
        ap.error("--since must be before --until")
    start = datetime.datetime.combine(since, datetime.time()).timestamp()
    seen, rows = set(), collections.defaultdict(list)
    for d in project_dirs(None, a.all_worktrees, None, a.checkout, a.projects_root):
        for path in sorted(pathlib.Path(d).rglob("*.jsonl")):
            if path.stat().st_mtime >= start:
                scan(path, since, until, seen, rows)
    days, hours = (until - since).days, sum(map(sum, rows.values())) / 3600
    gave_up = sum(len(v) for k, v in rows.items() if k.endswith("gave_up"))
    print(f"SLOTWAITS hours={hours:.1f} waits={sum(map(len, rows.values())) - gave_up} gave_up={gave_up} days={days} "
          f"per_day={hours / days:.2f}")
    for k, v in sorted(rows.items(), key=lambda x: -sum(x[1])):
        v.sort()
        print(f"{k:<20} n={len(v):<4} hours={sum(v) / 3600:<5.1f} median={statistics.median(v):.0f}s "
              f"p90={v[int(len(v) * .9)]:.0f}s max={v[-1]:.0f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
