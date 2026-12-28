# -*- coding: utf-8 -*-
"""Run a command only while holding one of N machine-wide slots, so parallel agents share Docker
without being dispatched in waves.

Usage:
  python3 dockerslot.py -- env -u GOROOT go test -C <tree>/backend-golang -tags integration -run X ./internal/foo/
  python3 dockerslot.py --all --max-wait 1800 -- <full run that is not gate.py>  # every slot; newcomers queue behind it
  python3 dockerslot.py --pool sqlc --slots 1 -- just sqlc
  python3 dockerslot.py --status                                            # who holds what

gate.py takes its own slot, and so do mutate.py and recv.py through it: do not wrap them.
A command run while a slot is held gets $DOCKERSLOT_HELD (pool:pid). A dockerslot.py or gate.py inside it whose
slot files still show that pid holding the same pool uses the wrapper's slot and queues for none; --all inside a
wrapper that holds one slot exits 2 at once (gate.py: TOOL-ERROR) instead of waiting on its own parent.

Exit code is the command's. 75 = gave up waiting (--max-wait); stderr names the holders.
In the default pool, leftover testcontainers (see _dockerclean.py) are removed once the slot is held and again when
the command ends, with one stderr line when any were; the command's own containers count as soon as it has exited.
A cleanup failure never changes the exit code. --no-sweep turns this off for callers that sweep themselves (gate.py).
Slots are flock'd files under $DOCKERSLOT_DIR (default ~/.cache/seven-phase/dockerslot); a crashed holder
releases its slot when its process dies. Slot count: --slots, else $DOCKERSLOT_SLOTS, else 6.
gate.py holds its frontend pools (`fe`, `fe-narrow`) in its own process through acquire() and release().
"""
import argparse
import fcntl
import json
import os
import pathlib
import signal
import subprocess
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import _dockerclean  # noqa: E402

DEFAULT_POOL = "docker"
# WHY 6: at 3, sessions waited about 30 h in 14 days for a slot (to 12-28). Probed 12-28 on ten packages: 8 at once took
# 65 s against 98 s for 3 at once, with the same reds, no testcontainers error and 2 of the VM's 12 GB; each package took
# a quarter longer, so 6 leaves CPU for the frontend runs beside it. Raise it only after a probe.
# INVARIANT: a slot is sized for one test binary and its postgres. A job that needs GBs gets a pool of its own as well
# (gate.py LINT_POOL), or six of them outgrow the VM.
DEFAULT_SLOTS = 6
EX_TEMPFAIL = 75
POLL_S = 1.0
QUEUE_TRIES, QUEUE_RETRY_S = 50, 0.01
# INVARIANT: a holder hands its command `pool:pid` entries here; inherited() believes one only while the slot files
# show that pid holding the pool, so a dead holder or another DOCKERSLOT_DIR never counts. gate.py reads it too.
HELD_ENV = "DOCKERSLOT_HELD"


def slot_dir():
    return pathlib.Path(os.environ.get("DOCKERSLOT_DIR") or pathlib.Path.home() / ".cache/seven-phase/dockerslot")


def open_lock(path):
    return os.open(path, os.O_RDWR | os.O_CREAT, 0o644)


def try_lock(fd, mode):
    try:
        fcntl.flock(fd, mode | fcntl.LOCK_NB)
        return True
    except BlockingIOError:
        return False


def holders(d, pool, slots):
    out = []
    for i in range(slots):
        p = d / f"{pool}-{i}.lock"
        fd = open_lock(p)
        try:
            if try_lock(fd, fcntl.LOCK_EX):
                fcntl.flock(fd, fcntl.LOCK_UN)
                continue
            info = p.read_text(encoding="utf-8").strip()
            out.append(f"slot {i + 1}: {info or '(held, no info)'}")
        finally:
            os.close(fd)
    return out


def write_holder(fd, cmd):
    info = json.dumps({"pid": os.getpid(), "since": time.strftime("%H:%M:%S"), "cwd": os.getcwd(),
                       "cmd": " ".join(cmd)[:200]}, ensure_ascii=False)
    os.ftruncate(fd, 0)
    os.lseek(fd, 0, os.SEEK_SET)
    os.write(fd, info.encode("utf-8"))


def release(fds):
    """Give back what acquire() returned."""
    for fd in fds:
        os.close(fd)


def _holder_pid(path):
    """The pid written in a slot file that is locked right now, else None."""
    if not path.exists():
        return None
    fd = open_lock(path)
    try:
        if try_lock(fd, fcntl.LOCK_EX):
            fcntl.flock(fd, fcntl.LOCK_UN)
            return None
        try:
            return str(json.loads(path.read_text(encoding="utf-8")).get("pid"))
        except (OSError, ValueError, AttributeError):
            return None
    finally:
        os.close(fd)


def inherited(pool, d, slots):
    """'all' or 'one' when a dockerslot wrapper above this process holds `pool` in `d` right now, else None."""
    claimed = {pid for name, _, pid in (x.strip().partition(":") for x in os.environ.get(HELD_ENV, "").split(","))
               if name == pool and pid.isdigit()}
    if not claimed:
        return None
    mine = sum(_holder_pid(pathlib.Path(d) / f"{pool}-{i}.lock") in claimed for i in range(slots))
    return None if mine == 0 else "all" if mine == slots else "one"


def held_env(pool):
    """os.environ plus this process's claim on `pool`, for the command it runs while holding it."""
    others = [x.strip() for x in os.environ.get(HELD_ENV, "").split(",")
              if x.strip() and x.strip().partition(":")[0] != pool]
    return {**os.environ, HELD_ENV: ",".join(others + [f"{pool}:{os.getpid()}"])}


def acquire(d, pool, slots, take_all, max_wait, cmd, stop=None, announce=True):
    """Return the held fds (release() them), or None after max_wait seconds or once stop() is true."""
    deadline = time.monotonic() + max_wait
    gate, fds, queue = None, [], None
    announced = not announce

    def wait_once():
        nonlocal announced, queue
        if queue is None:
            # INVARIANT: held shared for as long as this caller waits; borrow() reads it as "someone is queueing".
            # A waiter shows nowhere else: it only looks at the slots once per POLL_S.
            queue = open_lock(d / f"{pool}-queue.lock")
        # WHY more than one try: borrow() holds it exclusively for a few milliseconds, and a waiter that went to
        # sleep unmarked would lose the next free slot to another borrower. Taking it again while held is a no-op.
        for _ in range(QUEUE_TRIES):
            if try_lock(queue, fcntl.LOCK_SH):
                break
            time.sleep(QUEUE_RETRY_S)
        if not announced:
            busy = holders(d, pool, slots)
            print(f"dockerslot: waiting for {'all ' if take_all else ''}{pool} slot(s); "
                  f"{len(busy)}/{slots} busy" + "".join(f"\n  {h}" for h in busy), file=sys.stderr)
            announced = True
        if time.monotonic() >= deadline or (stop is not None and stop()):
            return False
        time.sleep(POLL_S)
        return True

    def give_up():
        release([gate] + fds)
        return None

    # INVARIANT: every fd opened here is either returned or closed. gate.py takes slots several times in one
    # process, and flock is per open file: a leftover locked fd would make that process wait on itself.
    try:
        gate = open_lock(d / f"{pool}-all.lock")
        for i in range(slots):
            fds.append(open_lock(d / f"{pool}-{i}.lock"))
        if take_all:
            # INVARIANT: the gate is taken exclusively before the slots, and single-slot callers need it
            # shared to start — so a waiting --all blocks newcomers instead of starving behind them.
            while not try_lock(gate, fcntl.LOCK_EX):
                if not wait_once():
                    return give_up()
            for fd in fds:
                while not try_lock(fd, fcntl.LOCK_EX):
                    if not wait_once():
                        return give_up()
                write_holder(fd, cmd)
            return [gate] + fds
        while True:
            if try_lock(gate, fcntl.LOCK_SH):
                for fd in fds:
                    if try_lock(fd, fcntl.LOCK_EX):
                        write_holder(fd, cmd)
                        release([gate] + [x for x in fds if x != fd])
                        return [fd]
                fcntl.flock(gate, fcntl.LOCK_UN)
            if not wait_once():
                return give_up()
    except BaseException:
        release(([] if gate is None else [gate]) + fds)
        raise
    finally:
        if queue is not None:
            os.close(queue)


def borrow(d, pool, slots, want, cmd):
    """Up to `want` more slots for a caller that already holds one, as fds to release(); [] rather than ever wait."""
    # INVARIANT: only slots nobody is waiting for. The queue file refuses while any caller waits, the all-lock
    # while a full run waits or runs; both are asked before a slot is touched. Anything unreadable lends nothing.
    asked, got = [], []
    try:
        asked.append(open_lock(d / f"{pool}-queue.lock"))
        if not try_lock(asked[0], fcntl.LOCK_EX):
            return []
        asked.append(open_lock(d / f"{pool}-all.lock"))
        if not try_lock(asked[1], fcntl.LOCK_SH):
            return []
        for i in range(slots):
            if len(got) >= want:
                break
            fd = open_lock(d / f"{pool}-{i}.lock")
            if try_lock(fd, fcntl.LOCK_EX):
                got.append(fd)
                write_holder(fd, cmd)
            else:
                os.close(fd)
        return got
    except OSError:
        release(got)
        return []
    finally:
        release(asked)


def sweep(moment):
    n, err = _dockerclean.sweep_quietly()
    if n:
        print(f"dockerslot: removed {n} leftover testcontainers ({moment} the command)", file=sys.stderr)
    if err:
        print(f"dockerslot: container cleanup failed {moment} the command: {err}", file=sys.stderr)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pool", default=DEFAULT_POOL, help="independent slot pool name (default: docker)")
    ap.add_argument("--slots", type=int, default=int(os.environ.get("DOCKERSLOT_SLOTS") or DEFAULT_SLOTS))
    ap.add_argument("--all", action="store_true", help="hold every slot of the pool (full integration gate)")
    ap.add_argument("--max-wait", type=float, default=300, help="seconds to wait before exit 75 (default 300)")
    ap.add_argument("--status", action="store_true", help="print current holders and exit")
    ap.add_argument("--no-sweep", action="store_true", help="do not remove leftover testcontainers before and after")
    ap.add_argument("cmd", nargs=argparse.REMAINDER)
    a = ap.parse_args()
    cmd = a.cmd[1:] if a.cmd[:1] == ["--"] else a.cmd
    if a.slots < 1:
        ap.error("--slots must be >= 1")
    d = slot_dir()
    d.mkdir(parents=True, exist_ok=True)
    if a.status:
        busy = holders(d, a.pool, a.slots)
        print(f"{a.pool}: {len(busy)}/{a.slots} busy" + "".join(f"\n  {h}" for h in busy))
        return 0
    if not cmd:
        ap.error("missing command after --")

    have = inherited(a.pool, d, a.slots)
    if have == "one" and a.all:
        print(f"dockerslot: --all needs every {a.pool} slot, but this command already runs inside a dockerslot "
              f"wrapper that holds one; run it outside that wrapper", file=sys.stderr)
        return 2
    if have:
        # WHY: the wrapper above holds this pool for its whole command, this one included, and its sweeps bracket
        # it. A second slot costs one more per nested run, and once wrappers hold every slot the commands inside
        # wait on each other until --max-wait (three wrapped integration runs started together all gave up).
        os.execvp(cmd[0], cmd)

    t0 = time.monotonic()
    fds = acquire(d, a.pool, a.slots, a.all, a.max_wait, cmd)
    if fds is None:
        busy = holders(d, a.pool, a.slots)
        print(f"dockerslot: gave up after {a.max_wait:.0f}s; {len(busy)}/{a.slots} {a.pool} slots busy"
              + "".join(f"\n  {h}" for h in busy) + "\nretry, or ask the parent session", file=sys.stderr)
        return EX_TEMPFAIL
    waited = time.monotonic() - t0
    if waited >= POLL_S:
        print(f"dockerslot: got {'all ' if a.all else ''}{a.pool} slot(s) after {waited:.0f}s", file=sys.stderr)

    # WHY only the default pool: that is where integration tests run; the sqlc pool starts no testcontainers.
    sweeping = a.pool == DEFAULT_POOL and not a.no_sweep
    if sweeping:
        sweep("before")
    child = subprocess.Popen(cmd, env=held_env(a.pool))

    def forward(sig, _frame):
        child.send_signal(sig)

    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, forward)
    try:
        rc = child.wait()
    finally:
        # INVARIANT: after the command on every way out, a forwarded signal included. Its own containers are
        # leftovers by now: the process that owned them has exited.
        if sweeping:
            sweep("after")
    return 128 - rc if rc < 0 else rc


if __name__ == "__main__":
    sys.exit(main())
