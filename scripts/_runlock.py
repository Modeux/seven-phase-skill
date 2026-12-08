# -*- coding: utf-8 -*-
"""Mark a gate.py／mutate.py run as the live writer of its --out, and wait for that run in one blocking call.

A run calls hold(out) first; `<out>.running` stays locked until the process exits, however it exits. wait(out)
blocks until no live run holds it, so a caller sleeps inside one tool call instead of polling with ls／date／tail.
"""
import fcntl
import json
import os
import pathlib
import time

# WHY: Workflow agents and subagents cache their prompt for 5 minutes. A wait that returns before that keeps the
# next turn a cache read; one that runs past it makes the next turn rewrite the whole context, which costs about as
# much as eight polling turns. Callers that still see AWAIT-RUNNING just call again.
DEFAULT_MAX_S = 270
# WHY: a caller launches the run in the background and awaits in its next tool call; the run creates its lock
# within a second of starting even on a loaded machine. Past this the --out is almost surely wrong.
START_GRACE_S = 30
POLL_S = 0.25
EXIT_STILL_RUNNING = 124

_held = {}


class Busy(Exception):
    """Another live process holds this --out."""


def running_path(out):
    return pathlib.Path(str(out) + ".running")


def hold(out):
    """Become the live writer of out until this process exits. Raises Busy when another live run holds it."""
    path = running_path(out)
    path.parent.mkdir(parents=True, exist_ok=True)
    # INVARIANT: lock a private file, write who holds it, then rename it into place. A waiter therefore only ever
    # opens a locked file or a finished run's file; creating the final path first would let a waiter lock it in the
    # gap before the run does and report the run as ended before it began.
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    fd = os.open(tmp, os.O_RDWR | os.O_CREAT | os.O_TRUNC, 0o644)
    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    info = {"pid": os.getpid(), "started": time.time()}
    os.write(fd, json.dumps(info).encode("utf-8"))
    os.fsync(fd)
    # INVARIANT: check-then-replace under one mutex, or two runs starting together both see no live holder and
    # both write the same --out.
    mx = os.open(path.with_name(path.name + ".mx"), os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(mx, fcntl.LOCK_EX)
        holder = _live_holder(path)
        if holder is not None:
            os.close(fd)
            tmp.unlink()
            raise Busy(f"another run is still writing {out} ({describe(holder)}); give this run its own --out")
        os.replace(tmp, path)
    finally:
        os.close(mx)
    _held[str(path)] = fd
    return info


def _live_holder(path):
    """The info of the live process holding path, or None."""
    try:
        fd = os.open(path, os.O_RDONLY)
    except FileNotFoundError:
        return None
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        return None
    except BlockingIOError:
        return _read_info(fd)
    finally:
        os.close(fd)


def holds(out):
    return str(running_path(out)) in _held


def _read_info(path_or_fd):
    try:
        if isinstance(path_or_fd, int):
            os.lseek(path_or_fd, 0, os.SEEK_SET)
            data = os.read(path_or_fd, 4096)
        else:
            data = pathlib.Path(path_or_fd).read_bytes()
        return json.loads(data.decode("utf-8"))
    except (OSError, ValueError):
        return {}


def describe(info):
    if not info:
        return "holder unknown"
    started = time.strftime("%H:%M:%S", time.localtime(info.get("started", 0)))
    return f"pid {info.get('pid', '?')}, started {started}"


def wait(out, max_s=DEFAULT_MAX_S, clock=time.monotonic, sleep=time.sleep):
    """Block until no live run holds out, at most max_s seconds.

    Returns (state, info): 'ended' (the holder exited: read its summary), 'running' (still held at max_s) or
    'no-run' (nothing ever held out within the start grace).
    """
    path = running_path(out)
    deadline = clock() + max_s
    grace_end = clock() + min(START_GRACE_S, max_s)
    while True:
        try:
            fd = os.open(path, os.O_RDONLY)
        except FileNotFoundError:
            if clock() >= grace_end:
                return "no-run", {}
            sleep(POLL_S)
            continue
        try:
            while True:
                try:
                    fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if clock() >= deadline:
                        return "running", _read_info(fd)
                    sleep(POLL_S)
            # INVARIANT: a new run at the same --out renames its own lock file over the old one. An unlocked file
            # that is no longer at the path belongs to an earlier run, so look again rather than report that run.
            try:
                same = os.fstat(fd).st_ino == os.stat(path).st_ino
            except FileNotFoundError:
                same = False
            if same:
                return "ended", _read_info(fd)
        finally:
            os.close(fd)


def fresh(summary_path, info):
    """True when summary_path was written by the run described by info (not left by an earlier run)."""
    try:
        written = os.stat(summary_path).st_mtime
    except FileNotFoundError:
        return False
    # WHY: no slack. On a filesystem with whole-second mtimes a fresh summary can read as stale, which reports
    # AWAIT-ENDED (rerun); slack would instead let a run killed early inherit an earlier run's verdict.
    return written >= info.get("started", float("inf"))
