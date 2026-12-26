# -*- coding: utf-8 -*-
"""Delete what Go leaves on the disk: build cache entries unused for 8 hours, and dead $TMPDIR/go-build* folders.

Shared by gate.py (the cache: in the background after a Go run, at most once per 3 hours on this machine) and
cleanup.py (the folders, kind `gotmp`). Stdlib only. By hand:
  python3 _goclean.py list      what a cache clean would delete right now; deletes nothing

A clean leaves one line in goclean.log, next to the docker slot files:
  <time> was=<GB before> removed=<GB>/<files> kept=<GB>/<files> <seconds>s      or      <time> ... FAILED: <why>
GB is what `du -h` calls G. The log is also the lock (flock) and the time stamp (mtime) of the last clean.
"""
import argparse
import fcntl
import os
import pathlib
import re
import shutil
import stat
import subprocess
import sys
import time

LOG_NAME = "goclean.log"
UNUSED_S = 8 * 3600
# WHY: go refreshes an entry's mtime when it uses it, but at most once an hour (mtimeInterval in go's
# cmd/go/internal/cache/cache.go), so an mtime can be an hour older than the last use. Go's own trim adds it too.
MTIME_LAG_S = 3600
EVERY_S = 3 * 3600
README_TEXT = "cached build artifacts from the Go build system"
SUBDIR_RE = re.compile(r"[0-9a-f]{2}")
OK_LINE_RE = re.compile(r"^\S+ \S+ was=\S+ removed=\S+ kept=\S+ \d+s$")
# WHY digits only: go names them with os.MkdirTemp("", "go-build"); anything else of that name is not go's.
TEMP_RE = re.compile(r"go-build\d+")
TEMP_IDLE_S = 6 * 3600
GB = 1 << 30

_started = []


class CleanError(Exception):
    """Something could not be read; nothing was deleted on a guess."""


def _short(text):
    lines = [x for x in str(text).strip().splitlines() if x.strip()]
    return lines[-1].strip()[:300] if lines else "(no output)"


def _run(cmd, **kw):
    try:
        r = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=60, **kw)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise CleanError(f"{cmd[0]} failed: {e}")
    if r.returncode != 0:
        raise CleanError(f"{cmd[0]} failed: {_short(r.stderr or r.stdout)}")
    return r.stdout


# ---- the build cache

def cache_dir(cwd):
    """The cache `go` uses when started in cwd."""
    # WHY without GOROOT: as gate.py runs go; a GOROOT from the shell can point at another version.
    path = _run(["go", "env", "GOCACHE"], cwd=str(cwd), env={k: v for k, v in os.environ.items() if k != "GOROOT"}).strip()
    # INVARIANT: go writes this README into every cache it makes. The path is another program's output, and whatever
    # it names gets files deleted.
    try:
        ours = os.path.isabs(path) and README_TEXT in pathlib.Path(path, "README").read_text(encoding="utf-8", errors="replace")
    except OSError:
        ours = False
    if not ours:
        raise CleanError(f"not a Go build cache: {path or '(empty)'}")
    return path


def sweep(cache, remove):
    """{"old": [files, bytes], "kept": [files, bytes], "errors": [text]}; deletes the old ones only with remove."""
    cutoff = time.time() - UNUSED_S - MTIME_LAG_S
    got = {"old": [0, 0], "kept": [0, 0], "errors": []}
    for sub in sorted(os.listdir(cache)):
        if not SUBDIR_RE.fullmatch(sub):
            continue
        try:
            # WHY a list: deleting while the folder is still being read can make the listing skip entries.
            with os.scandir(os.path.join(cache, sub)) as it:
                entries = list(it)
        except OSError as e:
            got["errors"].append(str(e))
            continue
        for e in entries:
            if not e.name.endswith(("-a", "-d")):
                continue
            try:
                # INVARIANT: look at the time and delete in one go, never from a list made earlier. A build that
                # picks the entry up in between refreshes its mtime and then expects to find the file.
                st = e.stat(follow_symlinks=False)
                # WHY files only: a `-d` folder is a program go keeps for `go run`／`go tool`. They come to a few MB,
                # go deletes them itself after 5 days, and one emptied halfway would stay behind broken.
                if not stat.S_ISREG(st.st_mode):
                    continue
                kind = "old" if st.st_mtime < cutoff else "kept"
                if kind == "old" and remove:
                    os.unlink(e.path)
            except FileNotFoundError:
                continue
            except OSError as err:
                got["errors"].append(str(err))
                kind = "kept"
            got[kind][0] += 1
            got[kind][1] += st.st_blocks * 512
    return got


def _due(st):
    # WHY abs: a stamp from a clock that ran ahead must not stop cleaning until that time comes.
    # WHY size: the run that creates the log has not cleaned anything yet.
    return st.st_size == 0 or abs(time.time() - st.st_mtime) >= EVERY_S


def clean(log, cwd):
    """The background job: clean the cache if one is due and nobody else is at it, and leave one line in the log."""
    fd = os.open(log, os.O_RDWR | os.O_CREAT | os.O_APPEND, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return
    if not _due(os.fstat(fd)):
        return
    # INVARIANT: stamp before the work, so a clean that is killed or fails is not started again by every run.
    os.utime(fd)
    os.nice(10)
    t0, line = time.monotonic(), ""
    try:
        got = sweep(cache_dir(cwd), remove=True)
        (old_n, old_b), (kept_n, kept_b) = got["old"], got["kept"]
        line = (f"was={(old_b + kept_b) / GB:.1f}GB removed={old_b / GB:.1f}GB/{old_n} kept={kept_b / GB:.1f}GB/{kept_n} "
                f"{time.monotonic() - t0:.0f}s")
        if got["errors"]:
            line += f" FAILED: {len(got['errors'])} not deleted, first: {_short(got['errors'][0])}"
    except (CleanError, OSError) as e:
        line = f"FAILED: {_short(e)}"
    os.write(fd, f"{time.strftime('%Y-%m-%d %H:%M:%S')} {line}\n".encode("utf-8"))


def _last_failure(log):
    try:
        lines = [x for x in pathlib.Path(log).read_text(encoding="utf-8", errors="replace").splitlines() if x.strip()]
    except FileNotFoundError:
        return None
    # WHY anything else counts as a failure: a clean that crashed leaves its traceback here instead of a line.
    return None if not lines or OK_LINE_RE.match(lines[-1]) else f"last clean failed: {_short(lines[-1])}"


def kick(log, cwd):
    """Start a clean in the background when one is due; what went wrong (now or last time), else None.

    Never raises and never waits: the caller is a gate whose verdict must not depend on this."""
    try:
        log = pathlib.Path(log)
        log.parent.mkdir(parents=True, exist_ok=True)
        # INVARIANT: only the lock in clean() decides who cleans. Two runs can both get here; one of the two leaves.
        if not log.exists() or _due(log.stat()):
            env = {k: v for k, v in os.environ.items() if k != "GOROOT"}
            with open(log, "ab") as sink:
                # INVARIANT: its own session, no pipe of ours, not in the tree. A caller reads our stdout to the end,
                # a stopped run kills its process group, and the tree may be removed the moment we exit.
                _started.append(subprocess.Popen([sys.executable, os.path.abspath(__file__), "clean", "--log", str(log),
                                                  "--cwd", str(cwd)], cwd="/", env=env, stdin=subprocess.DEVNULL,
                                                 stdout=subprocess.DEVNULL, stderr=sink, start_new_session=True))
        return _last_failure(log)
    except Exception as e:  # noqa: BLE001  WHY broad: see the docstring
        return f"clean did not start: {_short(e)}"


# ---- $TMPDIR/go-build*

def _names_in_use():
    """Every go-build<digits> name that an open file, a running program or a command line mentions."""
    # WHY by name and not by path: lsof prints /private/var/... and command lines say /var/... for the same folder. The
    # names are random, so the worst a chance match does is keep one folder longer.
    files = _run(["lsof", "-nP", "-Fpn"])
    # INVARIANT: a listing without this very process is a broken one, and would make every folder look unused.
    if f"p{os.getpid()}" not in files.splitlines():
        raise CleanError("lsof did not list this process; refusing to judge what is in use from it")
    return set(TEMP_RE.findall(files)) | set(TEMP_RE.findall(_run(["ps", "-axo", "command="])))


def temp_dirs():
    """(folders idle for 6 hours that no program uses, how many younger ones, how many old ones in use)"""
    base = os.path.realpath(os.environ.get("TMPDIR") or "/tmp")
    cutoff, old, young = time.time() - TEMP_IDLE_S, [], 0
    try:
        with os.scandir(base) as it:
            for e in it:
                if TEMP_RE.fullmatch(e.name) and e.is_dir(follow_symlinks=False):
                    if e.stat(follow_symlinks=False).st_mtime < cutoff:
                        old.append(e.path)
                    else:
                        young += 1
    except OSError as e:
        raise CleanError(f"cannot list {base}: {e}")
    used = _names_in_use() if old else set()
    free = sorted(p for p in old if os.path.basename(p) not in used)
    return free, young, len(old) - len(free)


def size_of(paths):
    total = 0
    for p in paths:
        for cur, _, files in os.walk(p):
            for f in files:
                try:
                    total += os.lstat(os.path.join(cur, f)).st_blocks * 512
                except OSError:
                    pass
    return total


def remove_temp(paths):
    """Delete the folders; the errors, one text each."""
    errors = []

    def note(_fn, _path, exc):
        if not issubclass(exc[0], FileNotFoundError):
            errors.append(str(exc[1]))
    for p in paths:
        shutil.rmtree(p, onerror=note)
    return errors


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    c = sub.add_parser("clean")
    c.add_argument("--log", required=True)
    c.add_argument("--cwd", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "clean":
        clean(a.log, a.cwd)
        return 0
    try:
        cache = cache_dir(os.getcwd())
        got = sweep(cache, remove=False)
    except (CleanError, OSError) as e:
        print(f"GOCLEAN TOOL-ERROR: {e}")
        return 2
    print(f"GOCLEAN list {cache}\nwould delete {got['old'][0]} files, {got['old'][1] / GB:.1f}GB (unused for {UNUSED_S // 3600}h)\n"
          f"would keep {got['kept'][0]} files, {got['kept'][1] / GB:.1f}GB")
    for x in got["errors"][:5]:
        print(f"not read: {x}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
