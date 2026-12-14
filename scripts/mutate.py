# -*- coding: utf-8 -*-
"""Prove tests catch bugs: apply each mutation, run its gate, restore, and report KILLED/SURVIVED/INVALID.

Usage:
  python3 mutate.py --tree T --manifest M.txt --out RUN.out [--only NAME ...] [--allow-main] [--no-baseline]
  python3 mutate.py --tree T --recover [--force] [--out RUN.out]
  python3 mutate.py --await RUN.out [--await-max SECONDS]

Manifest (or .json: {"test": "...", "mutations": [{"name","desc","test","narrow","files":[{"path","old","new"}]}]}):
  test: fe --project frontend --include projects/frontend/src/app/x.spec.ts     # default for the file
  === M-a what this breaks
  test: go --pkg ./internal/foo --run TestX                                     # optional override
  narrow: --run ^TestFoo --run ^TestBar                                         # optional, see below
  file: angular-workspace/projects/frontend/src/app/x.ts
  <<<<<<< old
  original text (may span lines)
  =======
  replacement
  >>>>>>> new
`test:` is gate.py arguments without --tree/--out/--expect/--label/--help: go test, fe or ai pytest only, since
--build, --vet, ruff and mypy run no tests. A mutation may have several file blocks; paths are relative to the tree.
Use .json when the text contains a bare ======= line.

Result: RED = KILLED; GREEN or RED-KNOWN = SURVIVED; BUILD-FAIL, NO-TESTS, INCOMPLETE, a tool error, an `old`
that does not occur exactly once, a file edited after planning, a pytest failure naming SyntaxError, IndentationError,
ImportError or ModuleNotFoundError, or a baseline that is not green = INVALID (a mutant that did not compile or load
killed nothing; a test already red cannot prove a kill). Each distinct command, a `test:` or a subset, runs once
unmutated before its first mutant; --no-baseline skips that.

narrow: (one mutation's own line) is the filter alone: --run for go, --include for fe, pytest paths for ai. It is added
to a `test:` that has no filter of that kind, may change nothing else, and may only name what that `test:` alone runs
(fe: a .spec.ts file or glob under projects/<project>/; ai: under tests/, a directory or a test_*.py / *_test.py
file), so every test it runs, `test:` runs too. The mutant runs under the subset first. A kill there stands, except
that the first one per distinct `test:` is also run on `test:`, which decides when it kills or survives. A subset that
survives, runs no test, gets no slot, cannot start, fails only on the listed unhandled errors (fe), or is not green
unmutated hands the mutant to `test:`; a mutant that breaks the subset run otherwise (no build, no load, a hang) is
INVALID with no second run, and so is one interrupted before `test:` decided. The second stdout line,
`NARROW tried=N killed=N fell_back=N invalid=N checked=N disagreed=N`, counts them and names the mutations `test:`
decided after the subset or disagreed with it.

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
import fcntl
import fnmatch
import hashlib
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
FORBIDDEN_TEST_FLAGS = ("--tree", "--out", "--expect", "--label")
EVIDENCE_CAP = 256 * 1024
MAX_ROWS = 25
LOCK_NAME = "mutate.lock"
LOAD_ERROR_RE = re.compile(r"\b(SyntaxError|IndentationError|ImportError|ModuleNotFoundError)\b")
TEMP_PREFIX = ".mutate-tmp-"
# WHY: macOS Docker Desktop bind mounts can serve new content with the old length right after a host write;
# a mutant truncated that way fails as a syntax error, which would read as INVALID rather than as the real result.
BIND_SETTLE_DEFAULT_S = 3
# WHY this narrow: a warning that fires on every package gets ignored (cmd/server alone has dozens of tests that
# parse some source file). os.ReadFile counts only with a .go name on the same line; alone it is mostly testdata
# readers. A reader is reported only when it names the mutated file or walks a directory (DISK_WALK_RE).
DISK_SOURCE_RE = re.compile(r'\bparser\.Parse(?:File|Dir)\(|\bpackages\.Load\(|\bos\.ReadFile\([^\n]*\.go"')
DISK_WALK_RE = re.compile(r'\bparser\.ParseDir\(|\bpackages\.Load\(|\bos\.ReadDir\(|\bfilepath\.(?:Glob|Walk|WalkDir)\(')
DISK_SOURCE_SKIP_DIRS = ("testdata", "tmp", "vendor", "node_modules")
MAX_WARN_FILES = 6

Hunk = collections.namedtuple("Hunk", "path old new")
Mutation = collections.namedtuple("Mutation", "name desc test hunks narrow")


class RestoreConflict(Exception):
    pass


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
        return data.get("test"), data["mutations"]
    except (ValueError, KeyError, AttributeError) as e:
        raise ToolError(f"bad manifest JSON: {e}")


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
        if not name or name in names:
            raise ToolError(f"mutation name missing or duplicated: {name}")
        names.add(name)
        test = item.get("test") or default
        if test:
            test = _split(test, f"{name} test:")
        if not test:
            raise ToolError(f"{name}: no test: line and no default")
        _check_test(test, name)
        narrow = item.get("narrow")
        if narrow is not None:
            narrow = _narrow_argv(test, _split(narrow, f"{name} narrow:"), name)
        files = item.get("files") or []
        if not files:
            raise ToolError(f"{name}: no file blocks")
        hunks = [Hunk(f["path"], f["old"], f["new"]) for f in files]
        out.append(Mutation(name, item.get("desc", ""), test, hunks, narrow))
    return out


def _narrow_argv(test, extra, where):
    """`test:` plus the narrow: filter; refused unless the filter is all it adds, to a test: that has none."""
    argv = list(test) + list(extra)
    _check_test(argv, f"{where} narrow:")
    base = vars(gate.parse_args(list(test) + ["--tree", "/unused"]))
    full = vars(gate.parse_args(argv + ["--tree", "/unused"]))
    key, flag = NARROW_FILTER[base["mode"]]
    # INVARIANT: a kill under narrow: is final only because every test it runs, test: runs too. A second --run or
    # --include is a union with test:'s own, so it could run tests test: never does.
    if base[key]:
        raise ToolError(f"{where}: narrow: needs a test: without {flag}; this test: already picks its tests, so a "
                        "narrow: could run tests it does not")
    changed = sorted(k for k in base if k != key and base[k] != full[k])
    if changed:
        raise ToolError(f"{where}: narrow: may only add {flag}; it also changes {', '.join(changed)}")
    if not full[key]:
        raise ToolError(f"{where}: narrow: adds no {flag}")
    stray = [p for p in full[key] if not _run_by_whole(full, p)]
    if stray:
        raise ToolError(f"{where}: narrow: {', '.join(stray)} is not something test: alone runs; {NARROW_SCOPE[base['mode']]}")
    return argv


# WHY: what a test: with no filter collects. fe runs the project's `**/*.spec.ts` (angular.json sets no include); ai
# runs pytest's testpaths ["tests"] with the default test_*.py / *_test.py names. A named path skips those rules
# (Angular also takes .test.ts files and whole directories, pytest any file it is given), so a narrow: outside them
# could kill with a test the gate never runs.
NARROW_SCOPE = {"fe": "an --include must be a .spec.ts file or glob under projects/<project>/",
                "ai": "a path must be relative, under tests/, and name a directory or a test_*.py / *_test.py file"}


def _run_by_whole(ns, raw):
    if ns["mode"] == "go":
        return True
    prefix = "angular-workspace/" if ns["mode"] == "fe" else "ai-service/"
    path = raw.partition("::")[0] if ns["mode"] == "ai" else raw
    path = path[len(prefix):] if path.startswith(prefix) else path
    if not path or os.path.isabs(path):
        return False
    path = os.path.normpath(path)
    if path == ".." or path.startswith(".." + os.sep):
        return False
    if ns["mode"] == "fe":
        return path.startswith(f"projects/{ns['project']}/") and path.endswith(".spec.ts")
    if path != "tests" and not path.startswith("tests" + os.sep):
        return False
    name = os.path.basename(path)
    return not name.endswith(".py") or fnmatch.fnmatch(name, "test_*.py") or fnmatch.fnmatch(name, "*_test.py")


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


class Runner:
    def __init__(self, args, tree, out):
        self.args = args
        self.tree = tree
        self.out = out
        self.evidence = pathlib.Path(str(out) + ".d")
        self.baselines = {}
        self.checked = set()
        self.disk_reader_cache = {}
        self.rows = []
        self.stop = None
        self.fatal = None

    def run_test(self, test, out_name):
        self.evidence.mkdir(parents=True, exist_ok=True)
        argv = list(test) + ["--tree", self.tree.root, "--out", str(self.evidence / f"{out_name}.out")]
        return gate.run_gate(argv)

    def baseline(self, test):
        key = tuple(test)
        if key not in self.baselines:
            try:
                s = self.run_test(test, f"baseline-{len(self.baselines)}")
                ok = s["verdict"] in ("GREEN", "RED-KNOWN")
                self.baselines[key] = (ok, f"baseline {s['verdict']} before any mutation: {s['out']}")
            except ToolError as e:
                self.baselines[key] = (False, f"baseline tool error: {e}")
        return self.baselines[key]

    def result_from(self, s):
        verdict = s["verdict"]
        if verdict == "RED":
            load_error = _pytest_load_error(s)
            if load_error:
                return "INVALID", [], f"gate RED, but the mutant did not load: {load_error}"
            return "KILLED", s["failed"], ""
        if verdict in ("GREEN", "RED-KNOWN"):
            return "SURVIVED", [], f"gate {verdict}"
        build = [x for x in s["build"] if not x.startswith("#")]
        detail = (build + s["incomplete"] + s["no_tests"] + [""])[0]
        return "INVALID", [], f"gate {verdict}: {detail}"

    def overlay_run(self, entries, test, out_name):
        test, extra = _split_overlay_arg(test)
        replace = {}
        if extra:
            try:
                replace = json.loads(pathlib.Path(extra).read_text(encoding="utf-8"))["Replace"]
            except (OSError, ValueError, KeyError) as e:
                return "INVALID", [], f"cannot read test overlay {extra}: {e}", None
        work = self.evidence / "overlay" / out_name
        work.mkdir(parents=True, exist_ok=True)
        for i, e in enumerate(entries):
            key = os.path.join(self.tree.root, e["rel"])
            if key in replace:
                return "INVALID", [], f"test overlay already replaces {e['rel']}", None
            copy = work / f"{i}-{os.path.basename(e['rel'])}"
            copy.write_bytes(e["mut"])
            replace[key] = str(copy)
        overlay = work / "overlay.json"
        overlay.write_text(json.dumps({"Replace": replace}, ensure_ascii=False), encoding="utf-8")
        try:
            s = self.run_test(test + ["--overlay", str(overlay)], out_name)
        except ToolError as err:
            return "INVALID", [], f"tool error: {err}", None
        result, killers, reason = self.result_from(s)
        changed = self.changed_since_plan(entries)
        if changed:
            return "INVALID", [], "file changed during the run, result unusable: " + ", ".join(changed), s
        return result, killers, reason, s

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
            return "INVALID", [], "changed after planning; nothing written, the edit is kept: " + ", ".join(moved), None
        journal = pathlib.Path(str(self.out) + ".journal")
        try:
            _write_journal(self.tree, journal, entries)
        except OSError as err:
            # WHY: the pointer is written last, so a failure here means the tree was never touched.
            shutil.rmtree(journal, ignore_errors=True)
            return "INVALID", [], f"{err}: could not write the journal", None
        s, outcome = None, None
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
                outcome = ("INVALID", [], f"tool error: {err}")
        except OSError as err:
            outcome = ("INVALID", [], f"{err}: could not apply or evaluate the mutant")
        finally:
            # INVARIANT: every path out of a mutated tree goes through here. Handlers only set a flag
            # (see _on_signal), so no signal can raise between the write above and this restore.
            try:
                _restore(self.tree, journal)
            except RestoreConflict as err:
                self.fatal = f"{err}; originals in {journal}/files, use --recover --force after checking"
                outcome = ("INVALID", [], str(err))
            except (OSError, ValueError, KeyError) as err:
                left = ", ".join(self.changed_since_plan(entries)) or "none, but the journal was not removed"
                self.fatal = f"{err}; not restored: {left}; originals in {journal}/files, fix the cause and run --recover"
                outcome = ("INVALID", [], self.fatal)
        return outcome + (s,)

    def attempt(self, m, entries, test, out_name):
        """(result, killers, reason, gate summary or None, ran): one mutant under one test command.

        ran is False when a stop came first or the command was not green unmutated: the mutant was never applied."""
        if self.stop or self.fatal:
            return "INVALID", [], f"not run: {self.stop or 'earlier restore failed'}", None, False
        if not self.args.no_baseline:
            ok, why = self.baseline(test)
            if not ok:
                return "INVALID", [], why, None, False
        if self.stop:
            return "INVALID", [], f"not run: {self.stop}", None, False
        run = self.overlay_run if _use_overlay(m) else self.in_tree_run
        result, killers, reason, s = run(entries, test, out_name)
        return result, killers, reason, s, True

    def decide(self, m, entries, row):
        """The run that decides this mutant: the subset's when it stands, else test:'s (see the module doc)."""
        if not m.narrow:
            return self.attempt(m, entries, m.test, m.name), False
        subset = self.attempt(m, entries, m.narrow, m.name + ".narrow")
        n_result, _, n_reason, n_s, n_ran = subset
        row.update(narrow_result=n_result, narrow_reason=n_reason, narrow_out=n_s["out"] if n_s else None)
        if n_ran and _subset_decided(n_result, n_s):
            if n_result != "KILLED" or tuple(m.test) in self.checked:
                return subset, True
            # INVARIANT: every test: runs at least one mutant itself, the first one its subset kills: that proves the
            # gate command reaches the tests, and a disagreement shows the subset argument failing (tests that depend
            # on each other or on order). test: decides when it gives a verdict; when it cannot, the subset's kill stands.
            self.checked.add(tuple(m.test))
            check = self.attempt(m, entries, m.test, m.name)
            row["narrow_check"] = check[0]
            return (check if check[0] in ("KILLED", "SURVIVED") else subset), True
        if self.stop or self.fatal:
            # INVARIANT: a subset that has not decided is no verdict, so an interrupt here never leaves its SURVIVED.
            why = self.stop or "earlier restore failed"
            return ("INVALID", [], f"interrupted before test: decided ({why}); subset: {n_result}", None, False), n_ran
        row["fell_back"] = True
        return self.attempt(m, entries, m.test, m.name), n_ran

    def process(self, m):
        row = {"name": m.name, "desc": m.desc, "test": " ".join(shlex.quote(x) for x in m.test), "hunks": m.hunks,
               "result": "INVALID", "killed_by": [], "reason": "", "gate_verdict": None, "gate_out": None, "shas": [],
               "warn": "", "narrow": " ".join(shlex.quote(x) for x in m.narrow[len(m.test):]) if m.narrow else "",
               "narrow_result": None, "narrow_reason": "", "narrow_out": None, "fell_back": False, "narrow_check": None}
        if self.stop or self.fatal:
            row["reason"] = f"not run: {self.stop or 'earlier restore failed'}"
            return row
        entries, reason = _plan_contents(self.tree, m)
        if reason:
            row["reason"] = reason
            return row
        (result, killers, reason, s, ran), subset_ran = self.decide(m, entries, row)
        row.update(result=result, killed_by=killers, reason=reason)
        if s:
            row.update(gate_verdict=s["verdict"], gate_out=s["out"])
        if not (ran or subset_ran):
            return row
        if _use_overlay(m):
            readers = self.disk_readers(m, entries)
            if readers:
                row["warn"] = _overlay_blind_text(readers)
        row["shas"] = [(e["rel"], _sha(e["orig"]), _sha_file(os.path.join(self.tree.root, e["rel"]))) for e in entries]
        if self.stop and result == "INVALID" and ran:
            row["reason"] = f"interrupted: {self.stop}"
        return row


# Gate verdicts after which a subset run said nothing about the mutant: it ran no test, or never got a slot.
SUBSET_SILENT = ("NO-TESTS", "SLOT-TIMEOUT")


def _subset_decided(result, s):
    """Whether a subset run's result stands: a kill, or a mutant that would break test: the same way."""
    if result == "KILLED":
        return True
    if result != "INVALID" or s is None:
        # WHY s is None: the gate never ran (a tool error), which says nothing about the mutant.
        return False
    if s["verdict"] in SUBSET_SILENT:
        return False
    # WHY: gate.py settles the project's whole known-unhandled list against an --include run, so a listed error of a
    # spec outside the subset reads as missing; only test: runs every spec and can settle it.
    unhandled_only = bool(s["incomplete"]) and all(x.startswith(gate.FE_UNHANDLED_LABEL) for x in s["incomplete"])
    return not (s["mode"] == "fe" and s["verdict"] == "INCOMPLETE" and unhandled_only)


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


def _narrow_lines(rows):
    # WHY second line: a capped tool result (tx.py keeps 500 characters) must still carry it after a long table.
    # WHY .get: --await reads summaries, and one written before narrow: existed has no such keys.
    tried = [r for r in rows if r.get("narrow_result")]
    if not tried:
        return []
    killed = [r for r in tried if r["narrow_result"] == "KILLED"]
    fell = [r for r in tried if r["fell_back"]]
    invalid = [r for r in tried if r["narrow_result"] != "KILLED" and not r["fell_back"]]
    checked = [r for r in tried if r.get("narrow_check")]
    disagreed = [r for r in checked if r["narrow_check"] == "SURVIVED"]
    line = (f"NARROW tried={len(tried)} killed={len(killed)} fell_back={len(fell)} invalid={len(invalid)} "
            f"checked={len(checked)} disagreed={len(disagreed)}")
    if fell:
        line += f"; decided by test: {_names(fell)}"
    if disagreed:
        line += f"; test: disagreed: {_names(disagreed)}"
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
    if r["narrow_check"]:
        lines.append(f"rerun on test: {r['narrow_check']}" + ("" if r["narrow_check"] == "INVALID" else "; test: decided"))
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
    body = [_first_line(rows, code, out)] + _narrow_lines(rows) + _table(rows)
    if runner.fatal:
        body.append(f"RESTORE FAILED: {runner.fatal}")
    text = "\n".join(body) + "\n\n" + "\n\n".join(_evidence_section(r) for r in rows) + "\n"
    pathlib.Path(out).write_text(text, encoding="utf-8")
    c = _counts(rows)
    summary = {
        "killed": c["KILLED"], "survived": c["SURVIVED"], "invalid": c["INVALID"], "exit": code, "out": str(out),
        "tree": runner.tree.root, "interrupted": runner.stop, "restore_error": runner.fatal,
        "planned": planned, "done": done,
        "mutations": [{k: r[k] for k in ("name", "desc", "test", "result", "killed_by", "reason", "gate_verdict", "gate_out", "warn",
                                         "narrow", "narrow_result", "narrow_reason", "narrow_out", "fell_back", "narrow_check")}
                      for r in rows],
    }
    pathlib.Path(str(out) + ".summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    return summary


def _report_lines(summary):
    """What a run prints when it ends; --await prints the same lines from the summary."""
    rows = summary["mutations"]
    lines = [_first_line(rows, summary["exit"], summary["out"])] + _narrow_lines(rows) + _table(rows)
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
    except ToolError as e:
        # INVARIANT: an awaiter reads the summary, not this process's stdout, so a tool error must land there too.
        pathlib.Path(str(out) + ".summary.json").write_text(json.dumps(
            {"tool_error": str(e), "exit": EXIT_INVALID, "out": str(out), "done": True}, ensure_ascii=False, indent=1),
            encoding="utf-8")
        raise


def _run(args, out):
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

    runner = Runner(args, tree, out)

    def on_signal(signum, _frame):
        # INVARIANT: only set flags here. Raising would let a signal land between the mutation and its
        # restore; the gate's poll loop notices the stop request and returns normally instead.
        runner.stop = f"interrupted by {signal.Signals(signum).name}"
        gate.request_stop(runner.stop)

    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, on_signal)

    rows = []
    for m in mutations:
        rows.append(runner.process(m))
        _write_evidence(out, rows, runner, len(mutations))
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
