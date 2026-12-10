# -*- coding: utf-8 -*-
"""List what subagents reported on the `Environment problems:` line of their hand-backs, and which runs reached
their turn limit.

Usage:
  python3 envflags.py --days 14 --all-worktrees            # table per agent type + the flagged lines
  python3 envflags.py --since 2026-12-10 --agent tdd-guide,pr-test-analyzer --show 40

A delivery is one `SubagentHandback` or `StructuredOutput` call (every string field of its input), or the
text of an assistant message that ends the turn. A resumed agent delivers more than once; each counts.
Each delivery is one of:
  none      the line says none／無／沒有
  flagged   the line says anything else (printed below the table, newest first, --show N, default 20)
  missing   no such line
A transcript whose last assistant message is a tool call other than those two is `no_delivery` (cut at
maxTurns, stopped, or still running).
`at_cap` counts stretches of work — from the start or the previous delivery up to the next delivery or the end
of the transcript — that took at least the agent type's `maxTurns` turns (distinct assistant API messages;
limits are read from --agents-dir, default ~/.claude/agents). It covers both the run that was cut and never
delivered and the one that was cut, woken up again by its caller and delivered late.

First stdout line: `ENVFLAGS deliveries=<n> flagged=<f> none=<k> missing=<m> no_delivery=<c> at_cap=<t> files=<n>`.
Filters: --days N (default 14) | --since YYYY-MM-DD (local midnight; files with an older mtime are not
opened), --all-worktrees, --agent <agentType>,… . Location (tests): --checkout PATH, --projects-root DIR.
Exit: 0 ok (zero rows included), 2 bad arguments.

WHY: nobody watches a subagent run. A harness block on report filenames was worked around 78 times over two
months before anyone looked; the line makes the agent say so, this tool is where the lines are read. A run cut
at its turn limit is the same kind of silence: the caller gets nothing, or pays to wake the agent up again.
"""
import argparse
import collections
import datetime
import json
import pathlib
import re
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from _usage import agent_files, main_checkout, project_dirs  # noqa: E402

DELIVERY_TOOLS = ("SubagentHandback", "StructuredOutput")
LINE = re.compile(r"(?:Environment problems|環境異常)\s*[:：][ \t]*(.*)", re.I)
NONE = re.compile(r"^[\s*`_]*(none|無|沒有|no problems?)\b", re.I)
TEXT_MAX = 300
MAX_TURNS = re.compile(r"^maxTurns:\s*(\d+)", re.M)


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)


def classify(text):
    """('none'|'flagged'|'missing', what the line says). The last such line wins: a report may quote the rule."""
    found = None
    for m in LINE.finditer(text):
        rest = m.group(1).strip()
        if not rest:
            # The agent put the detail on the following lines.
            tail = text[m.end():].lstrip("\n").split("\n\n", 1)[0]
            rest = " ".join(tail.split())
        found = rest
    if found is None:
        return "missing", ""
    return ("none", "") if NONE.match(found) or not found else ("flagged", found[:TEXT_MAX])


def deliveries(path):
    """Yield (timestamp, text, turns) per delivery, then (None, None, turns) once if the run ended without one.
    turns = distinct assistant API messages since the previous delivery."""
    open_work = False
    seg = set()
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                d = json.loads(line)
            except json.JSONDecodeError:
                continue
            msg = d.get("message") or {}
            if msg.get("role") != "assistant":
                continue
            seg.add(msg.get("id"))
            raw = msg.get("content")
            content = raw if isinstance(raw, list) else []
            tools = [b for b in content if isinstance(b, dict) and b.get("type") == "tool_use"]
            handed = [b for b in tools if b.get("name") in DELIVERY_TOOLS]
            if handed:
                yield d.get("timestamp") or "", "\n".join(s for b in handed for s in _strings(b.get("input"))), len(seg)
                open_work = False
                seg = set()
            elif tools:
                open_work = True
            elif msg.get("stop_reason") == "end_turn":
                yield d.get("timestamp") or "", "\n".join(b.get("text") or "" for b in content
                                                          if isinstance(b, dict) and b.get("type") == "text"), len(seg)
                open_work = False
                seg = set()
    if open_work:
        yield None, None, len(seg)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--since")
    ap.add_argument("--all-worktrees", action="store_true")
    ap.add_argument("--agent", default="")
    ap.add_argument("--show", type=int, default=20)
    ap.add_argument("--checkout")
    ap.add_argument("--projects-root")
    ap.add_argument("--agents-dir", default="~/.claude/agents")
    a = ap.parse_args()
    if a.since:
        try:
            since = time.mktime(datetime.date.fromisoformat(a.since).timetuple())
        except ValueError:
            print(f"envflags: --since {a.since!r} is not YYYY-MM-DD", file=sys.stderr)
            return 2
    else:
        since = time.time() - a.days * 86400
    want = {t for t in a.agent.split(",") if t}
    checkout = a.checkout or main_checkout()
    caps = {}
    for f in pathlib.Path(a.agents_dir).expanduser().glob("*.md"):
        try:
            m = MAX_TURNS.search(f.read_text(encoding="utf-8"))
        except OSError:
            continue
        if m:
            caps[f.stem] = int(m.group(1))

    per = collections.defaultdict(collections.Counter)
    flagged, files = [], 0
    for pd in project_dirs(all_worktrees=a.all_worktrees, cwd=checkout, checkout=checkout,
                           projects_root=a.projects_root):
        for af in agent_files(pd):
            typ = af.meta.get("agentType") or "?"
            if want and typ not in want:
                continue
            try:
                if af.path.stat().st_mtime < since:
                    continue
                found = list(deliveries(af.path))
            except OSError as e:
                print(f"envflags: skipped {af.path}: {e}", file=sys.stderr)
                continue
            files += 1
            for ts, text, turns in found:
                if caps.get(typ) and turns >= caps[typ]:
                    per[typ]["at_cap"] += 1
                if ts is None:
                    per[typ]["no_delivery"] += 1
                    continue
                kind, said = classify(text)
                per[typ][kind] += 1
                if kind == "flagged":
                    flagged.append((ts, typ, af.agent_id[:8], said))

    total = collections.Counter()
    for c in per.values():
        total.update(c)
    n = total["none"] + total["flagged"] + total["missing"]
    print(f"ENVFLAGS deliveries={n} flagged={total['flagged']} none={total['none']} missing={total['missing']} "
          f"no_delivery={total['no_delivery']} at_cap={total['at_cap']} files={files}")
    print(f"{'agent':24}{'deliv':>6}{'line%':>7}{'flagged':>8}{'no_deliv':>9}{'at_cap':>7}")
    for typ in sorted(per, key=lambda t: (-sum(per[t].values()), t)):
        c = per[typ]
        deliv = c["none"] + c["flagged"] + c["missing"]
        pct = f"{100 * (c['none'] + c['flagged']) // deliv}%" if deliv else "-"
        print(f"{typ[:24]:24}{deliv:>6}{pct:>7}{c['flagged']:>8}{c['no_delivery']:>9}{c['at_cap']:>7}")
    for ts, typ, aid, said in sorted(flagged, reverse=True)[:max(a.show, 0)]:
        print(f"{ts[:16]} {typ} {aid} {said}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
