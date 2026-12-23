# -*- coding: utf-8 -*-
"""dockerslot: a full pool makes callers wait (not fail), --max-wait gives up with 75, --all takes
priority over newcomers, the command's exit code passes through, and leftover testcontainers are removed
before and after a command in the default pool.

Usage: python3 -m unittest discover -s scripts/tests -p 'test_dockerslot.py' -v
"""
import fcntl
import json
import os
import pathlib
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "dockerslot.py"
# WHY a fake: the sweep would otherwise remove real leftovers from the machine running the tests.
FAKE_DOCKER = r'''#!%s
import json, os, pathlib, sys, time
d = pathlib.Path(os.environ["FAKE_DOCKER_DIR"])
with open(d / "docker.log", "a", encoding="utf-8") as f:
    f.write(json.dumps({"argv": sys.argv[1:], "t": time.time()}) + "\n")
if sys.argv[1] == "ps":
    if (d / "ps.fail").exists():
        print("Cannot connect to the Docker daemon")
        sys.exit(1)
    if (d / "ps.txt").exists():
        sys.stdout.write((d / "ps.txt").read_text(encoding="utf-8"))
''' % sys.executable


def tc_row(cid, state, minutes_ago):
    created = time.strftime("%Y-%m-%d %H:%M:%S +0800 CST", time.gmtime(time.time() + 8 * 3600 - minutes_ago * 60))
    return "\t".join([cid, state, created, "true", "c", "", "", ""]) + "\n"


class DockerSlotTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self.tmp.name)
        (self.dir / "bin").mkdir()
        fake = self.dir / "bin" / "docker"
        fake.write_text(FAKE_DOCKER, encoding="utf-8")
        fake.chmod(0o755)
        self.env = {**os.environ, "DOCKERSLOT_DIR": str(self.dir / "slots"), "FAKE_DOCKER_DIR": str(self.dir),
                    "PATH": f"{self.dir / 'bin'}{os.pathsep}{os.environ['PATH']}"}

    def docker_calls(self):
        log = self.dir / "docker.log"
        return [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []

    def tearDown(self):
        self.tmp.cleanup()

    def job(self, name, hold_s, *flags):
        """Start a slot holder that records its start/end wall times as files <name>.start / <name>.end."""
        code = (f"import time,pathlib; d=pathlib.Path({str(self.dir)!r}); "
                f"(d/'{name}.start').write_text(repr(time.time())); time.sleep({hold_s}); "
                f"(d/'{name}.end').write_text(repr(time.time()))")
        p = subprocess.Popen([sys.executable, str(SCRIPT), *flags, "--", sys.executable, "-c", code],
                             env=self.env, stderr=subprocess.PIPE, text=True)
        assert p.stderr is not None
        self.addCleanup(p.stderr.close)
        return p

    def t(self, name, edge):
        return float((self.dir / f"{name}.{edge}").read_text())

    def wait_for(self, name, edge="start", timeout=10):
        end = time.time() + timeout
        while not (self.dir / f"{name}.{edge}").exists():
            self.assertLess(time.time(), end, f"{name}.{edge} never appeared")
            time.sleep(0.05)

    def test_exit_code_passes_through(self):
        r = subprocess.run([sys.executable, str(SCRIPT), "--slots", "1", "--", sys.executable, "-c",
                            "import sys; sys.exit(3)"], env=self.env)
        self.assertEqual(r.returncode, 3)

    def test_full_pool_waits_instead_of_failing(self):
        a = self.job("a", 1.5, "--slots", "1")
        self.wait_for("a")
        b = self.job("b", 0, "--slots", "1")
        self.assertEqual(a.wait(), 0)
        self.assertEqual(b.wait(), 0)
        self.assertGreaterEqual(self.t("b", "start"), self.t("a", "end"))

    def test_free_slots_run_concurrently(self):
        a = self.job("a", 1.5, "--slots", "2")
        self.wait_for("a")
        b = self.job("b", 0, "--slots", "2")
        for p in (a, b):
            self.assertEqual(p.wait(), 0)
        self.assertLess(self.t("b", "start"), self.t("a", "end"))

    def test_gives_up_with_75_and_names_holder(self):
        a = self.job("a", 3, "--slots", "1")
        self.wait_for("a")
        b = self.job("b", 0, "--slots", "1", "--max-wait", "1")
        _, err = b.communicate()
        self.assertEqual(b.returncode, 75)
        self.assertIn("gave up", err)
        self.assertIn(str(a.pid), err)
        self.assertFalse((self.dir / "b.start").exists())
        a.wait()

    def test_all_waits_for_holders_and_newcomers_queue_behind_it(self):
        a = self.job("a", 1.5, "--slots", "2")
        self.wait_for("a")
        full = self.job("full", 1.0, "--slots", "2", "--all")
        time.sleep(0.5)  # full is now waiting on a's slot while holding the gate
        c = self.job("c", 0, "--slots", "2")
        for p in (a, full, c):
            self.assertEqual(p.wait(), 0)
        self.assertGreaterEqual(self.t("full", "start"), self.t("a", "end"))
        self.assertGreaterEqual(self.t("c", "start"), self.t("full", "end"))

    def test_pools_are_independent(self):
        a = self.job("a", 1.5, "--slots", "1", "--pool", "sqlc")
        self.wait_for("a")
        b = self.job("b", 0, "--slots", "1")
        for p in (a, b):
            self.assertEqual(p.wait(), 0)
        self.assertLess(self.t("b", "start"), self.t("a", "end"))

    def test_leftovers_are_removed_before_and_after_the_command(self):
        (self.dir / "ps.txt").write_text(tc_row("exited1", "exited", 5) + tc_row("young1", "running", 2), encoding="utf-8")
        a = self.job("a", 0.5)
        _, err = a.communicate()
        self.assertEqual(a.returncode, 0, err)
        calls = self.docker_calls()
        self.assertEqual([c["argv"][0] for c in calls], ["ps", "rm", "ps", "rm"])
        self.assertEqual([c["argv"][-1] for c in calls if c["argv"][0] == "rm"], ["exited1", "exited1"])
        self.assertLess(calls[1]["t"], self.t("a", "start"))
        self.assertGreater(calls[2]["t"], self.t("a", "end"))
        self.assertIn("dockerslot: removed 1 leftover testcontainers (before the command)", err)
        self.assertIn("dockerslot: removed 1 leftover testcontainers (after the command)", err)

    def test_nothing_left_over_prints_nothing(self):
        a = self.job("a", 0)
        _, err = a.communicate()
        self.assertEqual([c["argv"][0] for c in self.docker_calls()], ["ps", "ps"])
        self.assertEqual(err, "")

    def test_no_sweep_and_other_pools_never_call_docker(self):
        for flags in (("--no-sweep",), ("--pool", "sqlc", "--slots", "1")):
            with self.subTest(flags):
                self.assertEqual(self.job("a", 0, *flags).wait(), 0)
                self.assertEqual(self.docker_calls(), [])

    def test_cleanup_failure_keeps_the_commands_exit_code(self):
        (self.dir / "ps.fail").write_text("", encoding="utf-8")
        r = subprocess.run([sys.executable, str(SCRIPT), "--", sys.executable, "-c", "import sys; sys.exit(3)"],
                           env=self.env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 3)
        self.assertIn("dockerslot: container cleanup failed after the command", r.stderr)

    def test_sweeps_after_a_command_stopped_by_a_forwarded_signal(self):
        a = self.job("a", 30)
        self.wait_for("a")
        a.send_signal(signal.SIGTERM)
        self.assertEqual(a.wait(timeout=10), 128 + signal.SIGTERM)
        self.assertEqual([c["argv"][0] for c in self.docker_calls()], ["ps", "ps"])
        self.assertFalse((self.dir / "a.end").exists())

    def nested(self, outer, inner, code="pass", env=None):
        """dockerslot.py <outer> -- dockerslot.py <inner> -- python -c <code>."""
        return subprocess.run([sys.executable, str(SCRIPT), *outer, "--", sys.executable, str(SCRIPT), *inner, "--",
                               sys.executable, "-c", code], env=env or self.env, capture_output=True, text=True,
                              timeout=60)

    def mark(self):
        p = self.dir / "ran"
        return p, f"import pathlib; pathlib.Path({str(p)!r}).write_text('x')"

    def test_a_wrapped_command_uses_the_wrappers_slot_instead_of_waiting_on_it(self):
        ran, code = self.mark()
        r = self.nested(["--slots", "1", "--no-sweep"], ["--slots", "1", "--max-wait", "1"], code)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(ran.exists())

    def test_three_wrapped_commands_started_together_all_run(self):
        ran = [self.dir / f"ran{i}" for i in range(3)]
        procs = [subprocess.Popen([sys.executable, str(SCRIPT), "--slots", "3", "--no-sweep", "--", sys.executable,
                                   str(SCRIPT), "--slots", "3", "--max-wait", "2", "--", sys.executable, "-c",
                                   f"import pathlib,time; time.sleep(1); pathlib.Path({str(p)!r}).write_text('x')"],
                                  env=self.env) for p in ran]
        self.assertEqual([p.wait(timeout=60) for p in procs], [0, 0, 0])
        self.assertTrue(all(p.exists() for p in ran))

    def test_all_inside_a_one_slot_wrapper_exits_2_at_once_without_running(self):
        ran, code = self.mark()
        t0 = time.monotonic()
        r = self.nested(["--slots", "2", "--no-sweep"], ["--slots", "2", "--all", "--max-wait", "20"], code)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("inside a dockerslot wrapper", r.stderr)
        self.assertFalse(ran.exists())
        self.assertLess(time.monotonic() - t0, 10)

    def test_all_inside_an_all_wrapper_runs(self):
        ran, code = self.mark()
        r = self.nested(["--slots", "2", "--all", "--no-sweep"], ["--slots", "2", "--all", "--max-wait", "1"], code)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(ran.exists())

    def busy_holder(self):
        """Another process holding the only default-pool slot until the test ends."""
        a = self.job("a", 60, "--slots", "1", "--no-sweep")
        self.addCleanup(a.wait)
        self.addCleanup(a.terminate)
        self.wait_for("a")
        return a

    def test_a_wrapper_of_another_pool_does_not_count(self):
        self.busy_holder()
        r = self.nested(["--pool", "sqlc", "--slots", "1"], ["--slots", "1", "--no-sweep", "--max-wait", "0.5"])
        self.assertEqual(r.returncode, 75, r.stderr)

    def test_a_claim_whose_holder_no_longer_holds_the_slot_is_ignored(self):
        gone = subprocess.Popen([sys.executable, "-c", "pass"])
        gone.wait()
        self.busy_holder()
        for claim in (f"docker:{gone.pid}", "docker:0", "docker:x", "docker"):
            with self.subTest(claim):
                r = subprocess.run([sys.executable, str(SCRIPT), "--slots", "1", "--no-sweep", "--max-wait", "0.5",
                                    "--", sys.executable, "-c", "pass"], env={**self.env, "DOCKERSLOT_HELD": claim},
                                   capture_output=True, text=True, timeout=60)
                self.assertEqual(r.returncode, 75, r.stderr)

    def test_the_command_gets_the_claim_and_keeps_other_pools(self):
        out = self.dir / "env"
        r = subprocess.run([sys.executable, str(SCRIPT), "--pool", "sqlc", "--slots", "1", "--", sys.executable, "-c",
                            f"import os,pathlib; pathlib.Path({str(out)!r}).write_text(os.environ['DOCKERSLOT_HELD'])"],
                           env={**self.env, "DOCKERSLOT_HELD": "docker:123,sqlc:456"}, capture_output=True, text=True,
                           timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        held = out.read_text().split(",")
        self.assertIn("docker:123", held)
        self.assertNotIn("sqlc:456", held)
        self.assertEqual(len([x for x in held if x.startswith("sqlc:")]), 1)



class InProcessTest(unittest.TestCase):
    """gate.py takes and gives back slots many times inside one process."""

    def setUp(self):
        sys.path.insert(0, str(SCRIPT.parent))
        self.addCleanup(sys.path.remove, str(SCRIPT.parent))
        import dockerslot
        self.slot = dockerslot
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name)

    def take(self, take_all=False, max_wait=0.2, **kw):
        return self.slot.acquire(self.dir, "p", 2, take_all, max_wait, ["x"], announce=False, **kw)

    def open_fds(self):
        return len(os.listdir("/dev/fd"))

    def test_every_slot_can_be_taken_again_after_release(self):
        first = self.take(take_all=True)
        self.assertIsNotNone(first)
        self.assertIsNone(self.take(take_all=True))
        self.slot.release(first)
        again = self.take(take_all=True)
        self.assertIsNotNone(again, "the pool's all-lock stayed held after release")
        self.slot.release(again)
        one = self.take()
        self.assertIsNotNone(one, "a single slot could not start after an all-holder released")
        self.slot.release(one)

    def test_no_descriptor_is_left_open_on_any_way_out(self):
        before = self.open_fds()
        for take_all in (False, True):
            held = self.take(take_all=take_all)
            self.slot.release(held)
            self.assertEqual(self.open_fds(), before, f"take_all={take_all}")
        held = self.take(take_all=True)
        self.assertIsNone(self.take())
        self.assertIsNone(self.take(take_all=True))
        self.slot.release(held)
        self.assertEqual(self.open_fds(), before)

    def borrow(self, want=2, d=None):
        return self.slot.borrow(d or self.dir, "p", 3, want, ["extra"])

    def take3(self, take_all=False, **kw):
        return self.slot.acquire(self.dir, "p", 3, take_all, 0.2, ["x"], announce=False, **kw)

    def busy(self):
        return len(self.slot.holders(self.dir, "p", 3))

    def test_borrowing_takes_free_slots_up_to_what_was_asked_and_never_waits(self):
        mine = self.take3()
        one = self.borrow(want=1)
        self.assertEqual((len(one), self.busy()), (1, 2))
        rest = self.borrow()
        self.assertEqual((len(rest), self.busy()), (1, 3))
        self.assertIn("extra", self.slot.holders(self.dir, "p", 3)[2])
        t0 = time.monotonic()
        self.assertEqual(self.borrow(), [])
        self.assertLess(time.monotonic() - t0, 0.5)
        self.slot.release(mine + one + rest)
        self.assertEqual(self.busy(), 0)

    def test_nothing_is_borrowed_while_someone_queues(self):
        for take_all in (False, True):
            with self.subTest(take_all=take_all):
                full = [self.take3() for _ in range(3)]
                queued, got = threading.Event(), []

                def polled():
                    queued.set()
                    return False

                t = threading.Thread(target=lambda: got.append(self.slot.acquire(
                    self.dir, "p", 3, take_all, 20, ["queued"], announce=False, stop=polled)))
                t.start()
                self.assertTrue(queued.wait(5))
                # Two slots come free between two polls of the queue: they are the queue's, not the borrower's.
                self.slot.release(full[0] + full[1])
                self.assertEqual(self.borrow(), [])
                self.slot.release(full[2])
                t.join(10)
                self.assertEqual(len(got), 1)
                self.slot.release(got[0])
                extra = self.borrow()
                self.assertEqual(len(extra), 2, "the queue is over, so borrowing works again")
                self.slot.release(extra)

    def test_borrowing_leaves_no_descriptor_open_and_an_unusable_directory_lends_nothing(self):
        before = self.open_fds()
        self.slot.release(self.borrow())
        full = [self.take3() for _ in range(3)]
        self.assertEqual(self.borrow(), [])
        for held in full:
            self.slot.release(held)
        self.assertEqual(self.borrow(d=self.dir / "nope"), [])
        self.assertEqual(self.open_fds(), before)

    def test_a_waiter_is_marked_before_it_sleeps_even_when_a_borrower_is_looking(self):
        held = [self.take3() for _ in range(3)]
        queue = self.slot.open_lock(self.dir / "p-queue.lock")
        self.addCleanup(os.close, queue)
        self.assertTrue(self.slot.try_lock(queue, fcntl.LOCK_EX))
        with unittest.mock.patch.object(self.slot, "POLL_S", 3):
            t = threading.Thread(target=lambda: self.slot.release(self.slot.acquire(
                self.dir, "p", 3, False, 20, ["queued"], announce=False)))
            t.start()
            time.sleep(0.05)
            fcntl.flock(queue, fcntl.LOCK_UN)
            time.sleep(0.5)
            self.slot.release(held[0])
            self.assertEqual(self.borrow(), [], "the waiter slept without a mark and lost the slot")
            t.join(10)
        self.slot.release(held[1] + held[2])

    def test_an_error_while_waiting_gives_back_what_was_already_taken(self):
        one, before = self.take3(), self.open_fds()
        real = self.slot.open_lock

        for take_all, no in ((True, "queue"), (False, "queue"), (True, "p-1"), (False, "p-all")):
            with self.subTest(take_all=take_all, no=no):
                def refuse(path):
                    if no in str(path):
                        raise OSError(24, "Too many open files")
                    return real(path)

                full = [] if take_all else [self.take3(), self.take3()]
                with unittest.mock.patch.object(self.slot, "open_lock", refuse), self.assertRaises(OSError):
                    self.take3(take_all)
                for held in full:
                    self.slot.release(held)
                self.assertEqual((self.open_fds(), self.busy()), (before, 1))
        self.slot.release(one)

    def test_stop_ends_the_wait_before_max_wait(self):
        held = self.take(take_all=True)
        self.addCleanup(self.slot.release, held)
        t0 = time.monotonic()
        self.assertIsNone(self.take(max_wait=30, stop=lambda: True))
        self.assertLess(time.monotonic() - t0, 5)


if __name__ == "__main__":
    unittest.main()
