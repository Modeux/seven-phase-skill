# -*- coding: utf-8 -*-
"""How long Go packages and their top-level tests took in earlier gate.py runs (stdlib only).

INVARIANT: a hint for ordering and balancing, never a source of what to run: gate.py lists packages and tests afresh
every time. So nothing here raises: a record that is missing, old, busy or broken reads as empty.
"""
import fcntl
import json
import math
import os
import pathlib
import statistics
import tempfile
import time

FILE = "gotimes.json"
KEEP_S = 14 * 86400
KEEP_N = 5
LOCK_WAIT_S = 5


def _read(d):
    try:
        data = json.loads((pathlib.Path(d) / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


def _fresh(samples, now):
    """The last KEEP_N [epoch, seconds] pairs that are young enough; [] for anything of another shape."""
    try:
        pairs = [[float(t), float(s)] for t, s in samples]
    except (TypeError, ValueError, OverflowError):
        return []
    # WHY isfinite: json reads NaN and Infinity, and one of them would unbalance every slice.
    return [[t, s] for t, s in pairs if now - t <= KEEP_S and math.isfinite(s) and s >= 0][-KEEP_N:]


def _clean(packages, now):
    """{pkg: {test: samples}} without stale samples, emptied tests or anything malformed."""
    out = {}
    for pkg, tests in (packages.items() if isinstance(packages, dict) else ()):
        kept = {t: _fresh(s, now) for t, s in (tests.items() if isinstance(tests, dict) else ())}
        kept = {t: s for t, s in kept.items() if s}
        if kept:
            out[pkg] = kept
    return out


def load(d, module, mode):
    """{pkg: {test: median seconds}}; test "" is the whole package."""
    return {pkg: {t: statistics.median(s for _, s in samples) for t, samples in tests.items()}
            for pkg, tests in _clean(_read(d).get(f"{module} {mode}"), time.time()).items()}


def record(d, module, mode, seconds):
    """Add one run's {pkg: {test: seconds}}."""
    now, d = time.time(), pathlib.Path(d)
    try:
        lock = os.open(d / (FILE + ".lock"), os.O_RDWR | os.O_CREAT, 0o644)
    except OSError:
        return
    try:
        deadline = time.monotonic() + LOCK_WAIT_S
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    return
                time.sleep(0.05)
        data = {k: _clean(v, now) for k, v in _read(d).items()}
        mine = data.setdefault(f"{module} {mode}", {})
        for pkg, tests in seconds.items():
            for test, secs in tests.items():
                mine.setdefault(pkg, {}).setdefault(test, []).append([round(now), secs])
        data = {k: _clean(v, now) for k, v in data.items()}
        # WHY a rename: readers take no lock.
        fd, tmp = tempfile.mkstemp(dir=d, prefix=FILE + ".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({k: v for k, v in data.items() if v}, f)
        os.replace(tmp, d / FILE)
    except OSError:
        pass
    finally:
        os.close(lock)
