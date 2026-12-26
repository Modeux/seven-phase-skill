# -*- coding: utf-8 -*-
"""_goclean: only cache entries nobody used for 8 hours go, one clean at a time, and no gate result ever depends on it.

Every cache here is a fake one in a temp directory; the real one is never read. The $TMPDIR/go-build* side is in
test_cleanup.py.

Usage: python3 -m unittest discover -s scripts/tests -p 'test_goclean.py' -v
"""
import concurrent.futures
import fcntl
import os
import pathlib
import signal
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from _gate_fakes import SCRIPTS, Harness, go_replay, text_replay  # noqa: E402
from test_mutate import MutateHarness  # noqa: E402

import _goclean  # noqa: E402  (_gate_fakes puts scripts/ on the path)

LOGGER = "./internal/logger"
README = "This directory holds cached build artifacts from the Go build system.\nRun \"go clean -cache\" ...\n"
OLD_H, YOUNG_H = 9.5, 7.0


def age(path, hours):
    t = time.time() - hours * 3600
    os.utime(path, (t, t), follow_symlinks=False)
    return path


def wait_until(cond, seconds=20):
    end = time.time() + seconds
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


class FakeCache:
    """A Go cache with one old and one young entry of each kind, and everything a clean must not touch, all old."""

    def __init__(self, root):
        self.root = root
        root.mkdir()
        self.untouched = []
        for name, body in (("README", README), ("trim.txt", "1\n"), ("testexpire.txt", "1\n")):
            (root / name).write_text(body, encoding="utf-8")
            self.untouched.append(root / name)
        self.old = [self.entry("00", "aa-a", OLD_H), self.entry("ff", "bb-d", OLD_H), self.entry("3c", "cc-d", 24 * 6)]
        self.young = [self.entry("00", "dd-a", YOUNG_H), self.entry("ff", "ee-d", 0)]
        self.untouched += [self.entry("00", "notes.txt", OLD_H), self.entry("fuzz", "ff-d", OLD_H),
                           self.entry("0", "ff-a", OLD_H), self.entry("abc", "ff-a", OLD_H), self.entry("zz", "ff-a", OLD_H)]
        program = root / "00" / "gg-d"
        program.mkdir()
        self.untouched += [age(program / "tool", OLD_H) if (program / "tool").write_text("x") else None, program]
        link = root / "00" / "hh-d"
        link.symlink_to(root / "README")
        self.untouched.append(link)
        for p in self.untouched:
            age(p, OLD_H)

    def entry(self, sub, name, hours, body="x" * 5000):
        p = self.root / sub / name
        p.parent.mkdir(exist_ok=True)
        p.write_text(body, encoding="utf-8")
        return age(p, hours)

    def left(self, paths):
        return [p for p in paths if os.path.lexists(p)]


class SweepTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = pathlib.Path(os.path.realpath(tmp.name))
        self.cache = FakeCache(self.tmp / "cache")

    def test_only_entries_unused_for_eight_hours_go(self):
        got = _goclean.sweep(self.cache.root, remove=True)
        self.assertEqual(self.cache.left(self.cache.old), [])
        self.assertEqual(self.cache.left(self.cache.young), self.cache.young)
        self.assertEqual((got["old"][0], got["kept"][0], got["errors"]), (3, 2, []))
        self.assertGreater(got["old"][1], 0)

    def test_everything_that_is_not_a_cache_entry_stays_however_old(self):
        _goclean.sweep(self.cache.root, remove=True)
        self.assertEqual(self.cache.left(self.cache.untouched), self.cache.untouched)
        self.assertEqual((self.cache.root / "00/gg-d/tool").read_text(), "x")

    def test_an_mtime_go_may_not_have_refreshed_yet_counts_as_used(self):
        # Go refreshes the mtime at most once an hour, so 8.5 hours can mean "used 7.5 hours ago".
        edge = self.cache.entry("00", "ii-d", 8.5)
        _goclean.sweep(self.cache.root, remove=True)
        self.assertTrue(edge.exists())

    def test_listing_counts_the_same_and_deletes_nothing(self):
        listed = _goclean.sweep(self.cache.root, remove=False)
        self.assertEqual(self.cache.left(self.cache.old), self.cache.old)
        self.assertEqual(listed, _goclean.sweep(self.cache.root, remove=True))

    def test_an_entry_that_cannot_be_deleted_is_reported_and_the_rest_still_go(self):
        locked = self.cache.root / "3c"
        locked.chmod(0o500)
        self.addCleanup(locked.chmod, 0o700)
        got = _goclean.sweep(self.cache.root, remove=True)
        self.assertEqual(self.cache.left(self.cache.old), [self.cache.old[2]])
        self.assertEqual((got["old"][0], got["kept"][0], len(got["errors"])), (2, 3, 1))


class CleanHarness(Harness):
    def setUp(self):
        super().setUp()
        self.cache = FakeCache(self.tmp / "cache")
        self.log = self.tmp / "slots" / _goclean.LOG_NAME
        self.fake_go("go_green")
        self.log.unlink()

    def fake_go(self, replay, env_answer=None, **env_extra):
        answer = {"text": f"{self.cache.root if env_answer is None else env_answer}\n", **env_extra}
        self.fake(go={"argv": [{"has": ["env", "GOCACHE"], "use": answer}], **go_replay(replay)})

    def lines(self):
        return self.log.read_text(encoding="utf-8").splitlines() if self.log.exists() else []

    def clean(self):
        return subprocess.run([sys.executable, str(SCRIPTS / "_goclean.py"), "clean", "--log", str(self.log), "--cwd",
                               str(self.tree / "backend-golang")], env=self.env, capture_output=True, text=True, timeout=60)

    def make_due(self, text="2026-01-01 00:00:00 was=0.0GB removed=0.0GB/0 kept=0.0GB/0 0s\n"):
        self.log.parent.mkdir(exist_ok=True)
        self.log.write_text(text, encoding="utf-8")
        return age(self.log, 3.1)


class CleanTest(CleanHarness):
    def test_a_clean_leaves_one_line_with_the_size_before_it(self):
        self.assertEqual(self.clean().returncode, 0)
        self.assertEqual(self.cache.left(self.cache.old), [])
        self.assertEqual(len(self.lines()), 1)
        self.assertRegex(self.lines()[0], r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d was=0\.0GB removed=0\.0GB/3 kept=0\.0GB/2 \d+s$")

    def test_a_second_clean_within_three_hours_does_nothing(self):
        self.make_due()
        age(self.log, 2.9)
        self.clean()
        self.assertEqual(self.cache.left(self.cache.old), self.cache.old)
        self.assertEqual(len(self.lines()), 1)

    def test_a_stamp_from_a_clock_that_was_ahead_does_not_stop_cleaning_for_good(self):
        self.make_due()
        age(self.log, -24)
        self.clean()
        self.assertEqual(self.cache.left(self.cache.old), [])

    def test_a_clean_that_finds_another_one_at_work_leaves_at_once(self):
        self.make_due()
        with open(self.log, "a", encoding="utf-8") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            self.assertEqual(self.clean().returncode, 0)
        self.assertEqual(self.cache.left(self.cache.old), self.cache.old)
        self.assertEqual(len(self.lines()), 1)

    def test_of_many_started_together_exactly_one_cleans(self):
        with concurrent.futures.ThreadPoolExecutor(6) as pool:
            list(pool.map(lambda _: self.clean(), range(6)))
        self.assertEqual(len(self.lines()), 1)
        self.assertEqual(self.cache.left(self.cache.old), [])

    def test_a_clean_killed_halfway_is_not_started_again_by_the_next_run(self):
        self.make_due()
        self.fake_go("go_green", sleep=30)
        p = subprocess.Popen([sys.executable, str(SCRIPTS / "_goclean.py"), "clean", "--log", str(self.log), "--cwd",
                              str(self.tree / "backend-golang")], env=self.env, start_new_session=True)
        self.addCleanup(p.wait)
        self.assertTrue(wait_until(lambda: self.calls("go")))
        os.killpg(p.pid, signal.SIGKILL)
        p.wait()
        self.fake_go("go_green")
        self.clean()
        self.assertEqual(self.cache.left(self.cache.old), self.cache.old)

    def test_a_folder_that_is_not_a_go_cache_is_never_cleaned(self):
        (self.cache.root / "README").write_text("my notes\n", encoding="utf-8")
        for answer in (str(self.cache.root), "off", "", str(self.tmp / "nowhere"), "cache"):
            with self.subTest(answer):
                self.make_due()
                self.fake_go("go_green", env_answer=answer)
                self.clean()
                self.assertEqual(self.cache.left(self.cache.old), self.cache.old)
                self.assertIn(" FAILED: ", self.lines()[-1])

    def test_list_shows_the_counts_and_deletes_nothing(self):
        r = subprocess.run([sys.executable, str(SCRIPTS / "_goclean.py"), "list"], env=self.env, capture_output=True,
                           text=True, timeout=60, cwd=str(self.tree / "backend-golang"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("would delete 3 files", r.stdout)
        self.assertIn("would keep 2 files", r.stdout)
        self.assertEqual(self.cache.left(self.cache.old), self.cache.old)
        self.assertFalse(self.log.exists())


class GateTest(CleanHarness):
    def go(self, *args):
        return self.gate("go", "--tree", self.tree, *(args or ("--pkg", LOGGER)))

    def test_a_go_run_cleans_in_the_background(self):
        r = self.go()
        self.assertEqual((r.returncode, r.stderr), (0, ""), r.stdout)
        self.assertTrue(wait_until(self.lines))
        self.assertEqual(self.cache.left(self.cache.old), [])
        self.assertEqual(self.cache.left(self.cache.young), self.cache.young)
        self.assertNotIn("go cache", r.stdout)

    def test_the_gate_does_not_wait_for_the_clean(self):
        # WHY it proves more than speed: self.gate reads the pipe to its end, which a clean holding it would delay.
        self.fake_go("go_green", sleep=4)
        r = self.go()
        self.assertEqual((r.returncode, self.lines()), (0, []), r.stdout)
        self.assertTrue(wait_until(self.lines))

    def test_a_failing_clean_changes_neither_exit_code_nor_verdict_and_is_told_once_per_run(self):
        for replay, code, verdict in (("go_green", 0, "GREEN"), ("go_red", 1, "RED"), ("go_no_tests", 3, "NO-TESTS")):
            with self.subTest(replay):
                self.make_due()
                self.fake_go(replay, env_answer="off")
                before = self.go()
                self.assertTrue(wait_until(lambda: len(self.lines()) == 2))
                after = self.go()
                for r in (before, after):
                    self.assertEqual((r.returncode, r.stderr), (code, ""), r.stdout)
                    self.assertTrue(r.first.startswith(f"GATE go {verdict} "), r.first)
                self.assertNotIn("go cache", before.stdout)
                self.assertEqual(sum(x.startswith("go cache: ") for x in after.stdout.splitlines()), 1, after.stdout)
                self.assertEqual(len(self.lines()), 2)

    def test_a_clean_that_cannot_even_start_changes_nothing_either(self):
        self.log.parent.mkdir(exist_ok=True)
        self.log.mkdir()
        age(self.log, 5)
        r = self.go()
        self.assertEqual((r.returncode, r.stderr), (0, ""), r.stdout)
        self.assertIn(" GREEN ", r.first)
        self.assertIn("go cache: ", r.stdout)

    def test_a_clean_that_crashes_is_told_and_not_retried_at_once(self):
        crashed = "Traceback (most recent call last):\nSyntaxError: invalid syntax\n"
        self.make_due(crashed)
        os.utime(self.log)
        r = self.go()
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("go cache: last clean failed: SyntaxError: invalid syntax", r.stdout.splitlines())
        self.assertEqual(self.log.read_text(encoding="utf-8"), crashed)

    def test_vet_and_build_count_as_go_runs(self):
        for flag in ("--vet", "--build"):
            with self.subTest(flag):
                self.make_due()
                self.fake(go={"argv": [{"has": ["env", "GOCACHE"], "use": {"text": f"{self.cache.root}\n"}}], "text": "", "rc": 0})
                self.assertEqual(self.go(flag, "--pkg", LOGGER).returncode, 0)
                self.assertTrue(wait_until(lambda: len(self.lines()) == 2))

    def test_runs_that_compile_no_go_start_no_clean(self):
        self.fake(npx=text_replay("fe_green"))
        self.gate("fe", "--tree", self.tree, "--project", "frontend")
        self.assertEqual(self.go("--pkg", LOGGER, "--run", "^(a|b").returncode, 2)
        time.sleep(1)
        self.assertEqual((self.log.exists(), self.calls("go")), (False, []))


class MutateTest(MutateHarness):
    def test_a_manifest_of_mutants_cleans_once(self):
        cache = FakeCache(self.tmp / "cache")
        log = self.tmp / "slots" / _goclean.LOG_NAME
        log.unlink()
        self.fake(go={"argv": [{"has": ["env", "GOCACHE"], "use": {"text": f"{cache.root}\n"}}],
                      "when": [{"path": str(self.go_file), "contains": "MUTANT", "use": go_replay("go_red")}], **go_replay("go_green")})
        r = self.mutate(self.manifest("".join(self.go_block(f"G-{x}") for x in "abcd")))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertGreaterEqual(len([c for c in self.calls("go") if "test" in c["argv"]]), 5)
        self.assertTrue(wait_until(lambda: log.exists() and log.read_text(encoding="utf-8")))
        time.sleep(1)
        self.assertEqual(len(log.read_text(encoding="utf-8").splitlines()), 1)
        self.assertEqual(cache.left(cache.old), [])
        self.assert_clean_tree()


if __name__ == "__main__":
    unittest.main()
