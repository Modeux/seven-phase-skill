#!/usr/bin/env python3
"""Land the full reports a Workflow fan-out returned through its schema, one file per agent.

Workflow subagents cannot write report files, so review / verification lanes return the report
text in a schema field (default `report_markdown`) and the script returns only summaries. This
reads the run's journal.jsonl (each agent's validated return value), maps agentId -> label from
the "started" events, and writes <out-dir>/<label>.md plus <out-dir>/<label>.status.json
(read by reviewcov.py; a failed lane's status has rc 1 and any older <label>.md is left untouched;
a result's `counts` object, e.g. {"critical": 0, "high": 1, ...}, is kept in the status file).

Usage:
  python3 wf_reports.py --journal <transcript dir>/journal.jsonl --out-dir tmp/<slug>/review
  python3 wf_reports.py --journal ... --out-dir ... --field report_markdown --only lane-go lane-ts
  python3 wf_reports.py --journal ... --out-dir ... --early-tree <the tree that lane read>
  python3 wf_reports.py --journal ... --out-dir ... --late test
Labels become file names as-is (label 'lane-go' -> lane-go.md). Existing files are overwritten.
When <out-dir>/tasks/ exists, every tasks/<x>.md whose label lane-<x> never started is MISSING too, unless
--early-tree landed that lane before, another run landed it after the freeze (newer than baseline.sha256), or --late names it.
--late: a lane that runs in a Workflow of its own (the test lane) and has not handed in: nothing is written for it.
Land it later from its own journal with `--only lane-<x>`.
--early-tree: this run left before the review snapshot was frozen (the test lane that starts with the walk-through,
phases/5-implement.md). The digests of the change in that tree are kept as <label>.baseline.sha256 and named in the
status; reviewcov.py compares them with the snapshot. No other dispatched lane is expected of such a run.
Exit 1 when a started agent has no result or its result lacks the field, a result has no started event,
an --only label is unknown, or a dispatched lane never started (listed on stderr); 2 on bad arguments.
"""
import argparse
import json
import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from _common import changed_paths, is_worktree_root, write_baseline  # noqa: E402
from _lanes import read_status, write_status  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--journal", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--field", default="report_markdown")
    ap.add_argument("--only", nargs="*", help="labels to write (default: every started agent)")
    ap.add_argument("--late", nargs="*", default=[], metavar="LANE", help="lanes still running in another Workflow")
    ap.add_argument("--early-tree", metavar="TREE", help="the run left before the snapshot was frozen and read this tree")
    a = ap.parse_args()
    if a.early_tree and not is_worktree_root(a.early_tree):
        ap.error("--early-tree %s is not the root of a git work tree" % a.early_tree)

    labels, results = {}, {}
    with open(a.journal, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            ev = json.loads(line)
            if ev.get("type") == "started" and ev.get("agentId"):
                labels[ev["agentId"]] = ev.get("label") or ev["agentId"]
            elif ev.get("type") == "result" and ev.get("agentId"):
                results[ev["agentId"]] = ev.get("result")

    os.makedirs(a.out_dir, exist_ok=True)
    journal = str(pathlib.Path(a.journal).resolve())
    problems = []

    def status(label, aid, error=None, report=None, counts=None):
        extra = {"counts": counts} if isinstance(counts, dict) else {}
        if a.early_tree and error is None:
            # WHY from the tree and not from the baseline.sha256 it was built with: a patch folder gets frozen again
            # after a walk fix, and that file then equals the snapshot although this lane never read the fixed files.
            extra["baseline"] = label + ".baseline.sha256"
            write_baseline(a.early_tree, os.path.join(a.out_dir, extra["baseline"]), [p for _, p in changed_paths(a.early_tree)])
        write_status(os.path.join(a.out_dir, label + ".status.json"), source="workflow", journal=journal,
                     agent_id=aid, rc=0 if error is None else 1, ok=error is None, error=error, report=report, **extra)
        if error is not None:
            problems.append("%s (%s): %s" % (label, aid, error))

    for aid, label in labels.items():
        if a.only and label not in a.only:
            continue
        res = results.get(aid)
        if res is None:
            status(label, aid, "no result yet / agent died")
            continue
        text = res.get(a.field) if isinstance(res, dict) else None
        if not isinstance(text, str) or not text.strip():
            status(label, aid, "result has no %r" % a.field)
            continue
        path = os.path.join(a.out_dir, label + ".md")
        with open(path, "w", encoding="utf-8") as out:
            out.write(text if text.endswith("\n") else text + "\n")
        # WHY: the schema's `counts` is the lane's own tally; reviewcov compares it with the report's headings.
        status(label, aid, report=str(pathlib.Path(path).resolve()), counts=res.get("counts"))
        print("%-24s %8d B  %s" % (label, len(text.encode("utf-8")), path))

    started = set(labels.values())
    late = {"lane-" + x.removeprefix("lane-") for x in a.late}
    freeze = pathlib.Path(a.out_dir, "baseline.sha256")
    for aid in results:
        if aid not in labels:
            # WHY: a result without its "started" event has no label, so nothing would be written for it.
            problems.append("%s: result has no started event (no label; report not written)" % aid)
    for label in a.only or []:
        if label not in started and not pathlib.Path(a.out_dir, "tasks", label.removeprefix("lane-") + ".md").exists():
            problems.append("--only %s: no such label in the journal" % label)
    for task in [] if a.early_tree else sorted(pathlib.Path(a.out_dir, "tasks").glob("*.md")):
        label = "lane-" + task.stem
        if label in started or (a.only and label not in a.only):
            continue
        st = read_status(a.out_dir, label) or {}
        if st.get("baseline"):  # written only with a report that landed
            print("%-24s landed early, kept  %s" % (label, st.get("report")))
            continue
        report = pathlib.Path(a.out_dir, label + ".md")
        if (st.get("ok") and st.get("journal") not in (None, journal) and freeze.exists() and report.exists()
                and report.stat().st_mtime >= freeze.stat().st_mtime):
            print("%-24s landed from another run, kept" % label)
            continue
        if label in late:
            print("%-24s still running in another Workflow" % label)
            continue
        # WHY: a lane the Workflow never launched leaves no journal trace at all; without this it is
        # invisible, and an older lane-<x>.md from a previous round would pass as this round's report.
        status(label, None, "never started (tasks/%s exists; if it left before the freeze, land its run with --early-tree)" % task.name)
    for p in problems:
        print("MISSING " + p, file=sys.stderr)
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
