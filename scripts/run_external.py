# -*- coding: utf-8 -*-
"""Run one external review lane (codex / grok / agy) against a frozen snapshot. Run it in the background.

Usage:
  python3 run_external.py codex --packet <packet.md> --snapshot <wt-snap> --out <lane-codex.md> [--root <repo>]
  python3 run_external.py grok  --packet <packet.md> --snapshot <wt-snap> --out <lane-grok.md>
  python3 run_external.py agy   --packet <packet.md> --snapshot <wt-snap> --out <lane-agy.md>
  --purpose opinion (default review) for an outside opinion rather than a review: phase 2 direction/creative
  questions and the loop-breaker discussion. It only changes codex's effort (CODEX_EFFORT).
  --agy-key (agy only) runs this one call on the owner's Gemini API key (pay-per-use) instead of the signed-in
  quota; the key is read from ~/.agy-api/key (AGY_KEY_FILE overrides), saved by `zsh ~/.agy-api/set-key.sh`.
A log is written next to --out as ext-<lane>.log, and a status file as <out stem>.status.json
(lane-codex.md -> lane-codex.status.json) that reviewcov.py reads. The CLI writes to <out>.partial;
only a zero-exit, non-blank report replaces <out>, so a failure never clobbers or impersonates a report.
Exit: 0 ok; the CLI's exit code when it failed; 3 when it exited 0 without a report; 2 agy packet too big
or --agy-key without a saved key;
124 agy hit --print-timeout, or any lane ran past its wall clock (--timeout SECONDS, default codex 45 min,
grok 60 min, agy 40 min), when the CLI and everything it started are killed (partial output kept, never promoted).
Pitfalls: references/external-review.md.
"""
import argparse
import os
import pathlib
import signal
import subprocess
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from _lanes import write_status  # noqa: E402

# WHY: owner 12-13 picked gpt-6.3-astra: high for reviews (diff / PLAN), xhigh for outside opinions
# (direction and creative questions, loop-breaker). 6.2-astra xhigh on every review was too costly (11-25).
CODEX_MODEL = "gpt-6.3-astra"
CODEX_EFFORT = {"review": "high", "opinion": "xhigh"}
GROK_MODEL = "grok-4.7"
AGY_MODEL, AGY_EFFORT = "gemini-4-neon", "xhigh"
# WHY: the CLI waits at most 5 min for the first streamed bytes (hard-coded, no flag), then restarts the
# whole request; big packets keep tripping it (≤90KB 5/5 first-try in 5–8 min; 137–167KB mostly 30–80 min
# of restarts). 90KB avoids the restarts; the print timeout turns a restart loop into a fast "didn't run".
AGY_MAX_BYTES = 90_000
# WHY: owner 12-17 added a Gemini API key for when the signed-in quota runs out. It is pay-per-use, so it is
# opt-in per run (--agy-key) and never a silent fallback; --settings is session-only, the saved sign-in stays.
AGY_KEY_FILE = pathlib.Path.home() / ".agy-api" / "key"
AGY_KEY_SETTINGS = '{"modelProvider": "gemini"}'
AGY_PRINT_TIMEOUT = "20m"
# WHY: a hung CLI used to hold its lane until someone noticed. The longest finished runs on record (12-08, about
# 260 runs) were codex 19 min, grok 35 min, agy 20 min (its own print timeout); these leave room above them.
WALL_S = {"codex": 45 * 60, "grok": 60 * 60, "agy": 40 * 60}
EXIT_TIMEOUT = 124


def _run(argv, wall_s, log_path, **kw):
    """Run argv in its own process group; past wall_s kill the group and return EXIT_TIMEOUT."""
    p = subprocess.Popen(argv, start_new_session=True, **kw)
    try:
        return p.wait(timeout=wall_s)
    except subprocess.TimeoutExpired:
        # INVARIANT: the group, not the pid: the CLIs start workers that would keep running and writing.
        os.killpg(p.pid, signal.SIGKILL)
        p.wait()
        with open(log_path, "a") as log:
            log.write(f"\nrun_external: killed after {wall_s}s (wall clock)\n")
        return EXIT_TIMEOUT


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("lane", choices=["codex", "grok", "agy"])
    ap.add_argument("--packet", required=True)
    ap.add_argument("--snapshot", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--root", default=None, help="cwd for codex (repo root); default: snapshot's parent repo cwd")
    ap.add_argument("--purpose", choices=["review", "opinion"], default="review",
                    help="review: diff/PLAN review; opinion: direction/creative question (codex effort only)")
    ap.add_argument("--agy-key", action="store_true",
                    help="agy only: run on the saved Gemini API key (pay-per-use) instead of the signed-in quota")
    ap.add_argument("--timeout", type=int, default=None, help="wall clock in seconds; default per lane (see Exit)")
    a = ap.parse_args()
    if a.agy_key and a.lane != "agy":
        ap.error("--agy-key only applies to the agy lane")
    wall = a.timeout or WALL_S[a.lane]
    # INVARIANT: resolve before any CLI runs — grok gets cwd=snapshot and codex cwd=--root, so a
    # caller-relative path handed over as-is points inside that cwd ("Failed to read 'tmp/…'").
    packet, snap, out = (pathlib.Path(p).resolve() for p in (a.packet, a.snapshot, a.out))
    log_path = out.parent / f"ext-{a.lane}.log"
    partial = out.with_name(out.name + ".partial")
    status_file = out.with_suffix(".status.json")
    size = packet.stat().st_size
    base = dict(lane=a.lane, purpose=a.purpose, snapshot=str(snap), packet=str(packet), packet_bytes=size, log=str(log_path))
    if a.lane == "agy":
        base["auth"] = "api-key" if a.agy_key else "login"
    print(f"{a.lane}: packet {size} bytes")
    # WHY: a partial left by an earlier crash would otherwise be promoted as this run's report.
    partial.unlink(missing_ok=True)
    t0 = time.time()
    if a.lane == "codex":
        # WHY: codex writes -o only on success, so pointing it at <out> let the previous round's
        # report survive a failure and be read as current.
        with open(packet) as fin, open(log_path, "w") as log:
            rc = _run(["codex", "exec", "-m", CODEX_MODEL, "-c", 'sandbox_mode="read-only"',
                       "-c", f"model_reasoning_effort={CODEX_EFFORT[a.purpose]}", "-C", str(snap),
                       "--skip-git-repo-check", "-o", str(partial), "-"],
                      wall, log_path, stdin=fin, stdout=log, stderr=subprocess.STDOUT, cwd=a.root or None)
    elif a.lane == "grok":
        with open(partial, "w") as fout, open(log_path, "w") as log:
            rc = _run(["grok", "--prompt-file", str(packet), "--verbatim", "-m", GROK_MODEL,
                       "--output-format", "plain"], wall, log_path, stdout=fout, stderr=log, cwd=str(snap))
    else:
        if size > AGY_MAX_BYTES:
            err = (f"agy packet is {size} bytes (> {AGY_MAX_BYTES}); bigger packets keep tripping the CLI's 5-min "
                   "first-output timeout and restart - trim or split it (references/external-review.md)")
            write_status(status_file, **base, rc=2, ok=False, secs=0, report=None, error=err)
            print(err, file=sys.stderr)
            sys.exit(2)
        auth, env = [], None
        if a.agy_key:
            key_file = pathlib.Path(os.environ.get("AGY_KEY_FILE") or AGY_KEY_FILE)
            key = key_file.read_text().strip() if key_file.is_file() else ""
            if not key:
                err = f"--agy-key: no key in {key_file}; the owner saves one with `zsh ~/.agy-api/set-key.sh`"
                write_status(status_file, **base, rc=2, ok=False, secs=0, report=None, error=err)
                print(err, file=sys.stderr)
                sys.exit(2)
            # INVARIANT: the key travels only in the child's environment - never argv, the log or the status file.
            auth, env = ["--settings", AGY_KEY_SETTINGS], dict(os.environ, GEMINI_API_KEY=key)
            print("agy: running on the Gemini API key (pay-per-use)")
        with open(partial, "w") as fout, open(log_path, "w") as log:
            rc = _run(["agy", *auth, "--model", AGY_MODEL, "--effort", AGY_EFFORT,
                       "--print-timeout", AGY_PRINT_TIMEOUT, "--print", packet.read_text()],
                      wall, log_path, stdout=fout, stderr=log, cwd=str(snap), env=env)
    secs = int(time.time() - t0)
    # INVARIANT: agy's print timeout exits 0 and leaves the partial answer on stdout (marker on stderr only);
    # without this a cut-off report would be promoted as complete. 124 = timeout, like coreutils timeout.
    if a.lane == "agy" and rc == 0 and "print timeout after" in log_path.read_text(errors="replace"):
        rc = 124
    has_text = partial.exists() and partial.read_text(errors="replace").strip() != ""
    ok = rc == 0 and has_text
    if ok:
        partial.replace(out)
    write_status(status_file, **base, rc=rc, ok=ok, secs=secs, report=str(out.resolve()) if ok else None)
    if ok:
        print(f"{a.lane} EXIT 0 after {secs}s; report {out} ({out.stat().st_size} bytes)")
        if "truncat" in out.read_text(errors="replace").lower():
            print("WARNING: report mentions truncation - check the packet size")
        return
    why = f"exit {rc}" if rc != 0 else "exit 0 but no report / blank report"
    stale = f"; {out} is from an earlier run, NOT this one" if out.exists() else ""
    kept = f"; partial output kept at {partial}" if partial.exists() else ""
    print(f"{a.lane} FAILED ({why}) after {secs}s; see {log_path}{kept}{stale}", file=sys.stderr)
    sys.exit(rc if rc != 0 else 3)


if __name__ == "__main__":
    main()
