#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Remind the main session, once per wave, to prepare the next step before it waits for its agents.

Hook mode (default; ~/.claude/settings.json Stop): the main session is ending its turn, agents or a Workflow of phases 5-7
it has not been judged on yet are still running, the task's PROGRESS.md says `status: doing`, and since the newest launch
it wrote nothing but records (PROGRESS.md, REVIEW.md). Then it prints one `stack-nudge:` line as additionalContext, and the
session goes on instead of stopping. A job is judged at the first stop after its launch and never again.

  python3 stack_nudge.py --report --days 14    # reminders sent, and after how many the next step was prepared

WHY a hook: 12-22, 24 days replayed — 465 stops right after a launch, 215 of them with nothing prepared for the next step
although nothing asked for the owner. The hours with every agent idle and only the main session working came to 1.4 per
task in phases 5-7 (critpath.py), part of it briefs whose text was fixed in PLAN.md before the wave left.
WHY `background_tasks` and not the transcript: the harness hands over the live list (probed 12-22 on 2.1.354: an Agent is
`type: subagent` with `agent_type`, a Workflow run is `type: workflow` without one).
INVARIANT: a checkpoint is never pushed past. additionalContext on Stop makes the session continue, so silence needs only one of
the two signs: a status other than `doing`, or a `/compact` line in the reply (assets/checkpoint.md).
INVARIANT: fail-open. Any error exits 0 with no output, and a job counts as judged before anything that can fail is read.
INVARIANT: the context starts with `stack-nudge:`; --report greps transcripts for that prefix.
"""
import collections
import glob
import json
import os
import pathlib
import re
import sys
import time

STATE_DIR = os.path.expanduser("~/.claude/stack-nudge-state")
STATE_MAX_AGE_S = 3 * 86400
TAIL_BYTES = 4 * 1024 * 1024
PREFIX = "stack-nudge:"
# WHY only these: what follows an explorer, a planner or a lone lane-reviewer (PLAN review) hangs on its result or on the
# owner's approval, so work prepared ahead there may be thrown away.
AGENTS = ("tdd-guide", "doc-slice", "ui-lane-reviewer", "converge-verifier", "pr-test-analyzer")
LAUNCH = ("Agent", "Task", "Workflow")
RECORDS = ("PROGRESS.md", "REVIEW.md")
PREP_CMD = re.compile(r"mkbrief\.py|mkpacket\.py|(?:>|\btee\b)\s*\S*(?:brief|/tasks/|manifest)")
STATUS = re.compile(r"\A---\n(?:.*\n)*?status:\s*[\"']?(\w+)")
# INVARIANT: the section name the phase files use; the message sends the session there for the full list.
SECTION = "等的時候先做"


def running(tasks):
    """The jobs worth stacking on: live phase 5-7 agents and Workflow runs."""
    return [t for t in tasks if t.get("status") == "running" and t.get("id")
            and (t.get("type") == "workflow" or t.get("type") == "subagent" and t.get("agent_type") in AGENTS)]


def unjudged(session, jobs):
    """The jobs this session has not been judged on; all of them are marked judged."""
    os.makedirs(STATE_DIR, exist_ok=True)
    path = os.path.join(STATE_DIR, re.sub(r"[^A-Za-z0-9_-]", "_", session)[-120:] + ".json")
    try:
        with open(path, encoding="utf-8") as f:
            seen = set(json.load(f))
    except (OSError, ValueError):
        seen = set()
        for old in glob.glob(os.path.join(glob.escape(STATE_DIR), "*.json")):
            if time.time() - os.path.getmtime(old) > STATE_MAX_AGE_S:
                os.remove(old)
    new = [j for j in jobs if j["id"] not in seen]
    if new:
        tmp = path + ".%d.tmp" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(sorted(seen | {j["id"] for j in new}), f)
        os.replace(tmp, path)
    return new


def calls(line):
    """[(tool name, input)] of one main-session transcript line."""
    if '"tool_use"' not in line:
        return []
    try:
        e = json.loads(line)
    except ValueError:
        return []
    c = (e.get("message") or {}).get("content") if e.get("type") == "assistant" and not e.get("isSidechain") else None
    return [(b.get("name"), b.get("input") or {}) for b in c if isinstance(b, dict) and b.get("type") == "tool_use"] if isinstance(c, list) else []


def since_launch(transcript):
    """(calls after the newest launch, text of the last call that names a task folder)."""
    from kaizen import last_path
    with open(transcript, "rb") as f:
        f.seek(0, os.SEEK_END)
        f.seek(max(0, f.tell() - TAIL_BYTES))
        lines = f.read().decode("utf-8", "replace").splitlines()
    acts, named = [], ""
    for line in lines:
        for name, inp in calls(line):
            text = json.dumps(inp, ensure_ascii=False)
            named = text if last_path(text) else named
            if name in LAUNCH:
                acts = []
            else:
                acts.append((name, inp))
    return acts, named


def progress_status(named, cwd):
    """`status:` of the task the call names, from the checkout its path points into, else from the one around cwd.

    WHY the path first: a session opened in the main checkout can run a task that lives in a worktree, and the main
    checkout then holds an older committed copy of the same PROGRESS.md."""
    from kaizen import last_path
    hit = last_path(named)
    if not hit:
        return None
    slug = re.escape(hit[0])
    roots = [pathlib.Path(m) for m in re.findall(rf"(/[^\s\"'`]*?)/(?:tmp|\.claude/PRPs/plans)/{slug}/", named)[-1:]]
    here = pathlib.Path(cwd or "/")
    for root in (*roots, here, *here.parents):
        f = root / ".claude" / "PRPs" / "plans" / hit[0] / "PROGRESS.md"
        if f.is_file():
            m = STATUS.match(f.read_text(encoding="utf-8", errors="replace"))
            return m[1] if m else None
    return None


def prepared(name, inp):
    """True for a call that wrote something other than this wave's records."""
    if name in ("Write", "Edit", "NotebookEdit"):
        return os.path.basename(str(inp.get("file_path") or inp.get("notebook_path") or "")) not in RECORDS
    return name == "Bash" and bool(PREP_CMD.search(inp.get("command") or ""))


def message(jobs):
    kinds = collections.Counter(j.get("agent_type") or "Workflow" for j in jobs)
    if kinds["tdd-guide"]:
        step = "PROGRESS 這一波的紀錄骨架、下一波每片的 brief 與主寫紅測試；已是最後一波就寫走一趟的任務書與測試檢查員的派工單"
    elif kinds["ui-lane-reviewer"]:
        step = "在第 5 階段是第 6 階段的共用任務書與各路派工單（只寫不派），在第 7 階段是 BACKLOG 分流與流出分析"
    else:
        step = "這一階段的 PROGRESS 紀錄、第 7 階段修復片共用任務包的固定段落"
    who = "、".join(f"{k}×{n}" for k, n in kinds.items())
    return (f"{PREFIX} 還有 {len(jobs)} 顆在跑（{who}），派出後還沒備下一步。先做不必等它們結果的，做完再停：{step}"
            f"（清單在這一階段檔案的「{SECTION}」）。已經備好、或下一步全看它們的結果，回一句是哪一種就停。")


def hook():
    data = json.load(sys.stdin)
    if data.get("hook_event_name") != "Stop" or data.get("agent_id") or data.get("stop_hook_active"):
        return
    jobs = running(data.get("background_tasks") or [])
    if not jobs:
        return
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    if not unjudged(str(data.get("session_id") or ""), jobs) or "/compact" in (data.get("last_assistant_message") or ""):
        return
    acts, named = since_launch(data["transcript_path"])
    if progress_status(named, data.get("cwd")) != "doing" or any(prepared(*a) for a in acts):
        return
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "Stop", "additionalContext": message(jobs)}}, ensure_ascii=False))


def report(days, project_dir=None):
    """Reminders in main transcripts of the last N days, and after how many the next step was written before anything woke the session."""
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    from _usage import project_dirs
    sent, used, sessions = 0, 0, set()
    for d in ([project_dir] if project_dir else project_dirs(all_worktrees=True)):
        for path in glob.glob(os.path.join(glob.escape(str(d)), "*.jsonl")):
            if os.path.getmtime(path) < time.time() - days * 86400:
                continue
            waiting = False  # between a reminder and the next message that woke the session
            with open(path, encoding="utf-8", errors="replace") as f:
                for line in f:
                    if waiting and any(prepared(*c) for c in calls(line)):
                        used, waiting = used + 1, False
                    elif PREFIX in line or waiting and '"user"' in line:
                        try:
                            e = json.loads(line)
                        except ValueError:
                            continue
                        a = e.get("attachment") or {}
                        if a.get("type") == "hook_additional_context" and any(str(x).startswith(PREFIX) for x in a.get("content") or []):
                            sent, waiting = sent + 1, True
                            sessions.add(path)
                        elif e.get("type") == "user" and "tool_result" not in line:
                            waiting = False
    print(f"last {days:g} days: {sent} reminders in {len(sessions)} sessions; next step prepared after {used} ({used / max(sent, 1) * 100:.0f}%)")


def main():
    if "--help" in sys.argv or "-h" in sys.argv:
        print(__doc__)
        return
    if "--report" in sys.argv:
        days = float(sys.argv[sys.argv.index("--days") + 1]) if "--days" in sys.argv else 14.0
        report(days, sys.argv[sys.argv.index("--project-dir") + 1] if "--project-dir" in sys.argv else None)
        return
    try:
        hook()
    except Exception:
        pass


if __name__ == "__main__":
    main()
