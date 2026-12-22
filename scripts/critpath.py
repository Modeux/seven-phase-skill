#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Who is alone on the line: how much of phases 5-7 only the main session works, and how much of a real-browser walk runs with no other agent.

Usage:
  python3 critpath.py                        # every finished task whose records are still on disk (about 10 s)
  python3 critpath.py --since 2026-12-22     # only tasks that started on or after that day
  python3 critpath.py --tasks                # and one line per task

A task is measured once it has two tdd-guide runs, a review agent and a phase-7 agent. The three lines ACCEPTANCE.md compares:
  main alone         time in phases 5-7 when the main session works and no agent of the task runs, as a share of the clock time of
                     phases 5-7. Parallel calls share the clock; waiting for the owner is not work.
  walk alone         time when a ui-lane-reviewer of phase 5 or 7 is the only agent of its task, as a share of the hours of all walks.
  confirmed MEDIUM+  map rows with a valid verdict (laneyield.py's reading) per hour of phase-5 tdd-guide work: did speed cost quality.
                     A task folder that was deleted is read from its newest docs(prps) commit.
WHY shares and not hours per task: tasks differ tenfold in size. Six tasks drawn at random from the 44 that started 11-20..12-21, with nothing
changed, meet "30% fewer hours of main alone per task" in 19% of the draws and "a 30% smaller share" in 2%. The same draws put the confirmed
findings between 4.4 and 9.8 per hour (10th to 90th percentile), so six tasks say something about quality only above that range.
Not seen: codex, grok and agy leave no records here, so the main session working next to them counts as alone.
"""
import argparse
import collections
import csv
import datetime
import glob
import os
import pathlib
import statistics
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import accept  # noqa: E402
import kaizen as K  # noqa: E402
import laneyield  # noqa: E402
from _usage import agent_files, main_checkout, project_dirs  # noqa: E402

BUILDER, WALKER = "tdd-guide", "ui-lane-reviewer"
Run = collections.namedtuple("Run", "role stage spans")


def late(stage):
    return stage[0] in "567"


def read_main(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return os.path.basename(path)[:-6], K.scan(fh, False)[0]


def read_agent(job):
    path, session, role = job
    with open(path, encoding="utf-8", errors="replace") as fh:
        segs, _, where, _, _ = K.scan(fh, True)
    return session, role, [(a, b) for a, b, _, _ in segs], where


def load(dirs):
    """({task: [Run]}, {task: [(start, end, stage, method)] of the main session}), waiting for the owner left out."""
    mains = [f for d in dirs for f in glob.glob(glob.escape(str(d)) + "/*.jsonl")]
    agents = [(str(a.path), a.session, a.meta.get("agentType") or "?") for d in dirs for a in agent_files(d)]
    if len(mains) + len(agents) > 50:
        with ProcessPoolExecutor(8) as ex:
            segs, found = dict(ex.map(read_main, mains, chunksize=4)), list(ex.map(read_agent, agents, chunksize=16))
    else:
        segs, found = dict(map(read_main, mains)), list(map(read_agent, agents))
    runs, work = collections.defaultdict(list), collections.defaultdict(list)
    for session, role, spans, (task, folder) in found:
        if spans and not task:
            task, folder = K.working_on(segs.get(session, []), spans[0][0])
        if spans and task:
            runs[task].append(Run(role, K.stage(folder, role), [tuple(x) for x in K.merge(spans)]))
    for rows in segs.values():
        for a, b, method, (task, folder) in rows:
            if task and method != K.ASK and b > a:
                work[task].append((a, b, K.stage(folder, "main"), method))
    return runs, work


def finished(runs):
    return (sum(r.role == BUILDER for r in runs) >= 2 and any(r.stage.startswith("6") and r.role != WALKER for r in runs)
            and any(r.stage.startswith("7") for r in runs))


def together(runs):
    """{the runs live at the same time (indexes): seconds}"""
    events = sorted((t, on, i) for i, r in enumerate(runs) for a, b in r.spans for t, on in ((a, 1), (b, 0)))
    live, prev, out = set(), 0.0, collections.Counter()
    for t, on, i in events:
        if live:
            out[tuple(sorted(live))] += t - prev
        (live.add if on else live.discard)(i)
        prev = t
    return out


def measure(runs, work):
    """One task, in seconds."""
    busy = [x for r in runs for x in r.spans]
    # INVARIANT: K.clock shares every second among the calls live in it, so these add up to clock time.
    alone = K.clock([(x, y, stage, method, False) for a, b, stage, method in work for x, y in K.minus([(a, b)], busy)])
    crowd, solo = collections.defaultdict(collections.Counter), collections.Counter()
    for who, sec in together(runs).items():
        stage = collections.Counter(runs[i].stage for i in who).most_common(1)[0][0]
        crowd[stage]["1 agent" if len(who) == 1 else "2-3" if len(who) <= 3 else "4+"] += sec
        if len(who) == 1:
            solo[stage, runs[who[0]].role] += sec
    for (stage, _), sec in alone.items():
        crowd[stage]["main only"] += sec
    walks = [r for r in runs if r.role == WALKER and r.stage[0] in "57"]
    return {"alone": alone, "crowd": crowd, "solo": solo, "walks": len(walks), "walk": sum(K.length(r.spans) for r in walks),
            "walk alone": sum(v for (stage, role), v in solo.items() if role == WALKER and stage[0] in "57"),
            "main alone": sum(v for (stage, _), v in alone.items() if late(stage)),
            "clock": K.length(K.merge([x for r in runs if late(r.stage) for x in r.spans] + [(a, b) for a, b, stage, _ in work if late(stage)])),
            "built": sum(K.length(r.spans) for r in runs if r.role == BUILDER and r.stage.startswith("5"))}


def confirmed(repo, slug):
    """MEDIUM+ rows with a valid verdict in the task's records, or None without a verdict table: the main checkout, its
    history, then a worktree (a task that is not merged yet)."""
    def count(paths):
        rows = [(cls, verdicts.get(rid)) for p in paths for found, verdicts in [laneyield.parse(p, [])] for rid, (cls, _) in found.items()]
        return sum(cls == "R" and laneyield.verdict_class(v) == "valid" for cls, v in rows) if any(v for _, v in rows) else None

    n = count(laneyield.review_paths(repo, slug))
    folder = f".claude/PRPs/plans/{slug}"
    for ln in accept.docs_commits(repo, slug) if n is None else []:
        commit = ln.split(" ", 1)[0]
        names = accept.git(repo, "ls-tree", "--name-only", f"{commit}:{folder}", check=False).stdout.splitlines()
        with tempfile.TemporaryDirectory() as td:
            for name in names:
                if name == "PROGRESS.md" or name.startswith("REVIEW") and name.endswith(".md"):
                    dest = pathlib.Path(td, folder, name)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_text(accept.git(repo, "show", f"{commit}:{folder}/{name}").stdout, encoding="utf-8")
            n = count(laneyield.review_paths(td, slug))
        if n is not None:
            break
    for tree in sorted(glob.glob(glob.escape(str(repo)) + "/.claude/worktrees/*")) if n is None else []:
        n = n if n is not None else count(laneyield.review_paths(tree, slug))
    return n


def started(repo, runs, work):
    """{task: YYYY-MM-DD}; the time ledger knows the start of a task whose first records are deleted by now."""
    out = {t: K.stamp(min([r.spans[0][0] for r in runs[t]] + [a for a, *_ in work.get(t, [])]))[:10] for t in runs}
    ledger = pathlib.Path(repo) / "tmp" / "progress" / "timebook" / "tasks.csv"
    if ledger.exists():
        with ledger.open(newline="", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                if row["task"] in out:
                    out[row["task"]] = min(out[row["task"]], row["start"][:10])
    return out


def count(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def show(rows, per_task):
    h = 3600
    days = sorted(r["start"] for r in rows)
    print(f"CRITPATH tasks={len(rows)} " + (f"(started {days[0]}..{days[-1]})" if rows else "(none finished yet)"))
    if not rows:
        return
    total = lambda key, ts=rows: sum(r[key] for r in ts) / h  # noqa: E731
    walked, judged = [r for r in rows if r["walks"]], [r for r in rows if r["confirmed"] is not None]
    print(f"main alone, phases 5-7: {total('main alone'):.1f} h = {total('main alone') / total('clock'):.0%} of {total('clock'):.1f} h on the clock; "
          f"per task {total('main alone') / len(rows):.2f} h, median {statistics.median(r['main alone'] for r in rows) / h:.2f}")
    print(f"walk alone: {total('walk alone'):.1f} h = {total('walk alone') / total('walk'):.0%} of {total('walk'):.1f} h of walks; "
          f"per task {total('walk alone') / len(walked):.2f} h ({count(len(walked), 'task')}, {count(sum(r['walks'] for r in rows), 'walk')})" if walked else "walk alone: no walks")
    built = total("built", judged)
    print(f"confirmed MEDIUM+ findings: {sum(r['confirmed'] for r in judged)} in {count(len(judged), 'task')} = "
          f"{sum(r['confirmed'] for r in judged) / built:.1f} per hour of phase-5 tdd-guide work ({built:.1f} h)" if judged and built else "confirmed MEDIUM+ findings: no verdict table")
    cols = ["main only", "1 agent", "2-3", "4+"]
    print(f"\n{'hours by phase':<14}" + "".join(f"{c:>11}" for c in cols) + f"{'total':>9}  one at a time")
    crowd, solo, alone = collections.defaultdict(collections.Counter), collections.Counter(), collections.Counter()
    for r in rows:
        for stage, c in r["crowd"].items():
            crowd[stage].update(c)
        solo.update(r["solo"])
        for (stage, method), v in r["alone"].items():
            alone[method] += v if late(stage) else 0
    for stage in [s for s in K.STAGES if crowd[s]] + ["all"]:
        c = crowd[stage] if stage != "all" else sum(crowd.values(), collections.Counter())
        t = sum(c.values())
        print(f"{stage:<14}" + "".join(f"{c[k] / h:>11.1f}" for k in cols) + f"{t / h:>9.1f}  {(c['main only'] + c['1 agent']) / t:.0%}")
    print("\nthe only agent running, hours: " + "; ".join(f"{stage} {role} {v / h:.1f}" for (stage, role), v in solo.most_common(8)))
    print("what the main session does alone in phases 5-7, hours: " + "、".join(f"{k} {v / h:.1f}" for k, v in alone.most_common(9)))
    if per_task:
        print(f"\n{'task':<34}{'start':<12}{'clock':>6}{'main alone':>12}{'walks':>7}{'walk h':>8}{'alone':>7}{'confirmed':>11}")
        for r in sorted(rows, key=lambda r: r["start"]):
            print(f"{r['task'][:33]:<34}{r['start']:<12}{r['clock'] / h:>6.1f}{r['main alone'] / h:>6.1f} {r['main alone'] / max(r['clock'], 1):>4.0%} {r['walks']:>7}"
                  f"{r['walk'] / h:>8.1f}{r['walk alone'] / h:>7.1f}{'-' if r['confirmed'] is None else r['confirmed']:>11}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--since", metavar="YYYY-MM-DD", type=lambda s: datetime.date.fromisoformat(s).isoformat(), help="only tasks that started on or after this day")
    ap.add_argument("--tasks", action="store_true", help="one line per task as well")
    ap.add_argument("--project-dir", help="read this folder of session records instead of the repo's")
    ap.add_argument("--repo", help="where task records and the time ledger are (default: the main checkout)")
    a = ap.parse_args()
    repo = a.repo or main_checkout()
    runs, work = load(project_dirs(a.project_dir, all_worktrees=True))
    if not runs:
        sys.exit("no session records found: run this inside the project")
    start = started(repo, runs, work)
    pick = [t for t in runs if finished(runs[t]) and start[t] >= (a.since or "")]
    show([{"task": t, "start": start[t], "confirmed": confirmed(repo, t), **measure(runs[t], work.get(t, []))} for t in pick], a.tasks)


if __name__ == "__main__":
    main()
