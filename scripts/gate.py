# -*- coding: utf-8 -*-
"""Run a test gate (Go, Angular, ai-service) and report one verdict nothing can misread as green.

Usage:
  python3 gate.py go --tree T [--pkg P ...] [--run NAME ...] [--integ] [--race] [--all] [--timeout D]
                     [--overlay F] [--tags-off] [--build|--vet [--tags T]] [--max-wait S] [--no-shard] [--shuffle on|SEED]
  python3 gate.py fe --tree T --project frontend|admin [--include PATH ...] [--timeout D] [--max-wait S]
  python3 gate.py fe-build --tree T --project frontend|admin [--timeout D] [--max-wait S]
  python3 gate.py fe-checks --tree T [--baseline-tree B] [--timeout D]
  python3 gate.py ai --tree T --repo R [--kind pytest|ruff|mypy] [PATH ...] [--timeout D]
  python3 gate.py lint --tree T [--pkg P ...] [--concurrency 2] [--memlimit 3000MiB] [--gogc 50] [--image I]
                       [--timeout 40m] [--max-wait 1800] [--clean-docker] [--ignore-prefix tmp/ ... | --no-ignore]
                       [--cache-cap-mb N]
  python3 gate.py clean-docker [--apply]
  python3 gate.py --await OUT [--await-max SECONDS]
Shared: --out FILE (default <T>/tmp/gate/<mode>-<time>.out), --expect red|green, --known-red FILE, --no-known-red,
        --label TEXT

go: runs in <T>/backend-golang without GOROOT. --run repeats, one name each: --run '^TestA$' --run '^TestB$'.
    A plain `A|B` in one --run (no group, class, backslash or `/`) is read as --run A --run B, each name checked
    on its own; any other `|` is a tool error. --integ adds
    -tags integration and a dockerslot (-timeout 1500s); --all implies it, takes every slot (--max-wait 1800,
    -timeout 2400s, ./...). --tags T passes -tags T to --build or --vet only, to compile files behind other tags.
    --pkg accepts ./internal/x, internal/x, backend-golang/internal/x or an absolute path.
    An --integ/--all run removes leftover testcontainers before it starts and after it ends, however it ends
    (line `docker: cleaned N leftover testcontainers`); its own containers count once the go test has exited.
    The docker slot is held by this process (--max-wait 600, --all 1800): `seconds` and -timeout start once it is
    held, a wait of a second or more prints `docker slot: waited Ns` (`slot_wait` in the summary), and past
    --max-wait the verdict is SLOT-TIMEOUT. Inside a dockerslot.py wrapper that holds the pool the run uses the
    wrapper's slot and queues for none; --all inside a wrapper holding one slot is a tool error before anything runs.
    --all with no --pkg and no --run is split: each package of GO_SHARDS (./cmd/server 4, ./internal/worker 3,
    ./internal/dwelling 3) runs as slices of one `go test -c` binary, beside one `go test -p <CPUs - slices>` of every
    other package, longest first, so as many test binaries run at once as before. Slices are evened out over the
    seconds earlier complete runs took (gotimes.json next to the slot files, 14 days; a hint only), and the last one
    takes whatever the others do not name. Too few CPUs to leave the rest 4, or a tree without those packages: plain.
    --integ with one --pkg of GO_SHARDS and no --run is split too, one slice per docker slot: it queues for one slot
    as ever, then takes up to 2 more only if they are free and nobody is waiting, and gives each back as its slice
    ends. Never inside a dockerslot.py wrapper.
    A split run in which a slice, a listed test or a listed package never reported is INCOMPLETE, and so is a slice
    still running a minute past -timeout. Line `sliced: <pkg> x<n> (<seconds per slice>); build Ns; rest -p N Ns`,
    `shards` in the summary; `cmd` stays the plain command. --no-shard: plain. When the packages or a package's tests
    cannot be listed the run is plain, or that package one slice, and a line `not sliced: ...` / `... ran as one
    slice: ...` says why.
    A Docker run of more than one package or slice also prints `time: queued Ns, ran Ns, last alone Ns (<what ran
    last, after all else had ended>)`; every Docker run prints `該切而還沒切` for a package of 300 s or more that is
    not in GO_SHARDS (`slice_candidates`), and its summary has `tree_state`, a digest of the tree it read.
    After a Go run of any kind (--build and --vet too) the Go build cache is cleaned in the background, at most once
    per 3 hours on this machine: entries nobody used for 8 hours go (_goclean.py; goclean.log next to the slot
    files has a line per clean). The run never waits for it. A line `go cache: ...` is printed only when the last
    clean failed or none could be started, and never changes the verdict or the exit code.
fe: --include accepts absolute, repo-relative or workspace-relative paths, or a glob under projects/.
fe, fe-build: queue machine-wide (flock files, same directory as dockerslot.py). A whole-project `fe` holds the
    single slot of pool `fe`, so whole runs go one at a time (--max-wait 1800). An --include run or a build holds
    one of 3 slots of pool `fe-narrow` (--max-wait 300) and never waits for a whole run; an --include run gets
    VITEST_MAX_WORKERS=4. --timeout starts once the slot is held. Past --max-wait seconds the verdict is
    SLOT-TIMEOUT and nothing ran. A wait of a second or more prints `fe slot: waited Ns` (`slot_wait` in the
    summary). Who holds what: python3 dockerslot.py --pool fe --slots 1 --status (fe-narrow: --slots 3).
fe without --include, --known-red or --no-known-red also leaves its summary in the worktree's git directory
    (gate-fe-<project>.json) with a digest of HEAD and every dirty file outside tmp/ and .claude/PRPs/plans/; recv.py
    takes a passing one over instead of running the same files again. Nothing is kept when a file was written while
    the tests ran, even if it was put back (`*.generated.*` aside: a spec runs the generator), or while a mutate.py run
    is unrecovered; a red stays until the files change. A passing run recv.py cannot take over prints
    `收件不能沿用這次整包: <why>` (`not_reusable` in the summary).
fe-checks: in <T>/angular-workspace, `node scripts/<f>` for every scripts/check-*.mjs, then `node --test scripts/<f>`
    for every scripts/*.test.mjs, each its own test named by file, all of them even after a red one, 6 at a time
    (default --timeout 300s). With --baseline-tree B, a red item that is red in B/angular-workspace too is RED-KNOWN; only the
    red items run there, so a green run costs nothing extra. An item B does not have is never RED-KNOWN. B without
    node_modules borrows <T>'s through a symlink for that run and loses it after.
ai: always a throwaway container; never host uv/pytest. --repo owns the shared Linux ai-service/.venv.
    A stopped run (timeout, signal) removes the container it started; so does a stopped lint batch.
clean-docker: lists leftover testcontainers (dead/exited, owner gone = the go test that started them has ended, or
    owner unknown and older than 50 minutes; see _dockerclean.py); --apply removes them. A container whose
    go test is still alive is never listed.
lint: golangci-lint in docker on <T>/backend-golang, one docker slot per batch and at most 2 lints at once on the machine
    (pool `lint`; each may use 3 GB of the docker VM), GOMEMLIMIT/GOGC/--concurrency
    set. --pkg as in go (default ./...). The image defaults to `golangci_lint_image` in <T>/justfile. When a run is
    killed for memory (rc 137, `signal: killed`, `Killed`, `cannot allocate memory`), the first run is re-planned as
    ./cmd/... plus one ./internal/<dir>/... per directory in 4 batches, a later batch is halved, and a single pattern
    that still dies is listed as not finished. A batch past --timeout is not finished. Every batch's output is
    appended to --out after a `=== batch <i>/<n>: <patterns>` line. Line 2 is `clean-docker found=N removed=N`:
    leftover testcontainers are always listed and removed only with --clean-docker. An issue (typecheck included)
    whose path starts with an --ignore-prefix (repeatable, replaces the default tmp/, the gitignored probes) never
    counts; --no-ignore counts everything, an empty prefix is a tool error.
    Every batch mounts the volume `deepweave-golangci-cache` at /root/.cache (Go build cache and golangci's own),
    shared by every tree on the machine, so a rerun rechecks only the packages that changed and their dependents.
    Before the first batch its size is read once (`du` in a throwaway container). Over --cache-cap-mb (default
    `golangci_cache_cap_mb` in <T>/justfile, else 8000; 0 = no check) the volume is removed with `docker volume rm`
    and the run rebuilds it; docker refuses while another container mounts it, and then it stays. A line
    `cache: <size>MB over cap <cap>MB, reset|kept (...)` is printed only then; the summary's `lint.cache` always
    says what happened. A size that cannot be read removes nothing. None of this changes the verdict.
    First line: GATE lint <verdict> issues=<new> known=<listed hits> ignored=<n> batches=<finished>/<planned>
    incomplete=<patterns> out=<path>, then one line per new issue (`path:line:col message (linter)`) and per unfinished pattern.

Known-red list: `fe` reads <T>/angular-workspace/known-red-<project>.txt and `go --integ/--all` reads
<T>/backend-golang/known-red-integration.txt when they exist; --known-red FILE replaces it, --no-known-red turns
it off; giving both is a tool error. A line is one test's exact full name; `TestX/*` (go only) is TestX and every
subtest under it; `unhandled <N> <spec> :: <message>` is exactly N uncaught errors whose whole message is that text
from that spec; an --include run expects only the entries of the specs it includes. `#` starts a comment line. A
listed test may pass or fail; any other red stays red. Flags are never abbreviated.
`lint` reads <T>/backend-golang/known-red-golint.txt (missing = empty): `<path> :: <linter> :: <message>`, path as
golangci prints it, no line number; an issue is listed when path and linter are equal and its message starts with
<message>. A `typecheck` issue is a compile error: BUILD-FAIL, never on the list.

Verdicts: GREEN | RED | RED-KNOWN | BUILD-FAIL | NO-TESTS | INCOMPLETE | SLOT-TIMEOUT.
RED means an assertion failed: compile errors are BUILD-FAIL; panics, timeouts, kills, tests that started
without ending and unhandled errors off the list are INCOMPLETE. A --run name that matched nothing or only skipped
tests, or an explicit --pkg with zero tests, is NO-TESTS even when something else passed or every
red is on the list.

Exit: 0 matches the expectation (default green; RED-KNOWN counts as green, --expect red needs a new RED
      and a test for every --run);
      1 does not match; 2 tool error; 3 NO-TESTS; 4 INCOMPLETE; 75 gave up waiting for a slot (docker or fe).

First stdout line: GATE <mode> <verdict> pass=N fail=N skip=N <sec>s out=<path>. Full text goes to --out and
machine-readable results to <out>.summary.json; `packages` there is {"./internal/x": tests run (pass + fail, no skip)}
for go test runs, a missing key meaning 0, and null for every other mode.

--await OUT waits, in one blocking call, for the gate started in the background with that exact --out, then prints
what that run printed and exits with its code. Past --await-max seconds (default 270, inside a subagent's 5-minute
prompt cache) it prints `GATE AWAIT-RUNNING` and exits 124: call it again. A run that was killed prints
`GATE AWAIT-ENDED` (exit 2), never a verdict; no run at that --out within 30 s prints `GATE AWAIT-NO-RUN` (exit 2).
A run without --out cannot be awaited. A second gate on an --out that a live gate is writing is a tool error.

The command line refuses a tree with an unrecovered mutate.py run (exit 2). Import: gate.run_gate(argv) returns the
summary dict, raises ToolError and does not make that check; gate.pending_mutation(tree) is that check.
"""
import argparse
import datetime
import fnmatch
import json
import os
import pathlib
import re
import shlex
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import threading
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import _dockerclean  # noqa: E402
import _goclean  # noqa: E402
import _gotimes  # noqa: E402
import _runlock  # noqa: E402
import dockerslot  # noqa: E402
from _common import tree_state, written_since  # noqa: E402

EXIT_MISMATCH = 1
EXIT_TOOL = 2
EXIT_NO_TESTS = 3
EXIT_INCOMPLETE = 4
EXIT_SLOT = 75

DOCKERSLOT = pathlib.Path(__file__).resolve().parent / "dockerslot.py"
AI_IMAGE = "ghcr.io/astral-sh/uv:python3.12-bookworm"
# WHY: `docker run --rm` removes the container only while its client lives; a client killed at a timeout leaves
# the container running with nothing pointing at it. The label lets this process find what it started.
RUN_LABEL = f"seven-phase.gate={os.getpid()}-{time.time_ns()}"
MUTATE_POINTER = "mutate-journal"
PASSING_VERDICTS = ("GREEN", "RED-KNOWN")
MUTATE_SCRIPT = pathlib.Path(__file__).resolve().parent / "mutate.py"
WALL_DEFAULT_S = 1200
TERM_GRACE_S = 5
MAX_LISTED = 20
MAX_STDOUT_LINES = 30
MSG_LINE_WIDTH = 160

ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
DURATION_RE = re.compile(r"^(\d+(\.\d+)?(ns|us|ms|s|m|h))+$")
# WHY: `gate.py go --help` printed flags only, and callers then wrote go's own `-run 'A|B'`; the first thing a mode's
# help shows after its flags is the form this tool wants.
MODE_EPILOG = {
    "go": ("Example, two tests by name (repeat --run, one name each):\n"
           "  python3 gate.py go --tree T --pkg ./internal/x --run '^TestA$' --run '^TestB$'\n"
           "Every rule and verdict: python3 gate.py --help"),
}
GO_FATAL_RE = re.compile(r"^(panic: |signal: |fatal error: )")
GO_TIMED_OUT_RE = re.compile(r"^panic: test timed out")
GO_RUNNING_RE = re.compile(r"^\t\t(\S+) \(\S+\)$")
GO_BUILD_FAIL_RE = re.compile(r"^FAIL\s+\S+ \[(build|setup) failed\]")
GO_TIME_RE = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(\.\d+)?(Z|[+-]\d\d:\d\d)$")
GO_LOG_LINE_RE =re.compile(r"^\s+\S+\.go:\d+:")
GO_FRAME_RE = re.compile(r"^\s*(=== |--- |PASS$|FAIL$)")
GO_EMPTY_LOG_RE = re.compile(r"^\s*\S+\.go:\d+:\s*$")
GO_MODULE_RE = re.compile(r"""^module\s+"?([^\s"]+)"?""", re.M)
FE_FAIL_RE = re.compile(r"^\s*FAIL\s+(?:\S+\s+)?(\S+\.(?:ts|tsx|js|mjs)\b.*)$")
FE_SUITE_RE = re.compile(r"^(.*) \[ (.*) \]$")
FE_RUN_RE = re.compile(r"^\s*RUN\s+v\d")
FE_RULE_RE = re.compile(r"^\s*⎯")
FE_UNHANDLED_HEAD_RE = re.compile(r"^\s*⎯+ Unhandled Errors ⎯+\s*$")
FE_UNHANDLED_BLOCK_RE = re.compile(r"^\s*⎯+ \S.*? ⎯+\s*$")
FE_ORIGIN_RE = re.compile(r'This error originated in "([^"]+)" test file')
FE_UNHANDLED_LABEL = "vitest unhandled errors: "
FE_CHECK_START_RE = re.compile(r"^=== fe-check (\S+)$")
FE_CHECK_EXIT_RE = re.compile(r"^=== fe-check-exit (\S+) (-?\d+)$")
FE_CHECK_TAIL = 12
# WHY: the whole set runs in about 10 s; past 5 minutes something hangs, and the gate must end on its own.
FE_CHECKS_WALL = "300s"
FE_CHECKS_RUNNER = pathlib.Path(__file__).resolve().parent / "_fechecks.py"
# WHY 6: one after another the 27 items took 19 s (12-11); the slowest alone takes 8 s, so more than a handful
# at once buys nothing and only adds node processes.
FE_CHECKS_JOBS = 6
# WHY: a whole-project `ng test` starts cpu-1 vitest workers (17 on the 18-core machine, about 6 GB). Five at once
# (12-11: four fix slices of one session plus one receive) took 650-800 s each against 200 s alone and 10-109
# tests per run died on the 5 s test timeout, so every result was thrown away. One at a time, five runs take
# about 17 minutes and each one counts.
FE_WHOLE = ("fe", 1, "1800")
# WHY a second pool: a narrow run is a slice's red-green loop, seconds long and usually a foreground call; behind
# a whole run it would outlast the caller's timeout and its prompt cache. Uncapped it starts one worker per spec
# file (14 for a 14-file directory, probed 12-11), so 3 slots x 4 workers bounds what rides beside a whole run.
FE_NARROW = ("fe-narrow", 3, "300")
FE_NARROW_WORKERS = "4"
# WHY: in `go --all` every package was done by 270 s except ./cmd/server, whose tests run one after another for
# 390-670 s (12-11, 31 runs); the whole run, and every docker slot it holds, waited on that one binary.
# ./internal/worker (230-270 s) is the next longest. (package, slices) in the order they are sliced.
# INVARIANT: only packages whose sliced and unsliced runs were compared test by test and matched; tests that lean on
# an earlier test of their package pass whole and break sliced, or the other way round.
GO_SHARDS = (("./cmd/server", 4), ("./internal/worker", 3), ("./internal/dwelling", 3))
# WHY 3: each slice holds a docker slot of its own, so a slot still stands for one test binary and its postgres; more
# would let one package take most of the pool.
GO_ONE_SLICES = 3
# WHY: ./internal/dwelling grew to 864 s and held every full run for two weeks before anyone looked. In 13 full runs
# to 12-23 it was the only package past this; the next one took 229 s.
GO_SLICE_HINT_S = 300
# INVARIANT: slices are taken out of the main run's -p, so the number of test binaries (each with its own postgres
# container in the 12 GB docker VM) running at once stays what a plain `go test ./...` starts: one per CPU.
GO_SHARD_MIN_P = 4
GO_LIST_WALL_S = 300
# WHY not any word: a TestMain prints its own lines while it lists, and a benchmark is listed but never run here. No
# lower-case letter after the prefix is go test's own rule: `Testcontainers` is a line of output, not a test.
SHARD_NAME_RE = re.compile(r"^(Test|Example|Fuzz)(?![a-z])\w*$")
# WHY: -test.timeout only starts inside m.Run, so a TestMain that hangs before it never ends by itself (probed: 2 s
# asked, still running at 101 s). `go test` kills such a binary from outside a minute late; a slice runs without it.
GO_SLICE_GRACE_S = 60
GO_ALL_WAIT = "1800"
# WHY twice what dockerslot.py gives a single slot: two sliced packages hold every slot until a first slice ends, up to
# 275 s on an idle machine. The wait has to outlast that, or the next caller gives up just before its turn.
GO_INTEG_WAIT = "600"
KNOWN_UNHANDLED_RE = re.compile(r"^unhandled\s+([1-9]\d*)\s+(\S+)\s+::\s+(\S.*)$")
COUNT_RE = re.compile(r"(\d+) (failed|passed|skipped|todo|errors?|deselected|xfailed|xpassed)\b")
PYTEST_END_RE = re.compile(r"\bin \d+(\.\d+)?s\b|no tests ran")
RUFF_RE = re.compile(r"^(\S+?:\d+:\d+): ([A-Z]+\d+) (.*)$")
MYPY_RE = re.compile(r"^(\S+?:\d+): error: (.*)$")
# WHY 2: one lint may use 3 GB (--memlimit) of the 12 GB docker VM that every test container shares; two leave room for
# the other docker slots' tests.
LINT_POOL = ("lint", 2)
GOLINT_IMAGE = "golangci/golangci-lint:v2.14.0"
GOLINT_MODCACHE = "deepweave-golangci-modcache"
# INVARIANT: same volume name and mount point as the two lint recipes in the project justfile; a different name
# here means the gate and `just lint-gateway` each keep their own multi-GB copy.
GOLINT_CACHE = "deepweave-golangci-cache"
GOLINT_CACHE_CAP_MB = 8000
GOLINT_KNOWN = "known-red-golint.txt"
GOLINT_BATCHES = 4
GOLINT_OOM_RC = 137
GOLINT_MAX_NOTES = 20
# WHY: backend-golang/tmp/ holds gitignored probe code that the project rules do not count; golangci still lints it.
GOLINT_IGNORE_DEFAULT = ["tmp/"]
GOLINT_ISSUE_RE = re.compile(r"^(\S+?):(\d+):(\d+): (.*) \((\w[\w-]*)\)$")
GOLINT_TALLY_RE = re.compile(r"^(\d+ issues?[.:]?|\* [\w-]+: \d+)$")
GOLINT_CARET_RE = re.compile(r"^\s*\^+\s*$")
GOLINT_OOM_RE =re.compile(r"signal: killed|\bKilled\b|cannot allocate memory")
GOLINT_IMAGE_RE = re.compile(r'^golangci_lint_image\s*:=\s*"([^"]+)"', re.M)
GOLINT_CACHE_CAP_RE = re.compile(r'^golangci_cache_cap_mb\s*:=\s*"(\d+)"', re.M)
MEMLIMIT_RE = re.compile(r"^\d+(B|KiB|MiB|GiB|TiB)?$")

_stop_reason = None


class ToolError(Exception):
    """The gate itself could not run; says nothing about the code under test."""


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ToolError(message)


def _build_parser():
    # INVARIANT: no abbreviations. mutate.py reads --overlay, --pkg and the flags it owns straight from argv, so an
    # abbreviation argparse would accept (`--ov=x`) would mean one thing there and another here.
    ap = _Parser(prog="gate.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
                 allow_abbrev=False)
    sub = ap.add_subparsers(dest="mode")

    def mode(name, tree=True):
        p = sub.add_parser(name, allow_abbrev=False, epilog=MODE_EPILOG.get(name),
                           formatter_class=argparse.RawDescriptionHelpFormatter)
        p.add_argument("--tree", required=tree)
        p.add_argument("--out")
        p.add_argument("--expect", choices=("green", "red"), default="green")
        p.add_argument("--known-red", dest="known_red")
        p.add_argument("--no-known-red", dest="no_known_red", action="store_true")
        p.add_argument("--label")
        return p

    go = mode("go")
    go.add_argument("--pkg", action="append", default=[])
    go.add_argument("--run", action="append", default=[])
    go.add_argument("--integ", action="store_true")
    go.add_argument("--race", action="store_true")
    go.add_argument("--all", action="store_true")
    go.add_argument("--timeout")
    go.add_argument("--overlay")
    go.add_argument("--tags-off", dest="tags_off", action="store_true")
    go.add_argument("--tags")
    go.add_argument("--build", action="store_true")
    go.add_argument("--vet", action="store_true")
    go.add_argument("--max-wait", dest="max_wait")
    go.add_argument("--no-shard", dest="no_shard", action="store_true")
    go.add_argument("--shuffle")
    for name in ("fe", "fe-build"):
        p = mode(name)
        p.add_argument("--project", required=True, choices=("frontend", "admin"))
        p.add_argument("--timeout")
        p.add_argument("--max-wait", dest="max_wait")
        if name == "fe":
            p.add_argument("--include", action="append", default=[])
    checks = mode("fe-checks")
    checks.add_argument("--baseline-tree", dest="baseline_tree")
    checks.add_argument("--timeout")
    ai = mode("ai")
    ai.add_argument("--repo", required=True)
    ai.add_argument("--kind", choices=("pytest", "ruff", "mypy"), default="pytest")
    ai.add_argument("--timeout")
    ai.add_argument("paths", nargs="*")
    lint = mode("lint")
    lint.add_argument("--pkg", action="append", default=[])
    lint.add_argument("--concurrency", default="2")
    lint.add_argument("--memlimit", default="3000MiB")
    lint.add_argument("--gogc", default="50")
    lint.add_argument("--image")
    lint.add_argument("--timeout", default="40m")
    lint.add_argument("--max-wait", dest="max_wait", default="1800")
    lint.add_argument("--clean-docker", dest="clean_docker", action="store_true")
    lint.add_argument("--ignore-prefix", dest="ignore_prefix", action="append")
    lint.add_argument("--no-ignore", dest="no_ignore", action="store_true")
    lint.add_argument("--cache-cap-mb", dest="cache_cap_mb")
    clean = mode("clean-docker", tree=False)
    clean.add_argument("--apply", action="store_true")
    return ap


# WHY these: with any of them a `|` need not separate two whole names. go cuts the pattern at `/` into levels before
# it reads each level as a regexp, a group or a class can hold a `|` of its own, and a backslash makes one literal.
RUN_NOT_PLAIN_RE = re.compile(r"[()\[\]\\/]")


def _split_plain_alternation(pattern):
    """`A|B` as [A, B] when that is all the `|` can mean; any other pattern as itself, for _validate_go to refuse."""
    parts = pattern.split("|")
    if len(parts) == 1 or RUN_NOT_PLAIN_RE.search(pattern) or not all(p.strip() for p in parts):
        return [pattern]
    return parts


def parse_args(argv):
    ns = _build_parser().parse_args(argv)
    if not ns.mode:
        raise ToolError("missing mode: go, fe, fe-build, fe-checks, ai, lint or clean-docker")
    if ns.mode == "go":
        # WHY: callers write go's own `-run 'A|B'` (142 refusals in a month, most after reading --help). Split, each
        # name gets its own unmatched check and go still receives `-run A|B`. Done here, not at run time, so recv.py
        # and mutate.py read the names the run will check.
        ns.run = [part for r in ns.run for part in _split_plain_alternation(r)]
    return ns


def request_stop(reason):
    """Stop the current gate and any later one in this process; safe from a signal handler."""
    # INVARIANT: sticky and only polled, never raised. A signal landing before the run loop starts must
    # still stop it, and mutate.py relies on no exception ever crossing its restore path.
    global _stop_reason
    _stop_reason = reason


def _on_signal(signum, _frame):
    request_stop(f"interrupted by {signal.Signals(signum).name}")


def _child_env(cwd, extra=None):
    env = {k: v for k, v in os.environ.items() if k != "GOROOT"}
    env.update(extra or {})
    # WHY: the go tool trusts $PWD to resolve relative paths; a stale value from the caller's shell
    # would make -overlay keys miss on a tree reached through a symlink.
    env["PWD"] = str(cwd)
    return env


def _signal_group(pid, sig):
    try:
        os.killpg(pid, sig)
    except (ProcessLookupError, PermissionError):
        pass


def _wait_group_gone(pid):
    """Wait, TERM_GRACE_S at most, until no process of a killed group is left."""
    deadline = time.monotonic() + TERM_GRACE_S
    while time.monotonic() < deadline:
        try:
            os.killpg(pid, 0)
        # WHY PermissionError too: macOS answers with it once only zombies are left.
        except (ProcessLookupError, PermissionError):
            return
        time.sleep(0.02)


def _execute(argv, cwd, raw_path, wall_s, extra_env=None, stderr=subprocess.STDOUT):
    """Run argv in its own process group with output captured to raw_path; return (rc, stop_reason)."""
    with open(raw_path, "wb") as sink:
        try:
            proc = subprocess.Popen(argv, cwd=str(cwd), env=_child_env(cwd, extra_env), stdout=sink, stderr=stderr,
                                    stdin=subprocess.DEVNULL, start_new_session=True)
        except OSError as e:
            raise ToolError(f"cannot start {argv[0]}: {e}")
    deadline = time.monotonic() + wall_s if wall_s else None
    stop, term_at = None, None
    try:
        while proc.poll() is None:
            time.sleep(0.05)
            now = time.monotonic()
            if stop is None:
                if _stop_reason:
                    stop = _stop_reason
                elif deadline and now >= deadline:
                    stop = f"wall-clock timeout after {wall_s:g}s"
            if stop and term_at is None:
                term_at = now
                _signal_group(proc.pid, signal.SIGTERM)
            elif term_at is not None and now - term_at >= TERM_GRACE_S:
                _signal_group(proc.pid, signal.SIGKILL)
    finally:
        # INVARIANT: no test worker may outlive its gate; a mutation restore assumes nothing still reads the tree,
        # and a slice's docker slot is given back right after this.
        _signal_group(proc.pid, signal.SIGKILL)
        _wait_group_gone(proc.pid)
    return proc.returncode, stop


def _died_of_signal(rc):
    return rc < 0 or rc >= 128


class Result:
    def __init__(self):
        self.passed = 0
        self.failed = 0
        self.skipped = 0
        self.failures = []
        self.passed_names = set()
        self.seen_names = set()
        self.incomplete = []
        self.reasons = []
        self.no_tests = []
        self.build = []
        self.notes = []
        self.text = ""
        self.needs_tests = True
        self.run_unmatched = []
        self.unhandled_total = 0
        self.unhandled = []
        self.known_unhandled = 0
        self.packages = None
        # Go only: {./pkg: {top-level test: seconds}}, "" for the whole package, and {what ran: epoch it ended}.
        self.seconds = {}
        self.ended = {}


def _short(line):
    line = re.sub(r"\s+", " ", line).strip()
    return line if len(line) <= MSG_LINE_WIDTH else line[:MSG_LINE_WIDTH] + "…"


def _go_failure_lines(entries):
    """Pick the assertion text out of a test's output, skipping the log noise integration tests print first."""
    # WHY: go1.25+ tags t.Error output; the regex is the fallback for older toolchains.
    chosen = [t for kind, t in entries if kind in ("error", "error-continue")]
    if not chosen:
        lines = [t for kind, t in entries if kind != "frame" and not GO_FRAME_RE.match(t)]
        for i, t in enumerate(lines):
            if GO_LOG_LINE_RE.match(t) or "Error Trace:" in t:
                chosen = lines[i:]
                break
        else:
            chosen = lines
    return [t for t in chosen if t.strip() and not GO_EMPTY_LOG_RE.match(t) and "Error Trace:" not in t]


def _pattern_hits(pattern, names):
    parts = pattern.split("/")
    try:
        regexes = [re.compile(p) for p in parts]
    except re.error:
        # WHY: Go's RE2 accepts syntax Python rejects; unverifiable must not turn into a false NO-TESTS.
        return True
    for name in names:
        segs = name.split("/")
        if len(segs) >= len(parts) and all(r.search(s) for r, s in zip(regexes, segs)):
            return True
    return False


def _go_own_failure(entries):
    """Whether a parent test's body printed a failure of its own, beyond the rollup of its subtests."""
    # WHY: a bare t.Fail is invisible and t.Log looks the same as t.Error before go1.25, so a logged note counts too.
    # Over-reporting costs a list line; under-reporting hides a new failure behind a listed subtest.
    return any(kind in ("error", "error-continue") or (kind != "frame" and GO_LOG_LINE_RE.match(text))
               for kind, text in entries)


def _ancestors(name):
    parts = name.split("/")
    return ["/".join(parts[:i]) for i in range(1, len(parts))]


def _names_that_ran(ran, seen):
    """Drop parents whose subtests were all skipped: they pass without having checked anything."""
    parents = {a for n in seen for a in _ancestors(n)}
    leaves = ran - parents
    return ran & (leaves | {a for n in leaves for a in _ancestors(n)})


def _run_pattern_problem(pattern, seen, ran, skipped):
    if not _pattern_hits(pattern, seen):
        return "matched no test"
    if not _pattern_hits(pattern, ran):
        return "只命中被略過的測試"
    # WHY: `--run TestTarget` also matches TestTargetB by substring; a pass there says nothing about the test named.
    named = "/".join(seg.lstrip("^").rstrip("$") for seg in pattern.split("/"))
    if named in skipped and named not in ran:
        return f"點名的 {named} 被略過，沒有跑"
    return None


def _package_key(import_path, module):
    if module and import_path == module:
        return "."
    if module and import_path.startswith(module + "/"):
        return "./" + import_path[len(module) + 1:]
    # INVARIANT: an unmappable package keeps its import path, so a reader asking for ./internal/x gets 0, not coverage.
    return import_path


def _epoch(text):
    """Seconds since 1970 for a `go test -json` Time, else None."""
    # WHY by hand: python 3.9's fromisoformat takes neither `Z` nor a fraction of any length but 3 or 6.
    m = GO_TIME_RE.match(text or "")
    return datetime.datetime.fromisoformat(m[1] + m[3].replace("Z", "+00:00")).timestamp() + float(m[2] or 0) if m else None


def parse_go_stream(path, rc, requested=(), run_patterns=(), module=None):
    res = Result()
    pkgs, tests, raw_lines, build_lines = {}, {}, [], []
    build_failed = False
    timed_out = False
    hung = []

    def pkg_of(name):
        return pkgs.setdefault(name, {"out": [], "result": None, "lone_fail": False, "build": False, "fatal": None})

    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                ev = json.loads(line)
                if not isinstance(ev, dict) or "Action" not in ev:
                    raise ValueError
            except ValueError:
                raw_lines.append(line.rstrip("\n"))
                continue
            action = ev["Action"]
            if action == "build-output":
                build_lines.append(ev.get("Output", "").rstrip("\n"))
                continue
            if action == "build-fail":
                build_failed = True
                continue
            name, test = ev.get("Package", ""), ev.get("Test")
            pkg = pkg_of(name)
            if action == "output":
                text = ev.get("Output", "")
                stripped = text.rstrip("\n")
                pkg["out"].append(text)
                if GO_FATAL_RE.match(stripped) and pkg["fatal"] is None:
                    pkg["fatal"] = stripped
                if GO_TIMED_OUT_RE.match(stripped):
                    timed_out = True
                running = GO_RUNNING_RE.match(stripped)
                if running and timed_out and running.group(1) not in hung:
                    hung.append(running.group(1))
                if test:
                    tests.setdefault((name, test), {"state": "run", "lines": []})["lines"].append((ev.get("OutputType", ""), stripped))
                else:
                    if stripped == "FAIL":
                        pkg["lone_fail"] = True
                    if GO_BUILD_FAIL_RE.match(stripped):
                        pkg["build"] = True
            elif action == "run":
                tests.setdefault((name, test), {"state": "run", "lines": []})
            elif action in ("pass", "fail", "skip"):
                if "/" not in (test or "") and isinstance(ev.get("Elapsed"), (int, float)):
                    res.seconds.setdefault(_package_key(name, module), {})[test or ""] = ev["Elapsed"]
                if not test and _epoch(ev.get("Time")):
                    res.ended[_package_key(name, module)] = _epoch(ev["Time"])
                if test:
                    tests.setdefault((name, test), {"state": "run", "lines": []})["state"] = action
                else:
                    pkg["result"] = action
                    if ev.get("FailedBuild"):
                        pkg["build"] = True

    any_build = build_failed or any(p["build"] for p in pkgs.values())
    if any_build:
        res.build = build_lines + [x for x in raw_lines if not x.startswith(("go: downloading", "dockerslot:"))]
    elif not pkgs and rc != 0:
        if _died_of_signal(rc) or not raw_lines:
            res.reasons.append(f"go exited rc={rc} with no test events")
            res.incomplete.append(f"go process (rc={rc})")
        else:
            res.build = raw_lines

    by_pkg_ran = {}
    failed_keys = {k for k, t in tests.items() if t["state"] == "fail"}
    for (name, test), t in tests.items():
        res.seen_names.add(test)
        state = t["state"]
        if state == "pass":
            by_pkg_ran[name] = by_pkg_ran.get(name, 0) + 1
            res.passed += 1
            res.passed_names.add(test)
        elif state == "skip":
            res.skipped += 1
        elif state == "run":
            res.incomplete.append(f"{name}: {test}")

    for key, t in tests.items():
        if t["state"] != "fail":
            continue
        name, test = key
        # INVARIANT: a parent fails whenever a subtest does, so a bare rollup does not count; otherwise --known-red
        # would have to list rollups and `fail=` would not match the failures an agent has to look at.
        if any(n == name and other.startswith(test + "/") for n, other in failed_keys) and not _go_own_failure(t["lines"]):
            continue
        by_pkg_ran[name] = by_pkg_ran.get(name, 0) + 1
        res.failed += 1
        res.failures.append({"name": test, "pkg": name, "lines": _go_failure_lines(t["lines"])[:8]})

    for name, pkg in pkgs.items():
        ran_fail = any(n == name for n, _ in failed_keys)
        if pkg["build"]:
            continue
        if pkg["result"] is None:
            res.incomplete.append(f"{name}: package never finished")
            if pkg["fatal"]:
                res.reasons.append(pkg["fatal"])
        elif pkg["result"] == "fail" and (not pkg["lone_fail"] or not ran_fail):
            # INVARIANT: the testing package prints a bare FAIL only after every test ran. Without it the
            # binary died early (panic, os.Exit, kill), and tests after that point never started, so the
            # visible failures understate the damage. Log text like "panic:" is deliberately not the signal:
            # recover-path tests print it on green runs.
            res.incomplete.append(f"{name}: test binary did not finish; remaining tests never ran")
            if pkg["fatal"]:
                res.reasons.append(pkg["fatal"])
    if timed_out and not res.incomplete:
        res.incomplete.append("test timed out")
        res.reasons.append("panic: test timed out")
    if hung:
        # WHY: most unfinished tests at a timeout are t.Parallel ones still paused; only these were running.
        res.reasons.append("running at the timeout: " + ", ".join(hung[:5]))

    if rc != 0 and not res.failed and not res.incomplete and not res.build:
        res.incomplete.append(f"go exited rc={rc} but the stream shows no failure")

    for req in requested:
        tail = req.rstrip("/")
        if tail.endswith("...") or tail in (".", "./"):
            continue
        tail = tail[2:] if tail.startswith("./") else tail
        matches = [n for n in pkgs if n == tail or n.endswith("/" + tail)]
        if not any(by_pkg_ran.get(n) for n in matches):
            res.no_tests.append(f"{req}: 0 tests ran in this package")
    skipped_names = {test for (_, test), t in tests.items() if t["state"] == "skip"}
    ran_names = {test for (_, test), t in tests.items() if t["state"] != "skip"}
    counted = _names_that_ran(ran_names, res.seen_names)
    for pattern in run_patterns:
        problem = _run_pattern_problem(pattern, res.seen_names, counted, skipped_names)
        if problem:
            res.run_unmatched.append(pattern)
            res.no_tests.append(f"--run {pattern}: {problem}")
    res.packages = {_package_key(n, module): by_pkg_ran.get(n, 0) for n in pkgs if n}

    sections = []
    for name, pkg in pkgs.items():
        sections.append(f"=== package {name} ===\n" + "".join(pkg["out"]))
    if build_lines or raw_lines:
        sections.append("=== build / non-JSON output ===\n" + "\n".join(build_lines + raw_lines) + "\n")
    res.text = "\n".join(sections)
    return res


def _read_clean(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return ANSI_RE.sub("", f.read()).replace("\r", "")


def _reject_npx_failure(text):
    if "could not determine executable" in text:
        raise ToolError("npx could not find ng: run `pnpm install` in angular-workspace/")


def _ng(ws):
    """The workspace's own ng binary, or npx when the install has none."""
    local = os.path.join(ws, "node_modules", ".bin", "ng")
    # WHY: npx resolves to this same file but spends about 0.45 s looking it up on every gate run.
    return [local] if os.access(local, os.X_OK) else ["npx", "ng"]


def fe_check_items(ws, required=True):
    """[(name, argv)] for every scripts/check-*.mjs, then every scripts/*.test.mjs, in name order."""
    scripts = pathlib.Path(ws, "scripts")
    checks = sorted(p.name for p in scripts.glob("check-*.mjs") if not p.name.endswith(".test.mjs"))
    tests = sorted(p.name for p in scripts.glob("*.test.mjs"))
    # WHY: globbed, not read from run-pretest.mjs: a check or test someone forgot to register there still runs here.
    items = [(n, ["node", f"scripts/{n}"]) for n in checks] + [(n, ["node", "--test", f"scripts/{n}"]) for n in tests]
    if not items and required:
        raise ToolError(f"{scripts} has no check-*.mjs or *.test.mjs")
    return items


def fe_checks_argv(items):
    """One run of every item, FE_CHECKS_JOBS at a time; each is framed by start and exit markers so one red item
    cannot hide the next."""
    return [sys.executable, str(FE_CHECKS_RUNNER), str(FE_CHECKS_JOBS), json.dumps(items)]


def parse_fe_checks(path, rc, names):
    res = Result()
    res.text = text = _read_clean(path)
    current, buf, exits, outputs = None, [], {}, {}
    for line in text.splitlines():
        m = FE_CHECK_START_RE.match(line)
        if m:
            current, buf = m.group(1), []
            continue
        m = FE_CHECK_EXIT_RE.match(line)
        if m and m.group(1) == current:
            exits[current], outputs[current], current = int(m.group(2)), buf, None
            continue
        if current is not None:
            buf.append(line)
    for name in names:
        code = exits.get(name)
        if code is None or _died_of_signal(code):
            res.incomplete.append(f"{name}: " + ("did not finish" if code is None else f"killed (rc={code})"))
            continue
        res.seen_names.add(name)
        if code == 0:
            res.passed += 1
            res.passed_names.add(name)
            continue
        res.failed += 1
        lines = [_short(x) for x in outputs[name] if x.strip()]
        res.failures.append({"name": name, "lines": lines[-FE_CHECK_TAIL:] or [f"exit {code} with no output"]})
    if _died_of_signal(rc) and not res.incomplete:
        res.incomplete.append(f"runner killed (rc={rc})")
    return res


def fe_checks_baseline(ns, res, out, wall):
    """Known-red report for an fe-checks run: an item counts as existing only when it is red in --baseline-tree too."""
    failed = [f["name"] for f in res.failures]
    report = {"new": [], "existing": [], "absent": [], "passed": [], "unhandled": 0, "unhandled_absent": [],
              "baseline": ns.baseline_tree}
    base = os.path.realpath(ns.baseline_tree)
    ws = os.path.join(base, "angular-workspace")
    if not os.path.isdir(ws):
        raise ToolError(f"--baseline-tree {base} has no angular-workspace/")
    # INVARIANT: the items come from the baseline's own files. A check the slice added never runs there and stays
    # new; asking the baseline to run it by name would fail on the missing file and file it as existing.
    items = [x for x in fe_check_items(ws, required=False) if x[0] in failed]
    if items:
        nm = os.path.join(ws, "node_modules")
        borrowed = not os.path.lexists(nm)
        if borrowed:
            # WHY: snapshots are git worktrees without an install; the checks import typescript and postcss. The
            # link is gitignored and removed below, so the snapshot's tracked files stay as they were.
            os.symlink(os.path.join(os.path.realpath(ns.tree), "angular-workspace", "node_modules"), nm)
        raw = pathlib.Path(str(out) + ".baseline.raw")
        try:
            rc, stop = _execute(fe_checks_argv(items), ws, raw, wall)
            base_res = parse_fe_checks(str(raw), rc, [n for n, _ in items])
        finally:
            if borrowed:
                os.unlink(nm)
        if stop or base_res.incomplete:
            raise ToolError(f"baseline run in {base} did not finish: " + "; ".join(([stop] if stop else []) + base_res.incomplete))
        raw.unlink()
        red_before = {f["name"] for f in base_res.failures}
    else:
        red_before = set()
    report["existing"] = [n for n in failed if n in red_before]
    report["new"] = [n for n in failed if n not in red_before]
    return report


def _fe_build_errors(lines):
    start = next((i for i, x in enumerate(lines) if "[ERROR]" in x), None)
    if start is None:
        return [x for x in lines if x.strip()][-10:]
    return [x for x in lines[start:] if x.strip()][:12]


def _fe_unhandled(lines):
    start = next((i for i, x in enumerate(lines) if FE_UNHANDLED_HEAD_RE.match(x)), None)
    if start is None:
        return []
    blocks = []
    for line in lines[start + 1:]:
        if re.match(r"^\s*Test Files\s", line):
            break
        if FE_UNHANDLED_BLOCK_RE.match(line):
            blocks.append({"message": None, "origin": None})
        elif blocks and blocks[-1]["message"] is None and line.strip():
            blocks[-1]["message"] = line.strip()
        elif blocks and blocks[-1]["origin"] is None:
            origin = FE_ORIGIN_RE.search(line)
            if origin:
                blocks[-1]["origin"] = origin.group(1)
    return blocks


def parse_fe(path, rc, expected_files=0):
    res = Result()
    res.text = text = _read_clean(path)
    lines = text.splitlines()
    # INVARIANT: engine messages only count before vitest starts. After that the text is the code under
    # test logging, and a logged "[ERROR]" must not turn a real result into BUILD-FAIL or NO-TESTS.
    run_at = next((i for i, x in enumerate(lines) if FE_RUN_RE.match(x)), len(lines))
    before_run = lines[:run_at]
    _reject_npx_failure("\n".join(before_run))
    no_tests = next((x for x in before_run if "No tests found" in x), None)
    if no_tests:
        res.no_tests.append(no_tests)
        return res
    if any("Application bundle generation failed" in x or "[ERROR]" in x for x in before_run):
        res.build = _fe_build_errors(before_run)
        return res

    pending, block, suites = [], None, []
    for line in lines:
        m = FE_FAIL_RE.match(line)
        if m:
            name = m.group(1).strip()
            # WHY: vitest prints a suite-level failure as "<path> [ <path> ]"; requiring both halves to
            # match keeps a test merely titled "x [ y ]" counted as the assertion failure it is.
            suite = FE_SUITE_RE.match(name)
            if suite and suite.group(1) == suite.group(2):
                entry = {"name": name, "lines": []}
                suites.append(entry)
            else:
                entry = {"name": name, "pkg": "", "lines": []}
                res.failures.append(entry)
            pending.append(entry)
            block = pending
            continue
        if block is None:
            continue
        if FE_RULE_RE.match(line):
            block, pending = None, []
            continue
        if line.strip():
            pending = []
            for entry in block:
                if len(entry["lines"]) < 6:
                    entry["lines"].append(line)

    tests_line = next((x for x in reversed(lines) if re.match(r"^\s*Tests\s", x)), None)
    files_line = next((x for x in reversed(lines) if re.match(r"^\s*Test Files\s", x)), None)
    errors_line = next((x for x in reversed(lines) if re.match(r"^\s*Errors\s+\d", x)), None)
    if tests_line is None:
        if _died_of_signal(rc) or rc == 0 or "RUN" in text:
            res.incomplete.append(f"no vitest summary line (rc={rc})")
        else:
            res.build = [x for x in lines if x.strip()][-10:]
        return res

    counts = {k: int(n) for n, k in COUNT_RE.findall(tests_line)}
    res.passed = counts.get("passed", 0)
    res.failed = counts.get("failed", 0)
    res.skipped = counts.get("skipped", 0) + counts.get("todo", 0)
    if res.failed != len(res.failures):
        res.notes.append(f"summary says {res.failed} failed but {len(res.failures)} names were parsed; see out")
    for s in suites:
        res.incomplete.append(s["name"])
        res.reasons.extend(_short(x) for x in s["lines"][:2])
    if errors_line:
        res.incomplete.append(FE_UNHANDLED_LABEL + errors_line.strip())
        res.reasons.extend(_short(x) for x in lines if re.match(r"^\s*\w*Error: ", x))
        res.unhandled_total = int(re.search(r"\d+", errors_line).group())
        res.unhandled = _fe_unhandled(lines)
    if files_line and expected_files:
        m = re.search(r"\((\d+)\)\s*$", files_line)
        if m and int(m.group(1)) < expected_files:
            res.incomplete.append(f"{expected_files} spec files included but vitest ran {m.group(1)}")
    if rc != 0 and not res.failed and not res.incomplete:
        res.incomplete.append(f"ng test exited rc={rc} with an all-passed summary")
    return res


def _reject_docker_failure(text, rc):
    first = text.strip().splitlines()[0] if text.strip() else f"rc={rc}"
    # INVARIANT: only the first line; test output may quote these words and a real failure must stay RED.
    if rc in (125, 126, 127) or first.startswith("docker:") or "Cannot connect to the Docker daemon" in first:
        raise ToolError("container did not start: " + _short(first))


def parse_pytest(path, rc):
    res = Result()
    res.text = text = _read_clean(path)
    _reject_docker_failure(text, rc)
    lines = text.splitlines()
    if rc == 4:
        raise ToolError("pytest usage error: " + _short(lines[0] if lines else ""))
    if rc == 5:
        res.no_tests.append(next((x for x in reversed(lines) if x.strip()), "no tests collected"))
        return res
    if rc == 2 and "during collection" in text:
        res.build = [x for x in lines if x.startswith(("E ", "ERROR "))][:12]
        return res
    end = next((x for x in reversed(lines) if PYTEST_END_RE.search(x)), None)
    if end is None or _died_of_signal(rc):
        res.incomplete.append(f"pytest did not reach its summary line (rc={rc})")
        return res
    counts = {k: int(n) for n, k in COUNT_RE.findall(end)}
    res.passed = counts.get("passed", 0) + counts.get("xpassed", 0)
    res.failed = counts.get("failed", 0)
    res.skipped = counts.get("skipped", 0) + counts.get("xfailed", 0)
    errors = counts.get("error", 0) + counts.get("errors", 0)
    for line in lines:
        m = re.match(r"^(FAILED|ERROR) (\S+)(?: - (.*))?$", line)
        if not m:
            continue
        if m.group(1) == "FAILED":
            res.failures.append({"name": m.group(2), "pkg": "", "lines": [m.group(3) or ""]})
            res.seen_names.add(m.group(2))
        else:
            res.incomplete.append(m.group(2))
            res.reasons.append(_short(line))
    if errors and not res.incomplete:
        res.incomplete.append(f"{errors} pytest errors outside test bodies")
    if rc not in (0, 1) and not res.incomplete:
        res.incomplete.append(f"pytest exited rc={rc}")
    return res


def parse_lint(path, rc, kind):
    res = Result()
    res.needs_tests = False
    res.text = text = _read_clean(path)
    _reject_docker_failure(text, rc)
    lines = text.splitlines()
    ok_marker, rx = ("All checks passed", RUFF_RE) if kind == "ruff" else ("Success:", MYPY_RE)
    if rc == 0:
        if kind == "ruff" and "No Python files found" in text:
            res.needs_tests = True
            res.no_tests.append("ruff found no Python files")
        elif ok_marker not in text:
            res.incomplete.append(f"{kind} exited 0 without its success line")
        return res
    if rc == 1:
        for line in lines:
            m = rx.match(line)
            if m:
                res.failures.append({"name": line.split(" ", 1)[0].rstrip(":"), "pkg": "", "lines": [line]})
        res.failed = len(res.failures)
        if not res.failed:
            res.incomplete.append(f"{kind} exited 1 with no parsable finding")
        return res
    if _died_of_signal(rc):
        res.incomplete.append(f"{kind} killed (rc={rc})")
        return res
    raise ToolError(f"{kind} exited rc={rc}: " + _short(lines[0] if lines else ""))


def parse_plain_build(path, rc, tool):
    res = Result()
    res.needs_tests = False
    res.text = text = _read_clean(path)
    if tool == "ng":
        _reject_npx_failure(text)
    if _died_of_signal(rc):
        res.incomplete.append(f"{tool} killed (rc={rc})")
    elif rc != 0:
        lines = text.splitlines()
        res.build = _fe_build_errors(lines) if tool == "ng" else [x for x in lines if x.strip()][:12]
        if not res.build:
            res.build = [f"{tool} exited rc={rc} with no output"]
    return res


def _inside(root, path, label):
    rel = os.path.relpath(os.path.realpath(path), root)
    if rel == ".." or rel.startswith(".." + os.sep):
        raise ToolError(f"{label} is outside {root}: {path}")
    return rel


def _norm_pkg(backend, tree, pkg):
    wildcard = pkg.rstrip("/").endswith("...")
    base = pkg.rstrip("/")
    if wildcard:
        base = base[:-3].rstrip("/")
    if os.path.isabs(base):
        base = _inside(backend, base, "--pkg")
    else:
        base = base[2:] if base.startswith("./") else base
        if base.startswith("backend-golang/") or base == "backend-golang":
            base = base[len("backend-golang"):].lstrip("/")
    if base in ("", "."):
        return "./..." if wildcard else "."
    if not (pathlib.Path(backend) / base).is_dir():
        raise ToolError(f"--pkg {pkg}: no such directory under {backend}")
    return f"./{base}/..." if wildcard else f"./{base}"


def _resolve_tree(ns):
    if not ns.tree:
        raise ToolError("--tree is required")
    tree = os.path.realpath(ns.tree)
    if not os.path.isdir(tree):
        raise ToolError(f"--tree: no such directory: {ns.tree}")
    return tree


def _duration_seconds(text):
    if text is None:
        return WALL_DEFAULT_S
    if re.match(r"^\d+(\.\d+)?$", text):
        return float(text)
    if not DURATION_RE.match(text):
        raise ToolError(f"--timeout: not a duration: {text}")
    unit = {"ns": 1e-9, "us": 1e-6, "ms": 1e-3, "s": 1, "m": 60, "h": 3600}
    return sum(float(n) * unit[u] for n, _, u in re.findall(r"(\d+(\.\d+)?)(ns|us|ms|s|m|h)", text))


def go_argv(ns, tree):
    """The go command for go mode. A run that needs docker holds its slot in this process (slot_plan)."""
    backend = os.path.join(tree, "backend-golang")
    integ = ns.integ or ns.all
    if ns.build:
        cmd = ["go", "build", "-o", os.devnull]
    elif ns.vet:
        cmd = ["go", "vet"]
    else:
        cmd = ["go", "test", "-json", "-count=1"]
    if integ:
        cmd += ["-tags", "integration"]
    elif ns.tags:
        cmd += ["-tags", ns.tags]
    elif ns.tags_off:
        cmd += ["-tags="]
    if not (ns.build or ns.vet):
        timeout = ns.timeout or ("2400s" if ns.all else "1500s" if integ else None)
        if timeout:
            cmd += ["-timeout", timeout]
        if ns.race:
            cmd += ["-race"]
        if ns.shuffle:
            cmd += ["-shuffle", ns.shuffle]
        if ns.run:
            cmd += ["-run", "|".join(ns.run)]
    if ns.overlay:
        cmd += ["-overlay", ns.overlay]
    cmd += [_norm_pkg(backend, tree, p) for p in ns.pkg] or ["./..."]
    return cmd


def _docker_tests(ns):
    return ns.mode == "go" and (ns.integ or ns.all) and not (ns.build or ns.vet)


def _shard_filters(names, n, seconds=None):
    """Flags for each of up to n slices of a test binary: evened out over measured seconds, else every n-th name."""
    n = max(1, min(n, len(names)))
    if n == 1:
        return [[]]
    groups = [names[i::n] for i in range(n)]
    known = [seconds[x] for x in names if x in seconds] if seconds else []
    if known:
        typical = statistics.median(known)
        load, groups = [0.0] * n, [[] for _ in range(n)]
        for x in sorted(names, key=lambda x: -seconds.get(x, typical)):
            i = load.index(min(load))
            # WHY a floor: tests at 0.00 s would all go to one slice and leave another without a name.
            load[i] += max(seconds.get(x, typical), 0.001)
            groups[i].append(x)
    # INVARIANT: the last slice is whatever the others do not name (-test.skip), never a list of its own, so a
    # test the listing missed still runs in exactly one slice.
    named = [x for g in groups[:-1] for x in g]
    return [["-test.run", f"^({'|'.join(g)})$"] for g in groups[:-1]] + [["-test.skip", f"^({'|'.join(named)})$"]]


def _listing(argv, cwd, raw):
    """(what a short listing command printed, None), or (None, why there is no answer)."""
    said, err = pathlib.Path(f"{raw}.list"), pathlib.Path(f"{raw}.list.err")
    try:
        with open(err, "wb") as sink:
            # WHY _execute: a signal has to end this too, while the run holds docker slots.
            rc, stop = _execute(argv, cwd, said, GO_LIST_WALL_S, stderr=sink)
        if stop or rc != 0:
            last = [x.strip() for f in (said, err) for x in _read_clean(f).splitlines() if x.strip()][-1:]
            return None, stop or f"rc={rc}: {_short(last[0]) if last else 'no output'}"
        return said.read_text(encoding="utf-8", errors="replace"), None
    except (OSError, ToolError) as e:
        return None, str(e)
    finally:
        said.unlink(missing_ok=True)
        err.unlink(missing_ok=True)


def _go_test_names(binary, cwd, raw):
    """(top-level names a test binary would run, None), or (None, why it cannot say)."""
    text, why = _listing([binary, "-test.list", ".*"], cwd, raw)
    if text is None:
        return None, why
    # WHY the filter: names go into a regexp unescaped; anything that is not a plain identifier stays out of the
    # lists and so runs in the last slice.
    return list(dict.fromkeys(x.strip() for x in text.splitlines() if SHARD_NAME_RE.match(x.strip()))), None


def _build_flags(ns):
    """What decides which files, and so which packages and tests, a split run is made of."""
    # INVARIANT: the same for `go list` as for the build. A package whose only files need -race or come from the
    # overlay is otherwise in neither the list nor the run, and nothing says so.
    return ["-tags", "integration"] + (["-race"] if ns.race else []) + (["-overlay", ns.overlay] if ns.overlay else [])


def _one_package_plan(ns, tree):
    """The split of `go --integ --pkg <one heavy package>`, or None when it runs as one plain `go test`."""
    if not ns.integ or len(ns.pkg) != 1:
        return None
    backend = os.path.join(tree, "backend-golang")
    module, rel = _go_module(backend), _norm_pkg(backend, tree, ns.pkg[0])
    if not module or rel not in dict(GO_SHARDS):
        return None
    return {"rest": [], "p": None, "sliced": [(rel, f"{module}/{rel[2:]}", GO_ONE_SLICES)], "borrow": True}


def go_shard_plan(ns, tree, wrapped, raw, notes):
    """How a run is split, or None when it runs as one plain `go test`; a split that failed leaves a line in notes.

    {"rest": packages the main `go test` runs, "p": its -p, "sliced": [(./pkg, import path, slices)],
     "borrow": whether every slice past the first needs a docker slot this run does not hold yet}"""
    if ns.mode != "go" or ns.build or ns.vet or ns.run or ns.no_shard:
        return None
    if not ns.all:
        # WHY not inside a wrapper: its slot stands for one test binary, and is not this process's to add to.
        return None if wrapped else _one_package_plan(ns, tree)
    if ns.pkg:
        return None
    backend = os.path.join(tree, "backend-golang")
    module = _go_module(backend)
    seen, wanted = set(), []
    for rel, n in GO_SHARDS:
        base = os.path.basename(rel)
        # WHY the base name: `go test -c -o dir/` names each binary after it.
        if n > 1 and base not in seen and os.path.isdir(os.path.join(backend, rel)):
            seen.add(base)
            wanted.append((rel, n))
    p = (os.cpu_count() or 1) - sum(n for _, n in wanted)
    if not module or not wanted or p < GO_SHARD_MIN_P:
        return None
    text, why = _listing(["go", "list"] + _build_flags(ns) + ["./..."], backend, raw)
    # WHY None: what broke the listing mostly breaks the plain run too, and that run reports it as a build failure.
    if text is None:
        notes.append(f"not sliced: go list {why}")
        return None
    pkgs = text.split()
    sliced = [(rel, f"{module}/{rel[2:]}", n) for rel, n in wanted if f"{module}/{rel[2:]}" in pkgs]
    if not sliced:
        return None
    taken = {imp for _, imp, _ in sliced}
    return {"rest": [x for x in pkgs if x not in taken], "p": p, "sliced": sliced, "borrow": False}


def _merge_results(parts):
    res = Result()
    res.packages = {}
    texts = []
    for label, part in parts:
        res.passed += part.passed
        res.failed += part.failed
        res.skipped += part.skipped
        res.failures += part.failures
        res.passed_names |= part.passed_names
        res.seen_names |= part.seen_names
        res.incomplete += part.incomplete
        res.reasons += [x for x in part.reasons if x not in res.reasons]
        res.no_tests += part.no_tests
        res.build += part.build
        res.notes += part.notes
        for key, count in (part.packages or {}).items():
            res.packages[key] = res.packages.get(key, 0) + count
        for key, took in part.seconds.items():
            res.seconds.setdefault(key, {}).update(took)
        texts.append(f"=== {label} ===\n{part.text}")
    res.text = "\n".join(texts)
    return res


def _times_mode(ns, whole):
    return ("all" if whole else "one") + ("-race" if ns.race else "")


def _known_times(ns, module):
    """Seconds from earlier runs, {./pkg: {test: s}}; a package this kind of run never timed comes from the other."""
    d = dockerslot.slot_dir()
    return {**_gotimes.load(d, module, _times_mode(ns, not ns.all)), **_gotimes.load(d, module, _times_mode(ns, ns.all))}


def _last_alone(ended):
    """(seconds the last part ran after every other had ended, its name), or None with fewer than two parts."""
    order = sorted((t, who) for who, t in ended.items())
    return (round(order[-1][0] - order[-2][0], 1), order[-1][1]) if len(order) > 1 else None


def _slices_left_out(plan, slices, planned, listed, seen):
    """What a finished split did not run: slices that never ended or said nothing, listed tests no slice reported."""
    out = []
    for rel, _, _ in plan["sliced"]:
        mine = [j for j in slices if j["pkg"] == rel]
        ended = sum(j["rc"] is not None for j in mine)
        silent = [j["label"] for j in mine if j["rc"] is not None and rel not in seen[j["label"]].packages]
        if rel not in planned or ended < planned[rel]:
            out.append(f"{rel}: {ended} of {planned.get(rel, 'its')} slices ran")
        elif silent:
            out += [f"{rel}: {label} reported nothing" for label in silent]
        elif not any(seen[j["label"]].incomplete for j in mine):
            ran = set().union(*(seen[j["label"]].seen_names for j in mine))
            # WHY the second half: with no list to hold the run against, a run of nothing is all there is to see.
            out += [f"{rel}: {x}" for x in listed[rel] if x not in ran] if ran else [f"{rel}: no test ran"]
    return out


def run_go_shards(ns, tree, plan, raw, borrow_slots=None, slot_done=None):
    """Run a split `go test`; returns (rc, stop reason, merged Result, summary rows).

    A plan that borrows calls borrow_slots(n) -> how many it got, once, and slot_done() as each slice ends."""
    backend = os.path.join(tree, "backend-golang")
    module = _go_module(backend)
    base = go_argv(ns, tree)
    timeout = base[base.index("-timeout") + 1]
    bindir = tempfile.mkdtemp(prefix="gate-shard-")
    build_cmd = ["go", "test", "-c"] + _build_flags(ns) + ["-o", bindir + os.sep] + [rel for rel, _, _ in plan["sliced"]]
    jobs = []

    def job(label, argv, cwd):
        j = {"label": label, "argv": argv, "cwd": cwd, "raw": pathlib.Path(f"{raw}.{len(jobs)}"), "rc": None,
             "stop": None, "error": None, "seconds": 0.0}
        jobs.append(j)
        return j

    def run(j):
        t0 = time.monotonic()
        try:
            j["rc"], j["stop"] = _execute(j["argv"], j["cwd"], j["raw"], j.get("wall"))
        except Exception as e:  # noqa: BLE001 - runs in a thread, where anything uncaught would vanish
            j["error"] = str(e) if isinstance(e, ToolError) else f"{j['label']}: {type(e).__name__}: {e}"
        j["seconds"] = round(time.monotonic() - t0, 1)
        j["ended"] = time.time()

    def run_slice(j):
        try:
            run(j)
        finally:
            if plan["borrow"]:
                slot_done()

    times = _known_times(ns, module)
    # WHY: go test starts packages in the order given, and a long one started last runs on alone at the end. One
    # never timed may be a long one, so it goes first.
    rest = sorted(plan["rest"], key=lambda x: -times.get(_package_key(x, module), {}).get("", float("inf")))
    main = job("rest", base[:-1] + ["-p", str(plan["p"])] + rest, backend) if rest else None
    build = job("build", build_cmd, backend)
    slices, missing, planned, listed, threads, broke, halted, notes = [], [], {}, {}, [], [], [], []

    def start_slices():
        # WHY one build for every slice: N `go test` of one package would compile and link it N times at once.
        run(build)
        if build["rc"] != 0 or build["stop"] or build["error"]:
            return
        for rel, imp, n in plan["sliced"]:
            binary = os.path.join(bindir, os.path.basename(rel) + ".test")
            cwd = os.path.join(backend, rel[2:])
            if not os.path.isfile(binary):
                missing.append(rel)
                continue
            names, why = _go_test_names(binary, cwd, raw)
            if _stop_reason:
                halted.append(_stop_reason)
                return
            if names is None:
                notes.append(f"{rel} ran as one slice: its tests could not be listed ({why})")
            names = listed[rel] = names or []
            if plan["borrow"]:
                # WHY only now: a slot taken before the build would sit idle through it.
                n = 1 + borrow_slots(min(n, max(1, len(names))) - 1)
            filters = _shard_filters(names, n, times.get(rel))
            planned[rel] = len(filters)
            for i, flags in enumerate(filters, 1):
                # WHY these flags: they are what `go test -json` passes its test binaries; cwd is the package
                # directory for the same reason.
                j = job(f"slice {i}/{len(filters)} of {rel}",
                        ["go", "tool", "test2json", "-p", imp, "-t", binary, "-test.v=test2json", "-test.count=1",
                         "-test.paniconexit0", f"-test.timeout={timeout}"]
                        + ([f"-test.shuffle={ns.shuffle}"] if ns.shuffle else []) + flags, cwd)
                j["pkg"] = rel
                # WHY None: `-timeout 0` means no limit, here as in go test.
                j["wall"] = _duration_seconds(timeout) + GO_SLICE_GRACE_S if _duration_seconds(timeout) else None
                t = threading.Thread(target=run_slice, args=(j,))
                t.start()
                # WHY only now: a slice whose thread never started has no output to read, and counts as one that did
                # not run.
                threads.append(t)
                slices.append(j)

    def chain():
        # INVARIANT: an exception here reaches nobody (it is a thread), so it is kept for the verdict: without it
        # the packages that never started would be missing from a run that reads green.
        try:
            start_slices()
        except Exception as e:  # noqa: BLE001 - see above
            broke.append(f"slicing broke: {type(e).__name__}: {e}")
        finally:
            for t in threads:
                t.join()

    side = threading.Thread(target=chain)
    side.start()
    try:
        if main:
            run(main)
    finally:
        side.join()
    try:
        errors = [j["error"] for j in jobs if j["error"]]
        if errors:
            raise ToolError(errors[0])
        ran = ([main] if main else []) + slices
        parsed = {j["label"]: parse_go_stream(str(j["raw"]), j["rc"], (), (), module) for j in ran}
        res = _merge_results([(f"{j['label']} (rc={j['rc']}, {j['seconds']:g}s)", parsed[j["label"]]) for j in ran])
        if build["rc"] != 0 and not build["stop"]:
            res.build += [x for x in _read_clean(build["raw"]).splitlines() if x.strip() and not x.startswith("go: downloading")] \
                or [f"go test -c exited rc={build['rc']}"]
        res.incomplete += [f"{rel}: go test -c built no test binary" for rel in missing]
        if build["rc"] == 0 and not halted and not any(j["stop"] for j in jobs):
            built = dict(plan, sliced=[x for x in plan["sliced"] if x[0] not in missing])
            left_out = _slices_left_out(built, slices, planned, listed, parsed)
            if main:
                # WHY: every package go test was given ends with an event of its own, one without test files too.
                left_out += [f"{key}: go test never reported on it" for key in (_package_key(x, module) for x in rest)
                             if key not in parsed["rest"].packages]
            res.incomplete += left_out
            if not left_out and not res.incomplete:
                res.no_tests += [f"{rel}: 0 tests ran in this package" for rel, _, _ in plan["sliced"]
                                 if ns.pkg and not res.packages.get(rel)]
        res.reasons += broke
        for rel, _, _ in plan["sliced"]:
            # WHY: what each slice reports as its package's time is only that slice's.
            res.seconds.get(rel, {}).pop("", None)
        res.ended = {**(parsed["rest"].ended if main else {}), **{j["label"]: j["ended"] for j in slices}}
    finally:
        for j in jobs:
            j["raw"].unlink(missing_ok=True)
        shutil.rmtree(bindir, ignore_errors=True)
    stop = next((x for x in halted + [j["stop"] for j in jobs] if x), None)
    rc = next((j["rc"] for j in jobs if j["rc"]), 0)
    rows = [{"pkg": rel, "slices": [j["seconds"] for j in slices if j["pkg"] == rel]} for rel, _, _ in plan["sliced"]]
    # WHY whole seconds: with three packages the line outgrew what the report prints of one; `shards` has the tenths.
    took = ", ".join(f"{r['pkg']} x{len(r['slices'])} ({' '.join(f'{s:.0f}' for s in r['slices'])}s)" for r in rows if r["slices"])
    res.notes.append(f"sliced: {took or 'none ran'}; build {build['seconds']:.0f}s"
                     + (f"; rest -p {plan['p']} {main['seconds']:.0f}s" if main else ""))
    res.notes += notes
    return rc, stop, res, {"p": plan["p"], "build_seconds": build["seconds"],
                           "rest_seconds": main["seconds"] if main else None, "sliced": rows}


def _validate_go(ns, tree):
    if ns.build and ns.vet:
        raise ToolError("--build and --vet are mutually exclusive")
    if (ns.build or ns.vet) and (ns.run or ns.race or ns.timeout or ns.shuffle):
        raise ToolError("--run/--race/--timeout/--shuffle only apply to test runs")
    if ns.shuffle and not re.match(r"^(on|off|\d+)$", ns.shuffle):
        raise ToolError(f"--shuffle: want on, off or a seed, got {ns.shuffle}")
    if (ns.integ or ns.all) and ns.tags_off:
        raise ToolError("--tags-off contradicts --integ/--all")
    if ns.tags is not None:
        if not (ns.build or ns.vet):
            raise ToolError("--tags only applies to --build or --vet")
        if not ns.tags.strip():
            raise ToolError("--tags needs a value")
        if ns.integ or ns.all or ns.tags_off:
            raise ToolError("--tags contradicts --integ/--all/--tags-off")
    piped = next((r for r in ns.run if "|" in r), None)
    if piped is not None:
        # WHY: the unmatched check reads one --run as one name, so a typo on either side of `|` would pass unseen.
        # parse_args has already split the plain `A|B`; what is left has a group, a class, a level or an empty side.
        raise ToolError(f"--run {piped}: this `|` cannot be read as whole names; repeat the flag instead: --run A --run B")
    if ns.integ and not ns.all and not ns.pkg and not (ns.build or ns.vet):
        raise ToolError("--integ without --pkg would run every package on one slot; use --all or name packages")
    if ns.timeout and not DURATION_RE.match(ns.timeout):
        raise ToolError(f"--timeout: not a Go duration: {ns.timeout}")
    if ns.overlay:
        if not os.path.isfile(ns.overlay):
            raise ToolError(f"--overlay: no such file: {ns.overlay}")
        ns.overlay = os.path.abspath(ns.overlay)
    if not os.path.isdir(os.path.join(tree, "backend-golang")):
        raise ToolError(f"{tree} has no backend-golang/")


def _go_module(backend):
    try:
        text = pathlib.Path(backend, "go.mod").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    m = GO_MODULE_RE.search(text)
    return m.group(1) if m else None


def _norm_includes(ws, includes):
    """Return (normalized patterns, number of literal spec files)."""
    out, files = [], 0
    for inc in includes:
        if os.path.isabs(inc):
            rel = _inside(ws, inc, "--include")
        else:
            rel = inc[len("angular-workspace/"):] if inc.startswith("angular-workspace/") else inc
            rel = rel[2:] if rel.startswith("./") else rel
        if any(c in rel for c in "*?["):
            pattern = rel[len("projects/"):] if rel.startswith("projects/") else rel
            try:
                hit = next(pathlib.Path(ws, "projects").glob(pattern), None)
            except ValueError as e:
                # WHY: pathlib refuses some globs (`app/**.spec.ts`), and only a ToolError reaches the summary.
                raise ToolError(f"--include {inc}: {e}")
            if hit is None:
                raise ToolError(f"--include {inc}: glob matches nothing under {ws}/projects")
        else:
            target = pathlib.Path(ws, rel)
            if not target.exists():
                raise ToolError(f"--include {inc}: no such path (looked for {target})")
            if target.is_file():
                files += 1
        out.append(rel)
    return out, files


def _fe_workspace(ns, tree):
    ws = os.path.join(tree, "angular-workspace")
    if not os.path.isdir(ws):
        raise ToolError(f"{tree} has no angular-workspace/")
    if not os.path.isdir(os.path.join(ws, "node_modules")):
        raise ToolError(f"{ws} has no node_modules; run: cd {ws} && pnpm install")
    return ws


def _norm_ai_paths(ai_dir, paths):
    out = []
    for raw in paths:
        path, sep, node = raw.partition("::")
        if os.path.isabs(path):
            rel = _inside(ai_dir, path, "PATH")
        else:
            rel = path[len("ai-service/"):] if path.startswith("ai-service/") else path
            rel = rel[2:] if rel.startswith("./") else rel
        if not os.path.exists(os.path.join(ai_dir, rel)):
            raise ToolError(f"{raw}: no such path under {ai_dir}")
        out.append(rel + sep + node)
    return out


def _check_venv(repo):
    venv = os.path.join(repo, "ai-service", ".venv")
    cfg = os.path.join(venv, "pyvenv.cfg")
    if not os.path.isfile(cfg):
        raise ToolError(f"{venv} is not a venv (no pyvenv.cfg); --repo must own the shared ai-service/.venv")
    with open(cfg, encoding="utf-8", errors="replace") as f:
        home = next((x for x in f if x.startswith("home")), "")
    if "/Users/" in home or "macos" in home or "darwin" in home:
        raise ToolError(
            f"{cfg} is a macOS venv ({home.strip()}): containers cannot run it, something ran uv or pytest on the host. "
            f"Ask the owner to rebuild it inside a container (uv sync --frozen in {AI_IMAGE}), or pass --repo with a Linux venv")
    return venv


def _ai_argv(ns, tree, repo):
    ai_dir = os.path.join(tree, "ai-service")
    if not os.path.isdir(ai_dir):
        raise ToolError(f"{tree} has no ai-service/")
    venv = _check_venv(repo)
    paths = _norm_ai_paths(ai_dir, ns.paths)
    # WHY: the tree is mounted read-only, so docker cannot create the nested mount point itself. It is
    # an empty gitignored directory; never touch it when the tree owns the real venv.
    if tree != repo:
        os.makedirs(os.path.join(ai_dir, ".venv"), exist_ok=True)
    tool = {
        "pytest": ["-m", "pytest", "-q", "-p", "no:cacheprovider"] + paths,
        # WHY: concise output is one finding per line; the default multi-line form has nothing stable to count.
        "ruff": ["-m", "ruff", "check", "--no-cache", "--output-format=concise"] + (paths or ["app", "tests"]),
        "mypy": ["-m", "mypy"] + (paths or ["app"]),
    }[ns.kind]
    return ["docker", "run", "--rm", "--label", RUN_LABEL, "--network", "none",
            "-v", f"{ai_dir}:/app:ro", "-v", f"{venv}:/app/.venv:ro", "-w", "/app",
            "-e", "PYTHONDONTWRITEBYTECODE=1", "-e", "LANGFUSE_TRACING_ENABLED=false",
            "-e", "APP_ENV=development", "-e", "MYPY_CACHE_DIR=/tmp/mypy", AI_IMAGE, ".venv/bin/python"] + tool


def _justfile_value(tree, pattern, default):
    try:
        text = pathlib.Path(tree, "justfile").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return default
    m = pattern.search(text)
    return m.group(1) if m else default


def _justfile_lint_image(tree):
    return _justfile_value(tree, GOLINT_IMAGE_RE, GOLINT_IMAGE)


def _validate_lint(ns, tree):
    """Check the tuning flags, fill in the image, and return the normalized starting patterns."""
    backend = os.path.join(tree, "backend-golang")
    if not os.path.isdir(backend):
        raise ToolError(f"{tree} has no backend-golang/")
    if not re.match(r"^[1-9]\d*$", ns.concurrency):
        raise ToolError(f"--concurrency: want a positive integer, got {ns.concurrency}")
    if not MEMLIMIT_RE.match(ns.memlimit):
        raise ToolError(f"--memlimit: want a GOMEMLIMIT value like 3000MiB, got {ns.memlimit}")
    if not (ns.gogc == "off" or re.match(r"^\d+$", ns.gogc)):
        raise ToolError(f"--gogc: want an integer or off, got {ns.gogc}")
    try:
        float(ns.max_wait)
    except ValueError:
        raise ToolError(f"--max-wait: want seconds, got {ns.max_wait}")
    _duration_seconds(ns.timeout)
    if ns.no_ignore and ns.ignore_prefix:
        raise ToolError("--no-ignore and --ignore-prefix contradict each other")
    prefixes = [] if ns.no_ignore else GOLINT_IGNORE_DEFAULT if ns.ignore_prefix is None else ns.ignore_prefix
    for p in prefixes:
        # INVARIANT: an empty prefix matches every path and would turn any run green.
        if not p.strip():
            raise ToolError("--ignore-prefix needs a non-empty path prefix; use --no-ignore to count everything")
    ns.ignore_prefix = [p[2:] if p.startswith("./") else p for p in prefixes]
    if not ns.image:
        ns.image = _justfile_lint_image(tree)
    if ns.cache_cap_mb is None:
        ns.cache_cap_mb = _justfile_value(tree, GOLINT_CACHE_CAP_RE, str(GOLINT_CACHE_CAP_MB))
    if not re.match(r"^\d+$", ns.cache_cap_mb):
        raise ToolError(f"--cache-cap-mb: want megabytes as a whole number (0 = no check), got {ns.cache_cap_mb}")
    patterns = []
    for p in [_norm_pkg(backend, tree, p) for p in ns.pkg] or ["./..."]:
        if p not in patterns:
            patterns.append(p)
    return patterns


def lint_argv(ns, tree, patterns):
    """The full command for one lint batch, dockerslot wrapper included."""
    cmd = ["docker", "run", "--rm", "--label", RUN_LABEL, "-e", f"GOMEMLIMIT={ns.memlimit}", "-e", f"GOGC={ns.gogc}",
           "-v", f"{tree}:/app", "-v", f"{GOLINT_MODCACHE}:/go/pkg/mod", "-v", f"{GOLINT_CACHE}:/root/.cache",
           "-w", "/app/backend-golang",
           ns.image, "golangci-lint", "run", "--concurrency", ns.concurrency] + list(patterns)
    slot = [sys.executable, str(DOCKERSLOT), "--no-sweep", "--max-wait", ns.max_wait]
    # INVARIANT: the lint slot first, then a docker slot. The other way round, a lint waiting its turn sits on a docker slot.
    return slot + ["--pool", LINT_POOL[0], "--slots", str(LINT_POOL[1]), "--"] + slot + ["--"] + cmd


def _lint_expand(backend, patterns):
    """Replace ./... with ./cmd/... and one pattern per internal/ directory, listed without running go."""
    out = []
    for p in patterns:
        if p != "./...":
            out.append(p)
            continue
        if os.path.isdir(os.path.join(backend, "cmd")):
            out.append("./cmd/...")
        internal = os.path.join(backend, "internal")
        names = sorted(os.listdir(internal)) if os.path.isdir(internal) else []
        # INVARIANT: the same directories `./...` skips, so splitting never lints what the whole run would not.
        out += [f"./internal/{d}/..." for d in names
                if os.path.isdir(os.path.join(internal, d)) and not d.startswith((".", "_")) and d != "testdata"]
    return list(dict.fromkeys(out))


def _split_even(items, n):
    n = min(n, len(items))
    size, extra = divmod(len(items), n)
    out, i = [], 0
    for k in range(n):
        step = size + (1 if k < extra else 0)
        out.append(items[i:i + step])
        i += step
    return out


def parse_golint(text, rc):
    """One batch's output: {"issues", "build", "notes", "oom", "problem"}. Never raises on unknown lines."""
    issues, build, notes = [], [], []
    oom_text = False
    lines = [x.rstrip() for x in text.splitlines()]
    skip = set()
    for i, s in enumerate(lines):
        if i in skip or not s.strip() or s.startswith("dockerslot:"):
            continue
        m = GOLINT_ISSUE_RE.match(s)
        if m:
            path, ln, col, message, linter = m.groups()
            item = {"path": path, "line": int(ln), "col": int(col), "message": message, "linter": linter,
                    "name": f"{path}:{ln}:{col} {message} ({linter})"}
            (build if linter == "typecheck" else issues).append(item)
            # WHY: the text format quotes the source line and a caret under it; source text is not engine output.
            if i + 2 < len(lines) and GOLINT_CARET_RE.match(lines[i + 2]):
                skip.update((i + 1, i + 2))
            continue
        # INVARIANT: an issue message may say "Killed"; only engine lines can signal memory death.
        if GOLINT_OOM_RE.search(s):
            oom_text = True
        if not GOLINT_TALLY_RE.match(s.strip()):
            notes.append(s)
    # WHY: exit 0 means the engine finished; memory words in a finished run are log text, not a kill.
    oom = rc == GOLINT_OOM_RC or (rc != 0 and oom_text)
    problem = None
    if not oom:
        if rc == 1 and not issues and not build:
            problem = "golangci-lint exited 1 with no parsable issue"
        elif rc not in (0, 1) and not build:
            problem = f"golangci-lint exited rc={rc}" + (f": {_short(notes[0])}" if notes else " with no output")
    return {"issues": issues, "build": build, "notes": notes, "oom": oom, "problem": problem}


def _load_golint_known(path, explicit):
    """Return [{"path", "linter", "message", "line"}, ...], or None without a list."""
    if not path:
        return None
    try:
        with open(path, encoding="utf-8") as f:
            entries = [x.strip() for x in f if x.strip() and not x.lstrip().startswith("#")]
    except OSError as e:
        raise ToolError(f"--known-red: {e}")
    if explicit and not entries:
        raise ToolError(f"--known-red {path} lists no issue")
    known = []
    for entry in entries:
        parts = [x.strip() for x in entry.split(" :: ", 2)]
        if len(parts) != 3 or not all(parts):
            raise ToolError(f"--known-red {path}: want `<path> :: <linter> :: <message>`, got: {entry}")
        known.append({"path": parts[0], "linter": parts[1], "message": parts[2], "line": entry})
    return known


def _golint_listed(issue, entries):
    return any(e["path"] == issue["path"] and e["linter"] == issue["linter"] and issue["message"].startswith(e["message"])
               for e in entries)


def _load_known_red(path):
    """Return {"names": [...], "unhandled": [{"count", "origin", "message"}, ...]}, or None without a list."""
    if not path:
        return None
    try:
        with open(path, encoding="utf-8") as f:
            entries = [x.strip() for x in f if x.strip() and not x.lstrip().startswith("#")]
    except OSError as e:
        raise ToolError(f"--known-red: {e}")
    if not entries:
        raise ToolError(f"--known-red {path} lists no test")
    known = {"names": [], "unhandled": []}
    for entry in entries:
        if not entry.startswith("unhandled "):
            known["names"].append(entry)
            continue
        m = KNOWN_UNHANDLED_RE.match(entry)
        if not m:
            raise ToolError(f"--known-red {path}: want `unhandled <N> <spec> :: <message>`, got: {entry}")
        known["unhandled"].append({"count": int(m.group(1)), "origin": m.group(2), "message": m.group(3)})
    return known


def _tree_known_red(ns, tree):
    """(list path, whether it came from the tree) for this run."""
    if ns.known_red:
        return ns.known_red, False
    if ns.no_known_red:
        return None, False
    if ns.mode == "fe":
        path = os.path.join(tree, "angular-workspace", f"known-red-{ns.project}.txt")
    elif ns.mode == "go" and (ns.integ or ns.all) and not (ns.build or ns.vet or ns.tags_off):
        path = os.path.join(tree, "backend-golang", "known-red-integration.txt")
    elif ns.mode == "lint":
        path = os.path.join(tree, "backend-golang", GOLINT_KNOWN)
    else:
        return None, False
    # WHY: agents forget a flag on a healthy tree and then spend a turn reading a baseline as a regression.
    return (path, True) if os.path.exists(path) else (None, False)


def _unhandled_in_scope(entries, ns, tree):
    """The listed unhandled errors this run can raise: an --include run only reaches the specs it includes."""
    includes = getattr(ns, "include", None)
    if not includes:
        return entries
    rels, _ = _norm_includes(os.path.join(tree, "angular-workspace"), includes)
    return [e for e in entries if any(_include_covers(r, e["origin"]) for r in rels)]


def _include_covers(rel, origin):
    if any(c in rel for c in "*?["):
        # WHY over-wide on purpose: fnmatch's * crosses /, and an entry kept in scope that does not occur reads as
        # INCOMPLETE, never as a false green.
        return fnmatch.fnmatch(origin, rel)
    rel = rel.rstrip("/")
    stem, ext = os.path.splitext(rel)
    # WHY the infixes: Angular runs x.spec.ts / x.test.ts when given x.ts.
    return origin == rel or origin.startswith(rel + "/") or origin in (f"{stem}.spec{ext}", f"{stem}.test{ext}")


def _settle_unhandled(res, entries):
    """Clear the not-green state only for an exact match; return listed entries that did not occur."""
    if not res.unhandled_total:
        return [f"unhandled {e['count']} {e['origin']} :: {e['message']}" for e in entries]
    if not entries:
        return []
    problems = []
    if len(res.unhandled) != res.unhandled_total:
        problems.append(f"vitest counted {res.unhandled_total} unhandled errors but {len(res.unhandled)} were parsed")
    rest = list(res.unhandled)
    for e in entries:
        hits = [b for b in rest if b["origin"] == e["origin"] and b["message"] and e["message"].strip() == b["message"].strip()]
        rest = [b for b in rest if not any(b is h for h in hits)]
        if len(hits) != e["count"]:
            problems.append(f"list allows exactly {e['count']} of `{e['message']}` from {e['origin']}, got {len(hits)}")
    problems += [f"not on the list: {b['message']} (from {b['origin']})" for b in rest]
    if problems:
        # INVARIANT: more, fewer or another origin all need a look, so the list is never partly applied.
        res.reasons = problems + res.reasons
        return []
    res.incomplete = [x for x in res.incomplete if not x.startswith(FE_UNHANDLED_LABEL)]
    listed = {_short(b["message"]) for b in res.unhandled}
    res.reasons = [x for x in res.reasons if x not in listed]
    res.known_unhandled = res.unhandled_total
    return []


def _entry_covers(entry, name, star):
    if entry == name:
        return True
    # INVARIANT: absorbing a subtree must be written out. Implicit prefixes let a listed parent swallow a brand-new
    # subtest. `star` is go only: in fe and ai names a `/` is a directory, and `projects/*` would swallow everything.
    if star and entry.endswith("/*"):
        return name == entry[:-2] or name.startswith(entry[:-1])
    return False


def _split_known(res, names, star):
    failed = [f["name"] for f in res.failures]

    def covered(pool, entry):
        return any(_entry_covers(entry, x, star) for x in pool)

    known = [n for n in failed if any(_entry_covers(e, n, star) for e in names)]
    report = {"new": [n for n in failed if n not in known], "existing": known, "absent": [], "passed": []}
    for entry in names:
        if covered(failed, entry):
            continue
        if covered(res.passed_names, entry):
            report["passed"].append(entry)
        elif not covered(res.seen_names, entry):
            report["absent"].append(entry)
    return report


def _verdict(res, known):
    if res.build:
        return "BUILD-FAIL"
    if res.incomplete:
        return "INCOMPLETE"
    if res.failures or res.failed:
        if known is not None and not known["new"] and res.failed == len(res.failures):
            # INVARIANT: the list only speaks for tests that ran; it cannot vouch for a package or --run that ran none.
            return "NO-TESTS" if res.no_tests or res.run_unmatched else "RED-KNOWN"
        return "RED"
    if res.needs_tests and (res.no_tests or res.passed == 0):
        return "NO-TESTS"
    return "RED-KNOWN" if res.known_unhandled else "GREEN"


def _exit_code(verdict, expect, unmatched=()):
    if verdict == "NO-TESTS":
        return EXIT_NO_TESTS
    if verdict == "INCOMPLETE":
        return EXIT_INCOMPLETE
    if verdict == "SLOT-TIMEOUT":
        return EXIT_SLOT
    if expect == "red":
        # WHY unmatched: RED stays the verdict so a real failure is never hidden, but --expect red asks for proof that
        # the named tests fail, and a misspelt one beside a real red proves nothing.
        return 0 if verdict == "RED" and not unmatched else EXIT_MISMATCH
    return 0 if verdict in ("GREEN", "RED-KNOWN") else EXIT_MISMATCH


def _default_out(tree, mode):
    d = pathlib.Path(tree, "tmp", "gate")
    stem = f"{mode}-{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}"
    p = d / f"{stem}.out"
    n = 0
    while p.exists():
        n += 1
        p = d / f"{stem}-{n}.out"
    return p


def _leftovers():
    """(all labelled rows, the leftovers among them, notes)."""
    try:
        rows = _dockerclean.rows()
        found, notes = _dockerclean.split(rows)
    except _dockerclean.CleanError as e:
        raise ToolError(str(e))
    return rows, found, notes


def _docker_rm(ids):
    try:
        _dockerclean.remove(ids)
    except _dockerclean.CleanError as e:
        raise ToolError(str(e))


def _remove_own_containers():
    """A note line when a stopped run's container had to be removed, else None; never raises."""
    try:
        r = subprocess.run(["docker", "container", "ls", "-aq", "--filter", f"label={RUN_LABEL}"],
                           capture_output=True, text=True, timeout=60)
        ids = r.stdout.split() if r.returncode == 0 else []
        if not ids:
            return None
        _dockerclean.remove(ids)
        return f"docker: removed {len(ids)} container(s) the stopped run left running"
    except (OSError, subprocess.TimeoutExpired, _dockerclean.CleanError) as e:
        return f"docker: could not remove this run's container: {_short(str(e))}"


def clean_docker(ns):
    rows, found, notes = _leftovers()
    if ns.apply:
        _docker_rm([r["id"] for r in found])
    first = f"GATE clean-docker OK found={len(found)} removed={len(found) if ns.apply else 0} kept={len(rows) - len(found)}"
    lines = [first] + [f"- {r['id']} {r['why']} {r['state']} age={int(r['age_s'] // 60)}m {r['name']}" for r in found[:MAX_LISTED]]
    if len(found) > MAX_LISTED:
        lines.append(f"... {len(found)} total, first {MAX_LISTED} listed")
    lines += [f"note: {n}" for n in notes]
    if found and not ns.apply:
        lines.append("dry run: pass --apply to remove them")
    if ns.out:
        pathlib.Path(ns.out).parent.mkdir(parents=True, exist_ok=True)
        pathlib.Path(ns.out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return lines


def slot_plan(ns):
    """None for a mode that queues nowhere in this process, else (pool, slots, max wait seconds, whether it takes
    every slot, env for the run)."""
    if _docker_tests(ns):
        pool, slots = dockerslot.DEFAULT_POOL, int(os.environ.get("DOCKERSLOT_SLOTS") or dockerslot.DEFAULT_SLOTS)
        default_wait, take_all, env = GO_ALL_WAIT if ns.all else GO_INTEG_WAIT, ns.all, {}
    elif ns.mode in ("fe", "fe-build"):
        narrow = ns.mode == "fe-build" or bool(ns.include)
        pool, slots, default_wait = FE_NARROW if narrow else FE_WHOLE
        take_all, env = False, {"VITEST_MAX_WORKERS": FE_NARROW_WORKERS} if ns.mode == "fe" and narrow else {}
    else:
        return None
    try:
        max_wait = float(ns.max_wait or default_wait)
    except ValueError:
        raise ToolError(f"--max-wait: want seconds, got {ns.max_wait}")
    return pool, slots, max_wait, take_all, env


def _wrapper_holds(plan):
    """True when a dockerslot.py wrapper around this run already holds the plan's pool for it."""
    if not plan:
        return False
    pool, slots, _, take_all, _ = plan
    have = dockerslot.inherited(pool, dockerslot.slot_dir(), slots)
    if have == "one" and take_all:
        raise ToolError(f"--all needs every {pool} slot, but this run is inside a dockerslot.py wrapper that holds "
                        "one; run gate.py without the wrapper (it takes its own slot)")
    # WHY: the wrapper holds the pool for its whole command, this run included. A second slot costs one more per
    # wrapped run, and once wrappers hold every slot the runs inside wait on each other until --max-wait.
    return have is not None


def _slot_label(ns, tree):
    """What dockerslot.py --status shows for a slot this run holds."""
    what = ["--all"] if ns.mode == "go" and ns.all else ["--project", ns.project] if ns.mode != "go" else ["--integ"] + ns.pkg
    return ["gate.py", ns.mode] + what + ["--tree", tree]


def _hold_slot(ns, tree, plan):
    """(held fds or None, seconds waited, why it gave up). The caller releases the fds."""
    pool, slots, max_wait, take_all, _ = plan
    d = dockerslot.slot_dir()
    d.mkdir(parents=True, exist_ok=True)
    who = _slot_label(ns, tree)
    t0 = time.monotonic()
    # WHY announce=False: recv.py and mutate.py run gates in their own process and own what they print.
    held = dockerslot.acquire(d, pool, slots, take_all, max_wait, who, stop=lambda: _stop_reason is not None,
                              announce=False)
    waited = round(time.monotonic() - t0, 1)
    if held is not None:
        return held, waited, []
    busy = dockerslot.holders(d, pool, slots)
    want = f"every {pool} slot" if take_all else f"a {pool} slot"
    return None, waited, [f"gave up after {waited:g}s waiting for {want}; {len(busy)}/{slots} busy"] + busy


def _prepare(ns):
    """Validate arguments and return (mode label, argv, cwd, parser, wall seconds)."""
    tree = _resolve_tree(ns)
    if ns.known_red and ns.no_known_red:
        raise ToolError("--known-red and --no-known-red contradict each other")
    if ns.mode == "go":
        _validate_go(ns, tree)
        argv = go_argv(ns, tree)
        cwd = os.path.join(tree, "backend-golang")
        if ns.build or ns.vet:
            kind = "go-build" if ns.build else "go-vet"
            return kind, argv, cwd, lambda p, rc: parse_plain_build(p, rc, "go"), None
        requested = [_norm_pkg(cwd, tree, p) for p in ns.pkg]
        module = _go_module(cwd)
        return "go", argv, cwd, lambda p, rc: parse_go_stream(p, rc, requested, ns.run, module), None
    if ns.mode == "lint":
        patterns = _validate_lint(ns, tree)
        return "lint", lint_argv(ns, tree, patterns), tree, None, _duration_seconds(ns.timeout)
    if ns.mode == "fe":
        ws = _fe_workspace(ns, tree)
        includes, files = _norm_includes(ws, ns.include)
        argv = _ng(ws) + ["test", ns.project, "--watch=false"]
        for inc in includes:
            argv += ["--include", inc]
        return "fe", argv, ws, lambda p, rc: parse_fe(p, rc, files), _duration_seconds(ns.timeout)
    if ns.mode == "fe-build":
        ws = _fe_workspace(ns, tree)
        argv = _ng(ws) + ["build", ns.project]
        return "fe-build", argv, ws, lambda p, rc: parse_plain_build(p, rc, "ng"), _duration_seconds(ns.timeout)
    if ns.mode == "fe-checks":
        ws = _fe_workspace(ns, tree)
        items = fe_check_items(ws)
        names = [n for n, _ in items]
        return ("fe-checks", fe_checks_argv(items), ws, lambda p, rc: parse_fe_checks(p, rc, names),
                _duration_seconds(ns.timeout or FE_CHECKS_WALL))
    repo = os.path.realpath(ns.repo)
    argv = [sys.executable, str(DOCKERSLOT), "--no-sweep", "--"] + _ai_argv(ns, tree, repo)
    if ns.kind == "pytest":
        return "ai", argv, tree, parse_pytest, _duration_seconds(ns.timeout)
    return f"ai-{ns.kind}", argv, tree, lambda p, rc: parse_lint(p, rc, ns.kind), _duration_seconds(ns.timeout)


def _write_outputs(out, summary, res, stop):
    head = [_first_line(summary), f"cmd: {summary['cmd']}", f"tree: {summary['tree']}"]
    if stop:
        head.append(f"stopped: {stop}")
    head += _slot_wait_lines(summary)
    body = []
    for f in res.failures:
        body.append(f"--- FAILED {f['name']}" + (f" ({f['pkg']})" if f.get("pkg") else ""))
        body += f["lines"]
    if res.build:
        body.append("--- BUILD ERRORS")
        body += res.build
    if res.incomplete:
        body.append("--- DID NOT FINISH")
        body += res.incomplete + res.reasons
    if res.no_tests:
        body.append("--- NO TESTS")
        body += res.no_tests
    text = "\n".join(head + body) + "\n\n=== full output ===\n" + res.text
    pathlib.Path(out).write_text(text, encoding="utf-8")
    pathlib.Path(str(out) + ".summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")


def _slot_wait_lines(s):
    waited = s.get("slot_wait") or 0
    pool = "docker" if s["mode"] == "go" else "fe"
    return [f"{pool} slot: waited {waited:g}s"] if waited >= 1 else []


def _first_line(s):
    if s["mode"] == "lint":
        x = s["lint"]
        return (f"GATE lint {s['verdict']} issues={len(x['new'])} known={x['known_hits']} ignored={x['ignored']} "
                f"batches={x['batches_done']}/{x['batches_total']} incomplete={len(s['incomplete'])} out={s['out']}")
    return f"GATE {s['mode']} {s['verdict']} pass={s['pass']} fail={s['fail']} skip={s['skip']} {s['seconds']:g}s out={s['out']}"


def _git_dir(tree):
    """This worktree's own git directory, or None outside a readable git tree."""
    try:
        r = subprocess.run(["git", "-C", str(tree), "rev-parse", "--absolute-git-dir"], capture_output=True, text=True)
    except OSError:
        return None
    return pathlib.Path(os.path.realpath(r.stdout.strip())) if r.returncode == 0 else None


def mutate_pointer(tree):
    """Where mutate.py records its journal for this tree: per worktree, so siblings do not block each other."""
    # WHY: mutate.py refuses a tree git cannot read, so outside a readable git tree no mutation can be pending.
    git_dir = _git_dir(tree)
    return git_dir and git_dir / MUTATE_POINTER


def pending_mutation(tree):
    """The journal path of an unrecovered mutate.py run on this tree, or None. The path may no longer exist."""
    pointer = mutate_pointer(tree)
    if pointer is None or not pointer.exists():
        return None
    return pathlib.Path(pointer.read_text(encoding="utf-8", errors="replace").strip() or pointer)


def _refuse_pending_mutation(tree):
    pending = pending_mutation(tree)
    if pending is not None:
        raise ToolError(f"{tree} may still hold a mutant from an unfinished mutate.py run ({pending}), so a result here "
                        f"would describe the mutant. If no mutate is running: python3 {MUTATE_SCRIPT} --tree {tree} --recover")


def fe_record_path(tree, project):
    """Where the last whole `fe` run of this tree is kept for recv.py; gone with the worktree."""
    git_dir = _git_dir(tree)
    return git_dir and git_dir / f"gate-fe-{project}.json"


def _read_fe_record(path):
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        return record if isinstance(record["summary"]["verdict"], str) and isinstance(record["state"], str) else None
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def _is_whole_fe(ns):
    """A whole-project fe run measured against the tree's own known-red list."""
    return ns.mode == "fe" and not ns.include and not ns.known_red and not ns.no_known_red


def _keep_fe_record(ns, tree, state, started, summary):
    """Keep this whole `fe` run as what is known about exactly these files. Returns why recv.py cannot take it over,
    or None."""
    path = fe_record_path(tree, ns.project)
    if path is None or state is None or summary["verdict"] == "SLOT-TIMEOUT":
        return None
    if pending_mutation(tree) is not None:
        return "樹上有沒還原的 mutate"
    # WHY both: the digest sees a file that ended up different, the write time one that was changed and put back
    # (an edit tried out, a mutate.py run) while ng was serving it.
    moved = written_since(tree, started)
    if moved or tree_state(tree) != state:
        return f"測試跑的時候樹被改過: {moved or '有檔被刪或 HEAD 動了'}"
    old = _read_fe_record(path)
    # INVARIANT: a red on the same files stands. A later green there says the tests are not stable, so the receipt
    # has to take its own sample instead of the one an agent got by running again.
    if old and old["state"] == state and old["summary"]["verdict"] not in PASSING_VERDICTS:
        return f"同樣內容在 {old['finished']} 紅過"
    tmp = path.with_name(f"{path.name}.{os.getpid()}")
    try:
        tmp.write_text(json.dumps({"state": state, "finished": time.strftime("%m-%d %H:%M"), "summary": summary},
                                  ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
    except OSError as e:
        # WHY: the verdict took minutes to get and stands without the record.
        tmp.unlink(missing_ok=True)
        return f"紀錄寫不進 {path}: {e.strerror}"
    return None


def reusable_fe_run(ns):
    """(summary, when it finished) of a passing whole `fe` run on exactly the files now in the tree, else (None, why)."""
    if not _is_whole_fe(ns):
        return None, "這片改了 known-red 名單，或閘自帶名單"
    tree = os.path.realpath(ns.tree)
    path = fe_record_path(tree, ns.project)
    record = path and _read_fe_record(path)
    if not record:
        return None, "這棵樹沒有可沿用的整包紀錄"
    if record["state"] != tree_state(tree):
        return None, f"樹的內容跟 {record['finished']} 那次整包不同"
    if record["summary"]["verdict"] not in PASSING_VERDICTS:
        return None, f"同樣內容在 {record['finished']} 紅過（{record['summary']['verdict']}）"
    return record["summary"], record["finished"]


def run_gate(argv, check_pending=False):
    """Run one gate from gate.py-style argv and return the summary dict. Raises ToolError."""
    ns = parse_args(argv)
    if ns.mode == "clean-docker":
        raise ToolError("run_gate does not run clean-docker")
    summary_path = pathlib.Path(str(ns.out) + ".summary.json") if ns.out else None
    # INVARIANT: a summary only ever describes the latest run at this --out. recv.py and mutate.py read it,
    # so a crash or tool error must not leave an earlier GREEN there to be believed.
    if summary_path and summary_path.exists():
        summary_path.unlink()
    try:
        if check_pending:
            _refuse_pending_mutation(ns.tree)
        return _run_gate(ns)
    except ToolError as e:
        if summary_path:
            summary_path.parent.mkdir(parents=True, exist_ok=True)
            summary_path.write_text(json.dumps({"mode": ns.mode, "tree": ns.tree, "verdict": "TOOL-ERROR", "exit": EXIT_TOOL,
                                                "error": str(e), "out": str(ns.out), "label": ns.label}, ensure_ascii=False, indent=1), encoding="utf-8")
        raise


def _clean_line(apply):
    """Line 2 of a lint run. Listing always happens; a failure is fatal only when removal was asked for."""
    try:
        _, orphans, _ = _leftovers()
        if apply:
            _docker_rm([r["id"] for r in orphans])
    except ToolError as e:
        if apply:
            raise
        return f"clean-docker failed: {_short(str(e))}"
    return f"clean-docker found={len(orphans)} removed={len(orphans) if apply else 0}"


def _cache_line(ns):
    """What happened to the lint cache volume before the run. Never raises: the cache only buys speed."""
    cap = int(ns.cache_cap_mb)
    if not cap:
        return "cache: cap off"
    try:
        r = subprocess.run(["docker", "run", "--rm", "-v", f"{GOLINT_CACHE}:/c:ro", ns.image, "du", "-sm", "/c"],
                           capture_output=True, text=True, timeout=120)
        m = re.match(r"^(\d+)\s", r.stdout)
        if r.returncode or not m:
            return "cache: size unknown"
        size = int(m.group(1))
        if size <= cap:
            return f"cache: {size}MB (cap {cap}MB)"
        # WHY: `docker volume rm` fails while any container mounts the volume, and that refusal is the only lock
        # between trees. Deleting files inside the volume instead would pull entries out from under another
        # tree's running lint.
        rm = subprocess.run(["docker", "volume", "rm", GOLINT_CACHE], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return "cache: size unknown"
    return f"cache: {size}MB over cap {cap}MB, " + ("kept (docker would not remove it)" if rm.returncode else "reset")


def _run_lint(ns):
    mode, first_cmd, tree, _, wall = _prepare(ns)
    patterns = _validate_lint(ns, tree)
    known_file, from_tree = _tree_known_red(ns, tree)
    entries = _load_golint_known(known_file, explicit=not from_tree)
    out = pathlib.Path(os.path.abspath(ns.out if ns.out else _default_out(tree, mode)))
    out.parent.mkdir(parents=True, exist_ok=True)
    raw = pathlib.Path(str(out) + ".raw")
    clean = _clean_line(ns.clean_docker)
    cache = _cache_line(ns)
    backend = os.path.join(tree, "backend-golang")

    t0 = time.monotonic()
    queue, sections, batches = [patterns], [], []
    issues, build, notes, unfinished = {}, {}, [], []
    own_notes = []
    done = failed_leaves = 0
    slot_gave_up = False
    while queue:
        batch = queue.pop(0)
        if _stop_reason:
            unfinished += [(p, f"not started: {_stop_reason}") for p in batch]
            failed_leaves += 1
            continue
        attempt = len(batches) + 1
        rc, stop = _execute(lint_argv(ns, tree, batch), tree, raw, wall)
        if stop or _died_of_signal(rc):
            own_notes += [x for x in [_remove_own_containers()] if x]
        text = _read_clean(raw)
        sections.append(f"=== batch {attempt}/{attempt + len(queue)}: {' '.join(batch)}\n{text}")
        record = {"patterns": batch, "rc": rc}
        batches.append(record)
        if rc == EXIT_SLOT and "dockerslot: gave up" in text:
            slot_gave_up = True
            record["outcome"] = "slot-timeout"
            unfinished += [(p, "dockerslot gave up waiting") for b in [batch] + queue for p in b]
            break
        if stop:
            record["outcome"] = "stopped"
            unfinished += [(p, stop) for p in batch]
            failed_leaves += 1
            continue
        try:
            _reject_docker_failure("\n".join(x for x in text.splitlines() if not x.startswith("dockerslot:")), rc)
        except ToolError:
            pathlib.Path(out).write_text("\n".join(sections), encoding="utf-8")
            raw.unlink()
            raise
        b = parse_golint(text, rc)
        if b["oom"]:
            record["outcome"] = "oom"
            items = _lint_expand(backend, batch) if attempt == 1 else batch
            if len(items) <= 1:
                unfinished += [(p, f"out of memory alone (rc={rc})") for p in items]
                failed_leaves += 1
            elif attempt == 1:
                queue = _split_even(items, GOLINT_BATCHES) + queue
            else:
                queue = _split_even(items, 2) + queue
            continue
        if b["problem"]:
            record["outcome"] = "problem"
            unfinished += [(p, b["problem"]) for p in batch]
            failed_leaves += 1
            continue
        record["outcome"] = "done"
        done += 1
        for x in b["issues"]:
            issues.setdefault(x["name"], x)
        for x in b["build"]:
            build.setdefault(x["name"], x)
        notes += b["notes"]
    if raw.exists():
        raw.unlink()
    seconds = round(time.monotonic() - t0, 1)
    prefixes = tuple(ns.ignore_prefix)
    ignored = [n for n, x in list(issues.items()) + list(build.items()) if prefixes and x["path"].startswith(prefixes)]
    issues = {n: x for n, x in issues.items() if n not in ignored}
    build = {n: x for n, x in build.items() if n not in ignored}

    res = Result()
    res.needs_tests = False
    res.text = "\n".join(sections)
    res.failures = [{"name": n, "pkg": "", "lines": []} for n in issues]
    res.failed = len(res.failures)
    res.build = list(build)
    res.incomplete = [p for p, _ in unfinished]
    res.reasons = [f"{p}: {why}" for p, why in unfinished]
    res.notes = notes[:GOLINT_MAX_NOTES]
    if len(notes) > GOLINT_MAX_NOTES:
        res.notes.append(f"... {len(notes)} unparsed lines total, see out")

    known = None
    if entries is not None:
        listed = [n for n, x in issues.items() if _golint_listed(x, entries)]
        hit = {e["line"] for e in entries for x in issues.values() if _golint_listed(x, [e])}
        known = {"new": [n for n in issues if n not in listed], "existing": listed,
                 "absent": [e["line"] for e in entries if e["line"] not in hit], "passed": [],
                 "unhandled": 0, "unhandled_absent": []}
        # WHY: a narrowed or unfinished run never reaches most of the list, so "absent" would be noise.
        if (from_tree and ns.pkg) or unfinished:
            known["absent"] = []
    verdict = "SLOT-TIMEOUT" if slot_gave_up else _verdict(res, known)
    new = known["new"] if known else list(issues)
    summary = {
        "mode": mode, "tree": tree, "verdict": verdict, "exit": _exit_code(verdict, ns.expect),
        "expect": ns.expect, "pass": 0, "fail": res.failed, "skip": 0,
        "failed": [f["name"] for f in res.failures], "failures": res.failures,
        "incomplete": res.incomplete, "reasons": res.reasons, "no_tests": [], "build": res.build,
        "notes": res.notes, "run_unmatched": [], "known_red": known, "known_red_file": known_file,
        "packages": None, "docker_cleaned": None, "docker_clean_error": None,
        "lint": {"new": new, "known_hits": len(issues) - len(new), "batches_done": done,
                 "batches_total": done + failed_leaves, "runs": batches, "image": ns.image, "clean_docker": clean,
                 "cache": cache,
                 "own_containers": own_notes,
                 "ignored": len(ignored), "ignored_issues": ignored, "ignore_prefixes": list(prefixes)},
        "out": str(out), "seconds": seconds, "slot_wait": None, "cmd": " ".join(shlex.quote(c) for c in first_cmd),
        "label": ns.label,
    }
    _write_outputs(out, summary, res, None)
    return summary


def _run_gate(ns):
    if ns.mode == "lint":
        return _run_lint(ns)
    _load_known_red(ns.known_red)
    mode, cmd, cwd, parse, wall = _prepare(ns)
    plan = slot_plan(ns)
    wrapped = _wrapper_holds(plan)
    tree = os.path.realpath(ns.tree)
    known_file, from_tree = _tree_known_red(ns, tree)
    known_list = _load_known_red(known_file)
    out = pathlib.Path(ns.out) if ns.out else _default_out(tree, mode)
    out = pathlib.Path(os.path.abspath(out))
    out.parent.mkdir(parents=True, exist_ok=True)
    raw = pathlib.Path(str(out) + ".raw")

    docker_tests = _docker_tests(ns)
    cleaned, clean_errs = (0 if docker_tests else None), []
    # WHY a lock of this run's own: slices end in threads, and mutate.py has two of these runs in one process.
    lock = threading.Lock()

    def sweep():
        nonlocal cleaned
        with lock:
            n, err = _dockerclean.sweep_quietly()
            cleaned += n
            if err and err not in clean_errs:
                clean_errs.append(err)

    def borrow_slots(want):
        extra = dockerslot.borrow(dockerslot.slot_dir(), plan[0], plan[1], want, _slot_label(ns, tree) + ["(extra slice)"])
        with lock:
            held.extend(extra)
        return len(extra)

    def slot_done():
        # INVARIANT: the slice's process group is gone (_execute) and its containers are swept before the slot is
        # given back; popping under the lock is what keeps a descriptor from being closed twice.
        sweep()
        with lock:
            dockerslot.release([held.pop()] if held else [])

    if docker_tests:
        sweep()
    held, slot_wait, slot_why, run_env = [], None, [], {}
    if plan:
        if not wrapped:
            held, slot_wait, slot_why = _hold_slot(ns, tree, plan)
        run_env = plan[4]
    # WHY here: an agent may still be editing while this run queues, and only what ng builds from counts.
    keep = held is not None and _is_whole_fe(ns)
    started, state = time.time(), tree_state(tree) if keep or (docker_tests and held is not None) else None
    # INVARIANT: the clock starts after the slot is held, so `seconds` and --timeout measure the run, never the queue.
    t0 = time.monotonic()
    rc, stop, sliced, shards, not_split = None, None, None, None, []
    try:
        if held is not None:
            # WHY here: the package list is read once the queue is over, from the tree as the run finds it.
            split = go_shard_plan(ns, tree, wrapped, raw, not_split)
            if split:
                rc, stop, sliced, shards = run_go_shards(ns, tree, split, raw, borrow_slots, slot_done)
            else:
                rc, stop = _execute(cmd, cwd, raw, wall, run_env)
    finally:
        # INVARIANT: on every way out of the run, verdict or not. By now the go test has exited, so the
        # containers it started have no owner and go with the rest; a cleanup failure never changes the verdict.
        if docker_tests:
            sweep()
        dockerslot.release(held or [])
    seconds = round(time.monotonic() - t0, 1)
    # WHY here and not in main(): mutate.py and recv.py call run_gate in their own process and fill most of the cache.
    # The stamp and the lock in _goclean.py keep any number of runs to one clean per 3 hours.
    go_cache = _goclean.kick(dockerslot.slot_dir() / _goclean.LOG_NAME, cwd) if ns.mode == "go" and held is not None else None
    own_note = _remove_own_containers() if ns.mode == "ai" and (stop or _died_of_signal(rc)) else None

    slot_gave_up = False
    if rc == EXIT_SLOT and raw.exists():
        with open(raw, encoding="utf-8", errors="replace") as f:
            slot_gave_up = "dockerslot: gave up" in f.read()
    if held is None:
        res, known = Result(), None
        res.text = "\n".join(slot_why) + "\n"
        if _stop_reason:
            res.incomplete = [f"{_stop_reason} while waiting for a slot; nothing ran"]
            verdict = "INCOMPLETE"
        else:
            res.reasons = slot_why[:5]
            verdict = "SLOT-TIMEOUT"
    elif slot_gave_up:
        res = Result()
        res.text = raw.read_text(encoding="utf-8", errors="replace")
        res.reasons = [x for x in res.text.splitlines() if x.strip()][:5]
        verdict, known = "SLOT-TIMEOUT", None
    else:
        try:
            res = sliced or parse(str(raw), rc)
        except ToolError:
            # WHY: keep what the engine printed; the raw file is about to be removed on every other path.
            raw.replace(out)
            raise
        if stop:
            res.incomplete.insert(0, stop)
        known = None
        if known_list:
            unhandled_absent = _settle_unhandled(res, _unhandled_in_scope(known_list["unhandled"], ns, tree))
            known = _split_known(res, known_list["names"], star=ns.mode == "go")
            known["unhandled"] = res.known_unhandled
            known["unhandled_absent"] = unhandled_absent
            # WHY: a narrow run never reaches most of the tree's list, so "absent" would be noise on every slice.
            if from_tree and (getattr(ns, "include", None) or (ns.mode == "go" and not ns.all)):
                known["absent"], known["unhandled_absent"] = [], []
        elif ns.mode == "fe-checks" and ns.baseline_tree and res.failures and not res.incomplete:
            known = fe_checks_baseline(ns, res, out, wall)
            res.notes.append(f"既存紅比對: {ns.baseline_tree}")
        verdict = _verdict(res, known)

    if own_note:
        res.notes.append(own_note)
    res.notes += not_split
    # INVARIANT: only a run of every test, to the end, of the tree as it is: a cut one is short, a mutant's time is
    # not the code's. WHY a red one counts, less its failed tests (they stop early): one red that is not on the
    # known-red list yet fails every full run of the branch, and then nothing would ever be timed.
    if docker_tests and verdict in PASSING_VERDICTS + ("RED",) and not ns.run and not ns.overlay:
        module = _go_module(cwd)
        failed = {(_package_key(f["pkg"], module), f["name"].split("/", 1)[0]) for f in res.failures}
        # WHY test by test only for GO_SHARDS: nothing else is balanced, and every test of the repo made a 2.7 MB file.
        _gotimes.record(dockerslot.slot_dir(), module or tree, _times_mode(ns, ns.all), {
            p: {t: s for t, s in took.items() if not t or (p in dict(GO_SHARDS) and (p, t) not in failed)}
            for p, took in res.seconds.items()})
    worth = [] if not docker_tests or ns.run else sorted(
        ({"pkg": p, "seconds": t[""]} for p, t in res.seconds.items()
         if t.get("", 0) >= GO_SLICE_HINT_S and p not in dict(GO_SHARDS)), key=lambda x: -x["seconds"])

    summary = {
        "mode": mode, "tree": tree, "verdict": verdict, "exit": _exit_code(verdict, ns.expect, res.run_unmatched),
        "expect": ns.expect, "pass": res.passed, "fail": res.failed, "skip": res.skipped,
        "failed": [f["name"] for f in res.failures],
        "failures": res.failures,
        "incomplete": res.incomplete, "reasons": res.reasons, "no_tests": res.no_tests, "build": res.build,
        "notes": res.notes, "run_unmatched": res.run_unmatched, "known_red": known, "known_red_file": known_file,
        "packages": res.packages, "shards": shards,
        # WHY None once it changed: gocmp.py takes it as proof that two runs read the same files.
        "tree_state": state if docker_tests and state and state == tree_state(tree) else None,
        "last_alone": _last_alone(res.ended) if docker_tests else None, "slice_candidates": worth,
        "docker_cleaned": cleaned, "docker_clean_error": "; ".join(clean_errs) or None, "go_cache": go_cache,
        "out": str(out), "seconds": seconds, "slot_wait": slot_wait, "label": ns.label, "not_reusable": None,
        "cmd": " ".join([f"{k}={v}" for k, v in run_env.items()] + [shlex.quote(c) for c in cmd]),
    }
    if keep:
        why = _keep_fe_record(ns, tree, state, started, summary)
        summary["not_reusable"] = why if verdict in PASSING_VERDICTS else None
    _write_outputs(out, summary, res, stop)
    raw.unlink(missing_ok=True)
    return summary


def _names_line(title, names, limit=8):
    shown = ", ".join(names[:limit])
    more = f" ... {len(names)} total" if len(names) > limit else ""
    return f"{title} {len(names)}: {shown}{more}"


def _failure_lines(failures, per_failure):
    lines = []
    for f in failures[:MAX_LISTED]:
        lines.append(f"- {f['name']}")
        lines += [f"    {_short(x)}" for x in f["lines"][:per_failure]]
    if len(failures) > MAX_LISTED:
        lines.append(f"... {len(failures)} failures total, first {MAX_LISTED} listed")
    return lines


def _render_lint(s):
    x = s["lint"]
    lines = [_first_line(s), x["clean_docker"]] + x["own_containers"]
    if "over cap" in x.get("cache", ""):
        lines.append(x["cache"])
    if s["label"]:
        lines.append(f"label: {s['label']}")
    lines += [_short(b) for b in s["build"][:12]]
    lines += [_short(n) for n in x["new"][:MAX_LISTED]]
    if len(x["new"]) > MAX_LISTED:
        lines.append(f"... {len(x['new'])} new issues total, see out")
    lines += [_short(f"did not finish: {p} ({why.split(': ', 1)[-1]})")
              for p, why in zip(s["incomplete"], s["reasons"])][:MAX_LISTED]
    if s["notes"]:
        lines.append(f"unparsed lines: {len(s['notes'])} (summary notes / out)")
    if s["known_red_file"]:
        lines.append(f"known-red: {s['known_red_file']}")
    if s["known_red"] and s["known_red"]["absent"]:
        lines.append(_names_line("名單內但這次沒出現", s["known_red"]["absent"]))
    return lines


def render(s):
    """The concise stdout for one summary; first line is the verdict line."""
    if s["mode"] == "lint":
        return _render_lint(s)
    lines = [_first_line(s)]
    if s["label"]:
        lines.append(f"label: {s['label']}")
    lines += _slot_wait_lines(s)
    if s.get("last_alone"):
        alone, who = s["last_alone"]
        lines.append(f"time: queued {s['slot_wait'] or 0:.0f}s, ran {s['seconds']:g}s, last alone {alone:g}s ({who})")
    if s.get("slice_candidates"):
        lines.append(f"該切而還沒切（單一套件 ≥{GO_SLICE_HINT_S} 秒；分片與不分片逐支比對過才加進 gate.py 的 GO_SHARDS）: "
                     + ", ".join(f"{x['pkg']} {x['seconds']:.0f}s" for x in s["slice_candidates"][:3]))
    if s.get("not_reusable"):
        lines.append(_short(f"收件不能沿用這次整包: {s['not_reusable']}"))
    if s["docker_cleaned"] is not None:
        lines.append(f"docker: cleaned {s['docker_cleaned']} leftover testcontainers")
    if s["docker_clean_error"]:
        lines.append(f"docker: clean failed: {_short(s['docker_clean_error'])}")
    if s.get("go_cache"):
        lines.append(_short(f"go cache: {s['go_cache']}"))
    lines += [_short(x) for x in s["build"][:12]]
    if s["incomplete"]:
        # WHY: entries repeat the long import path; the test name alone is what the reader acts on.
        lines.append(_short(_names_line("did not finish", [x.split(": ", 1)[-1] if x.split(": ", 1)[-1].startswith("Test") else x for x in s["incomplete"]], limit=5)))
        if all(x.startswith(FE_UNHANDLED_LABEL) for x in s["incomplete"]):
            lines.append("every test ran, but errors escaped them and can hide a false green; they are not on the list")
        else:
            lines.append("tests after the stopping point never ran; their number is unknown")
        lines += [_short(x) for x in s["reasons"][:4]]
    elif s["reasons"]:
        lines += [_short(x) for x in s["reasons"][:4]]
    if s["verdict"] == "NO-TESTS":
        lines += [_short(x) for x in s["no_tests"][:6]]
    elif s["run_unmatched"]:
        lines.append(_names_line("--run matched nothing:", s["run_unmatched"]))
        if s["expect"] == "red" and s["verdict"] == "RED":
            lines.append("not the expected red: a --run name that matched no test proves no failure; fix the name and run again")
    lines += [_short(x) for x in s["notes"]]
    known = s["known_red"]
    if s["known_red_file"]:
        lines.append(f"known-red: {s['known_red_file']}")
    if known:
        if known["unhandled"]:
            lines.append(f"既存 unhandled: {known['unhandled']}")
        if known["unhandled_absent"]:
            lines.append(_names_line("名單內但這次沒出現", known["unhandled_absent"]))
        if known["new"] or s["fail"]:
            lines.append(_names_line("新增紅", known["new"]))
            lines.append(_names_line("既存紅", known["existing"]))
        if known["absent"]:
            lines.append(_names_line("名單內但這次沒出現", known["absent"]))
        if known["passed"]:
            lines.append(_names_line("名單內且這次通過", known["passed"]))
    failures = [f for f in s["failures"] if not known or f["name"] in known["new"]]
    per_failure = 3 if len(failures) <= 4 else 1 if len(failures) <= 12 else 0
    budget = MAX_STDOUT_LINES - len(lines)
    tail = _failure_lines(failures, per_failure)
    if len(tail) > budget:
        tail = tail[:budget - 1] + [f"... {len(failures)} failures total, see out"]
    return lines + tail


def await_run(args):
    ap = argparse.ArgumentParser(prog="gate.py --await", description="Wait for the gate writing OUT; print its report.")
    ap.add_argument("--await", dest="out", required=True)
    ap.add_argument("--await-max", dest="max_s", type=float, default=_runlock.DEFAULT_MAX_S)
    ns, rest = ap.parse_known_args(args)
    if rest:
        raise ToolError(f"--await takes only --await-max, got: {' '.join(rest)}")
    out = os.path.abspath(ns.out)
    state, info = _runlock.wait(out, ns.max_s)
    if state == "no-run":
        print(f"GATE AWAIT-NO-RUN: no gate.py run started writing {out} within "
              f"{min(_runlock.START_GRACE_S, ns.max_s):g}s; launch it with this exact --out")
        return EXIT_TOOL
    who = _runlock.describe(info)
    if state == "running":
        print(f"GATE AWAIT-RUNNING: still running after {ns.max_s:g}s ({who}); call --await again")
        return _runlock.EXIT_STILL_RUNNING
    summary_path = out + ".summary.json"
    summary = None
    if _runlock.fresh(summary_path, info):
        try:
            summary = json.loads(pathlib.Path(summary_path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            summary = None
    if summary is None:
        print(f"GATE AWAIT-ENDED: the run ({who}) ended without a result at {out} (killed); not a verdict")
        return EXIT_TOOL
    if summary.get("verdict") == "TOOL-ERROR":
        print(f"GATE TOOL-ERROR: {summary.get('error', '')}")
        return EXIT_TOOL
    print("\n".join(render(summary)))
    return summary["exit"]


def main(argv=None):
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, _on_signal)
    args = sys.argv[1:] if argv is None else argv
    try:
        if any(a == "--await" or a.startswith("--await=") for a in args):
            return await_run(args)
        ns = parse_args(args)
        if ns.mode == "clean-docker":
            print("\n".join(clean_docker(ns)))
            return 0
        if ns.out:
            try:
                _runlock.hold(os.path.abspath(ns.out))
            except _runlock.Busy as e:
                raise ToolError(str(e))
        summary = run_gate(args, check_pending=True)
    except ToolError as e:
        print(f"GATE TOOL-ERROR: {e}")
        return EXIT_TOOL
    print("\n".join(render(summary)))
    return summary["exit"]


if __name__ == "__main__":
    sys.exit(main())
