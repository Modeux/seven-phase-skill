# -*- coding: utf-8 -*-
"""_runlock: a waiter never reports an earlier run at the same --out as the one it is waiting for.

Usage: python3 -m unittest discover -s scripts/tests -p 'test_runlock.py' -v
"""
import fcntl
import os
import pathlib
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

SCRIPTS = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
import _runlock  # noqa: E402

HOLD = ("import sys, time; sys.path.insert(0, sys.argv[1]); import _runlock; _runlock.hold(sys.argv[2]); "
        "print('held', flush=True); time.sleep(float(sys.argv[3]))")


class WaitTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.out = os.path.join(os.path.realpath(d.name), "run.out")

    def holder(self, seconds):
        p = subprocess.Popen([sys.executable, "-c", HOLD, str(SCRIPTS), self.out, str(seconds)],
                             stdout=subprocess.PIPE, text=True)
        self.addCleanup(p.stdout.close)
        self.addCleanup(lambda: p.poll() is None and p.kill())
        self.assertEqual(p.stdout.readline().strip(), "held")
        return p

    def test_waiter_holding_an_earlier_runs_file_waits_for_the_run_that_replaced_it(self):
        earlier = self.holder(0)
        earlier.wait(timeout=10)
        real_flock = fcntl.flock
        later = []

        def flock(fd, op):
            real_flock(fd, op)
            # WHY: the new run takes over the path right after the waiter locked the earlier run's file.
            if op & fcntl.LOCK_SH and not later:
                later.append(self.holder(1.5))

        t0 = time.monotonic()
        with mock.patch.object(_runlock.fcntl, "flock", flock):
            state, info = _runlock.wait(self.out, 20)
        self.assertEqual(state, "ended")
        self.assertEqual(info.get("pid"), later[0].pid)
        self.assertGreaterEqual(time.monotonic() - t0, 1.0)


if __name__ == "__main__":
    unittest.main()
