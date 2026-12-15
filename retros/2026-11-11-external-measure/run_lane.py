# -*- coding: utf-8 -*-
"""One-off runner for this retro: scripts/run_external.py with the model / effort overridden in memory.

Usage: python3 run_lane.py <codex|grok|agy> --packet <p> --snapshot <dir> --out <report.md> [--root <dir>]
WHY: the owner asked for the strongest model at the highest effort for this discussion only; the skill's
pinned review recipe (gpt-6-sol xhigh, grok without an effort flag) stays as it is until an A/B says otherwise.
Probed 2026-11-11: codex accepts gpt-6-astra and gpt-6.1-sol up to effort max; grok tops out at xhigh;
agy's gemini-4-argon tops out at high (the recipe's value).
"""
import pathlib
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "scripts"))
import run_external as r  # noqa: E402

r.CODEX_MODEL, r.CODEX_EFFORT = "gpt-6-astra", "max"
_run = subprocess.run


def run(cmd, *a, **k):
    if cmd and cmd[0] == "grok":
        cmd = list(cmd) + ["--reasoning-effort", "xhigh"]
    return _run(cmd, *a, **k)


subprocess.run = run
r.main()
