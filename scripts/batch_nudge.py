#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Nudge a subagent when two messages in a row each sent one read that did not depend on the other.

Hook mode (default; ~/.claude/settings.json PostToolBatch, no matcher): reads the batch on stdin. When the batch is
one read-only call (turns.tool_label in turns.READ_ONLY), the previous batch of the same agent was one too, and this
call's target (file basename, grep／glob pattern, paths in a Bash command) is not in the previous call's result,
prints one `batch-nudge:` line as additionalContext. At most once per COOLDOWN batches per agent. Main session
(no agent_id) gets nothing.

  python3 batch_nudge.py --report --days 2     # nudges sent, and how many next messages carried >1 call

WHY PostToolBatch and not PostToolUse: it fires once per message with every call of that message (`tool_calls`),
so the hook knows a message was a single read without reading the transcript; PostToolUse fires per call and the
rest of a streamed message may not be in the transcript yet (probe 12-08: agent_id／agent_type present inside
subagents, transcript_path is the main session's, a one-call message fires with n=1).
WHY the dependence check: a read whose target came out of the previous result (grep hit → Read) has to wait for it;
nudging those would teach the agent to guess. Same file again (next range) counts as dependent too.
INVARIANT: fail-open. Any error exits 0 with no output — a hook on every tool batch must never block a run.
INVARIANT: the context starts with `batch-nudge:`; --report greps transcripts for that prefix.
"""
import json
import os
import re
import sys
import time

STATE_DIR = os.path.expanduser("~/.claude/batch-nudge-state")
STATE_MAX_AGE_S = 3 * 86400
COOLDOWN = 10
PREV_RESULT_MAX = 64 * 1024
PREFIX = "batch-nudge:"
PATH_RE = re.compile(r"[\w./-]+\.(?:go|ts|html|css|scss|py|md|mjs|js|json|sql|txt|yaml|yml|sh|toml)")
MSG = (PREFIX + " 這一則和上一則各只發了一個讀取，而這次要讀的（{target}）不在上一次的結果裡——它不必等上一次。"
       "互不相依的 Read／Grep／Glob／唯讀 Bash 放進同一則訊息一起發（3–6 個）；每多一則訊息就重送一次整段 context。"
       "要看到上一次結果才知道下一步讀什麼的，照舊分開發。")


def targets(name, inp):
    inp = inp if isinstance(inp, dict) else {}
    if name == "Read":
        return [os.path.basename(inp.get("file_path") or "")]
    if name in ("Grep", "Glob"):
        return [inp.get("pattern") or ""]
    if name == "LSP":
        return [os.path.basename(inp.get("filePath") or inp.get("file_path") or "")]
    cmd = inp.get("command") or ""
    return [os.path.basename(p) for p in PATH_RE.findall(cmd)] or [cmd[:40]]


def text_of(resp):
    if isinstance(resp, str):
        return resp
    if isinstance(resp, list):
        return "\n".join(x.get("text", "") if isinstance(x, dict) else str(x) for x in resp)
    return json.dumps(resp, ensure_ascii=False) if resp is not None else ""


def state_path(session, agent):
    key = re.sub(r"[^A-Za-z0-9_-]", "_", f"{session}_{agent}")[-160:]
    return os.path.join(STATE_DIR, key + ".json")


def load_state(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        os.makedirs(STATE_DIR, exist_ok=True)
        now = time.time()
        for name in os.listdir(STATE_DIR):
            p = os.path.join(STATE_DIR, name)
            try:
                if now - os.path.getmtime(p) > STATE_MAX_AGE_S:
                    os.remove(p)
            except OSError:
                pass
        return {"batches": 0, "last_nudge": None, "prev": None}


def save_state(path, st):
    tmp = path + ".%d.tmp" % os.getpid()
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False)
    os.replace(tmp, path)


def decide(st, calls, tool_label, read_only):
    """New state and the nudge text (or None) for one batch."""
    st = dict(st)
    st["batches"] = st.get("batches", 0) + 1
    prev, st["prev"] = st.get("prev"), None
    if len(calls) != 1 or not isinstance(calls[0], dict):
        return st, None
    c = calls[0]
    name, inp = c.get("tool_name"), c.get("tool_input") or {}
    if tool_label({"name": name, "input": inp}) not in read_only:
        return st, None
    tg = [t for t in targets(name, inp) if t]
    st["prev"] = {"targets": tg, "result": text_of(c.get("tool_response"))[:PREV_RESULT_MAX]}
    if prev is None or not tg:
        return st, None
    if set(tg) & set(prev.get("targets") or []) or any(t in (prev.get("result") or "") for t in tg):
        return st, None
    last = st.get("last_nudge")
    if last is not None and st["batches"] - last < COOLDOWN:
        return st, None
    st["last_nudge"] = st["batches"]
    return st, MSG.format(target=", ".join(tg)[:80])


def hook():
    data = json.load(sys.stdin)
    agent = data.get("agent_id")
    if not agent or data.get("hook_event_name") not in (None, "PostToolBatch"):
        return
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from turns import READ_ONLY, tool_label
    path = state_path(data.get("session_id") or "", agent)
    st, msg = decide(load_state(path), data.get("tool_calls") or [], tool_label, READ_ONLY)
    save_state(path, st)
    if msg:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolBatch", "additionalContext": msg}},
                         ensure_ascii=False))


def report(days, project_dir=None):
    """Nudges in subagent transcripts of the last N days and the call count of the message that followed each."""
    import collections
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import _usage
    since = time.time() - days * 86400
    per = collections.defaultdict(lambda: [0, 0, 0])  # agent type -> nudges, next msg >1 call, next msg seen
    for proj in ([project_dir] if project_dir else _usage.project_dirs(all_worktrees=True)):
        for af in _usage.agent_files(proj):
            if af.path.stat().st_mtime < since:
                continue
            kind = af.meta.get("agentType") or "?"
            # WHY by message id: one message's tool_use blocks are separate transcript entries and their results
            # can land between them, so "calls in the next message" is every block carrying that message's id.
            pending, mid, n = False, None, 0

            def close():
                if pending and mid is not None:
                    per[kind][2] += 1
                    per[kind][1] += n > 1

            with open(af.path, errors="replace") as f:
                lines = f.readlines()
            for line in lines:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                a = e.get("attachment") or {}
                if e.get("type") == "attachment" and a.get("type") == "hook_additional_context" and \
                        any(str(x).startswith(PREFIX) for x in (a.get("content") or [])):
                    close()
                    per[kind][0] += 1
                    pending, mid, n = True, None, 0
                elif e.get("type") == "assistant" and pending:
                    m = e.get("message") or {}
                    if mid is not None and m.get("id") != mid:
                        close()
                        pending, mid, n = False, None, 0
                        continue
                    mid = m.get("id")
                    n += sum(1 for b in m.get("content") or [] if isinstance(b, dict) and b.get("type") == "tool_use")
            close()
    print(f"last {days:g} days: agent type, nudges, next message had >1 call / next message seen")
    for kind, (n, multi, seen) in sorted(per.items(), key=lambda kv: -kv[1][0]):
        print(f"  {kind:<28} {n:>5}  {multi}/{seen} ({multi / max(seen, 1) * 100:.0f}%)")
    if not per:
        print("  (no nudges)")


def main():
    if "--help" in sys.argv or "-h" in sys.argv:
        print(__doc__)
        return
    if "--report" in sys.argv:
        days = float(sys.argv[sys.argv.index("--days") + 1]) if "--days" in sys.argv else 2.0
        pd = sys.argv[sys.argv.index("--project-dir") + 1] if "--project-dir" in sys.argv else None
        report(days, pd)
        return
    try:
        hook()
    except Exception:
        pass


if __name__ == "__main__":
    main()
