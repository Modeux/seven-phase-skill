# -*- coding: utf-8 -*-
"""Prove tests catch bugs: apply each mutation, run its gate, restore, and report KILLED/SURVIVED/INVALID.

Usage:
  python3 mutate.py --tree T --manifest M.txt --out RUN.out [--only NAME ...] [--jobs N] [--allow-main] [--no-baseline]
  python3 mutate.py --tree T --recover [--force] [--out RUN.out]
  python3 mutate.py --await RUN.out [--await-max SECONDS]

Manifest (or .json: {"test": "...", "mutations": [{"name","desc","test","narrow","files":[{"path","old","new"}]}]}):
  test: fe --project frontend --include projects/frontend/src/app/x.spec.ts     # default for the file
  === M-a what this breaks
  test: go --pkg ./internal/foo                                                 # optional override
  narrow: --run '^TestFoo$' --run '^TestBar$'                                   # optional, see below
  file: backend-golang/internal/foo/foo.go
  <<<<<<< old
  original text (may span lines)
  =======
  replacement
  >>>>>>> new
`test:` is gate.py arguments without --tree/--out/--expect/--label/--help: go test, fe or ai pytest only, since
--build, --vet, ruff and mypy run no tests. A mutation may have several file blocks; paths are relative to the tree.
Use .json when the text contains a bare ======= line. A name may not hold a slash or backslash, start with a dot, end in .narrow
or .confirm, or be baseline-N: it names files in <out>.d/.

Result: RED = KILLED; GREEN or RED-KNOWN = SURVIVED; BUILD-FAIL, NO-TESTS, INCOMPLETE, a tool error, an `old`
that does not occur exactly once, a file edited after planning, a pytest failure naming SyntaxError, IndentationError,
ImportError or ModuleNotFoundError, or a baseline that is not green = INVALID (a mutant that did not compile or load
killed nothing; a test already red cannot prove a kill). Each distinct command, a `test:` or a subset, runs once
unmutated before its first mutant; --no-baseline skips that.

narrow: (one mutation's own line) is the filter alone, written out in full: --run VALUE for go (no `|`: repeat the
flag), --include FILE for fe, pytest paths for ai. It goes on a `test:` with no filter of that kind and may only name
what that `test:` alone collects: fe a .spec.ts file, no glob, under projects/<project>/src/ (Angular's sourceRoot);
ai a directory or a test_*.py / *_test.py file under tests/. No component may be `.`, `..`, hidden, node_modules or a
pytest norecursedirs name, and no path may go through a symlink, since the engines take a named path past the rules
their whole run applies; a run also refuses narrow: when angular.json or the pytest config collects otherwise.
The mutant runs under the subset first, and a kill there stands, except: the first kill per distinct `test:` is
rerun on `test:`, whose result then decides, INVALID included (only a KILLED or SURVIVED counts as checked); a go
kill made only by parents of known-red tests goes to `test:`, which reads a silent parent failure as that subtest's
rollup; and once `test:` has survived a subset kill, later mutants of that `test:` skip the subset. A subset that
survives, runs no test, gets no slot, is refused by gate.py, or is not green unmutated hands the mutant to `test:`;
one that breaks the run otherwise (no build, no load, a hang, an unlisted unhandled error, a file edited, no
journal) is INVALID with no second run, and so is one interrupted before `test:` decided. The subset may still run
differently from `test:` (go --all does not shard it, fe uses another worker count), which the checked rerun covers.
Whenever a mutation has narrow: or a filterless `test:` without one, the second stdout line is
`NARROW tried=N killed=N fell_back=N disagreed=N invalid=N checked=N skipped=N unnarrowed=N fb_survived=N
fb_missed=N fb_unusable=N` (tried = killed + fell_back + disagreed + invalid; skipped and unnarrowed ran `test:`
alone; a --only run prints `NARROW (--only)`), then names the mutations `test:` decided after the subset or disagreed
with. fell_back = fb_survived + fb_missed + fb_unusable. fb_survived: `test:` let the mutant through as well, so only
the whole run could say so; that is a finding, not a cost of the subset. fb_missed: `test:` killed what the subset let
through, so the subset left out the test that catches it. fb_unusable: the subset never judged the mutant (not green
unmutated, no test, no slot, refused), its kill came only from parents of known-red tests, or `test:` was INVALID;
the mutation's `narrow result:` and `result` lines say which, and only the first is a narrow: to rewrite.
gate.py wants a test in every package a command names, so a go narrow: that matches none in one of several --pkg
could never decide; it is a tool error before anything runs, naming the packages.

A kill that only an unfiltered `test:` made (no narrow:, a subset that missed it, or a subset no longer trusted) is
repeated once with just the tests that failed, or as it was when their names do not say how to run them; if none of
them fails again the mutant is INVALID, since a test that failed by chance on a busy machine proves nothing. The
evidence line is `rerun of the killers alone:`.

A frontend kill, by a subset too, in a run where any test hit vitest's own time limit (`Test timed out in 5000ms`) is
repeated the same way, on the same command when that has a filter, and only the tests that fail both times are its
killers. None left: INVALID with `killed only in a run where tests timed out`, which is no verdict; rerun it with --only.

Go overlay mutants run --jobs at a time (default 2); a baseline and the first-kill rerun are still shared and still come
first, so the results are those of a serial run. Mutants written into the tree run one by one, before the overlay ones.
While another process waits for a docker slot this run starts no second docker job, and inside a dockerslot.py wrapper
that holds one slot it runs one at a time.

No slot: a run that gets none keeps trying for 30 minutes (an explicit --max-wait in `test:` is taken as it is). Then
that mutant is INVALID with `not run: no slot in Ns`, and later ones run only if a slot is free by then. A baseline that
got no slot is not a red baseline: the next mutant tries it again.

Go files under a go test use -overlay: the tree is never written, so this works on any tree and alongside other
overlay runs. Everything else is written into the tree, run, and restored, which is refused on the main checkout
without --allow-main. A run holding the tree (shared for overlay-only, exclusive otherwise) makes a conflicting one
a tool error at once; it never waits.

-overlay only changes what the compiler reads. A test that parses or reads .go source at run time (an AST or
source-text guard) still opens the file on disk, so it never sees an overlay mutant. When a test file in the packages
under test reads source that way and either names the mutated file or walks a directory, the run prints
`WARN overlay-blind` naming it: a SURVIVED aimed at one of those guards may be false and a KILLED was not their doing. Prove such a guard on a real-file copy of the tree instead (a private
mkworktree tree: edit the file there, run gate.py, throw the tree away). The warning changes no result and no exit.

If a run is SIGKILLed, the next run and `gate.py` on that tree refuse to start until `--recover` restores the originals
from <out>.journal/ and verifies their sha. --recover will not overwrite a file someone else edited; --force does.
It refuses a journal written for another tree, even with --force. If the journal itself is gone nothing can be
restored: --force only clears the pointer that blocks new runs, and any mutant stays in the tree.

Exit: 0 all KILLED; 1 some SURVIVED; 2 some INVALID, or a tool error, or interrupted, or a restore that failed.
First stdout line: MUTATE KILLED=N SURVIVED=N INVALID=N exit=N out=<path>. --out holds per-mutation evidence;
<out>.d/ the full gate outputs; <out>.summary.json the results.

--await RUN.out waits, in one blocking call, for the run started in the background with that exact --out, then prints
what that run printed and exits with its code. It returns after --await-max seconds (default 270, inside the 5-minute
prompt cache of a subagent) with `MUTATE AWAIT-RUNNING ... N/M mutations done` and exit 124: call it again. A run that
was killed or crashed prints `MUTATE AWAIT-ENDED` (exit 2) and is never read as a result; no run at that --out within
30 s prints `MUTATE AWAIT-NO-RUN` (exit 2). A second run on an --out that a live run is writing is a tool error.
"""
import argparse
import collections
import concurrent.futures
import contextlib
import fcntl
import fnmatch
import hashlib
import heapq
import itertools
import json
import os
import pathlib
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import traceback

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import gate  # noqa: E402
import _runlock  # noqa: E402
from gate import ToolError  # noqa: E402

EXIT_SURVIVED = 1
EXIT_INVALID = 2
MUTABLE_MODES = ("go", "fe", "ai")
# The gate.py argument that picks which tests run, per mode, and how a message names it.
NARROW_FILTER = {"go": ("run", "--run"), "fe": ("include", "--include"), "ai": ("paths", "pytest paths")}
# WHY: pytest's default norecursedirs plus __pycache__; a path named on the command line skips them all.
PYTEST_NORECURSE = ("*.egg", ".*", "_darcs", "build", "CVS", "dist", "node_modules", "venv", "{arch}", "__pycache__")
PYTEST_CONFIG_RE = re.compile(r"^\s*(norecursedirs|python_files|addopts|testpaths)\s*=\s*(.*)$", re.M)
FE_LITERAL_RE = re.compile(r"[A-Za-z0-9_./-]+")
RESERVED_NAME_RE = re.compile(r"baseline-\d+|.*\.(?:narrow|confirm)|\..*|.*[/\\].*")
FORBIDDEN_TEST_FLAGS = ("--tree", "--out", "--expect", "--label")
EVIDENCE_CAP = 256 * 1024
MAX_ROWS = 25
LOCK_NAME = "mutate.lock"
GO_TEST_FUNC_RE = re.compile(r"^func ((?:Test|Example|Fuzz)\w*)\(", re.M)
# WHY fe alone: of 1,787 recorded go kills only two were time limits throughout, and both mutants changed a deadline. Of
# 2,208 frontend ones 8 held a timeout, one of them a synchronous test that took 9 s on a busy machine (12-22).
FE_TIME_LIMIT_RE = re.compile(r"(?:\w*Error: )?(?:Test|Hook) timed out in \d+ms")
LOAD_ERROR_RE = re.compile(r"\b(SyntaxError|IndentationError|ImportError|ModuleNotFoundError)\b")
TEMP_PREFIX = ".mutate-tmp-"
# WHY: macOS Docker Desktop bind mounts can serve new content with the old length right after a host write;
# a mutant truncated that way fails as a syntax error, which would read as INVALID rather than as the real result.
BIND_SETTLE_DEFAULT_S = 3
# WHY 2: every session on the machine shares 3 docker slots. 38 recorded mutants took 34 min one at a time, 16.4 min two
# at a time and 15.7 min three at a time, and three left no slot for anyone else (12-22).
DEFAULT_JOBS = 2
# WHY: as long as gate.py's --all waits. One full run holds every slot for longer than a single run's 300 s, and giving
# up then once voided 18 mutants at a stroke (12-22).
SLOT_PATIENCE_DEFAULT_S = 1800
YIELD_POLL_S = 1.0
# WHY this narrow: a warning that fires on every package gets ignored (cmd/server alone has dozens of tests that
# parse some source file). os.ReadFile counts only with a .go name on the same line; alone it is mostly testdata
# readers. A reader is reported only when it names the mutated file or walks a directory (DISK_WALK_RE).
DISK_SOURCE_RE = re.compile(r'\bparser\.Parse(?:File|Dir)\(|\bpackages\.Load\(|\bos\.ReadFile\([^\n]*\.go"')
DISK_WALK_RE = re.compile(r'\bparser\.ParseDir\(|\bpackages\.Load\(|\bos\.ReadDir\(|\bfilepath\.(?:Glob|Walk|WalkDir)\(')
DISK_SOURCE_SKIP_DIRS = ("testdata", "tmp", "vendor", "node_modules")
MAX_WARN_FILES = 6

Hunk = collections.namedtuple("Hunk", "path old new")
# whole: test: has no filter of its kind, so a narrow: could go on it. filters: the narrow: values alone.
Mutation = collections.namedtuple("Mutation", "name desc test hunks narrow whole filters", defaults=(False, ()))
# refused: gate.py turned the command down before running it, which says nothing about the mutant.
Attempt = collections.namedtuple("Attempt", "result killers reason s ran refused")


class RestoreConflict(Exception):
    pass


def _others_queue_for_docker():
    """True while another process waits for a docker slot."""
    # INVARIANT: dockerslot.acquire keeps <pool>-all.lock open for as long as it waits, and closes it once it holds one
    # slot. If that changes, this reads as "nobody waits" and the second job stops giving way.
    lock = gate.dockerslot.slot_dir() / f"{gate.dockerslot.DEFAULT_POOL}-all.lock"
    try:
        r = subprocess.run(["lsof", "-t", str(lock)], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        # WHY: giving way is a courtesy; without lsof the run still holds at most --jobs slots.
        return False
    return any(pid != str(os.getpid()) for pid in r.stdout.split())


class JobGate:
    """Lets n gate runs go at a time, smallest order first."""

    def __init__(self, n, others_queue=_others_queue_for_docker):
        self.n = n
        self.others_queue = others_queue
        self.cv = threading.Condition()
        self.waiting = []
        self.serial = itertools.count()
        self.running = 0
        self.docker = 0

    @contextlib.contextmanager
    def job(self, order, docker):
        with self.cv:
            me = (order, next(self.serial))
            heapq.heappush(self.waiting, me)
            while not self._may_start(me, docker):
                self.cv.wait(YIELD_POLL_S)
            heapq.heappop(self.waiting)
            self.running += 1
            self.docker += docker
            self.cv.notify_all()
        try:
            yield
        finally:
            with self.cv:
                self.running -= 1
                self.docker -= docker
                self.cv.notify_all()

    def _may_start(self, me, docker):
        if self.running >= self.n or self.waiting[0] != me:
            return False
        # INVARIANT: only a second docker job gives way. The first always starts, or a busy machine would starve the run.
        return not (docker and self.docker and self.others_queue())


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ToolError(message)


def _asks_for_help(arg):
    name = arg.split("=", 1)[0]
    return arg == "-h" or (name.startswith("--") and len(name) > 2 and "--help".startswith(name))


def _check_test(argv, where):
    if not argv or argv[0] not in MUTABLE_MODES:
        raise ToolError(f"{where}: test must start with one of {MUTABLE_MODES}, got: {' '.join(argv)}")
    for a in argv:
        if a.split("=", 1)[0] in FORBIDDEN_TEST_FLAGS:
            raise ToolError(f"{where}: test must not set {a}; mutate.py owns it")
        # WHY: argparse would print usage and exit 0 from inside the parse below, with no MUTATE line at all.
        if _asks_for_help(a):
            raise ToolError(f"{where}: test asks for help instead of running: {a}")
    ns = gate.parse_args(argv + ["--tree", "/unused"])
    if ns.mode == "go" and (ns.build or ns.vet):
        raise ToolError(f"{where}: --build/--vet run no tests, so they cannot kill a mutant")
    if ns.mode == "ai" and ns.kind != "pytest":
        raise ToolError(f"{where}: --kind {ns.kind} runs no tests, so a lint finding would read as a killed mutant")
    return ns


def _parse_text(text):
    default, items, cur, path = None, [], None, None
    lines = text.splitlines()
    i = 0

    def fail(msg):
        raise ToolError(f"manifest line {i + 1}: {msg}")

    while i < len(lines):
        line = lines[i]
        if line.startswith("=== "):
            parts = line[4:].strip().split(None, 1)
            if not parts:
                fail("mutation has no name")
            cur = {"name": parts[0], "desc": parts[1] if len(parts) > 1 else "", "test": None, "narrow": None, "files": []}
            items.append(cur)
            path = None
        elif line.startswith("test:"):
            value = _split(line[5:], f"manifest line {i + 1}")
            if cur is None:
                default = value
            else:
                cur["test"] = value
        elif line.startswith("narrow:"):
            if cur is None:
                fail("narrow: before the first === mutation; it names the tests expected to catch one mutant")
            if cur["narrow"] is not None:
                fail(f"a second narrow: for {cur['name']}; put every filter on one line")
            cur["narrow"] = _split(line[7:], f"manifest line {i + 1}")
        elif line.startswith("file:"):
            if cur is None:
                fail("file: before the first === mutation")
            path = line[5:].strip()
        elif line.strip() == "<<<<<<< old":
            if cur is None or not path:
                fail("old/new block without file:")
            old, new, seen_sep = [], [], False
            i += 1
            while i < len(lines) and lines[i].strip() != ">>>>>>> new":
                if lines[i] == "=======":
                    if seen_sep:
                        fail("second ======= in a block is ambiguous; use the .json form")
                    seen_sep = True
                else:
                    (new if seen_sep else old).append(lines[i])
                i += 1
            if i >= len(lines):
                fail("block never closed with >>>>>>> new")
            if not seen_sep:
                fail("block has no ======= separator")
            cur["files"].append({"path": path, "old": "\n".join(old), "new": "\n".join(new)})
        elif line.strip() and not line.lstrip().startswith("#"):
            fail(f"unexpected text: {line[:80]}")
        i += 1
    return default, items


def _split(value, where):
    """A manifest command as argv: a string is shell-split, a list of strings is taken as it is."""
    if isinstance(value, list) and all(isinstance(x, str) for x in value):
        return value
    if not isinstance(value, str):
        raise ToolError(f"{where}: expected a string or a list of strings, got {type(value).__name__}")
    try:
        return shlex.split(value)
    except ValueError as e:
        # INVARIANT: only a ToolError reaches the summary, so an awaiter would otherwise read a crash.
        raise ToolError(f"{where}: {e}")


def _parse_json(text):
    try:
        data = json.loads(text)
    except ValueError as e:
        raise ToolError(f"bad manifest JSON: {e}")
    # INVARIANT: every shape error is a ToolError, since only that reaches the summary an awaiter reads.
    if not isinstance(data, dict) or not isinstance(data.get("mutations"), list):
        raise ToolError('bad manifest JSON: want an object with a "mutations" list')
    for item in data["mutations"]:
        if not isinstance(item, dict):
            raise ToolError(f"bad manifest JSON: a mutation is {type(item).__name__}, not an object")
        files = item.get("files", [])
        if not isinstance(files, list) or not all(
                isinstance(f, dict) and all(isinstance(f.get(k), str) for k in ("path", "old", "new")) for f in files):
            raise ToolError(f"bad manifest JSON: {item.get('name')}: each file block needs string path, old and new")
    return data.get("test"), data["mutations"]


def _check_name(name, seen):
    if not isinstance(name, str) or not name or name in seen:
        raise ToolError(f"mutation name missing or duplicated: {name}")
    # INVARIANT: a name is a file name in <out>.d/ (<name>.out, <name>.narrow.out, baseline-<n>.out, overlay/<name>/),
    # so it must not climb out of it or land on another run's output.
    if RESERVED_NAME_RE.fullmatch(name):
        raise ToolError(f"mutation name {name}: no / or \\, no leading dot, no .narrow ending, not baseline-N; "
                        "it names the gate output files")


def load_manifest(path):
    """Parse a manifest into Mutations, validating everything that can be checked without the tree."""
    try:
        text = pathlib.Path(path).read_text(encoding="utf-8")
    except OSError as e:
        raise ToolError(f"cannot read manifest: {e}")
    default, items = _parse_json(text) if str(path).endswith(".json") else _parse_text(text)
    if default is not None:
        default = _split(default, "manifest test:")
    if not items:
        raise ToolError(f"manifest {path} has no mutations")
    out, names = [], set()
    for item in items:
        name = item.get("name")
        _check_name(name, names)
        names.add(name)
        # WHY None only: an empty test: or one of the wrong type is a mistake, not a request for the default.
        test = default if item.get("test") is None else _split(item["test"], f"{name} test:")
        if not test:
            raise ToolError(f"{name}: no test: line and no default")
        ns = _check_test(test, name)
        narrow, filters = None, ()
        if item.get("narrow") is not None:
            narrow, filters = _narrow_argv(test, _split(item["narrow"], f"{name} narrow:"), name)
        files = item.get("files") or []
        if not files:
            raise ToolError(f"{name}: no file blocks")
        hunks = [Hunk(f["path"], f["old"], f["new"]) for f in files]
        whole = not getattr(ns, NARROW_FILTER[ns.mode][0])
        out.append(Mutation(name, item.get("desc", ""), test, hunks, narrow, whole, filters))
    return out


def _narrow_argv(test, extra, where):
    """(test: plus the narrow: filter, the filter values); refused unless the filter is all it adds, to a test: that
    has none."""
    key, flag = NARROW_FILTER[test[0]]
    values = _narrow_values(test[0], flag, extra, where)
    base = vars(_check_test(test, where))
    # INVARIANT: a kill under narrow: stands only because every test it runs, test: runs too. A second --run or
    # --include is a union with test:'s own, so it could run tests test: never does.
    if base[key]:
        raise ToolError(f"{where}: narrow: needs a test: without {flag}; this test: already picks its tests, so a "
                        "narrow: could run tests it does not")
    argv = list(test) + list(extra)
    full = vars(_check_test(argv, f"{where} narrow:"))
    changed = sorted(k for k in base if k != key and base[k] != full[k])
    if changed:
        raise ToolError(f"{where}: narrow: may only add {flag}; it also changes {', '.join(changed)}")
    stray = [v for v in values if not _run_by_whole(full, v)]
    if stray:
        raise ToolError(f"{where}: narrow: {', '.join(stray)} is not something test: alone runs; {NARROW_SCOPE[test[0]]}")
    return argv, tuple(values)


def _narrow_values(mode, flag, extra, where):
    """The narrow: values, read token by token: gate.py's parser alone would also take a stray flag."""
    values, i = [], 0
    while i < len(extra):
        tok = extra[i]
        if mode == "ai" and not tok.startswith("-"):
            values.append(tok)
            i += 1
        elif mode != "ai" and tok == flag and i + 1 < len(extra):
            values.append(extra[i + 1])
            i += 2
        elif mode != "ai" and tok.startswith(flag + "="):
            values.append(tok[len(flag) + 1:])
            i += 1
        else:
            raise ToolError(f"{where}: narrow: takes only {flag if mode != 'ai' else 'pytest paths'}, written out in "
                            f"full with a value; got {tok}")
    if not values:
        raise ToolError(f"{where}: narrow: adds no {flag}")
    for v in values:
        if not v.strip():
            raise ToolError(f"{where}: narrow: an empty {flag} picks every test, so it is no subset")
        # WHY refused though gate.py splits a plain `A|B`: the checks here read one value as one name, and a pattern
        # gate.py refuses would only be found at run time, quietly handing the mutant to test:.
        if mode == "go" and "|" in v:
            raise ToolError(f"{where}: narrow: --run {v}: `|` is not allowed; repeat the flag instead: --run A --run B")
    return values


# WHY: what a test: with no filter collects, mirrored because a named path skips those rules. fe: angular.json sets
# no include, so Angular globs **/*.spec.ts under the project's sourceRoot ignoring node_modules (and dot paths),
# but joins a literal path to sourceRoot as written: `src/../x.spec.ts` lands outside. ai: pytest walks testpaths
# ["tests"], skips norecursedirs and keeps test_*.py / *_test.py, but takes a path it is given past every one of
# those rules. _check_narrow_scope confirms at run time that the configs still say so.
NARROW_SCOPE = {"fe": "an --include must be a .spec.ts file, written out (no glob), under projects/<project>/src/",
                "ai": "a path must be under tests/, name a directory or a test_*.py / *_test.py file, and pass no "
                      "directory pytest skips (build, dist, venv, node_modules, *.egg, hidden ones)"}


def _run_by_whole(ns, raw):
    if ns["mode"] == "go":
        return True
    prefix = "angular-workspace/" if ns["mode"] == "fe" else "ai-service/"
    path = raw.partition("::")[0] if ns["mode"] == "ai" else raw
    path = path[len(prefix):] if path.startswith(prefix) else path
    parts = path.rstrip("/").split("/")
    # INVARIANT: judged on the text as written, never normalized: the engine resolves `..` itself, after its rules.
    if os.path.isabs(path) or any(p in ("", ".", "..") for p in parts):
        return False
    if ns["mode"] == "fe":
        return (FE_LITERAL_RE.fullmatch(path) is not None and len(parts) > 3
                and parts[:3] == ["projects", ns["project"], "src"] and path.endswith(".spec.ts")
                and not any(p.startswith(".") or p == "node_modules" for p in parts))
    if parts[0] != "tests" or any(fnmatch.fnmatch(p, pat) for p in parts[1:] for pat in PYTEST_NORECURSE):
        return False
    name = parts[-1]
    return not name.endswith(".py") or fnmatch.fnmatch(name, "test_*.py") or fnmatch.fnmatch(name, "*_test.py")


def _go_packages_unmatched(root, m):
    """The packages a go test: names in which no test matches narrow:, when it names more than one."""
    backend = os.path.join(root, "backend-golang")
    pkgs = [gate._norm_pkg(backend, root, p) for p in gate.parse_args(list(m.test) + ["--tree", root]).pkg]
    # WHY: gate.py asks nothing of a wildcard, and a lone package that runs no test already falls back by itself.
    pkgs = [p for p in pkgs if not p.endswith("...")]
    if len(pkgs) < 2:
        return []
    try:
        patterns = [re.compile(v.split("/", 1)[0]) for v in m.filters]
    except re.error:
        # WHY: Go's RE2 accepts syntax Python rejects; the subset's unmutated run decides then.
        return []
    out = []
    for pkg in pkgs:
        names = set()
        for f in pathlib.Path(backend, pkg).glob("*_test.go"):
            # Build tags are not read: a test behind one counts as present, so a doubt never refuses a manifest.
            names.update(GO_TEST_FUNC_RE.findall(f.read_text(encoding="utf-8", errors="replace")))
        if not any(p.search(n) for p in patterns for n in names):
            out.append(pkg)
    return out


def _check_narrow_scope(root, mutations):
    """Refuse a narrow: that could never decide, a path the tree would resolve past test:'s rules, or a config that
    collects otherwise."""
    configs = {}
    for m in mutations:
        mode = m.test[0]
        if not m.narrow:
            continue
        if mode == "go":
            # WHY an error, not a fall-back: 41 of 103 review-stage fall-backs on record were this. The subset is
            # NO-TESTS before any mutation, so every such mutant ran the whole test: and only the report said so.
            unmatched = _go_packages_unmatched(root, m)
            if unmatched:
                raise ToolError(
                    f"{m.name} narrow: {' '.join(m.filters)} matches no test in {', '.join(unmatched)}, and gate.py wants "
                    "one in every package test: names, so this subset could never decide. Give the mutation its own "
                    "`test:` line, the same command with only the --pkg that hold those tests (a survivor there still "
                    "has to be run under the full command before it is reported as a gap), or drop its narrow:")
            continue
        base = "angular-workspace" if mode == "fe" else "ai-service"
        for raw in m.filters:
            rel = raw.partition("::")[0] if mode == "ai" else raw
            rel = rel[len(base) + 1:] if rel.startswith(base + "/") else rel
            full = os.path.join(root, base, rel.rstrip("/"))
            if not os.path.exists(full):
                raise ToolError(f"{m.name} narrow: {raw}: no such path under {os.path.join(root, base)}")
            if os.path.realpath(full) != full:
                raise ToolError(f"{m.name} narrow: {raw} goes through a symlink, which the whole run need not follow; "
                                "name the real path")
        project = gate.parse_args(list(m.test) + ["--tree", root]).project if mode == "fe" else None
        if (mode, project) not in configs:
            configs[mode, project] = _fe_collect_problem(root, project) if mode == "fe" else _pytest_collect_problem(root)
        if configs[mode, project]:
            raise ToolError(f"{m.name} narrow: {configs[mode, project]}; drop the narrow: lines of this manifest")


def _fe_collect_problem(root, project):
    path = os.path.join(root, "angular-workspace", "angular.json")
    try:
        doc = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        # WHY: no workspace file means no ng test at all, and the gate run reports that itself.
        return None
    except (OSError, ValueError) as e:
        return f"cannot read {path}: {e}"
    proj = (doc.get("projects") or {}).get(project) or {}
    if proj.get("sourceRoot") != f"projects/{project}/src":
        return f"angular.json gives {project} the sourceRoot {proj.get('sourceRoot')!r}, not projects/{project}/src"
    target = (proj.get("architect") or {}).get("test") or {}
    for conf in [target.get("options") or {}] + list((target.get("configurations") or {}).values()):
        hit = [k for k in ("include", "exclude") if k in conf]
        if hit:
            return f"angular.json sets the {project} test {' and '.join(hit)}, so test: is not every **/*.spec.ts"
    return None


def _pytest_collect_problem(root):
    ai = os.path.join(root, "ai-service")
    for name in ("pytest.ini", ".pytest.ini"):
        if os.path.exists(os.path.join(ai, name)):
            return f"ai-service/{name} takes over the pytest config"
    try:
        text = pathlib.Path(ai, "pyproject.toml").read_text(encoding="utf-8")
    except OSError:
        text = ""
    for section in re.findall(r"^\[tool\.pytest(?:\.ini_options)?\]\s*$(.*?)(?=^\[|\Z)", text, re.M | re.S):
        for key, value in PYTEST_CONFIG_RE.findall(section):
            if key != "testpaths" or value.strip() != '["tests"]':
                return f"pyproject.toml sets pytest {key} = {value.strip()}"
    for base, dirs, names in os.walk(ai):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in ("node_modules", "__pycache__")]
        if "conftest.py" in names:
            body = pathlib.Path(base, "conftest.py").read_text(encoding="utf-8", errors="replace")
            if "collect_ignore" in body or "pytest_ignore_collect" in body:
                return f"{os.path.relpath(os.path.join(base, 'conftest.py'), root)} changes what pytest collects"
    return None


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _sha_file(path):
    try:
        return _sha(pathlib.Path(path).read_bytes())
    except OSError:
        return None


def _atomic_write(path, data, mode=None):
    path = pathlib.Path(path)
    fd, tmp = tempfile.mkstemp(prefix=TEMP_PREFIX, dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode if mode is not None else 0o644)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


class Tree:
    def __init__(self, path):
        self.root = os.path.realpath(path)
        if not os.path.isdir(self.root):
            raise ToolError(f"--tree: no such directory: {path}")
        r = subprocess.run(["git", "-C", self.root, "rev-parse", "--show-toplevel", "--git-dir", "--git-common-dir"],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise ToolError(f"--tree {path} is not a git tree: {r.stderr.strip()}")
        top, git_dir, common = r.stdout.splitlines()
        if os.path.realpath(top) != self.root:
            raise ToolError(f"--tree {path} is not the top of its git tree ({top})")
        self.git_dir = os.path.realpath(os.path.join(self.root, git_dir))
        self.common_dir = os.path.realpath(os.path.join(self.root, common))
        self.is_main = self.git_dir == self.common_dir
        self.pointer = gate.mutate_pointer(self.root)
        self.lock_path = pathlib.Path(self.git_dir, LOCK_NAME)
        self.lock_fd = None

    def rel(self, p):
        rel = os.path.relpath(os.path.realpath(os.path.join(self.root, p)), self.root)
        if rel == ".." or rel.startswith(".." + os.sep):
            raise ToolError(f"file is outside the tree: {p}")
        return rel

    def lock(self, shared=False):
        """Take the per-worktree lock without waiting; a crashed holder releases it by dying."""
        # INVARIANT: overlay runs read the whole tree, so one sharing a tree with an in-tree run can be killed by that
        # run's mutant and report a kill it did not cause. Shared lets overlay runs coexist; exclusive excludes both.
        try:
            self.lock_fd = os.open(self.lock_path, os.O_RDWR | os.O_CREAT, 0o644)
        except OSError as e:
            raise ToolError(f"cannot open {self.lock_path}: {e}")
        try:
            fcntl.flock(self.lock_fd, (fcntl.LOCK_SH if shared else fcntl.LOCK_EX) | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(self.lock_fd)
            self.lock_fd = None
            raise ToolError(f"another mutate.py is running on {self.root} in a way that conflicts with this run; wait for it to finish")

    def active_journal(self, out=None):
        """The leftover journal, if any. The pointer finds it even when this run names a different --out."""
        pending = gate.pending_mutation(self.root)
        if pending is not None:
            return pending
        if out is not None:
            own = pathlib.Path(str(out) + ".journal")
            if own.exists():
                return own
        return None


def _write_journal(tree, journal, entries):
    # INVARIANT: originals, journal and pointer are durable before the first tree write, so a SIGKILL at
    # any later instruction leaves --recover everything it needs. Reordering this loses the original.
    files = journal / "files"
    files.mkdir(parents=True, exist_ok=True)
    rows = []
    for i, e in enumerate(entries):
        backup = f"files/{i}"
        _atomic_write(journal / backup, e["orig"])
        rows.append({"path": e["rel"], "sha_orig": _sha(e["orig"]), "sha_mut": _sha(e["mut"]), "backup": backup, "mode": e["mode"]})
    doc = {"tree": tree.root, "pid": os.getpid(), "started": time.strftime("%Y-%m-%d %H:%M:%S"), "entries": rows}
    _atomic_write(journal / "journal.json", json.dumps(doc, ensure_ascii=False, indent=1).encode("utf-8"))
    _atomic_write(tree.pointer, str(journal).encode("utf-8"))


def _restore(tree, journal, force=False):
    """Restore from the journal and verify; returns (restored, already clean). Raises RestoreConflict."""
    doc = json.loads((journal / "journal.json").read_text(encoding="utf-8"))
    restored, clean, conflicts = 0, 0, []
    for e in doc["entries"]:
        path = pathlib.Path(tree.root, e["path"])
        current = _sha_file(path)
        if current == e["sha_orig"]:
            clean += 1
            continue
        if current != e["sha_mut"] and not force:
            conflicts.append(e["path"])
            continue
        _atomic_write(path, (journal / e["backup"]).read_bytes(), e["mode"])
        if _sha_file(path) != e["sha_orig"]:
            raise RestoreConflict(f"restore of {e['path']} did not verify")
        restored += 1
    if conflicts:
        raise RestoreConflict("edited by someone else since the mutation, not overwritten: " + ", ".join(conflicts))
    # WHY: a kill between mkstemp and os.replace strands the temp file next to its target, in the tree.
    for parent in {pathlib.Path(tree.root, e["path"]).parent for e in doc["entries"]}:
        for stray in parent.glob(TEMP_PREFIX + "*"):
            stray.unlink()
    shutil.rmtree(journal)
    if tree.pointer.exists():
        tree.pointer.unlink()
    return restored, clean


def _load_journal(journal):
    """The journal document, or None when it is missing or unreadable and so cannot drive a restore."""
    try:
        doc = json.loads((journal / "journal.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) and isinstance(doc.get("entries"), list) else None


def _lost_journal_text(tree, journal):
    return (f"原檔備份不見了（{journal}），樹可能還是突變，自己用 `git -C {tree.root} status` 查；"
            f"查完用 `python3 mutate.py --tree {tree.root} --recover --force` 解開：不會還原任何檔案、會刪掉殘留的 journal，突變若還在就留在樹上")


def _clear_lost_journal(tree, journal, force):
    if not force:
        raise ToolError(_lost_journal_text(tree, journal))
    if tree.pointer.exists():
        tree.pointer.unlink()
    if journal.exists():
        shutil.rmtree(journal)
    print(f"MUTATE RECOVER CLEARED nothing restored, the backup is gone: {journal}. "
          f"The tree may still hold a mutant; check it with `git -C {tree.root} status`")
    return 0


def recover(args):
    tree = Tree(args.tree)
    tree.lock()
    journal = tree.active_journal(args.out)
    if journal is None:
        raise ToolError(f"nothing to recover in {tree.root}: no mutate journal")
    doc = _load_journal(journal)
    if doc is None:
        return _clear_lost_journal(tree, journal, args.force)
    owner = doc.get("tree")
    # INVARIANT: checked before any restore and regardless of --force. This tree's files match another tree's
    # originals, so the journal would be deleted as "already clean" while its own tree stays mutated with no backup.
    if not owner or os.path.realpath(owner) != tree.root:
        raise ToolError(f"{journal} belongs to {owner}, not {tree.root}; run --recover with --tree {owner}")
    try:
        restored, clean = _restore(tree, journal, force=args.force)
    except RestoreConflict as e:
        print(f"MUTATE RECOVER FAILED: {e}\noriginals are in {journal}/files; pass --recover --force to overwrite with them")
        return EXIT_INVALID
    except OSError as e:
        left = [x["path"] for x in doc["entries"] if _sha_file(os.path.join(tree.root, x["path"])) != x["sha_orig"]]
        print(f"MUTATE RECOVER FAILED: {e}\nnot restored: {', '.join(left) or 'none, but the journal was not removed'}\noriginals are in {journal}/files")
        return EXIT_INVALID
    print(f"MUTATE RECOVER OK restored={restored} already_clean={clean} journal removed: {journal}")
    return 0


def _plan_contents(tree, m):
    """Return ([{rel, orig, mut, mode}], None), or (None, reason) when the mutation is INVALID."""
    by_path, order = {}, []
    for h in m.hunks:
        rel = tree.rel(h.path)
        if rel not in by_path:
            path = pathlib.Path(tree.root, rel)
            try:
                data = path.read_bytes()
            except OSError as e:
                return None, f"cannot read {rel}: {e.strerror}"
            by_path[rel] = {"rel": rel, "orig": data, "mut": data, "mode": path.stat().st_mode & 0o7777}
            order.append(rel)
        if not h.old:
            return None, f"{rel}: empty old text"
        if h.old == h.new:
            return None, f"{rel}: old and new are identical"
        old = h.old.encode("utf-8")
        count = by_path[rel]["mut"].count(old)
        if count != 1:
            return None, f"{rel}: old text found {count} times, need exactly 1"
        by_path[rel]["mut"] = by_path[rel]["mut"].replace(old, h.new.encode("utf-8"))
    return [by_path[r] for r in order], None


def _split_overlay_arg(test):
    rest, overlay, i = [], None, 0
    while i < len(test):
        if test[i] == "--overlay" and i + 1 < len(test):
            overlay = test[i + 1]
            i += 2
        elif test[i].startswith("--overlay="):
            overlay = test[i].split("=", 1)[1]
            i += 1
        else:
            rest.append(test[i])
            i += 1
    return rest, overlay


def _use_overlay(m):
    return m.test[0] == "go" and all(h.path.endswith(".go") for h in m.hunks)


def _scan_disk_readers(directory, deep):
    """(path, text) of the test files under directory that parse or read .go source from disk at run time."""
    if not os.path.isdir(directory):
        return []
    hits = []
    walker = os.walk(directory) if deep else [(directory, [], os.listdir(directory))]
    for base, subdirs, names in walker:
        subdirs[:] = [d for d in subdirs if d not in DISK_SOURCE_SKIP_DIRS and not d.startswith(".")]
        for name in names:
            if not name.endswith("_test.go"):
                continue
            path = os.path.join(base, name)
            try:
                text = pathlib.Path(path).read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if DISK_SOURCE_RE.search(text):
                hits.append((path, text))
    return hits


def _reads_mutated_file(text, basenames):
    if DISK_WALK_RE.search(text):
        return True
    return any(re.search(r'["/`]' + re.escape(b) + r'["`]', text) for b in basenames)


def _pkg_args(test):
    for i, a in enumerate(test):
        if a == "--pkg" and i + 1 < len(test):
            yield test[i + 1]
        elif a.startswith("--pkg="):
            yield a.split("=", 1)[1]


def _overlay_blind_text(readers):
    shown = ", ".join(readers[:MAX_WARN_FILES])
    if len(readers) > MAX_WARN_FILES:
        shown += f" (+{len(readers) - MAX_WARN_FILES})"
    return (f"overlay-blind: {len(readers)} test file(s) in the packages under test read the mutated .go source from disk "
            f"(they name the file or walk a directory): {shown}. -overlay leaves the disk file unchanged, so those guards "
            "never saw this mutant: a SURVIVED aimed at one of them may be false, and a KILLED was not their doing. "
            "Prove such a guard on a real-file copy of the tree.")


def _no_slot(s):
    return f"not run: no slot in {s['slotless_s']}s ({(s['reasons'] or ['gave up waiting'])[0]})"


def _pytest_load_error(s):
    """The line showing a pytest failure was the mutant failing to load, or None."""
    if s["mode"] != "ai":
        return None
    # WHY: pytest cuts the summary message to the terminal width, so the traceback's E lines have to be read too.
    lines = [x for f in s["failures"] for x in f["lines"]]
    lines += [x for x in pathlib.Path(s["out"]).read_text(encoding="utf-8", errors="replace").splitlines() if x.startswith("E ")]
    # WHY: tests import lazily (function-local imports, conftest), so a mutant that cannot parse fails inside a test
    # instead of at collection, and would otherwise count as killed by a test that never reached the code.
    return next((gate._short(x) for x in lines if LOAD_ERROR_RE.search(x)), None)


def _new_failures(s):
    new = (s.get("known_red") or {}).get("new")
    return [f for f in s["failures"] if new is None or f["name"] in new]


def _timed_out(s):
    """The tests that newly failed in gate summary s by running into vitest's time limit."""
    if s["mode"] != "fe":
        return []
    return [f["name"] for f in _new_failures(s) if f["lines"] and FE_TIME_LIMIT_RE.match(f["lines"][0])]


def _killers_alone(test, s):
    """`test`, which has no filter, cut down to the tests that newly failed in gate summary s; None when their names do
    not say how to run them."""
    failures = _new_failures(s)
    names = [f["name"] for f in failures]
    if not names:
        return None
    if test[0] == "fe":
        specs = sorted({n.split(" > ", 1)[0] for n in names})
        return list(test) + [a for x in specs for a in ("--include", x)] if all(x.endswith(".spec.ts") for x in specs) else None
    if test[0] == "ai":
        return list(test) + sorted({n.split("[", 1)[0] for n in names}) if all("::" in n for n in names) else None
    module = gate._go_module(os.path.join(s["tree"], "backend-golang"))
    pkgs = sorted({gate._package_key(f["pkg"], module) for f in failures})
    keep, i = [], 0
    while i < len(test):
        if test[i] == "--pkg":
            i += 1
        elif test[i] == "--all":
            keep.append("--integ")
        elif test[i] != "--no-shard" and not test[i].startswith("--pkg="):
            keep.append(test[i])
        i += 1
    return (keep + [a for p in pkgs for a in ("--pkg", p)]
            + [a for n in sorted({n.split("/", 1)[0] for n in names}) for a in ("--run", f"^{n}$")])


class Runner:
    def __init__(self, args, tree, out, jobs=1):
        self.args = args
        self.tree = tree
        self.out = out
        self.evidence = pathlib.Path(str(out) + ".d")
        self.baselines = {}
        self.checked = set()
        self.distrust = set()
        self.known_red = {}
        self.disk_reader_cache = {}
        self.stop = None
        self.fatal = None
        self.jobs = JobGate(jobs)
        self.mu = threading.Lock()
        self.locks = {}
        self.baseline_names = itertools.count()
        self.slotless = {}

    def lock_for(self, kind, test):
        with self.mu:
            return self.locks.setdefault((kind, tuple(test)), threading.Lock())

    def run_test(self, test, out_name):
        self.evidence.mkdir(parents=True, exist_ok=True)
        argv = list(test) + ["--tree", self.tree.root, "--out", str(self.evidence / f"{out_name}.out")]
        ns = gate.parse_args(argv)
        # INVARIANT: one docker slot per run. JobGate counts what this process starts by that; a run that borrowed
        # more would take the slot of the mutant beside it. Added here, not to `test`, which keys the baselines.
        if ns.mode == "go" and not ns.all and not ns.no_shard:
            argv.append("--no-shard")
            ns = gate.parse_args(argv)
        docker = gate._docker_tests(ns) or ns.mode == "ai"
        filtered = bool(getattr(ns, NARROW_FILTER[ns.mode][0]))
        # WHY this order: a baseline holds other mutants back, and a subset finds out early who needs a whole run.
        order = (docker, 0 if out_name.startswith("baseline-") else 1 if filtered else 2)
        with self.jobs.job(order, docker):
            return self.run_with_patience(ns, argv)

    def run_with_patience(self, ns, argv):
        """gate.run_gate, trying again for a slot until this run has had none for SLOT_PATIENCE seconds on end."""
        plan = gate.slot_plan(ns)
        pool, slots = plan[:2] if plan else (gate.dockerslot.DEFAULT_POOL,
                                             int(os.environ.get("DOCKERSLOT_SLOTS") or gate.dockerslot.DEFAULT_SLOTS))
        patience = float(os.environ.get("MUTATE_SLOT_PATIENCE_S", SLOT_PATIENCE_DEFAULT_S))
        began = time.monotonic()
        while True:
            since, last = self.slotless.get(pool, (None, None))
            # WHY: without this every later mutant would wait a full turn of its own on a machine that has no slot.
            if since is not None and time.monotonic() - since >= patience:
                d = gate.dockerslot.slot_dir()
                if len(gate.dockerslot.holders(d, pool, slots)) >= slots:
                    return last
            s = gate.run_gate(argv)
            if s["verdict"] != "SLOT-TIMEOUT":
                self.slotless.pop(pool, None)
                return s
            since = since if since is not None else began
            s = {**s, "slotless_s": round(time.monotonic() - since)}
            self.slotless[pool] = (since, s)
            if self.stop or getattr(ns, "max_wait", None) or time.monotonic() - since >= patience:
                return s

    def baseline(self, test):
        key = tuple(test)
        with self.lock_for("baseline", test):
            if key in self.baselines:
                return self.baselines[key]
            try:
                s = self.run_test(test, f"baseline-{next(self.baseline_names)}")
            except ToolError as e:
                self.baselines[key] = (False, f"baseline tool error: {e}")
                return self.baselines[key]
            if s["verdict"] == "SLOT-TIMEOUT":
                # INVARIANT: never cached. It says nothing about the tests, and a cached one voids every later mutant.
                return False, _no_slot(s)
            ok = s["verdict"] in ("GREEN", "RED-KNOWN")
            self.baselines[key] = (ok, f"baseline {s['verdict']} before any mutation: {s['out']}")
            return self.baselines[key]

    def result_from(self, s):
        verdict = s["verdict"]
        if verdict == "RED":
            load_error = _pytest_load_error(s)
            if load_error:
                return "INVALID", [], f"gate RED, but the mutant did not load: {load_error}"
            # WHY only without a baseline: a green one has already matched every --run, so a name that goes missing
            # under the mutant is a subtest its failing parent never reached. Without one it may be a misspelling.
            if s.get("run_unmatched") and self.args.no_baseline:
                return "INVALID", [], f"gate RED, but --run {s['run_unmatched'][0]} matched no test"
            return "KILLED", s["failed"], ""
        if verdict in ("GREEN", "RED-KNOWN"):
            return "SURVIVED", [], f"gate {verdict}"
        if verdict == "SLOT-TIMEOUT":
            return "INVALID", [], _no_slot(s)
        build = [x for x in s["build"] if not x.startswith("#")]
        detail = (build + s["incomplete"] + s["no_tests"] + [""])[0]
        return "INVALID", [], f"gate {verdict}: {detail}"

    def overlay_run(self, entries, test, out_name):
        """(result, killers, reason, gate summary or None, refused); refused: gate.py turned the command down."""
        test, extra = _split_overlay_arg(test)
        replace = {}
        if extra:
            try:
                replace = json.loads(pathlib.Path(extra).read_text(encoding="utf-8"))["Replace"]
            except (OSError, ValueError, KeyError) as e:
                return "INVALID", [], f"cannot read test overlay {extra}: {e}", None, False
        work = self.evidence / "overlay" / out_name
        work.mkdir(parents=True, exist_ok=True)
        for i, e in enumerate(entries):
            key = os.path.join(self.tree.root, e["rel"])
            if key in replace:
                return "INVALID", [], f"test overlay already replaces {e['rel']}", None, False
            copy = work / f"{i}-{os.path.basename(e['rel'])}"
            copy.write_bytes(e["mut"])
            replace[key] = str(copy)
        overlay = work / "overlay.json"
        overlay.write_text(json.dumps({"Replace": replace}, ensure_ascii=False), encoding="utf-8")
        try:
            s = self.run_test(test + ["--overlay", str(overlay)], out_name)
        except ToolError as err:
            return "INVALID", [], f"tool error: {err}", None, True
        result, killers, reason = self.result_from(s)
        changed = self.changed_since_plan(entries)
        if changed:
            return "INVALID", [], "file changed during the run, result unusable: " + ", ".join(changed), s, False
        return result, killers, reason, s, False

    def disk_readers(self, m, entries):
        """Tree-relative test files, in the packages this mutation's gate runs, that read the mutated source from disk."""
        root = self.tree.root
        backend = os.path.join(root, "backend-golang")
        # WHY both: a guard usually sits beside the file it parses, but the gate may run another package whose guard
        # walks this one.
        dirs = {(os.path.dirname(os.path.join(root, e["rel"])), False) for e in entries}
        for pkg in _pkg_args(_split_overlay_arg(m.test)[0]):
            try:
                norm = gate._norm_pkg(backend, root, pkg)
            except ToolError:
                continue
            deep = norm.endswith("...")
            dirs.add((os.path.normpath(os.path.join(backend, norm[:-3] if deep else norm)), deep))
        basenames = {os.path.basename(e["rel"]) for e in entries}
        found = set()
        for key in dirs:
            if key not in self.disk_reader_cache:
                self.disk_reader_cache[key] = _scan_disk_readers(*key)
            found.update(p for p, text in self.disk_reader_cache[key] if _reads_mutated_file(text, basenames))
        return sorted(os.path.relpath(p, root) for p in found)

    def changed_since_plan(self, entries):
        return [e["rel"] for e in entries if _sha_file(os.path.join(self.tree.root, e["rel"])) != _sha(e["orig"])]

    def in_tree_run(self, entries, test, out_name):
        # INVARIANT: the baseline ran since planning. Writing now would test stale content, and the restore would put
        # that stale content back over whatever the other writer did.
        moved = self.changed_since_plan(entries)
        if moved:
            return "INVALID", [], "changed after planning; nothing written, the edit is kept: " + ", ".join(moved), None, False
        journal = pathlib.Path(str(self.out) + ".journal")
        try:
            _write_journal(self.tree, journal, entries)
        except OSError as err:
            # WHY: the pointer is written last, so a failure here means the tree was never touched.
            shutil.rmtree(journal, ignore_errors=True)
            return "INVALID", [], f"{err}: could not write the journal", None, False
        s, outcome, refused = None, None, False
        try:
            for e in entries:
                _atomic_write(os.path.join(self.tree.root, e["rel"]), e["mut"], e["mode"])
            if test[0] == "ai":
                os.sync()
                time.sleep(float(os.environ.get("MUTATE_BIND_SETTLE_S", BIND_SETTLE_DEFAULT_S)))
            try:
                s = self.run_test(test, out_name)
                outcome = self.result_from(s)
            except ToolError as err:
                outcome, refused = ("INVALID", [], f"tool error: {err}"), True
        except OSError as err:
            outcome = ("INVALID", [], f"{err}: could not apply or evaluate the mutant")
        finally:
            # INVARIANT: every path out of a mutated tree goes through here. Handlers only set a flag
            # (see _on_signal), so no signal can raise between the write above and this restore.
            try:
                _restore(self.tree, journal)
            except RestoreConflict as err:
                self.fatal = f"{err}; originals in {journal}/files, use --recover --force after checking"
                outcome, refused = ("INVALID", [], str(err)), False
            except (OSError, ValueError, KeyError) as err:
                left = ", ".join(self.changed_since_plan(entries)) or "none, but the journal was not removed"
                self.fatal = f"{err}; not restored: {left}; originals in {journal}/files, fix the cause and run --recover"
                outcome, refused = ("INVALID", [], self.fatal), False
        return outcome + (s, refused)

    def attempt(self, m, entries, test, out_name):
        """One mutant under one test command, as an Attempt.

        ran is False when a stop came first or the command was not green unmutated: the mutant was never applied."""
        if self.stop or self.fatal:
            return Attempt("INVALID", [], f"not run: {self.stop or 'earlier restore failed'}", None, False, False)
        if not self.args.no_baseline:
            ok, why = self.baseline(test)
            if not ok:
                return Attempt("INVALID", [], why, None, False, False)
        if self.stop:
            return Attempt("INVALID", [], f"not run: {self.stop}", None, False, False)
        run = self.overlay_run if _use_overlay(m) else self.in_tree_run
        result, killers, reason, s, refused = run(entries, test, out_name)
        return Attempt(result, killers, reason, s, True, refused)

    def masked_kill(self, test, killers):
        """Why a go subset kill cannot stand for test:, or None: every killer is a parent of a known-red test."""
        if test[0] != "go" or not killers:
            return None
        key = tuple(test)
        if key not in self.known_red:
            path, _ = gate._tree_known_red(gate.parse_args(list(test) + ["--tree", self.tree.root]), self.tree.root)
            self.known_red[key] = (gate._load_known_red(path) or {}).get("names", [])
        parents = {}
        for k in killers:
            listed = next((n for n in self.known_red[key] if n.startswith(k + "/")), None)
            if listed is None:
                return None
            parents[k] = listed
        # WHY: with a listed subtest failing, the whole run reads a parent's failure that printed nothing as that
        # subtest's rollup (gate.parse_go_stream), so the subset can kill where test: cannot see it.
        return "subset kill only by parents of known-red tests (" + ", ".join(f"{k} > {n}" for k, n in parents.items()) + ")"

    def by_test_line(self, m, entries, row, vouched=False):
        """test:'s Attempt, settled. vouched: a subset killed this mutant already."""
        a = self.attempt(m, entries, m.test, m.name)
        return self.settle(m, entries, row, a, m.test, m.name, m.whole and not vouched)

    def settle(self, m, entries, row, a, test, name, doubtful):
        """Attempt a of `test`, or INVALID when a is a kill that has to happen again and does not. That is a doubtful one
        (nothing but an unfiltered test: made it) and one from a run where a test timed out."""
        if a.result != "KILLED" or not a.s:
            return a
        slow = _timed_out(a.s)
        if not (slow or doubtful):
            return a
        # WHY `or test`: failures whose names say no way to run them alone still have to happen again, in the same command.
        alone = (_killers_alone(test, a.s) if m.whole and test == m.test else None) or test
        again = self.attempt(m, entries, alone, name + ".confirm")
        row.update(confirm=again.result, confirm_reason=again.reason)
        # WHY the top-level name for go: its subtests may fail in another order or stop earlier the second time.
        def key(k):
            return k.split("/", 1)[0] if m.test[0] == "go" else k
        new, failed_again = {f["name"] for f in _new_failures(a.s)}, {key(k) for k in again.killers}
        twice = [k for k in a.killers if k in new and key(k) in failed_again]
        if again.result == "KILLED" and twice:
            if not slow:
                return a
            # WHY every single one has to repeat, not just the timed-out ones: what a slow test leaves behind can fail
            # the next test on an assertion.
            once = [k for k in a.killers if k not in twice]
            if once:
                row["confirm_reason"] = f"failed only the first time: {', '.join(once[:3])}"
            return a._replace(killers=twice)
        # WHY INVALID and not SURVIVED: a test that needs the others to fail, or that the mutant hangs now and then, is a
        # real catch, one that failed by chance is not, and this run cannot tell them apart.
        why = again.reason if again.result == "INVALID" else "they did not fail again"
        where = "a run where tests timed out" if slow else "the whole run"
        how = "run again" if slow or alone is test else "run alone"
        return Attempt("INVALID", [], f"killed only in {where}, by {', '.join(a.killers[:3])}; {how}: {why}", a.s, True, False)

    def decide(self, m, entries, row):
        """(the Attempt that decides this mutant, whether a subset ran): the subset's when it stands, else test:'s."""
        if not m.narrow:
            return self.by_test_line(m, entries, row), False
        key = tuple(m.test)
        if key in self.distrust:
            row["narrow_skipped"] = True
            return self.by_test_line(m, entries, row), False
        name = m.name + ".narrow"
        subset = self.settle(m, entries, row, self.attempt(m, entries, m.narrow, name), m.narrow, name, False)
        row.update(narrow_result=subset.result, narrow_reason=subset.reason,
                   narrow_out=subset.s["out"] if subset.s else None)
        if subset.ran and _subset_decided(subset):
            masked = self.masked_kill(m.test, subset.killers) if subset.result == "KILLED" else None
            if masked:
                row["narrow_reason"] = masked
            elif subset.result != "KILLED":
                return subset, True
            else:
                # INVARIANT: test: runs at least one subset-killed mutant itself and its result decides, INVALID
                # included: a test: never seen to kill (its baseline red, the rerun broken or interrupted) cannot be
                # vouched for by its subset. Only a verdict counts as checked, and a SURVIVED shows the subset
                # argument failing for this test:, so its later mutants skip the subset. One mutant at a time: the
                # others wait here for its verdict instead of standing on a subset nobody has vouched for yet.
                with self.lock_for("check", m.test):
                    if key not in self.checked:
                        check = self.by_test_line(m, entries, row, vouched=True)
                        row.update(narrow_check=check.result, narrow_check_reason=check.reason)
                        if check.result == "SURVIVED":
                            self.distrust.add(key)
                        if check.result in ("KILLED", "SURVIVED"):
                            self.checked.add(key)
                        return check, True
                if key not in self.distrust:
                    return subset, True
                # WHY the reset: a serial run would never have tried this subset, and the counts must read the same.
                row.update(narrow_result=None, narrow_reason="", narrow_out=None, narrow_skipped=True)
                return self.by_test_line(m, entries, row), True
        if self.stop or self.fatal:
            # INVARIANT: a subset that has not decided is no verdict, so an interrupt here never leaves its SURVIVED.
            why = self.stop or "earlier restore failed"
            reason = f"interrupted before test: decided ({why}); subset: {subset.result}"
            return Attempt("INVALID", [], reason, None, False, False), subset.ran
        row["fell_back"] = True
        return self.by_test_line(m, entries, row), subset.ran

    def process(self, m):
        row = {"name": m.name, "desc": m.desc, "test": " ".join(shlex.quote(x) for x in m.test), "hunks": m.hunks,
               "result": "INVALID", "killed_by": [], "reason": "", "gate_verdict": None, "gate_out": None, "shas": [],
               "warn": "", "narrow": " ".join(shlex.quote(x) for x in m.narrow[len(m.test):]) if m.narrow else "",
               "narrow_result": None, "narrow_reason": "", "narrow_out": None, "fell_back": False, "narrow_check": None,
               "narrow_check_reason": "", "narrow_skipped": False, "unnarrowed": bool(m.whole and not m.narrow), "confirm": None,
               "confirm_reason": ""}
        if self.stop or self.fatal:
            row["reason"] = f"not run: {self.stop or 'earlier restore failed'}"
            return row
        entries, reason = _plan_contents(self.tree, m)
        if reason:
            row["reason"] = reason
            return row
        a, subset_ran = self.decide(m, entries, row)
        row.update(result=a.result, killed_by=a.killers, reason=a.reason)
        if a.s:
            row.update(gate_verdict=a.s["verdict"], gate_out=a.s["out"])
        if not (a.ran or subset_ran):
            return row
        if _use_overlay(m):
            readers = self.disk_readers(m, entries)
            if readers:
                row["warn"] = _overlay_blind_text(readers)
        row["shas"] = [(e["rel"], _sha(e["orig"]), _sha_file(os.path.join(self.tree.root, e["rel"]))) for e in entries]
        if self.stop and a.result == "INVALID" and a.ran:
            row["reason"] = f"interrupted: {self.stop}"
        return row


# Gate verdicts after which a subset run said nothing about the mutant: it ran no test, or never got a slot.
SUBSET_SILENT = ("NO-TESTS", "SLOT-TIMEOUT")


def _subset_decided(a):
    """Whether a subset Attempt's result stands: a kill, or a mutant that would break test: the same way."""
    if a.result == "KILLED":
        return True
    if a.result != "INVALID":
        return False
    if a.s is None:
        # WHY: a refusal is about the subset's filter; a file edited or no journal stops test: the same way.
        return not a.refused
    return a.s["verdict"] not in SUBSET_SILENT


def _counts(rows):
    return {k: sum(r["result"] == k for r in rows) for k in ("KILLED", "SURVIVED", "INVALID")}


def _exit_code(rows, runner):
    c = _counts(rows)
    if c["INVALID"] or runner.stop or runner.fatal:
        return EXIT_INVALID
    return EXIT_SURVIVED if c["SURVIVED"] else 0


def _first_line(rows, code, out):
    c = _counts(rows)
    return f"MUTATE KILLED={c['KILLED']} SURVIVED={c['SURVIVED']} INVALID={c['INVALID']} exit={code} out={out}"


def _tail(text, width=90):
    return text if len(text) <= width else "…" + text[-width:]


def _row_line(r):
    if r["result"] == "KILLED":
        detail = "; ".join(_tail(x) for x in r["killed_by"][:2])
        if len(r["killed_by"]) > 2:
            detail += f" (+{len(r['killed_by']) - 2})"
    else:
        detail = _tail(r["reason"], 140)
    return f"{r['name']} | {r['result']} | {detail}"


def _table(rows):
    # WHY: problems first, because a long run must not push the rows that need action past the line cap.
    ordered = sorted(rows, key=lambda r: {"INVALID": 0, "SURVIVED": 1, "KILLED": 2}[r["result"]])
    lines = [_row_line(r) for r in ordered[:MAX_ROWS]]
    if len(ordered) > MAX_ROWS:
        lines.append(f"... {len(ordered)} mutations total, first {MAX_ROWS} listed")
    return lines + _warn_lines(rows)


def _narrow_lines(rows, only=False):
    # WHY second line: a capped tool result (tx.py keeps 500 characters) must still carry it after a long table.
    # WHY whenever a test: could take narrow:: a lane that writes none must still show up as unnarrowed, not vanish.
    # WHY .get: --await reads summaries, and one written before these keys existed has none of them.
    if not any(r.get("narrow") or r.get("unnarrowed") for r in rows):
        return []
    tried = [r for r in rows if r.get("narrow_result")]
    fell = [r for r in tried if r["fell_back"]]
    kept = {k: [r for r in tried if not r["fell_back"] and r["result"] == k] for k in ("KILLED", "SURVIVED", "INVALID")}
    checked = [r for r in tried if r.get("narrow_check") in ("KILLED", "SURVIVED")]
    skipped = [r for r in rows if r.get("narrow_skipped")]
    unnarrowed = [r for r in rows if r.get("unnarrowed")]
    # INVARIANT: tried = killed + fell_back + disagreed + invalid; the acceptance row of ACCEPTANCE.md greps
    # `NARROW tried=`, so a --only rerun says so before it and stays out of that count.
    # WHY the split: fell_back alone reads as a subset badly chosen, yet a mutant `test:` lets through as well needs
    # the whole run to say so. Only the other two are the subset's doing, and each asks for a different repair.
    survived = [r for r in fell if r.get("narrow_result") == "SURVIVED" and r["result"] == "SURVIVED"]
    missed = [r for r in fell if r.get("narrow_result") == "SURVIVED" and r["result"] == "KILLED"]
    line = (f"NARROW{' (--only)' if only else ''} tried={len(tried)} killed={len(kept['KILLED'])} "
            f"fell_back={len(fell)} disagreed={len(kept['SURVIVED'])} invalid={len(kept['INVALID'])} "
            f"checked={len(checked)} skipped={len(skipped)} unnarrowed={len(unnarrowed)} "
            f"fb_survived={len(survived)} fb_missed={len(missed)} fb_unusable={len(fell) - len(survived) - len(missed)}")
    if fell:
        line += f"; decided by test: {_names(fell)}"
    if kept["SURVIVED"]:
        line += f"; test: disagreed: {_names(kept['SURVIVED'])}"
    return [line]


def _names(rows):
    shown = [r["name"] for r in rows]
    return ", ".join(shown[:MAX_ROWS]) + (f" (+{len(shown) - MAX_ROWS})" if len(shown) > MAX_ROWS else "")


def _warn_lines(rows):
    # INVARIANT: warnings go after the table and never into a row line or the first line; callers read those.
    by_text = collections.OrderedDict()
    for r in rows:
        if r["warn"]:
            by_text.setdefault(r["warn"], []).append(r["name"])
    return [f"WARN {text} Mutations: {', '.join(names)}" for text, names in by_text.items()]


def _evidence_section(r):
    lines = [f"=== {r['name']} {r['desc']}".rstrip(), f"result: {r['result']}", f"test: {r['test']}"]
    if r["narrow"]:
        lines.append(f"narrow: {r['narrow']}")
    if r["narrow_result"]:
        line = f"narrow result: {r['narrow_result']}"
        if r["narrow_reason"]:
            line += f" ({r['narrow_reason']})"
        if r["fell_back"]:
            line += "; decided by test:" + (f", subset output {r['narrow_out']}" if r["narrow_out"] else "")
        lines.append(line)
    if r.get("narrow_skipped"):
        lines.append("narrow: skipped, since test: survived an earlier subset kill; test: decided")
    if r["narrow_check"]:
        line = f"rerun on test: {r['narrow_check']}; test: decided"
        if r.get("narrow_check_reason"):
            line += f" ({r['narrow_check_reason']})"
        lines.append(line)
    if r["confirm"]:
        lines.append(f"rerun of the killers alone: {r['confirm']}" + (f" ({r['confirm_reason']})" if r["confirm_reason"] else ""))
    if r["killed_by"]:
        lines.append("killed by: " + ", ".join(r["killed_by"]))
    if r["reason"]:
        lines.append(f"reason: {r['reason']}")
    if r["warn"]:
        lines.append(f"warn: {r['warn']}")
    if r["gate_verdict"]:
        lines.append(f"gate verdict: {r['gate_verdict']}")
    for rel, before, after in r["shas"]:
        lines.append(f"sha {rel}: before={before} after={after}")
    for h in r["hunks"]:
        lines += [f"file: {h.path}", "<<<<<<< old", h.old, "=======", h.new, ">>>>>>> new"]
    if r["gate_out"]:
        p = pathlib.Path(r["gate_out"])
        data = p.read_bytes() if p.exists() else b""
        lines.append(f"--- gate output ({p})")
        lines.append(data[:EVIDENCE_CAP].decode("utf-8", "replace"))
        if len(data) > EVIDENCE_CAP:
            lines.append(f"... cut at {EVIDENCE_CAP} bytes of {len(data)}; the rest is in {p}")
    return "\n".join(lines)


def _write_evidence(out, rows, runner, planned, done=False):
    code = _exit_code(rows, runner)
    only = list(runner.args.only)
    body = [_first_line(rows, code, out)] + _narrow_lines(rows, bool(only)) + _table(rows)
    if runner.fatal:
        body.append(f"RESTORE FAILED: {runner.fatal}")
    text = "\n".join(body) + "\n\n" + "\n\n".join(_evidence_section(r) for r in rows) + "\n"
    pathlib.Path(out).write_text(text, encoding="utf-8")
    c = _counts(rows)
    summary = {
        "killed": c["KILLED"], "survived": c["SURVIVED"], "invalid": c["INVALID"], "exit": code, "out": str(out),
        "tree": runner.tree.root, "interrupted": runner.stop, "restore_error": runner.fatal,
        "planned": planned, "done": done, "only": only, "jobs": runner.jobs.n,
        "mutations": [{k: r[k] for k in ("name", "desc", "test", "result", "killed_by", "reason", "gate_verdict", "gate_out", "warn",
                                         "narrow", "narrow_result", "narrow_reason", "narrow_out", "fell_back", "narrow_check",
                                         "narrow_check_reason", "narrow_skipped", "unnarrowed", "confirm", "confirm_reason")}
                      for r in rows],
    }
    pathlib.Path(str(out) + ".summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    return summary


def _report_lines(summary):
    """What a run prints when it ends; --await prints the same lines from the summary."""
    rows = summary["mutations"]
    lines = [_first_line(rows, summary["exit"], summary["out"])] + _narrow_lines(rows, bool(summary.get("only"))) + _table(rows)
    if summary["interrupted"]:
        lines.append(summary["interrupted"])
    if summary["restore_error"]:
        lines.append(f"RESTORE FAILED: {summary['restore_error']}")
    return lines


def run(args):
    if not args.manifest or not args.out:
        raise ToolError("--manifest and --out are required unless --recover")
    out = pathlib.Path(os.path.abspath(args.out))
    try:
        _runlock.hold(out)
    except _runlock.Busy as e:
        raise ToolError(str(e))
    try:
        return _run(args, out)
    except Exception as e:
        # INVARIANT: an awaiter reads the summary, not this process's stdout, so any failure must land there too.
        msg = str(e) if isinstance(e, ToolError) else f"{type(e).__name__}: {e}"
        pathlib.Path(str(out) + ".summary.json").write_text(json.dumps(
            {"tool_error": msg, "exit": EXIT_INVALID, "out": str(out), "done": True}, ensure_ascii=False, indent=1),
            encoding="utf-8")
        raise


def _job_count(asked):
    ds = gate.dockerslot
    slots = int(os.environ.get("DOCKERSLOT_SLOTS") or ds.DEFAULT_SLOTS)
    # INVARIANT: runs inside a wrapper reuse its slot and take none, so a second job there would run on no slot at all.
    return 1 if ds.inherited(ds.DEFAULT_POOL, ds.slot_dir(), slots) == "one" else asked


def _process_all(runner, mutations, report):
    """Every mutation's row, in manifest order; report(rows so far) after each one."""
    rows = {}

    def finished(i, row):
        rows[i] = row
        report([rows[k] for k in sorted(rows)])

    together = [i for i, m in enumerate(mutations) if _use_overlay(m)] if runner.jobs.n > 1 else []
    # INVARIANT: a mutant written into the tree is never there while an overlay run compiles the same tree.
    for i in sorted(set(range(len(mutations))) - set(together)):
        finished(i, runner.process(mutations[i]))
    if together:
        # WHY a thread each: one that waits for a shared baseline or check must not use up a job (JobGate counts those).
        with concurrent.futures.ThreadPoolExecutor(len(together)) as pool:
            todo = {pool.submit(runner.process, mutations[i]): i for i in together}
            try:
                for f in concurrent.futures.as_completed(todo):
                    finished(todo[f], f.result())
            except BaseException as e:
                # WHY: leaving the pool waits for every thread, so the rest have to be told to stop first.
                runner.stop = runner.stop or f"stopped by {type(e).__name__}"
                gate.request_stop(runner.stop)
                raise
    return [rows[i] for i in sorted(rows)]


def _run(args, out):
    if args.jobs < 1:
        raise ToolError(f"--jobs must be at least 1, got {args.jobs}")
    tree = Tree(args.tree)
    mutations = load_manifest(args.manifest)
    if args.only:
        known = {m.name for m in mutations}
        missing = [n for n in args.only if n not in known]
        if missing:
            raise ToolError(f"--only names not in the manifest: {', '.join(missing)}")
        mutations = [m for m in mutations if m.name in args.only]
    for m in mutations:
        for h in m.hunks:
            tree.rel(h.path)
    _check_narrow_scope(tree.root, mutations)
    writes_tree = any(not _use_overlay(m) for m in mutations)
    if writes_tree and tree.is_main and not args.allow_main:
        raise ToolError(f"{tree.root} is the main checkout; mutations that write the tree need --allow-main")
    # INVARIANT: lock before the leftover check. A run that dies between the two would otherwise leave a mutant this
    # one never saw, and a live run's pointer must read as "wait", not as "recover".
    tree.lock(shared=not writes_tree)
    leftover = tree.active_journal(out)
    if leftover is not None:
        if _load_journal(leftover) is None:
            raise ToolError(_lost_journal_text(tree, leftover))
        raise ToolError(f"{leftover} is left from an unfinished run, so the tree may still be mutated. "
                        f"If no other mutate is running: python3 mutate.py --tree {tree.root} --recover")
    out.parent.mkdir(parents=True, exist_ok=True)
    # INVARIANT: a summary only describes the latest run at this --out; a kill must not leave an earlier one to be believed.
    stale = pathlib.Path(str(out) + ".summary.json")
    if stale.exists():
        stale.unlink()

    runner = Runner(args, tree, out, _job_count(args.jobs))

    def on_signal(signum, _frame):
        # INVARIANT: only set flags here. Raising would let a signal land between the mutation and its
        # restore; the gate's poll loop notices the stop request and returns normally instead.
        runner.stop = f"interrupted by {signal.Signals(signum).name}"
        gate.request_stop(runner.stop)

    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, on_signal)

    rows = _process_all(runner, mutations, lambda done: _write_evidence(out, done, runner, len(mutations)))
    summary = _write_evidence(out, rows, runner, len(mutations), done=True)
    print("\n".join(_report_lines(summary)))
    return summary["exit"]


def _load_summary(path):
    try:
        return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def await_run(argv):
    ap = _Parser(prog="mutate.py --await", description="Wait for the mutate.py run writing OUT; print its report.")
    ap.add_argument("--await", dest="out", required=True)
    ap.add_argument("--await-max", dest="max_s", type=float, default=_runlock.DEFAULT_MAX_S)
    args = ap.parse_args(argv)
    out = os.path.abspath(args.out)
    state, info = _runlock.wait(out, args.max_s)
    if state == "no-run":
        print(f"MUTATE AWAIT-NO-RUN: no mutate.py run started writing {out} within "
              f"{min(_runlock.START_GRACE_S, args.max_s):g}s; launch it with this exact --out")
        return EXIT_INVALID
    summary_path = out + ".summary.json"
    summary = _load_summary(summary_path) if _runlock.fresh(summary_path, info) else None
    who = _runlock.describe(info)
    if state == "running":
        done = len(summary["mutations"]) if summary and "mutations" in summary else 0
        planned = summary.get("planned", "?") if summary else "?"
        print(f"MUTATE AWAIT-RUNNING: still running after {args.max_s:g}s ({who}; {done}/{planned} mutations done); "
              f"call --await again")
        return _runlock.EXIT_STILL_RUNNING
    if summary is None:
        print(f"MUTATE AWAIT-ENDED: the run ({who}) ended without a result at {out}: killed, or crashed before its "
              f"first mutation finished; if it was mutating the tree, run --recover")
        return EXIT_INVALID
    if summary.get("tool_error"):
        print(f"MUTATE TOOL-ERROR: {summary['tool_error']}")
        return EXIT_INVALID
    if not summary.get("done"):
        print(f"MUTATE AWAIT-ENDED: the run ({who}) stopped after {len(summary['mutations'])} of {summary['planned']} "
              f"mutations without finishing (killed); not a result. If it was mutating the tree, run --recover")
        print("\n".join(_table(summary["mutations"])))
        return EXIT_INVALID
    print("\n".join(_report_lines(summary)))
    return summary["exit"]


def main(argv=None):
    args_in = sys.argv[1:] if argv is None else list(argv)
    if any(a == "--await" or a.startswith("--await=") for a in args_in):
        try:
            return await_run(args_in)
        except ToolError as e:
            print(f"MUTATE TOOL-ERROR: {e}")
            return EXIT_INVALID
    ap = _Parser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tree", required=True)
    ap.add_argument("--manifest")
    ap.add_argument("--out")
    ap.add_argument("--only", action="append", default=[])
    ap.add_argument("--jobs", type=int, default=DEFAULT_JOBS, help=f"Go overlay mutants run at a time (default {DEFAULT_JOBS})")
    ap.add_argument("--allow-main", dest="allow_main", action="store_true")
    ap.add_argument("--no-baseline", dest="no_baseline", action="store_true")
    ap.add_argument("--recover", action="store_true")
    ap.add_argument("--force", action="store_true", help="with --recover: overwrite files edited since the mutation")
    try:
        args = ap.parse_args(argv)
        return recover(args) if args.recover else run(args)
    except ToolError as e:
        print(f"MUTATE TOOL-ERROR: {e}")
        return EXIT_INVALID
    except Exception as e:
        # INVARIANT: an uncaught traceback exits 1, which callers read as "some SURVIVED".
        traceback.print_exc()
        print(f"MUTATE TOOL-ERROR: {type(e).__name__}: {e}")
        return EXIT_INVALID


if __name__ == "__main__":
    sys.exit(main())
