# -*- coding: utf-8 -*-
"""Count main-session self-corrections ("更正", "我前面說…錯") and how many of them corrected a claim
that had been labelled 推測, plus how often the follow-up hook fired.

Acceptance scan for `.claude/rules/evidence-and-root-cause.md` §說法要穩 and the UserPromptSubmit hook
`.claude/hooks/followup-evidence-reminder.py` (ACCEPTANCE.md, 2026-12-07 row).

Usage:
  python3 selfcorrect.py [--days 21] [--project-dir ~/.claude/projects/<proj>] [--hook <hook.py>] [--show 10]

Output (stdout): owner messages, self-corrections (and per 100 owner messages), corrections whose text says the
earlier claim was 推測 (protocol-compliant), hook fires, and the share of owner messages the hook's regex matches.
Subagent transcripts (isSidechain) are skipped: the owner never talks to them.
"""
import argparse
import importlib.util
import json
import os
import pathlib
import re
import sys
import time

DEFAULT_PROJ = pathlib.Path.home() / ".claude/projects/-Users-huntwu-Desktop-deepweave-deepweave"
DEFAULT_HOOK = pathlib.Path("/Users/huntwu/Desktop/deepweave/deepweave/.claude/hooks/followup-evidence-reminder.py")
CORRECTION = re.compile(
    r"(我(前面|剛才|剛剛|之前|上面)(說|講|的說法|的判斷|報的|寫的).{0,12}(錯|不對|不成立|不準|有誤)"
    r"|更正[:：]|收回(前面|剛才|上面)|說錯了|判斷錯了|前面的說法|剛才的說法|先前的說法)"
)
LABELLED = re.compile(r"推測")
# INVARIANT: same marker the hook prints first (followup-evidence-reminder.py INVARIANT).
HOOK_MARK = "[followup-evidence]"


def text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(x.get("text", "") for x in content if isinstance(x, dict) and x.get("type") == "text")
    return ""


def load_followup(hook_path):
    try:
        spec = importlib.util.spec_from_file_location("followup_hook", hook_path)
        if spec is None or spec.loader is None:
            raise ImportError(f"cannot load {hook_path}")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.FOLLOWUP, mod.HEAD
    except Exception as e:  # noqa: BLE001 — replay is optional; say so instead of failing the scan
        print(f"selfcorrect: hook regex not loaded ({e}); replay skipped", file=sys.stderr)
        return None, 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=float, default=21)
    ap.add_argument("--project-dir", type=pathlib.Path, default=DEFAULT_PROJ)
    ap.add_argument("--hook", type=pathlib.Path, default=DEFAULT_HOOK)
    ap.add_argument("--show", type=int, default=10, help="print the last N corrections")
    a = ap.parse_args()

    followup, head = load_followup(a.hook)
    cutoff = time.time() - a.days * 86400
    files = [f for f in a.project_dir.glob("*.jsonl") if f.stat().st_mtime >= cutoff]
    owner = corrections = labelled = fires = matched = 0
    shown = []
    for f in sorted(files, key=os.path.getmtime):
        last_owner = ""
        for line in open(f, errors="replace"):
            # WHY: writing or reading the hook file echoes the marker inside tool_use / tool_result
            # records; only the injected context is a fire.
            if HOOK_MARK in line and "tool_use" not in line and "tool_result" not in line:
                fires += 1
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if d.get("isSidechain"):
                continue
            kind = d.get("type")
            txt = text_of(d.get("message", {}).get("content"))
            if kind == "user":
                if not txt or txt.startswith("<"):
                    continue
                owner += 1
                last_owner = txt.replace("\n", " ")[:100]
                if followup is not None and followup.search(txt[:head]):
                    matched += 1
            elif kind == "assistant" and txt:
                m = CORRECTION.search(txt)
                if not m:
                    continue
                corrections += 1
                window = txt[max(0, m.start() - 80): m.end() + 200]
                ok = bool(LABELLED.search(window))
                labelled += ok
                shown.append((d.get("timestamp", "")[:10], f.stem[:8], "推測✓" if ok else "未標", last_owner,
                              window.replace("\n", " ")[:160]))

    per100 = 100 * corrections / owner if owner else 0
    print(f"SELFCORRECT days={a.days:g} transcripts={len(files)} owner_msgs={owner} corrections={corrections} "
          f"per100={per100:.2f} labelled={labelled}/{corrections} hook_fires={fires} "
          f"hook_match={matched}/{owner} ({100 * matched / owner if owner else 0:.1f}%)")
    for row in shown[-a.show:] if a.show > 0 else []:
        print(" | ".join(row))
    return 0


if __name__ == "__main__":
    sys.exit(main())
