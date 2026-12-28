# -*- coding: utf-8 -*-
"""gate: every verdict row, exit code and command shape, replayed from real captured engine output.

Usage: python3 -m unittest discover -s scripts/tests -p 'test_gate.py' -v
"""
import contextlib
import json
import os
import pathlib
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
import unittest.mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from _gate_fakes import (FIXTURES, GATE, PS_INIT, PS_OWNER_ALIVE, Harness, count_go_events, fixture_rc,  # noqa: E402
                         go_replay, go_row, tc_row, text_replay)

import _gotimes  # noqa: E402  (_gate_fakes puts scripts/ on the path)
import dockerslot  # noqa: E402
import gate  # noqa: E402

LOGGER = "./internal/logger"
FE_SPEC = "projects/frontend/src/app/site-content.spec.ts"


class GoVerdictTest(Harness):
    def go(self, fixture, *args):
        self.fake(go=go_replay(fixture))
        return self.gate("go", "--tree", self.tree, *(args or ("--pkg", LOGGER)))

    def test_green_counts_match_the_stream(self):
        r = self.go("go_green")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        want = count_go_events("go_green", "pass")
        self.assertGreater(want, 0)
        self.assertRegex(r.first, rf"^GATE go GREEN pass={want} fail=0 skip=0 \d+(\.\d+)?s out=/")

    def test_zero_tests_is_never_green(self):
        for fixture in ("go_no_tests", "go_no_test_files", "go_all_skip"):
            with self.subTest(fixture):
                r = self.go(fixture)
                self.assertEqual(r.returncode, 3, r.stdout)
                self.assertIn(" NO-TESTS ", r.first)

    def test_empty_output_with_zero_exit_is_no_tests(self):
        self.fake(go={"text": "", "rc": 0})
        r = self.gate("go", "--tree", self.tree, "--pkg", LOGGER)
        self.assertEqual(r.returncode, 3, r.stdout)
        self.assertIn(" NO-TESTS ", r.first)

    def test_red_lists_leaf_failures_with_messages(self):
        r = self.go("go_red")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("GATE go RED pass=1 fail=2 skip=0", r.first)
        self.assertIn("TestZZFail", r.stdout)
        self.assertIn("boom: want 1 got 2", r.stdout)
        self.assertIn("TestZZSub/bad_one", r.stdout)
        self.assertIn("sub failed", r.stdout)
        s = self.summary_of(r)
        self.assertEqual(sorted(s["failed"]), ["TestZZFail", "TestZZSub/bad_one"])

    def test_red_message_starts_at_the_assertion_not_log_noise(self):
        r = self.go("go_testify_red")
        self.assertIn("Not equal", r.stdout)
        self.assertNotIn("noise before", r.stdout)

    def test_expect_red_accepts_only_assertion_failures(self):
        self.fake(go=go_replay("go_red"))
        self.assertEqual(self.gate("go", "--tree", self.tree, "--pkg", LOGGER, "--expect", "red").returncode, 0)
        self.fake(go=go_replay("go_green"))
        self.assertEqual(self.gate("go", "--tree", self.tree, "--pkg", LOGGER, "--expect", "red").returncode, 1)

    def test_build_failures(self):
        for fixture, needle in (("go_compile_error", "cannot use"),  # build-output events
                                ("go_raw_pre124_compile", "cannot use"),  # stderr text, JSON only for the FAIL
                                ("go_raw_bad_gomod", "unknown directive"),  # no JSON at all
                                ("go_bad_flag", "no Go files")):  # the real text: go reads the flag as a package
            with self.subTest(fixture):
                r = self.go(fixture)
                self.assertEqual(r.returncode, 1, r.stdout)
                self.assertIn(" BUILD-FAIL ", r.first)
                self.assertIn(needle, r.stdout)

    def test_build_failure_is_not_red_under_expect_red(self):
        for fixture in ("go_compile_error", "go_raw_pre124_compile", "go_raw_bad_gomod"):
            with self.subTest(fixture):
                self.fake(go=go_replay(fixture))
                r = self.gate("go", "--tree", self.tree, "--pkg", LOGGER, "--expect", "red")
                self.assertEqual(r.returncode, 1, r.stdout)
                self.assertIn(" BUILD-FAIL ", r.first)

    def test_interrupted_runs_are_incomplete_never_red(self):
        for fixture, unfinished, needle in (
                ("go_timeout", "TestZZSlow", "test timed out"),
                ("go_panic", None, "kaboom"),
                ("go_goroutine_panic", "TestZZGo", "bg"),
                ("go_os_exit0_in_test", None, "os.Exit(0)"),
                ("go_os_exit1_in_test", "TestZZExit", None),
                ("go_testmain_exit", None, None),
                ("go_binary_killed", "TestZZKilled", "signal: killed")):
            for expect in ("green", "red"):
                with self.subTest(fixture=fixture, expect=expect):
                    self.fake(go=go_replay(fixture))
                    r = self.gate("go", "--tree", self.tree, "--pkg", LOGGER, "--expect", expect)
                    self.assertEqual(r.returncode, 4, r.stdout)
                    self.assertIn(" INCOMPLETE ", r.first)
                    s = self.summary_of(r)
                    self.assertTrue(s["incomplete"])
                    if unfinished:
                        self.assertIn(unfinished, r.stdout)
                        self.assertTrue(any(unfinished in x for x in s["incomplete"]), s["incomplete"])
                    if needle:
                        self.assertIn(needle, r.stdout)

    def test_timeout_names_the_test_that_was_actually_running(self):
        r = self.go("go_timeout")
        self.assertIn("running at the timeout: TestZZSlow", r.stdout)

    def test_process_killed_mid_stream_is_incomplete(self):
        head = "".join((FIXTURES / "go_green.jsonl").read_text(encoding="utf-8").splitlines(True)[:6])
        self.fake(go={"text": head, "kill_self": True})
        r = self.gate("go", "--tree", self.tree, "--pkg", LOGGER)
        self.assertEqual(r.returncode, 4, r.stdout)
        self.assertIn(" INCOMPLETE ", r.first)

    def test_package_without_terminal_event_is_incomplete_even_with_exit_zero(self):
        head = "".join((FIXTURES / "go_green.jsonl").read_text(encoding="utf-8").splitlines(True)[:6])
        self.fake(go={"text": head, "rc": 0})
        r = self.gate("go", "--tree", self.tree, "--pkg", LOGGER)
        self.assertEqual(r.returncode, 4, r.stdout)

    def test_killed_with_no_output_is_incomplete(self):
        self.fake(go={"kill_self": True})
        r = self.gate("go", "--tree", self.tree, "--pkg", LOGGER)
        self.assertEqual(r.returncode, 4, r.stdout)

    def test_panic_text_in_logs_does_not_change_the_verdict(self):
        self.assertIn(" GREEN ", self.go("go_panic_text_in_pass").first)
        self.assertIn(" RED ", self.go("go_red_with_panic_log").first)

    def test_failure_inside_incomplete_run_is_still_incomplete(self):
        r = self.go("go_panic")
        self.assertNotIn(" RED ", r.first)

    def test_explicit_package_with_zero_tests_blocks_green(self):
        r = self.go("go_multi_partial", "--pkg", LOGGER, "--pkg", "./internal/tag", "--run", "TestZZOk")
        self.assertEqual(r.returncode, 3, r.stdout)
        self.assertIn(" NO-TESTS ", r.first)
        self.assertIn("internal/tag", r.stdout)

    def test_wildcard_package_with_zero_tests_is_allowed(self):
        r = self.go("go_multi_partial", "--pkg", "./internal/...", "--run", "TestZZOk")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn(" GREEN ", r.first)

    def test_run_name_matching_nothing_blocks_green(self):
        r = self.go("go_multi_partial", "--pkg", "./internal/...", "--run", "TestZZOk", "--run", "TestTypo")
        self.assertEqual(r.returncode, 3, r.stdout)
        self.assertIn("TestTypo", r.stdout)
        self.assertEqual(self.summary_of(r)["run_unmatched"], ["TestTypo"])

    def test_subtest_pattern_needs_a_matching_subtest(self):
        r = self.go("go_red", "--pkg", LOGGER, "--run", "TestZZFail", "--run", "TestZZSub/nomatch")
        self.assertEqual(self.summary_of(r)["run_unmatched"], ["TestZZSub/nomatch"])
        r = self.go("go_red", "--pkg", LOGGER, "--run", "TestZZFail", "--run", "TestZZSub/bad_one")
        self.assertEqual(self.summary_of(r)["run_unmatched"], [])

    def test_a_real_red_beside_a_name_that_matched_nothing_is_not_the_expected_red(self):
        for typo in (["--run", "^TestZZFail$", "--run", "^TestTypo$"], ["--run", "^TestZZFail$|^TestTypo$"]):
            with self.subTest(typo):
                r = self.go("go_red", "--pkg", LOGGER, *typo, "--expect", "red")
                self.assertEqual(r.returncode, 1, r.stdout)
                self.assertIn(" RED ", r.first)  # the real failure still shows
                self.assertEqual(self.summary_of(r)["run_unmatched"], ["^TestTypo$"])
                self.assertIn("not the expected red", r.stdout)
                self.assertEqual(self.summary_of(r)["exit"], 1)
        r = self.go("go_red", "--pkg", LOGGER, "--run", "^TestZZFail$", "--expect", "red")
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_exit_zero_cannot_override_a_failed_test(self):
        self.fake(go={"file": str(FIXTURES / "go_red.jsonl"), "rc": 0})
        self.assertEqual(self.gate("go", "--tree", self.tree, "--pkg", LOGGER).returncode, 1)

    def test_nonzero_exit_with_all_green_stream_is_not_green(self):
        self.fake(go={"file": str(FIXTURES / "go_green.jsonl"), "rc": 1})
        r = self.gate("go", "--tree", self.tree, "--pkg", LOGGER)
        self.assertEqual(r.returncode, 4, r.stdout)

    def test_stdout_truncates_failures_and_states_the_total(self):
        lines = ['{"Action":"start","Package":"p"}']
        for i in range(25):
            lines.append(json.dumps({"Action": "run", "Package": "p", "Test": f"TestN{i}"}))
            lines.append(json.dumps({"Action": "output", "Package": "p", "Test": f"TestN{i}", "Output": "    a_test.go:1: nope\n"}))
            lines.append(json.dumps({"Action": "fail", "Package": "p", "Test": f"TestN{i}"}))
        lines.append(json.dumps({"Action": "output", "Package": "p", "Output": "FAIL\n"}))
        lines.append(json.dumps({"Action": "fail", "Package": "p"}))
        self.fake(go={"text": "\n".join(lines) + "\n", "rc": 1})
        r = self.gate("go", "--tree", self.tree, "--pkg", LOGGER)
        self.assertEqual(r.returncode, 1)
        self.assertIn("fail=25", r.first)
        self.assertLessEqual(len(r.stdout.splitlines()), 30)
        self.assertIn("25", r.stdout.splitlines()[-1] + r.stdout.splitlines()[-2])
        self.assertIn("TestN19", r.stdout)
        self.assertNotIn("TestN20", r.stdout)
        self.assertEqual(len(self.summary_of(r)["failed"]), 25)


class KnownRedTest(Harness):
    def known(self, *names):
        p = self.tmp / "known.txt"
        p.write_text("\n".join(names) + "\n", encoding="utf-8")
        return p

    def run_with(self, fixture, *names, expect=None):
        self.fake(go=go_replay(fixture))
        args = ["go", "--tree", self.tree, "--pkg", LOGGER, "--known-red", self.known(*names)]
        if expect:
            args += ["--expect", expect]
        return self.gate(*args)

    def test_only_known_reds_is_red_known_and_passes_the_green_gate(self):
        r = self.run_with("go_red", "TestZZFail", "TestZZSub/bad_one")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn(" RED-KNOWN ", r.first)
        kr = self.summary_of(r)["known_red"]
        self.assertEqual(sorted(kr["existing"]), ["TestZZFail", "TestZZSub/bad_one"])
        self.assertEqual(kr["new"], [])

    def test_only_known_reds_does_not_satisfy_expect_red(self):
        r = self.run_with("go_red", "TestZZFail", "TestZZSub/bad_one", expect="red")
        self.assertEqual(r.returncode, 1, r.stdout)

    def test_new_red_is_separated_from_existing(self):
        r = self.run_with("go_red", "TestZZFail")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn(" RED ", r.first)
        kr = self.summary_of(r)["known_red"]
        self.assertEqual(kr["new"], ["TestZZSub/bad_one"])
        self.assertEqual(kr["existing"], ["TestZZFail"])
        self.assertIn("新增紅", r.stdout)
        self.assertIn("既存紅", r.stdout)

    def test_star_covers_a_listed_parents_subtests(self):
        kr = self.summary_of(self.run_with("go_red", "TestZZSub/*"))["known_red"]
        self.assertEqual(kr["existing"], ["TestZZSub/bad_one"])
        self.assertEqual(kr["new"], ["TestZZFail"])

    def test_name_prefix_does_not_match(self):
        r = self.run_with("go_red", "TestZZ", "TestZZSu")
        self.assertIn(" RED ", r.first)
        self.assertEqual(sorted(self.summary_of(r)["known_red"]["new"]), ["TestZZFail", "TestZZSub/bad_one"])

    def test_listed_but_absent_and_listed_but_passed_are_reported(self):
        r = self.run_with("go_red", "TestZZFail", "TestZZSub/bad_one", "TestGone", "TestZZSub/ok")
        kr = self.summary_of(r)["known_red"]
        self.assertEqual(kr["absent"], ["TestGone"])
        self.assertEqual(kr["passed"], ["TestZZSub/ok"])
        self.assertIn("名單內但這次沒出現", r.stdout)
        self.assertIn("TestGone", r.stdout)

    def test_known_red_cannot_absorb_an_incomplete_run(self):
        r = self.run_with("go_timeout", "TestZZSlow")
        self.assertEqual(r.returncode, 4, r.stdout)
        self.assertIn(" INCOMPLETE ", r.first)

    def test_comments_and_blanks_are_ignored(self):
        p = self.tmp / "k.txt"
        p.write_text("# baseline\n\nTestZZFail\nTestZZSub/bad_one\n", encoding="utf-8")
        self.fake(go=go_replay("go_red"))
        self.assertEqual(self.gate("go", "--tree", self.tree, "--pkg", LOGGER, "--known-red", p).returncode, 0)

    def test_empty_or_missing_list_is_a_tool_error(self):
        self.fake(go=go_replay("go_red"))
        empty = self.tmp / "empty.txt"
        empty.write_text("# nothing\n", encoding="utf-8")
        self.assertEqual(self.gate("go", "--tree", self.tree, "--pkg", LOGGER, "--known-red", empty).returncode, 2)
        self.assertEqual(self.gate("go", "--tree", self.tree, "--pkg", LOGGER, "--known-red", self.tmp / "nope").returncode, 2)


class GoCommandTest(Harness):
    def argv(self):
        return self.calls("go")[-1]["argv"]

    def test_unit_command_shape_and_environment(self):
        self.fake(go=go_replay("go_green"))
        self.gate("go", "--tree", self.tree, "--pkg", LOGGER, "--run", "TestA", "--run", "TestB", "--race")
        call = self.calls("go")[-1]
        self.assertIsNone(call["goroot"])
        self.assertEqual(call["cwd"], str(self.tree / "backend-golang"))
        self.assertEqual(call["pwd"], str(self.tree / "backend-golang"))
        a = call["argv"]
        self.assertEqual(a[:2], ["test", "-json"])
        self.assertIn("-count=1", a)
        self.assertIn("-race", a)
        self.assertEqual(a[a.index("-run") + 1], "TestA|TestB")
        self.assertEqual(a[-1], LOGGER)
        self.assertNotIn("-tags", a)

    def test_package_forms_normalize(self):
        self.fake(go=go_replay("go_green"))
        for form in ("internal/logger", "./internal/logger", "backend-golang/internal/logger",
                     str(self.tree / "backend-golang/internal/logger")):
            with self.subTest(form):
                self.gate("go", "--tree", self.tree, "--pkg", form)
                self.assertEqual(self.argv()[-1], LOGGER)

    def test_tags_off_and_overlay_and_timeout_flags(self):
        self.fake(go=go_replay("go_green"))
        ov = self.tmp / "o.json"
        ov.write_text('{"Replace":{}}', encoding="utf-8")
        self.gate("go", "--tree", self.tree, "--pkg", LOGGER, "--tags-off", "--overlay", ov, "--timeout", "90s")
        a = self.argv()
        self.assertIn("-tags=", a)
        self.assertEqual(a[a.index("-overlay") + 1], str(ov))
        self.assertEqual(a[a.index("-timeout") + 1], "90s")

    def test_integ_adds_tag_default_timeout_and_takes_a_docker_slot(self):
        self.fake(go=dict(go_replay("go_green"), shell=[sys.executable, str(GATE.parent / "dockerslot.py"), "--status"]))
        r = self.gate("go", "--tree", self.tree, "--integ", "--pkg", LOGGER)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        call = self.calls("go")[-1]
        a = call["argv"]
        self.assertEqual(a[a.index("-tags") + 1], "integration")
        self.assertEqual(a[a.index("-timeout") + 1], "1500s")
        self.assertIn("-count=1", a)
        self.assertIn("1/6 busy", call["shell"])

    def test_all_holds_every_slot_with_long_timeout(self):
        self.fake(go=dict(go_replay("go_green"), shell=[sys.executable, str(GATE.parent / "dockerslot.py"), "--status"]))
        r = self.gate("go", "--tree", self.tree, "--all")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        call = self.calls("go")[-1]
        a = call["argv"]
        self.assertEqual(a[a.index("-timeout") + 1], "2400s")
        self.assertEqual(a[a.index("-tags") + 1], "integration")
        self.assertEqual(a[-1], "./...")
        self.assertIn("6/6 busy", call["shell"])

    def test_all_waits_up_to_1800s_for_every_slot_and_one_package_600s_for_one(self):
        import gate
        ns = gate.parse_args(["go", "--tree", str(self.tree), "--all"])
        self.assertEqual(gate.slot_plan(ns)[:4], ("docker", 6, 1800.0, True))
        ns = gate.parse_args(["go", "--tree", str(self.tree), "--integ", "--pkg", LOGGER])
        self.assertEqual(gate.slot_plan(ns)[:4], ("docker", 6, 600.0, False))

    def test_queue_for_a_docker_slot_is_not_on_the_clock(self):
        holder = subprocess.Popen([sys.executable, str(GATE.parent / "dockerslot.py"), "--no-sweep", "--slots", "1", "--",
                                   sys.executable, "-c", "import time; time.sleep(3)"], env=self.env)
        self.addCleanup(holder.wait)
        self.addCleanup(holder.kill)
        deadline = time.time() + 10
        slot = self.tmp / "slots/docker-0.lock"
        while time.time() < deadline and not (slot.exists() and slot.read_text()):
            time.sleep(0.05)
        self.env["DOCKERSLOT_SLOTS"] = "1"
        self.fake(go=go_replay("go_green"))
        r = self.gate("go", "--tree", self.tree, "--integ", "--pkg", LOGGER)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        s = self.summary_of(r)
        self.assertGreaterEqual(s["slot_wait"], 1)
        self.assertLess(s["seconds"], s["slot_wait"])
        self.assertRegex(r.stdout, r"(?m)^docker slot: waited \d")

    def test_the_recorded_command_is_the_go_command_itself(self):
        self.fake(go=go_replay("go_green"))
        s = self.summary_of(self.gate("go", "--tree", self.tree, "--integ", "--pkg", LOGGER))
        self.assertTrue(s["cmd"].startswith("go test -json "), s["cmd"])

    def test_slot_timeout_passes_75_through(self):
        holder = subprocess.Popen([sys.executable, str(GATE.parent / "dockerslot.py"), "--slots", "1", "--", sys.executable, "-c", "import time; time.sleep(30)"],
                                  env=self.env)
        self.addCleanup(holder.wait)
        self.addCleanup(holder.kill)
        deadline = time.time() + 10
        slot = self.tmp / "slots/docker-0.lock"
        while time.time() < deadline and not (slot.exists() and slot.read_text()):
            time.sleep(0.05)
        self.env["DOCKERSLOT_SLOTS"] = "1"
        self.fake(go=go_replay("go_green"))
        r = self.gate("go", "--tree", self.tree, "--integ", "--pkg", LOGGER, "--max-wait", "0.2")
        self.assertEqual(r.returncode, 75, r.stdout + r.stderr)
        self.assertEqual(self.calls("go"), [])
        self.assertNotIn(" GREEN ", r.first)

    def test_exit_75_from_the_test_itself_is_not_a_slot_timeout(self):
        self.fake(go={"text": "", "rc": 75})
        r = self.gate("go", "--tree", self.tree, "--integ", "--pkg", LOGGER)
        self.assertEqual(r.returncode, 4, r.stdout)

    def wrapped_gate(self, wrapper_flags, *args):
        """gate.py run inside `dockerslot.py <wrapper_flags> --`, the way briefs used to have agents run it."""
        r = subprocess.run([sys.executable, str(GATE.parent / "dockerslot.py"), "--no-sweep", *wrapper_flags, "--",
                            sys.executable, str(GATE), *map(str, args)], env=self.env, capture_output=True, text=True,
                           timeout=60)
        r.first = r.stdout.splitlines()[0] if r.stdout.strip() else ""
        return r

    def test_a_run_inside_a_dockerslot_wrapper_uses_the_wrappers_slot(self):
        # WHY one slot: a run that queues for a second slot waits on its own wrapper until --max-wait.
        self.env["DOCKERSLOT_SLOTS"] = "1"
        self.fake(go=dict(go_replay("go_green"), shell=[sys.executable, str(GATE.parent / "dockerslot.py"), "--status"]))
        r = self.wrapped_gate([], "go", "--tree", self.tree, "--integ", "--pkg", LOGGER, "--max-wait", "2")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("1/1 busy", self.calls("go")[-1]["shell"])
        self.assertNotRegex(r.stdout, r"(?m)^docker slot: waited")

    def test_all_inside_an_all_wrapper_runs_in_the_wrappers_slots(self):
        self.fake(go=dict(go_replay("go_green"), shell=[sys.executable, str(GATE.parent / "dockerslot.py"), "--status"]))
        r = self.wrapped_gate(["--all"], "go", "--tree", self.tree, "--all", "--max-wait", "2")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("6/6 busy", self.calls("go")[-1]["shell"])

    def test_all_inside_a_one_slot_wrapper_is_a_tool_error_before_anything_runs(self):
        self.fake(go=go_replay("go_green"))
        t0 = time.monotonic()
        r = self.wrapped_gate([], "go", "--tree", self.tree, "--all", "--max-wait", "20")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("TOOL-ERROR", r.stdout + r.stderr)
        self.assertIn("dockerslot.py wrapper", r.stdout + r.stderr)
        self.assertEqual(self.calls("go"), [])
        self.assertEqual(self.calls("docker"), [])
        self.assertLess(time.monotonic() - t0, 10)

    def test_build_and_vet_modes(self):
        self.fake(go={"text": "", "rc": 0})
        r = self.gate("go", "--tree", self.tree, "--pkg", LOGGER, "--build")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("GATE go-build GREEN", r.first)
        a = self.argv()
        self.assertEqual(a[0], "build")
        self.assertEqual(a[a.index("-o") + 1], os.devnull)
        r = self.gate("go", "--tree", self.tree, "--pkg", LOGGER, "--vet")
        self.assertIn("GATE go-vet GREEN", r.first)
        self.assertEqual(self.argv()[0], "vet")
        self.fake(go={"text": "# p\na.go:1:1: bad thing\n", "rc": 1})
        r = self.gate("go", "--tree", self.tree, "--pkg", LOGGER, "--vet")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("GATE go-vet BUILD-FAIL", r.first)
        self.assertIn("bad thing", r.stdout)

    def test_argument_errors_are_tool_errors_before_any_run(self):
        ov = self.tmp / "missing.json"
        cases = [
            ("go", "--tree", self.tmp / "nope"),
            ("go", "--tree", self.tree, "--pkg", "./internal/nope"),
            ("go", "--tree", self.tree, "--pkg", "./internal/nope/..."),
            ("go", "--tree", self.tree, "--integ"),
            ("go", "--tree", self.tree, "--integ", "--pkg", LOGGER, "--tags-off"),
            ("go", "--tree", self.tree, "--pkg", LOGGER, "--overlay", ov),
            ("go", "--tree", self.tree, "--pkg", LOGGER, "--build", "--vet"),
            ("go", "--tree", self.tree, "--pkg", LOGGER, "--build", "--run", "X"),
            ("go", "--tree", self.tree, "--pkg", LOGGER, "--timeout", "soon"),
            ("nosuchmode",),
            ("go",),
        ]
        for args in cases:
            with self.subTest(args=[str(a) for a in args[1:]]):
                r = self.gate(*args)
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertEqual(self.calls("go"), [])

    def test_missing_go_binary_is_a_tool_error(self):
        (self.bin / "go").unlink()
        self.env["PATH"] = str(self.bin)
        r = self.gate("go", "--tree", self.tree, "--pkg", LOGGER)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)

    def test_sigterm_kills_the_run_and_reports_incomplete(self):
        self.fake(go={"text": "", "sleep": 30})
        p = subprocess.Popen([sys.executable, str(GATE), "go", "--tree", str(self.tree), "--pkg", LOGGER],
                             env=self.env, stdout=subprocess.PIPE, text=True)
        self.addCleanup(p.stdout.close)
        deadline = time.time() + 10
        while time.time() < deadline and not self.calls("go"):
            time.sleep(0.05)
        p.send_signal(signal.SIGTERM)
        out, _ = p.communicate(timeout=20)
        self.assertEqual(p.returncode, 4, out)
        self.assertIn(" INCOMPLETE ", out.splitlines()[0])
        child = self.calls("go")[-1]["pid"]
        deadline = time.time() + 10
        while time.time() < deadline and _alive(child):
            time.sleep(0.05)
        self.assertFalse(_alive(child))


def _alive(pid):
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


SLICE_BIN = "#!/bin/sh\nprintf 'TestA\\nTestB\\nTestC\\nTestD\\nTestE\\nTestF\\nTestG\\nTestH\\nTestI\\n'\n"
SLICE_NAMES = ["TestA", "TestB", "TestC", "TestD", "TestE", "TestF", "TestG", "TestH", "TestI"]
MODULE = "deepweave/backend-golang"
LISTED = [f"{MODULE}/cmd/server", f"{MODULE}/internal/logger", f"{MODULE}/internal/tag", f"{MODULE}/internal/worker"]


STATUS = [sys.executable, str(GATE.parent / "dockerslot.py"), "--status"]
PLAY = {"tests": dict.fromkeys(SLICE_NAMES, 1.0), "shell": STATUS}


def no_tests_in(*packages):
    """What `go test -json` says of a package without test files (go1.27, probed)."""
    return "".join(json.dumps({"Action": a, "Package": p, **e}) + "\n" for p in packages
                   for a, e in (("start", {}), ("skip", {"Elapsed": 0})))


REST = dict(go_replay("go_green"), text=no_tests_in(LISTED[2]))


class SlicedHarness(Harness):
    def setUp(self):
        super().setUp()
        for d in ("cmd/server", "internal/worker"):
            (self.tree / "backend-golang" / d).mkdir(parents=True)
        (self.tree / "backend-golang/go.mod").write_text(f"module {MODULE}\n\ngo 1.27\n", encoding="utf-8")

    def rules(self, **over):
        r = {"list": {"text": "\n".join(LISTED) + "\n"},
             "build": {"emit": {"server.test": SLICE_BIN, "worker.test": SLICE_BIN}},
             "slice": PLAY, "rest": REST}
        r.update(over)
        self.fake(go={"argv": [{"has": ["list"], "use": r["list"]}, {"has": ["test", "-c"], "use": r["build"]},
                               {"has": ["tool", "test2json", "-test.skip"], "use": r.get("last", r["slice"])},
                               {"has": ["tool", "test2json"], "use": r["slice"]}], **r["rest"]})

    def go_calls(self, *has):
        return [c for c in self.calls("go") if all(t in c["argv"] for t in has)]

    def gate_here(self, *args, **patches):
        """The gate in this process, so a part of it can be made to break."""
        with unittest.mock.patch.dict(os.environ, self.env), contextlib.ExitStack() as stack:
            for name, value in patches.items():
                stack.enter_context(unittest.mock.patch.object(gate, name, value))
            return gate.run_gate(["go", "--tree", str(self.tree), *args])


class GoOneSlicedTest(SlicedHarness):
    """`go --integ --pkg <a heavy package>` borrows free slots and runs one slice in each."""

    def one(self, *args, pkg="./cmd/server"):
        return self.gate("go", "--tree", self.tree, "--integ", "--pkg", pkg, *args)

    def hold(self, n):
        """Another run holding n of the slots."""
        d = self.tmp / "slots"
        d.mkdir(exist_ok=True)
        fds = [dockerslot.acquire(d, "docker", dockerslot.DEFAULT_SLOTS, False, 0, ["someone else"], announce=False) for _ in range(n)]
        self.addCleanup(lambda: [dockerslot.release(x) for x in fds])

    def test_with_every_slot_free_it_runs_three_slices_that_cover_each_test_once(self):
        self.rules(slice=dict(PLAY, sleep=1))
        r = self.one()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertRegex(r.first, r"^GATE go GREEN pass=9 fail=0 ")
        self.assertEqual(self.go_calls("test", "-json"), [])
        self.assertEqual(self.go_calls("list"), [])
        self.assertEqual([c["argv"][-1:] for c in self.go_calls("test", "-c")], [["./cmd/server"]])
        slices = self.go_calls("tool", "test2json")
        self.assertEqual([c["cwd"] for c in slices], [str(self.tree / "backend-golang/cmd/server")] * 3)
        for c in slices:
            self.assertIn("-test.timeout=1500s", c["argv"])
            self.assertIn("3/6 busy", c["shell"], "a slice ran without a slot of its own")
        s = self.summary_of(r)
        self.assertEqual(s["packages"], {"./cmd/server": 9})
        self.assertEqual([(x["pkg"], len(x["slices"])) for x in s["shards"]["sliced"]], [("./cmd/server", 3)])
        self.assertRegex(r.stdout, r"(?m)^sliced: ./cmd/server x3 ")
        self.assertEqual(dockerslot.holders(self.tmp / "slots", "docker", dockerslot.DEFAULT_SLOTS), [])

    def test_it_makes_as_many_slices_as_it_has_slots(self):
        for more, slices in ((dockerslot.DEFAULT_SLOTS - 2, 2), (1, 1)):
            with self.subTest(slices=slices):
                self.rules()
                self.log_path.unlink(missing_ok=True)
                self.hold(more)
                r = self.one("--max-wait", "5")
                self.assertRegex(r.first, r"^GATE go GREEN pass=9 fail=0 ")
                calls = self.go_calls("tool", "test2json")
                self.assertEqual(len(calls), slices)
                if slices == 1:
                    self.assertEqual([a for a in calls[0]["argv"] if a.startswith(("-test.run", "-test.skip"))], [])

    def test_a_finished_slice_gives_its_slot_back_after_its_containers_are_swept(self):
        self.rules(last=dict(PLAY, sleep=40))
        self.fake(docker={"ps": {"text": ""}})
        p = subprocess.Popen([sys.executable, str(GATE), "go", "--tree", str(self.tree), "--integ", "--pkg",
                              "./cmd/server"], env=self.env, stdout=subprocess.PIPE, text=True)
        self.addCleanup(p.stdout.close)
        self.addCleanup(p.wait)
        self.addCleanup(p.terminate)
        deadline, busy = time.time() + 30, None
        while time.time() < deadline and not (len(self.go_calls("tool", "test2json")) == 3 and busy == 1):
            time.sleep(0.1)
            busy = len(dockerslot.holders(self.tmp / "slots", "docker", dockerslot.DEFAULT_SLOTS)) if (self.tmp / "slots").exists() else None
        sweeps = len([c for c in self.calls("docker") if c["argv"][0] == "ps"])
        self.assertIsNone(p.poll(), "the last slice is still running")
        self.assertEqual(busy, 1)
        self.assertGreaterEqual(sweeps, 3, "one before the run and one behind each finished slice")

    def test_anything_but_one_whole_listed_package_is_one_plain_go_test(self):
        cases = [("./cmd/server", ["--no-shard"]), ("./cmd/server", ["--run", "TestNewHandler_TextAddSource"]),
                 ("./cmd/server", ["--pkg", "./internal/worker"]), (LOGGER, []), ("./cmd/server/...", [])]
        for pkg, extra in cases:
            with self.subTest(pkg=pkg, extra=extra):
                self.rules()
                self.log_path.unlink(missing_ok=True)
                self.one(*extra, pkg=pkg)
                self.assertEqual([c["argv"][:2] for c in self.calls("go")], [["test", "-json"]])

    def test_without_integ_it_is_one_plain_go_test(self):
        self.rules()
        self.gate("go", "--tree", self.tree, "--pkg", "./cmd/server")
        self.assertEqual([c["argv"][:2] for c in self.calls("go")], [["test", "-json"]])

    def test_inside_a_wrapper_it_never_takes_more_than_the_wrappers_slot(self):
        self.rules()
        r = self.run_tool(GATE.parent / "dockerslot.py", "--no-sweep", "--", sys.executable, GATE, "go", "--tree",
                          self.tree, "--integ", "--pkg", "./cmd/server")
        self.assertEqual([c["argv"][:2] for c in self.calls("go")], [["test", "-json"]], r.stdout + r.stderr)

    def test_a_red_a_dead_and_a_silent_slice_are_never_green(self):
        cases = [(dict(PLAY, red=["TestC"]), "RED", None), (go_replay("go_binary_killed"), "INCOMPLETE", None),
                 (dict(PLAY, drop=["TestC"]), "INCOMPLETE", "./cmd/server: TestC")]
        for last, verdict, missing in cases:
            with self.subTest(verdict=verdict, missing=missing):
                self.rules(last=last)
                r = self.one()
                self.assertIn(f" {verdict} ", r.first, r.stdout + r.stderr)
                if missing:
                    self.assertIn(missing, " ".join(self.summary_of(r)["incomplete"]))

    def test_a_build_failure_is_one_and_starts_no_slice(self):
        self.rules(build={"text": "# deepweave/backend-golang/cmd/server\ncmd/server/x_test.go:3:1: syntax error\n", "rc": 1})
        r = self.one()
        self.assertIn(" BUILD-FAIL ", r.first)
        self.assertIn("syntax error", r.stdout)
        self.assertEqual(self.go_calls("tool", "test2json"), [])

    def test_a_signal_stops_every_slice_and_frees_every_slot(self):
        self.rules(slice=dict(PLAY, sleep=30))
        p = subprocess.Popen([sys.executable, str(GATE), "go", "--tree", str(self.tree), "--integ", "--pkg",
                              "./cmd/server"], env=self.env, stdout=subprocess.PIPE, text=True)
        self.addCleanup(p.stdout.close)
        deadline = time.time() + 10
        while time.time() < deadline and len(self.go_calls("tool", "test2json")) < 3:
            time.sleep(0.05)
        p.send_signal(signal.SIGTERM)
        out, _ = p.communicate(timeout=20)
        self.assertEqual(p.returncode, 4, out)
        self.assertEqual([_alive(c["pid"]) for c in self.go_calls("tool", "test2json")], [False] * 3)
        self.assertEqual(dockerslot.holders(self.tmp / "slots", "docker", dockerslot.DEFAULT_SLOTS), [])

    def test_two_runs_in_one_process_do_not_mix(self):
        self.rules()
        out, before = {}, len(os.listdir("/dev/fd"))

        def run(pkg):
            out[pkg] = gate.run_gate(["go", "--tree", str(self.tree), "--integ", "--pkg", pkg, "--out",
                                      str(self.fresh_out())])

        with unittest.mock.patch.dict(os.environ, self.env):
            ts = [threading.Thread(target=run, args=(p,)) for p in ("./cmd/server", "./internal/worker")]
            for t in ts:
                t.start()
            for t in ts:
                t.join(60)
        self.assertEqual({p: (s["verdict"], s["packages"]) for p, s in out.items()},
                         {p: ("GREEN", {p: 9}) for p in ("./cmd/server", "./internal/worker")})
        self.assertEqual(len(os.listdir("/dev/fd")), before)
        self.assertEqual(dockerslot.holders(self.tmp / "slots", "docker", dockerslot.DEFAULT_SLOTS), [])

    def test_a_slicer_that_breaks_is_incomplete_and_frees_every_slot(self):
        self.rules()
        for what in ("_shard_filters", "_go_test_names"):
            with self.subTest(what):
                s = self.gate_here("--integ", "--pkg", "./cmd/server",
                                   **{what: unittest.mock.Mock(side_effect=RuntimeError("boom"))})
                self.assertEqual(s["verdict"], "INCOMPLETE")
                self.assertIn("boom", " ".join(s["incomplete"] + s["reasons"]))
                self.assertEqual(dockerslot.holders(self.tmp / "slots", "docker", dockerslot.DEFAULT_SLOTS), [])

    def test_a_slice_whose_thread_cannot_start_still_gives_a_verdict_and_says_why(self):
        self.rules()

        class Third(threading.Thread):
            started = 0

            def start(self):
                Third.started += 1
                if Third.started == 4:  # the slicer itself, then its three slices
                    raise RuntimeError("can't start new thread")
                super().start()

        s = self.gate_here("--integ", "--pkg", "./cmd/server",
                           threading=types.SimpleNamespace(Lock=threading.Lock, Thread=Third))
        self.assertEqual((s["verdict"], s["incomplete"]), ("INCOMPLETE", ["./cmd/server: 2 of 3 slices ran"]))
        self.assertIn("can't start new thread", " ".join(s["reasons"]))
        self.assertEqual(dockerslot.holders(self.tmp / "slots", "docker", dockerslot.DEFAULT_SLOTS), [])

    def test_a_signal_while_a_binary_lists_its_tests_starts_no_slice(self):
        mark = self.tmp / "listing"
        self.rules(build={"emit": {"server.test": f"#!/bin/sh\ntouch {mark}\nsleep 25\n" + SLICE_BIN.split("\n", 1)[1]}})
        p = subprocess.Popen([sys.executable, str(GATE), "go", "--tree", str(self.tree), "--integ", "--pkg",
                              "./cmd/server"], env=self.env, stdout=subprocess.PIPE, text=True)
        self.addCleanup(p.stdout.close)
        deadline = time.time() + 10
        while time.time() < deadline and not mark.exists():
            time.sleep(0.05)
        t0 = time.monotonic()
        p.send_signal(signal.SIGTERM)
        out, _ = p.communicate(timeout=60)
        self.assertLess(time.monotonic() - t0, 10)
        self.assertEqual(p.returncode, 4, out)
        self.assertIn("SIGTERM", out)
        # WHY the report and not the calls: a slice started here is killed before the fake go can log that it ran.
        self.assertIn("sliced: none ran", out)
        self.assertEqual(dockerslot.holders(self.tmp / "slots", "docker", dockerslot.DEFAULT_SLOTS), [])

    def test_a_slice_that_died_says_what_killed_it(self):
        dead = [{"Action": "run", "Package": LISTED[0], "Test": "TestC"},
                {"Action": "output", "Package": LISTED[0], "Test": "TestC", "Output": "panic: boom\n"}]
        self.rules(last={"text": "".join(json.dumps(x) + "\n" for x in dead), "rc": 2})
        r = self.one()
        self.assertIn(" INCOMPLETE ", r.first)
        self.assertIn("panic: boom", self.summary_of(r)["reasons"])

    def test_the_summary_says_what_tree_it_ran_on_unless_that_changed_under_it(self):
        for args in (["init", "-q"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "x"]):
            subprocess.run(["git", "-C", str(self.tree), *args], check=True, capture_output=True)
        self.rules()
        first, again = (self.summary_of(self.one())["tree_state"] for _ in range(2))
        self.assertRegex(first or "", r"^[0-9a-f]{64}$")
        self.assertEqual(first, again)
        edited = self.tree / "backend-golang/new.go"
        self.rules(slice=dict(PLAY, shell=["touch", str(edited)]))
        self.assertIsNone(self.summary_of(self.one())["tree_state"])
        self.rules()
        self.assertNotEqual(self.summary_of(self.one())["tree_state"], first)


@unittest.skipUnless((os.cpu_count() or 1) >= 11, "slicing leaves the main run at least 4 of the CPUs")
class GoAllSlicedTest(SlicedHarness):
    """`go --all` runs ./cmd/server and ./internal/worker as slices of one prebuilt binary each."""

    def record(self, seconds, mode="all"):
        (self.tmp / "slots").mkdir(exist_ok=True)
        _gotimes.record(self.tmp / "slots", MODULE, mode, seconds)

    def times(self, mode="all"):
        return _gotimes.load(self.tmp / "slots", MODULE, mode)

    def test_the_other_packages_start_longest_first_and_one_never_timed_before_them(self):
        more = [f"{MODULE}/internal/{x}" for x in ("alpha", "beta")]
        self.rules(list={"text": "\n".join(LISTED + more) + "\n"}, rest=dict(REST, text=no_tests_in(LISTED[2], *more)))
        self.record({"./internal/logger": {"": 5}, "./internal/tag": {"": 50}, "./internal/beta": {"": 20}})
        self.all()
        a = self.go_calls("test", "-json")[0]["argv"]
        self.assertEqual([x.rsplit("/", 1)[1] for x in a[a.index("-p") + 2:]], ["alpha", "tag", "beta", "logger"])

    def test_a_long_test_gets_a_slice_of_its_own_next_time(self):
        self.rules(slice=dict(PLAY, tests=dict(PLAY["tests"], TestE=100.0)))
        for run in (1, 2):
            self.log_path.unlink(missing_ok=True)
            self.assertIn(" GREEN pass=", self.all().first)
        worker = [c["argv"] for c in self.go_calls("tool", "test2json") if c["cwd"].endswith("internal/worker")]
        self.assertIn("^(TestE)$", [a[a.index("-test.run") + 1] for a in worker if "-test.run" in a])
        self.assertEqual(self.times()["./internal/worker"]["TestE"], 100.0)

    def test_a_red_run_is_remembered_but_for_the_tests_that_failed(self):
        # One red nobody listed yet would otherwise keep every full run of the branch from being timed at all.
        self.rules(slice=dict(PLAY, red=["TestD"]), rest=dict(REST, **go_replay("go_red")))
        self.assertIn(" RED ", self.all().first)
        t = self.times()
        self.assertEqual(sorted(t["./cmd/server"]), [x for x in SLICE_NAMES if x != "TestD"])
        self.assertEqual(list(t["./internal/logger"]), [""], "a red package still says how long it takes, as a whole")

    def test_a_run_that_did_not_finish_or_ran_something_else_is_not_remembered(self):
        cases = [("a dead slice", dict(last=go_replay("go_binary_killed")), []),
                 ("a build failure", dict(build={"text": "x_test.go:3:1: syntax error\n", "rc": 1}), []),
                 ("a narrowed run", {}, ["--run", "TestNewHandler_TextAddSource"]),
                 ("a mutated file", {}, ["--overlay", str(self.tmp / "ov.json")])]
        (self.tmp / "ov.json").write_text('{"Replace": {}}', encoding="utf-8")
        for what, over, extra in cases:
            with self.subTest(what):
                self.rules(**over)
                self.all(*extra)
                self.assertEqual(self.times(), {})
        self.rules()
        self.all()
        self.assertEqual(sorted(self.times()), ["./cmd/server", "./internal/logger", "./internal/tag", "./internal/worker"])
        self.assertIn("", self.times()["./internal/logger"])
        self.assertNotIn("", self.times()["./cmd/server"], "one slice's time is not the package's")

    def test_it_says_how_long_the_last_part_ran_alone_and_names_a_package_worth_slicing(self):
        slow = {"text": "".join(json.dumps(x) + "\n" for x in (
            {"Action": "run", "Package": LISTED[2], "Test": "TestT"},
            {"Action": "pass", "Package": LISTED[2], "Test": "TestT", "Elapsed": 864.2},
            {"Time": "2099-01-01T00:00:00.5+08:00", "Action": "pass", "Package": LISTED[2], "Elapsed": 864.2},
            {"Time": "2099-01-01T00:01:00.123456789+08:00", "Action": "pass", "Package": LISTED[1], "Elapsed": 299}))}
        self.rules(rest=slow)
        r = self.all()
        self.assertRegex(r.stdout, r"(?m)^time: queued 0s, ran [\d.]+s, last alone 59\.6s \(\./internal/logger\)$")
        self.assertRegex(r.stdout, r"(?m)^該切而還沒切.*\./internal/tag 864s$")
        s = self.summary_of(r)
        self.assertEqual(s["slice_candidates"], [{"pkg": "./internal/tag", "seconds": 864.2}])

    def test_a_slicer_that_breaks_never_leaves_the_rest_green(self):
        self.rules()
        s = self.gate_here("--all", _shard_filters=unittest.mock.Mock(side_effect=RuntimeError("boom")))
        self.assertEqual(s["verdict"], "INCOMPLETE")
        self.assertEqual(s["incomplete"], ["./cmd/server: 0 of its slices ran", "./internal/worker: 0 of its slices ran"])

    def test_a_package_go_never_reported_on_makes_the_run_incomplete(self):
        self.rules(rest=go_replay("go_green"))
        r = self.all()
        self.assertIn(" INCOMPLETE ", r.first)
        self.assertEqual(self.summary_of(r)["incomplete"], ["./internal/tag: go test never reported on it"])

    def test_packages_are_listed_with_the_flags_they_are_built_with(self):
        # A file behind `//go:build race`, or one an overlay adds, can be the whole of a package.
        overlay = self.tmp / "ov.json"
        overlay.write_text('{"Replace": {}}', encoding="utf-8")
        self.rules()
        self.all("--race", "--overlay", overlay)
        listed = self.go_calls("list")[0]["argv"]
        for c in self.go_calls("test"):
            self.assertIn("-race", c["argv"])
        self.assertEqual(listed, ["list", "-tags", "integration", "-race", "-overlay", str(overlay), "./..."])

    def test_a_slice_that_says_nothing_is_incomplete_however_it_exits(self):
        silent, dumb = {"text": ""}, SLICE_BIN + "exit 1\n"
        only_the_package = {"text": json.dumps({"Action": "pass", "Package": LISTED[0], "Elapsed": 1.0}) + "\n"}
        cases = [("no events", dict(last=silent), "reported nothing"),
                 ("unlisted, no events", dict(slice=silent, build={"emit": dict.fromkeys(("server.test", "worker.test"), dumb)}),
                  "reported nothing"),
                 ("unlisted, no test", dict(slice=only_the_package, build={"emit": dict.fromkeys(("server.test", "worker.test"), dumb)}),
                  "./cmd/server: no test ran")]
        for what, over, why in cases:
            with self.subTest(what):
                self.rules(**over)
                r = self.all()
                self.assertIn(" INCOMPLETE ", r.first, r.stdout)
                self.assertIn(why, " ".join(self.summary_of(r)["incomplete"]))

    def test_a_binary_that_cannot_list_its_tests_still_runs_them_all_in_one_slice(self):
        self.rules(build={"emit": {"server.test": SLICE_BIN + "exit 1\n", "worker.test": SLICE_BIN}})
        r = self.all()
        self.assertIn(" GREEN ", r.first, r.stdout)
        self.assertEqual([len(x["slices"]) for x in self.summary_of(r)["shards"]["sliced"]], [1, 3])
        self.assertEqual(self.summary_of(r)["packages"]["./cmd/server"], 9)
        self.assertRegex(r.stdout, r"(?m)^\./cmd/server ran as one slice: its tests could not be listed \(rc=1: ")

    def test_what_a_testmain_prints_while_listing_is_not_a_test(self):
        # `Testcontainers` fits Test\w* but go test takes no lower-case letter after the prefix; \377 is not UTF-8.
        chatty = "#!/bin/sh\necho 'setup complete'\necho 'Test database ready'\necho BenchmarkX\necho Testcontainers\n" \
                 "printf '\\377\\n'\n" + SLICE_BIN.split("\n", 1)[1]
        self.rules(build={"emit": {"server.test": chatty, "worker.test": SLICE_BIN}})
        r = self.all()
        self.assertIn(" GREEN ", r.first, r.stdout)
        named = " ".join(a for c in self.go_calls("tool", "test2json") for a in c["argv"])
        self.assertEqual([len(x["slices"]) for x in self.summary_of(r)["shards"]["sliced"]], [4, 3])
        for noise in ("setup", "database", "BenchmarkX", "Testcontainers"):
            self.assertNotIn(noise, named)

    def test_a_slice_stuck_before_its_first_test_is_stopped(self):
        # -test.timeout starts in m.Run: a TestMain that hangs before it never ends by itself (2 s asked, ran 101 s).
        self.rules(slice=dict(PLAY, sleep=40))
        t0 = time.monotonic()
        s = self.gate_here("--all", "--timeout", "1s", GO_SLICE_GRACE_S=1)
        self.assertLess(time.monotonic() - t0, 20)
        self.assertEqual(s["verdict"], "INCOMPLETE")
        self.assertIn("wall-clock timeout after 2s", s["incomplete"][0])

    def test_a_shuffle_seed_reaches_every_slice_and_the_rest(self):
        self.rules()
        self.all("--shuffle", "11")
        for c in self.go_calls("tool", "test2json"):
            self.assertIn("-test.shuffle=11", c["argv"])
        rest = self.go_calls("test", "-json")[0]["argv"]
        self.assertEqual(rest[rest.index("-shuffle") + 1], "11")
        for bad in (["--shuffle", "x"], ["--shuffle", "11", "--vet"]):
            self.assertEqual(self.gate("go", "--tree", self.tree, "--all", *bad).returncode, 2, bad)

    def test_the_sliced_line_is_printed_whole(self):
        self.rules()
        line = next(x for x in self.all().stdout.splitlines() if x.startswith("sliced: "))
        self.assertRegex(line, r"^sliced: \./cmd/server x4 \(\d+ \d+ \d+ \d+s\), \./internal/worker x3 \(\d+ \d+ \d+s\); build \d+s; rest -p \d+ \d+s$")

    def test_a_listed_test_no_slice_ran_makes_the_run_incomplete(self):
        self.rules(slice=dict(PLAY, drop=["TestB"]))
        r = self.all()
        self.assertIn(" INCOMPLETE ", r.first)
        self.assertIn("./cmd/server: TestB", " ".join(self.summary_of(r)["incomplete"]))

    def all(self, *args):
        return self.gate("go", "--tree", self.tree, "--all", *args)

    def test_heavy_packages_run_as_slices_of_one_build_beside_the_rest(self):
        self.rules()
        r = self.all()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        rest = self.go_calls("test", "-json")
        self.assertEqual(len(rest), 1)
        a = rest[0]["argv"]
        self.assertEqual(a[-2:], [LISTED[1], LISTED[2]])
        self.assertEqual(a[a.index("-p") + 1], str(os.cpu_count() - 7))
        self.assertEqual(a[a.index("-timeout") + 1], "2400s")
        builds = self.go_calls("test", "-c")
        self.assertEqual(len(builds), 1)
        self.assertEqual(builds[0]["argv"][-2:], ["./cmd/server", "./internal/worker"])
        self.assertEqual(builds[0]["argv"][builds[0]["argv"].index("-tags") + 1], "integration")
        slices = self.go_calls("tool", "test2json")
        back = str(self.tree / "backend-golang")
        self.assertEqual(sorted(c["cwd"] for c in slices), [back + "/cmd/server"] * 4 + [back + "/internal/worker"] * 3)
        for c in slices:
            self.assertIn("-test.timeout=2400s", c["argv"])
            self.assertIn("6/6 busy", c["shell"])
        want = count_go_events("go_green", "pass")
        self.assertRegex(r.first, rf"^GATE go GREEN pass={want + 18} fail=0 ")
        s = self.summary_of(r)
        self.assertEqual([(x["pkg"], len(x["slices"])) for x in s["shards"]["sliced"]],
                         [("./cmd/server", 4), ("./internal/worker", 3)])
        self.assertTrue(s["cmd"].endswith(" ./..."), s["cmd"])
        self.assertEqual(s["packages"], {"./internal/logger": want, "./internal/tag": 0, "./cmd/server": 9, "./internal/worker": 9})
        self.assertRegex(r.stdout, r"(?m)^sliced: ./cmd/server x4 ")

    def test_every_listed_name_runs_in_one_slice_and_the_last_takes_whatever_is_left(self):
        self.rules()
        self.all()
        server = [c["argv"] for c in self.go_calls("tool", "test2json") if c["cwd"].endswith("cmd/server")]
        runs = [a[a.index("-test.run") + 1] for a in server if "-test.run" in a]
        skips = [a[a.index("-test.skip") + 1] for a in server if "-test.skip" in a]
        self.assertEqual((len(runs), len(skips)), (3, 1))
        self.assertEqual([a for a in server if "-test.run" in a and "-test.skip" in a], [])
        named = [n for pat in runs for n in pat[2:-2].split("|")]
        self.assertEqual(sorted(named), sorted(set(named)))
        self.assertEqual(sorted(skips[0][2:-2].split("|")), sorted(named))
        self.assertLess(set(named), set(SLICE_NAMES))
        self.assertGreaterEqual(len(named), 6)

    def test_fewer_names_than_slices_never_leaves_a_slice_running_everything_twice(self):
        import gate
        self.assertEqual(gate._shard_filters([], 4), [[]])
        self.assertEqual(gate._shard_filters(["TestA"], 4), [[]])
        self.assertEqual(gate._shard_filters(["TestA", "TestB"], 4), [["-test.run", "^(TestA)$"], ["-test.skip", "^(TestA)$"]])

    def test_slices_even_out_measured_time_and_keep_every_name_in_exactly_one(self):
        names = [f"Test{i}" for i in range(40)]
        secs = {x: float(i % 7) ** 2 for i, x in enumerate(names) if i % 5}  # 8 names never timed, some at 0 s
        for n in (2, 3, 4):
            filters = gate._shard_filters(names, n, secs)
            groups = [re.compile(f[1]) for f in filters[:-1]]
            self.assertEqual([f[0] for f in filters], ["-test.run"] * (n - 1) + ["-test.skip"])
            ran = [[x for x in names if g.search(x)] for g in groups]
            ran.append([x for x in names if not re.search(filters[-1][1], x)])
            self.assertEqual(sorted(x for g in ran for x in g), sorted(names))
            load = [sum(secs.get(x, 9.0) for x in g) for g in ran]
            self.assertLess(max(load) - min(load), 37, f"{n} slices: {load}")
        zero = gate._shard_filters(["TestA", "TestB", "TestC"], 3, {"TestA": 0.0, "TestB": 0.0, "TestC": 0.0})
        self.assertNotIn("^()$", [f[1] for f in zero])

    def test_a_slice_whose_binary_dies_makes_the_run_incomplete(self):
        self.rules(last=go_replay("go_binary_killed"))
        r = self.all()
        self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
        self.assertIn(" INCOMPLETE ", r.first)

    def test_a_red_test_in_one_slice_is_red(self):
        self.rules(last=dict(PLAY, red=["TestD"]))
        r = self.all()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn(" RED ", r.first)
        self.assertIn("TestD", self.summary_of(r)["failed"])

    def test_a_slice_build_that_fails_is_a_build_failure_and_starts_no_slice(self):
        self.rules(build={"text": "# deepweave/backend-golang/cmd/server\ncmd/server/x_test.go:3:1: syntax error\n", "rc": 1})
        r = self.all()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn(" BUILD-FAIL ", r.first)
        self.assertIn("syntax error", r.stdout)
        self.assertEqual(self.go_calls("tool", "test2json"), [])

    def test_a_package_the_build_left_without_a_binary_is_incomplete(self):
        self.rules(build={"emit": {"server.test": SLICE_BIN}})
        r = self.all()
        self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
        self.assertIn("./internal/worker: go test -c built no test binary", self.summary_of(r)["incomplete"])

    def test_a_narrowed_or_opted_out_run_is_one_plain_go_test(self):
        for extra in (["--no-shard"], ["--run", "TestNewHandler_TextAddSource"], ["--pkg", "./cmd/server"]):
            with self.subTest(extra):
                self.rules()
                self.log_path.unlink(missing_ok=True)
                self.all(*extra)
                self.assertEqual([c["argv"][:2] for c in self.calls("go")], [["test", "-json"]])

    def test_a_package_list_that_cannot_be_read_falls_back_to_the_plain_run(self):
        self.rules(list={"text": "pattern ./...: directory prefix . does not contain main module\n", "rc": 1})
        r = self.all()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual([c["argv"][:2] for c in self.calls("go")], [["list", "-tags"], ["test", "-json"]])
        self.assertEqual(self.calls("go")[-1]["argv"][-1], "./...")
        self.assertRegex(r.stdout, r"(?m)^not sliced: go list rc=1: pattern \./\.\.\.: directory prefix")

    def test_temporary_binaries_and_raw_streams_are_gone_afterwards(self):
        self.rules()
        r = self.all()
        builds = self.go_calls("test", "-c")[0]["argv"]
        self.assertFalse(os.path.exists(builds[builds.index("-o") + 1]))
        out = pathlib.Path(self.summary_of(r)["out"])
        self.assertEqual(sorted(p.name for p in out.parent.iterdir() if ".raw" in p.name), [])


class OutputShapeTest(Harness):
    def test_default_out_goes_under_tree_tmp_gate(self):
        self.fake(go=go_replay("go_green"))
        r = self.gate("go", "--tree", self.tree, "--pkg", LOGGER)
        out = r.first.rsplit("out=", 1)[1]
        self.assertTrue(out.startswith(str(self.tree / "tmp/gate/go-")), out)
        self.assertTrue(pathlib.Path(out).exists())

    def test_two_runs_do_not_share_a_default_out(self):
        self.fake(go=go_replay("go_green"))
        a = self.gate("go", "--tree", self.tree, "--pkg", LOGGER).first.rsplit("out=", 1)[1]
        b = self.gate("go", "--tree", self.tree, "--pkg", LOGGER).first.rsplit("out=", 1)[1]
        self.assertNotEqual(a, b)

    def test_out_file_keeps_the_failure_message_verbatim_as_text(self):
        self.fake(go=go_replay("go_red"))
        out = self.fresh_out()
        r = self.gate("go", "--tree", self.tree, "--pkg", LOGGER, "--out", out)
        self.assertEqual(r.first.rsplit("out=", 1)[1], str(out))
        text = out.read_text(encoding="utf-8")
        self.assertIn("zz_probe_test.go:15: boom: want 1 got 2", text)
        self.assertNotIn('"Action"', text)

    def test_summary_json_shape(self):
        self.fake(go=go_replay("go_red"))
        r = self.gate("go", "--tree", self.tree, "--pkg", LOGGER, "--label", "slice-a")
        s = self.summary_of(r)
        for key in ("mode", "tree", "verdict", "exit", "pass", "fail", "skip", "failed", "incomplete", "known_red", "out", "seconds", "cmd", "label"):
            self.assertIn(key, s)
        self.assertEqual(s["mode"], "go")
        self.assertEqual(s["verdict"], "RED")
        self.assertEqual(s["exit"], 1)
        self.assertEqual(s["fail"], 2)
        self.assertEqual(s["label"], "slice-a")
        self.assertEqual(s["tree"], str(self.tree))

    def test_import_api_returns_the_same_summary(self):
        import gate
        env = dict(os.environ)
        os.environ.update(self.env)
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(env)))
        self.fake(go=go_replay("go_red"))
        s = gate.run_gate(["go", "--tree", str(self.tree), "--pkg", LOGGER, "--out", str(self.fresh_out())])
        self.assertEqual(s["verdict"], "RED")
        self.assertEqual(s["exit"], 1)
        with self.assertRaises(gate.ToolError):
            gate.run_gate(["go", "--tree", str(self.tmp / "nope")])

    def test_tool_error_replaces_an_earlier_green_summary_at_the_same_out(self):
        self.fake(go=go_replay("go_green"))
        out = self.fresh_out()
        self.assertEqual(self.gate("go", "--tree", self.tree, "--pkg", LOGGER, "--out", out).returncode, 0)
        r = self.gate("go", "--tree", self.tree, "--pkg", "./internal/nope", "--out", out)
        self.assertEqual(r.returncode, 2)
        s = json.loads(pathlib.Path(str(out) + ".summary.json").read_text(encoding="utf-8"))
        self.assertEqual(s["verdict"], "TOOL-ERROR")
        self.assertEqual(s["exit"], 2)
        self.assertIn("internal/nope", s["error"])

    def test_killed_gate_leaves_no_earlier_summary_behind(self):
        self.fake(go=go_replay("go_green"))
        out = self.fresh_out()
        self.gate("go", "--tree", self.tree, "--pkg", LOGGER, "--out", out)
        summary = pathlib.Path(str(out) + ".summary.json")
        self.assertTrue(summary.exists())
        self.fake(go={"text": "", "sleep": 30})
        p = subprocess.Popen([sys.executable, str(GATE), "go", "--tree", str(self.tree), "--pkg", LOGGER, "--out", str(out)],
                             env=self.env, stdout=subprocess.DEVNULL)
        deadline = time.time() + 10
        while time.time() < deadline and len(self.calls("go")) < 2:
            time.sleep(0.05)
        self.assertFalse(summary.exists())
        p.kill()
        p.wait()
        os.kill(self.calls("go")[-1]["pid"], signal.SIGKILL)

    def test_stale_raw_stream_file_is_removed_after_a_normal_run(self):
        self.fake(go=go_replay("go_green"))
        out = self.fresh_out()
        self.gate("go", "--tree", self.tree, "--pkg", LOGGER, "--out", out)
        self.assertFalse(pathlib.Path(str(out) + ".raw").exists())


class FeTest(Harness):
    def fe(self, fixture, *args):
        self.fake(npx=text_replay(fixture))
        return self.gate("fe", "--tree", self.tree, "--project", "frontend", *(args or ("--include", FE_SPEC)))

    def test_green_counts_and_command(self):
        r = self.fe("fe_green")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertRegex(r.first, r"^GATE fe GREEN pass=2 fail=0 skip=0 ")
        call = self.calls("npx")[-1]
        self.assertEqual(call["cwd"], str(self.tree / "angular-workspace"))
        self.assertEqual(call["argv"][:4], ["ng", "test", "frontend", "--watch=false"])
        self.assertEqual(call["argv"][call["argv"].index("--include") + 1], FE_SPEC)

    def test_include_forms_normalize_relative_to_the_workspace(self):
        self.fake(npx=text_replay("fe_green"))
        for form in (FE_SPEC, f"angular-workspace/{FE_SPEC}", str(self.tree / "angular-workspace" / FE_SPEC)):
            with self.subTest(form):
                r = self.gate("fe", "--tree", self.tree, "--project", "frontend", "--include", form)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                a = self.calls("npx")[-1]["argv"]
                self.assertEqual(a[a.index("--include") + 1], FE_SPEC)

    def test_include_glob_must_match_something(self):
        self.fake(npx=text_replay("fe_green"))
        self.assertEqual(self.gate("fe", "--tree", self.tree, "--project", "frontend", "--include", "**/site-content.spec.ts").returncode, 0)
        self.assertEqual(self.gate("fe", "--tree", self.tree, "--project", "frontend", "--include", "**/zz-nope.spec.ts").returncode, 2)

    def test_missing_include_is_a_tool_error_before_running(self):
        self.fake(npx=text_replay("fe_green"))
        r = self.gate("fe", "--tree", self.tree, "--project", "frontend", "--include", "projects/frontend/src/app/zz.spec.ts")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertEqual(self.calls("npx"), [])

    def test_missing_node_modules_is_a_tool_error_naming_the_fix(self):
        (self.tree / "angular-workspace/node_modules").rmdir()
        r = self.gate("fe", "--tree", self.tree, "--project", "frontend")
        self.assertEqual(r.returncode, 2)
        self.assertIn("pnpm install", r.stdout + r.stderr)
        self.assertEqual(self.calls("npx"), [])

    def test_unknown_project_is_a_tool_error(self):
        self.assertEqual(self.gate("fe", "--tree", self.tree, "--project", "nope").returncode, 2)

    def test_could_not_determine_executable_is_a_tool_error(self):
        self.fake(npx={"text": "npm error could not determine executable to run\n", "rc": 1})
        r = self.gate("fe", "--tree", self.tree, "--project", "frontend")
        self.assertEqual(r.returncode, 2, r.stdout)

    def test_red_names_and_messages_without_ansi(self):
        r = self.fe("fe_red")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("GATE fe RED pass=1 fail=2 skip=0", r.first)
        s = self.summary_of(r)
        self.assertEqual(sorted(s["failed"]), [
            "projects/frontend/src/app/zz-probe-fe_red.spec.ts > zz probe > fails one",
            "projects/frontend/src/app/zz-probe-fe_red.spec.ts > zz probe > nested > fails two"])
        self.assertIn("expected 1 to be 2", r.stdout)
        self.assertIn("kaboom two", r.stdout)
        self.assertNotIn("\x1b", r.stdout)
        self.assertNotIn("\x1b", pathlib.Path(s["out"]).read_text(encoding="utf-8"))

    def test_expect_red(self):
        self.fake(npx=text_replay("fe_red"))
        self.assertEqual(self.gate("fe", "--tree", self.tree, "--project", "frontend", "--expect", "red").returncode, 0)

    def test_compile_error_is_build_fail_and_not_red(self):
        r = self.fe("fe_compile_error", "--include", FE_SPEC, "--expect", "red")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn(" BUILD-FAIL ", r.first)
        self.assertIn("TS2322", r.stdout)

    def test_no_tests_forms(self):
        for fixture in ("fe_no_tests", "fe_all_skip"):
            with self.subTest(fixture):
                r = self.fe(fixture)
                self.assertEqual(r.returncode, 3, r.stdout)
                self.assertIn(" NO-TESTS ", r.first)

    def test_suite_that_failed_to_load_is_incomplete(self):
        for fixture in ("fe_collect_error", "fe_empty_spec"):
            with self.subTest(fixture):
                r = self.fe(fixture)
                self.assertEqual(r.returncode, 4, r.stdout)
                self.assertIn(" INCOMPLETE ", r.first)

    def test_unhandled_error_with_all_passed_is_incomplete(self):
        r = self.fe("fe_unhandled")
        self.assertEqual(r.returncode, 4, r.stdout)
        self.assertIn("late boom", r.stdout)

    def test_no_summary_line_is_incomplete_even_with_exit_zero(self):
        head = (FIXTURES / "fe_green.txt").read_text(encoding="utf-8").split("Test Files")[0]
        self.fake(npx={"text": head, "rc": 0})
        r = self.gate("fe", "--tree", self.tree, "--project", "frontend")
        self.assertEqual(r.returncode, 4, r.stdout)

    def test_killed_is_incomplete(self):
        self.fake(npx={"text": "Building...\n", "kill_self": True})
        self.assertEqual(self.gate("fe", "--tree", self.tree, "--project", "frontend").returncode, 4)

    def test_wall_clock_timeout_is_incomplete(self):
        self.fake(npx={"text": "Building...\n", "sleep": 30})
        r = self.gate("fe", "--tree", self.tree, "--project", "frontend", "--timeout", "1s")
        self.assertEqual(r.returncode, 4, r.stdout)
        self.assertIn("timeout", r.stdout.lower())

    def test_fewer_test_files_than_includes_is_incomplete(self):
        r = self.fe("fe_green", "--include", FE_SPEC, "--include", "projects/frontend/src/app/other.spec.ts")
        self.assertEqual(r.returncode, 4, r.stdout)

    def test_known_red_uses_the_full_name(self):
        k = self.tmp / "k.txt"
        k.write_text("projects/frontend/src/app/zz-probe-fe_red.spec.ts > zz probe > fails one\n"
                     "projects/frontend/src/app/zz-probe-fe_red.spec.ts > zz probe > nested > fails two\n", encoding="utf-8")
        self.fake(npx=text_replay("fe_red"))
        r = self.gate("fe", "--tree", self.tree, "--project", "frontend", "--known-red", k)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn(" RED-KNOWN ", r.first)

    def test_error_text_in_test_logs_is_not_a_build_failure(self):
        real = (FIXTURES / "fe_green.txt").read_text(encoding="utf-8")
        noisy = real.replace(" Test Files", "stderr | x.spec.ts > y\n[ERROR] logged by the code under test\nNo tests found matching nothing\n\n Test Files", 1)
        self.assertNotEqual(real, noisy)
        self.fake(npx={"text": noisy, "rc": 0})
        r = self.gate("fe", "--tree", self.tree, "--project", "frontend")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn(" GREEN ", r.first)

    def test_test_title_with_brackets_is_a_failure_not_a_suite_error(self):
        real = (FIXTURES / "fe_red.txt").read_text(encoding="utf-8")
        titled = real.replace("fails one", "fails one [ a b ]")
        self.assertNotEqual(real, titled)
        self.fake(npx={"text": titled, "rc": 1})
        r = self.gate("fe", "--tree", self.tree, "--project", "frontend")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn(" RED ", r.first)

    def test_fe_build(self):
        self.fake(npx={"text": "Application bundle generation complete.\n", "rc": 0})
        r = self.gate("fe-build", "--tree", self.tree, "--project", "admin")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("GATE fe-build GREEN", r.first)
        self.assertEqual(self.calls("npx")[-1]["argv"], ["ng", "build", "admin"])
        self.fake(npx=text_replay("fe_compile_error"))
        r = self.gate("fe-build", "--tree", self.tree, "--project", "admin")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn(" BUILD-FAIL ", r.first)
        self.assertIn("TS2322", r.stdout)
        self.fake(npx={"kill_self": True})
        self.assertEqual(self.gate("fe-build", "--tree", self.tree, "--project", "admin").returncode, 4)


class FeSlotTest(Harness):
    """Whole-project runs go one at a time; narrow runs and builds use their own small pool."""
    SLOT = [sys.executable, str(GATE.parent / "dockerslot.py")]
    STATUS = [sys.executable, "-c",
              "import os, subprocess, sys\n"
              "slot = sys.argv[1]\n"
              "for pool, n in (('fe', '1'), ('fe-narrow', '3')):\n"
              "    sys.stdout.write(subprocess.run([sys.executable, slot, '--pool', pool, '--slots', n, '--status'],\n"
              "                                    capture_output=True, text=True).stdout)\n"
              "print('workers=' + os.environ.get('VITEST_MAX_WORKERS', 'unset'))\n",
              str(GATE.parent / "dockerslot.py")]

    def setUp(self):
        super().setUp()
        self.env.pop("VITEST_MAX_WORKERS", None)

    def during_the_run(self, *args):
        """What the pools and the worker cap looked like from inside the ng process."""
        self.fake(npx=dict(text_replay("fe_green"), shell=self.STATUS))
        r = self.gate(*args, "--tree", self.tree, "--project", "frontend")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return self.calls("npx")[-1]["shell"], r

    def hold(self, pool, slots, seconds):
        holder = subprocess.Popen(self.SLOT + ["--pool", pool, "--slots", str(slots), "--", sys.executable, "-c",
                                               f"import time; time.sleep({seconds})"], env=self.env)
        self.addCleanup(holder.wait)
        self.addCleanup(holder.kill)
        lock = self.tmp / f"slots/{pool}-0.lock"
        deadline = time.time() + 10
        while time.time() < deadline and not (lock.exists() and lock.read_text()):
            time.sleep(0.05)
        self.assertTrue(lock.exists() and lock.read_text(), "the holder never took its slot")
        return holder

    def test_whole_project_run_holds_the_only_whole_slot_and_keeps_every_worker(self):
        seen, r = self.during_the_run("fe")
        self.assertIn("fe: 1/1 busy", seen)
        self.assertIn("fe-narrow: 0/3 busy", seen)
        self.assertIn("workers=unset", seen)
        self.assertEqual(self.summary_of(r)["slot_wait"], 0.0)
        self.assertNotIn("fe slot:", r.stdout)

    def test_include_run_holds_one_narrow_slot_with_capped_workers(self):
        seen, r = self.during_the_run("fe", "--include", FE_SPEC)
        self.assertIn("fe: 0/1 busy", seen)
        self.assertIn("fe-narrow: 1/3 busy", seen)
        self.assertIn("workers=4", seen)
        self.assertTrue(self.summary_of(r)["cmd"].startswith("VITEST_MAX_WORKERS=4 "), self.summary_of(r)["cmd"])

    def test_build_holds_one_narrow_slot_without_a_worker_cap(self):
        self.fake(npx={"text": "", "rc": 0, "shell": self.STATUS})
        r = self.gate("fe-build", "--tree", self.tree, "--project", "frontend")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        seen = self.calls("npx")[-1]["shell"]
        self.assertIn("fe-narrow: 1/3 busy", seen)
        self.assertIn("workers=unset", seen)

    def test_slots_are_free_again_after_the_run(self):
        self.during_the_run("fe")
        self.during_the_run("fe", "--include", FE_SPEC)
        for pool, n in (("fe", "1"), ("fe-narrow", "3")):
            status = subprocess.run(self.SLOT + ["--pool", pool, "--slots", n, "--status"], env=self.env,
                                    capture_output=True, text=True).stdout
            self.assertIn(f"{pool}: 0/{n} busy", status)

    def test_second_whole_run_gives_up_with_slot_timeout_and_never_starts_ng(self):
        self.hold("fe", 1, 30)
        self.fake(npx=text_replay("fe_green"))
        r = self.gate("fe", "--tree", self.tree, "--project", "frontend", "--max-wait", "0.2")
        self.assertEqual(r.returncode, 75, r.stdout + r.stderr)
        self.assertRegex(r.first, r"^GATE fe SLOT-TIMEOUT ")
        self.assertEqual(self.calls("npx"), [])
        self.assertIn("waiting for a fe slot; 1/1 busy", r.stdout)
        self.assertIn("slot 1:", r.stdout)

    def test_narrow_run_does_not_wait_for_a_whole_run(self):
        self.hold("fe", 1, 30)
        self.fake(npx=text_replay("fe_green"))
        r = self.gate("fe", "--tree", self.tree, "--project", "frontend", "--include", FE_SPEC, "--max-wait", "0.2")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertLess(self.summary_of(r)["slot_wait"], 1)

    def test_fourth_narrow_run_gives_up_when_all_three_slots_are_held(self):
        holders = [subprocess.Popen(self.SLOT + ["--pool", "fe-narrow", "--slots", "3", "--", sys.executable, "-c",
                                                 "import time; time.sleep(30)"], env=self.env) for _ in range(3)]
        for h in holders:
            self.addCleanup(h.wait)
            self.addCleanup(h.kill)
        deadline = time.time() + 10
        locks = [self.tmp / f"slots/fe-narrow-{i}.lock" for i in range(3)]
        while time.time() < deadline and not all(p.exists() and p.read_text() for p in locks):
            time.sleep(0.05)
        self.fake(npx=text_replay("fe_green"))
        r = self.gate("fe", "--tree", self.tree, "--project", "frontend", "--include", FE_SPEC, "--max-wait", "0.2")
        self.assertEqual(r.returncode, 75, r.stdout + r.stderr)
        self.assertIn("3/3 busy", r.stdout)
        self.assertEqual(self.calls("npx"), [])

    def test_queued_run_starts_when_the_slot_frees_and_the_queue_is_not_on_the_clock(self):
        self.hold("fe", 1, 3)
        self.fake(npx=text_replay("fe_green"))
        # WHY --timeout 2s: shorter than the 3 s queue, so a clock that started before the slot would report INCOMPLETE.
        r = self.gate("fe", "--tree", self.tree, "--project", "frontend", "--timeout", "2s")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertRegex(r.first, r"^GATE fe GREEN pass=2 ")
        s = self.summary_of(r)
        self.assertGreaterEqual(s["slot_wait"], 1)
        self.assertLess(s["seconds"], s["slot_wait"])
        self.assertRegex(r.stdout, r"(?m)^fe slot: waited \d")
        self.assertRegex(pathlib.Path(s["out"]).read_text(encoding="utf-8"), r"(?m)^fe slot: waited \d")

    def test_two_whole_runs_in_one_process_do_not_wait_on_each_other(self):
        self.fake(npx=text_replay("fe_green"))
        code = ("import sys, gate\n"
                "argv = ['fe', '--tree', sys.argv[1], '--project', 'frontend', '--max-wait', '2']\n"
                "print([gate.run_gate(argv)['verdict'] for _ in range(2)])\n")
        r = subprocess.run([sys.executable, "-c", code, str(self.tree)], env={**self.env, "PYTHONPATH": str(GATE.parent)},
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.stdout.strip(), "['GREEN', 'GREEN']", r.stdout + r.stderr)

    def test_signal_while_queued_is_incomplete_and_never_starts_ng(self):
        self.hold("fe", 1, 30)
        self.fake(npx=text_replay("fe_green"))
        p = subprocess.Popen([sys.executable, str(GATE), "fe", "--tree", str(self.tree), "--project", "frontend"],
                             env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        time.sleep(1.5)
        p.send_signal(signal.SIGTERM)
        out, _ = p.communicate(timeout=20)
        self.assertEqual(p.returncode, 4, out)
        self.assertRegex(out.splitlines()[0], r"^GATE fe INCOMPLETE ")
        self.assertIn("while waiting for a slot", out)
        self.assertEqual(self.calls("npx"), [])

    def test_max_wait_must_be_seconds(self):
        self.fake(npx=text_replay("fe_green"))
        r = self.gate("fe", "--tree", self.tree, "--project", "frontend", "--max-wait", "soon")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertEqual(self.calls("npx"), [])

    def test_modes_without_ng_take_no_frontend_slot(self):
        self.hold("fe", 1, 30)
        self.fake(go=go_replay("go_green"))
        r = self.gate("go", "--tree", self.tree, "--pkg", LOGGER)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIsNone(self.summary_of(r)["slot_wait"])


class AiTest(Harness):
    def ai(self, fixture, *args):
        self.fake(docker={"run": text_replay(fixture)})
        return self.gate("ai", "--tree", self.tree, "--repo", self.repo, *args)

    def test_green_and_exact_container_command(self):
        r = self.ai("ai_green", "tests/test_config.py")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertRegex(r.first, r"^GATE ai GREEN pass=25 fail=0 skip=0 ")
        a = self.calls("docker")[-1]["argv"]
        self.assertRegex(a[3], r"^seven-phase\.gate=\d+-\d+$")
        self.assertEqual(a, [
            "run", "--rm", "--label", a[3], "--network", "none",
            "-v", f"{self.tree}/ai-service:/app:ro",
            "-v", f"{self.repo}/ai-service/.venv:/app/.venv:ro",
            "-w", "/app", "-e", "PYTHONDONTWRITEBYTECODE=1", "-e", "LANGFUSE_TRACING_ENABLED=false",
            "-e", "APP_ENV=development", "-e", "MYPY_CACHE_DIR=/tmp/mypy",
            "ghcr.io/astral-sh/uv:python3.12-bookworm", ".venv/bin/python",
            "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/test_config.py"])

    def test_mount_point_is_created_in_the_tree(self):
        self.assertFalse((self.tree / "ai-service/.venv").exists())
        self.ai("ai_green", "tests/test_config.py")
        self.assertTrue((self.tree / "ai-service/.venv").is_dir())

    def test_path_forms_normalize_and_keep_the_node_id(self):
        self.fake(docker={"run": text_replay("ai_green")})
        for form, want in (("tests/test_config.py", "tests/test_config.py"),
                           ("ai-service/tests/test_config.py", "tests/test_config.py"),
                           (str(self.tree / "ai-service/tests/test_config.py"), "tests/test_config.py"),
                           ("tests/test_config.py::test_a", "tests/test_config.py::test_a")):
            with self.subTest(form):
                r = self.gate("ai", "--tree", self.tree, "--repo", self.repo, form)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertEqual(self.calls("docker")[-1]["argv"][-1], want)

    def test_missing_path_is_a_tool_error_before_running(self):
        r = self.ai("ai_green", "tests/test_zz.py")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertEqual(self.calls("docker"), [])

    def test_pytest_verdicts(self):
        for fixture, verdict, code, needle in (
                ("ai_no_tests", "NO-TESTS", 3, None),
                ("ai_all_skip", "NO-TESTS", 3, None),
                ("ai_red", "RED", 1, "test_zz_probe.py::test_bad"),
                ("ai_collect_error", "BUILD-FAIL", 1, "not_a_module_zz"),
                ("ai_fixture_error", "INCOMPLETE", 4, "fx")):
            with self.subTest(fixture):
                r = self.ai(fixture, "tests/test_config.py")
                self.assertEqual(r.returncode, code, r.stdout)
                self.assertIn(f" {verdict} ", r.first)
                if needle:
                    self.assertIn(needle, r.stdout)

    def test_red_counts(self):
        r = self.ai("ai_red", "tests/test_config.py")
        self.assertIn("pass=1 fail=1 skip=0", r.first)
        self.assertEqual(self.summary_of(r)["failed"], ["tests/test_zz_probe.py::test_bad"])

    def test_collect_error_is_not_red_under_expect_red(self):
        self.assertEqual(self.ai("ai_collect_error", "tests/test_config.py", "--expect", "red").returncode, 1)

    def test_container_start_failure_and_usage_errors_are_tool_errors(self):
        for fixture in ("ai_venv_macos", "ai_missing_path"):
            with self.subTest(fixture):
                r = self.ai(fixture, "tests/test_config.py")
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)

    def test_macos_venv_is_refused_before_starting_a_container(self):
        (self.repo / "ai-service/.venv/pyvenv.cfg").write_text(
            "home = /Users/x/.local/share/uv/python/cpython-3.12-macos-aarch64-none/bin\n", encoding="utf-8")
        r = self.ai("ai_green", "tests/test_config.py")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("macOS", r.stdout + r.stderr)
        self.assertEqual(self.calls("docker"), [])

    def test_missing_venv_is_a_tool_error(self):
        (self.repo / "ai-service/.venv/pyvenv.cfg").unlink()
        self.assertEqual(self.ai("ai_green", "tests/test_config.py").returncode, 2)

    def test_repo_is_required(self):
        self.assertEqual(self.gate("ai", "--tree", self.tree).returncode, 2)

    def test_ruff(self):
        r = self.ai("ai_ruff_green", "--kind", "ruff", "tests/test_config.py")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("GATE ai-ruff GREEN", r.first)
        self.assertEqual(self.calls("docker")[-1]["argv"][-6:], ["-m", "ruff", "check", "--no-cache", "--output-format=concise", "tests/test_config.py"])
        r = self.ai("ai_ruff_red", "--kind", "ruff", "tests/test_config.py")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("GATE ai-ruff RED pass=0 fail=3", r.first)
        self.assertIn("F401", r.stdout)

    def test_ruff_default_targets(self):
        self.ai("ai_ruff_green", "--kind", "ruff")
        self.assertEqual(self.calls("docker")[-1]["argv"][-2:], ["app", "tests"])

    def test_mypy(self):
        r = self.ai("ai_mypy_green", "--kind", "mypy")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("GATE ai-mypy GREEN", r.first)
        self.assertEqual(self.calls("docker")[-1]["argv"][-3:], ["-m", "mypy", "app"])
        r = self.ai("ai_mypy_red", "--kind", "mypy")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("GATE ai-mypy RED pass=0 fail=2", r.first)
        self.assertIn("app/zz_probe.py:1", r.stdout)

    def test_docker_daemon_down_is_a_tool_error_even_with_exit_1(self):
        self.fake(docker={"run": {"text": "docker: Cannot connect to the Docker daemon at unix:///x. Is it running?\n", "rc": 1}})
        r = self.gate("ai", "--tree", self.tree, "--repo", self.repo)
        self.assertEqual(r.returncode, 2, r.stdout)

    def test_daemon_text_in_test_output_does_not_hide_a_real_failure(self):
        real = (FIXTURES / "ai_red.txt").read_text(encoding="utf-8")
        self.fake(docker={"run": {"text": real.replace("E       assert 1 == 2", "E       Cannot connect to the Docker daemon"), "rc": 1}})
        r = self.gate("ai", "--tree", self.tree, "--repo", self.repo)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn(" RED ", r.first)

    def test_lint_exit_zero_without_its_success_line_is_incomplete(self):
        self.fake(docker={"run": {"text": "", "rc": 0}})
        for kind in ("ruff", "mypy"):
            with self.subTest(kind):
                self.assertEqual(self.gate("ai", "--tree", self.tree, "--repo", self.repo, "--kind", kind).returncode, 4)


class CleanDockerTest(Harness):
    def rows(self):
        return (tc_row("exited1", "exited", 5) + tc_row("dead1", "dead", 5)
                + tc_row("runningyoung", "running", 49) + tc_row("runningold", "running", 51)
                + tc_row("createdyoung", "created", 1))

    def test_dry_run_lists_and_removes_nothing(self):
        self.fake(docker={"ps": {"text": self.rows()}})
        r = self.gate("clean-docker")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        for cid in ("exited1", "dead1", "runningold"):
            self.assertIn(cid, r.stdout)
        self.assertNotIn("runningyoung", r.stdout)
        self.assertNotIn("createdyoung", r.stdout)
        self.assertEqual(self.removed(), [])
        self.assertIn("found=3", r.first)
        self.assertIn("--apply", r.stdout)

    def test_apply_removes_only_orphans_and_counts(self):
        self.fake(docker={"ps": {"text": self.rows()}})
        r = self.gate("clean-docker", "--apply")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.removed(), ["dead1", "exited1", "runningold"])
        self.assertIn("removed=3", r.first)

    def test_listing_is_filtered_by_the_label(self):
        self.fake(docker={"ps": {"text": ""}})
        r = self.gate("clean-docker")
        self.assertEqual(r.returncode, 0)
        a = self.calls("docker")[-1]["argv"]
        self.assertEqual(a[a.index("--filter") + 1], "label=org.testcontainers=true")
        self.assertIn("-a", a)
        self.assertIn("found=0", r.first)

    def test_row_without_the_label_is_never_touched(self):
        self.fake(docker={"ps": {"text": tc_row("devstack", "exited", 500, label="")}})
        r = self.gate("clean-docker", "--apply")
        self.assertEqual(self.removed(), [])
        self.assertIn("removed=0", r.first)

    def test_unparsable_row_is_a_tool_error_not_silently_kept(self):
        self.fake(docker={"ps": {"text": "garbage row\n"}})
        self.assertEqual(self.gate("clean-docker").returncode, 2)
        self.fake(docker={"ps": {"text": "x\trunning\tlast tuesday\ttrue\tc\t\t\t\n"}})
        self.assertEqual(self.gate("clean-docker").returncode, 2)

    def test_docker_failure_is_a_tool_error(self):
        self.fake(docker={"ps": {"text": "Cannot connect to the Docker daemon\n", "rc": 1}})
        self.assertEqual(self.gate("clean-docker").returncode, 2)

    def test_rm_failure_is_a_tool_error(self):
        self.fake(docker={"ps": {"text": self.rows()}, "rm": {"text": "boom\n", "rc": 1}})
        self.assertEqual(self.gate("clean-docker", "--apply").returncode, 2)

    def test_rm_also_removes_the_anonymous_volumes(self):
        self.fake(docker={"ps": {"text": self.rows()}})
        self.gate("clean-docker", "--apply")
        rm = [c["argv"] for c in self.calls("docker") if c["argv"][0] == "rm"][0]
        self.assertIn("-v", rm)

    def test_container_someone_else_is_already_removing_is_not_a_failure(self):
        for text in ("Error response from daemon: removal of container exited1 is already in progress\n",
                     "Error response from daemon: No such container: exited1\n"):
            with self.subTest(text):
                self.fake(docker={"ps": {"text": self.rows()}, "rm": {"text": text, "rc": 1}})
                r = self.gate("clean-docker", "--apply")
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def sweeps_around_the_run(self):
        """docker subcommands before and after the fake go test, in call order."""
        log = [json.loads(x) for x in self.log_path.read_text(encoding="utf-8").splitlines()]
        at = [i for i, c in enumerate(log) if c["name"] == "go"][0]
        subs = lambda part: [c["argv"][0] for c in part if c["name"] == "docker"]  # noqa: E731
        return subs(log[:at]), subs(log[at + 1:])

    def test_integ_run_removes_leftovers_before_and_after_and_prints_the_count(self):
        self.fake(go=go_replay("go_green"), docker={"ps": {"text": self.rows()}})
        r = self.gate("go", "--tree", self.tree, "--integ", "--pkg", LOGGER)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.sweeps_around_the_run(), (["ps", "rm"], ["ps", "rm"]))
        # WHY 6: the fake listing never shrinks, so each of the two sweeps removes the same three.
        self.assertEqual(self.removed(), ["dead1", "dead1", "exited1", "exited1", "runningold", "runningold"])
        self.assertIn("docker: cleaned 6 leftover testcontainers", r.stdout.splitlines())
        self.assertEqual(self.summary_of(r)["docker_cleaned"], 6)

    def test_integ_run_cleans_even_when_red(self):
        self.fake(go=go_replay("go_red"), docker={"ps": {"text": self.rows()}})
        self.gate("go", "--tree", self.tree, "--integ", "--pkg", LOGGER)
        self.assertEqual(self.sweeps_around_the_run()[1], ["ps", "rm"])

    def test_integ_run_cleans_when_the_slot_never_came(self):
        holder = subprocess.Popen([sys.executable, str(GATE.parent / "dockerslot.py"), "--no-sweep", "--slots", "1",
                                   "--", sys.executable, "-c", "import time; time.sleep(30)"], env=self.env)
        self.addCleanup(holder.wait)
        self.addCleanup(holder.kill)
        time.sleep(0.5)
        self.env["DOCKERSLOT_SLOTS"] = "1"
        self.fake(go=go_replay("go_green"), docker={"ps": {"text": self.rows()}})
        r = self.gate("go", "--tree", self.tree, "--integ", "--pkg", LOGGER, "--max-wait", "0.2")
        self.assertEqual(r.returncode, 75, r.stdout + r.stderr)
        self.assertEqual([c["argv"][0] for c in self.calls("docker")], ["ps", "rm", "ps", "rm"])

    def test_the_run_takes_its_slot_without_a_second_sweep(self):
        self.fake(go=go_replay("go_green"), docker={"ps": {"text": ""}})
        self.gate("go", "--tree", self.tree, "--integ", "--pkg", LOGGER)
        self.assertEqual([c["argv"][0] for c in self.calls("docker")], ["ps", "ps"])

    def test_unit_run_never_touches_docker(self):
        self.fake(go=go_replay("go_green"), docker={"ps": {"text": self.rows()}})
        self.gate("go", "--tree", self.tree, "--pkg", LOGGER)
        self.assertEqual(self.calls("docker"), [])

    def test_docker_failure_after_a_run_does_not_change_the_verdict(self):
        self.fake(go=go_replay("go_green"), docker={"ps": {"text": "nope\n", "rc": 1}})
        r = self.gate("go", "--tree", self.tree, "--integ", "--pkg", LOGGER)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn(" GREEN ", r.first)
        self.assertIn("clean", r.stdout.lower())


@unittest.skipUnless(sys.platform == "darwin", "the owner check reads the macOS process table")
class OwnerCheckTest(Harness):
    def listed(self, rows, ps):
        self.fake(docker={"ps": {"text": rows}})
        self.fake_ps(ps)
        r = self.gate("clean-docker", "--apply")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def test_container_of_a_live_go_test_is_kept_whatever_its_age(self):
        r = self.listed(go_row("young", 1) + go_row("old", 600), PS_OWNER_ALIVE)
        self.assertEqual(self.removed(), [])
        self.assertIn("found=0 removed=0 kept=2", r.first)

    def test_container_whose_go_test_has_exited_is_a_leftover_at_once(self):
        r = self.listed(go_row("young", 1) + go_row("reaper", 1, state="created"), PS_INIT)
        self.assertEqual(self.removed(), ["reaper", "young"])
        self.assertIn("- young owner-gone running", r.stdout)

    def test_same_pid_started_at_another_second_is_not_the_owner(self):
        self.listed(go_row("young", 1), PS_INIT + "90920 Tue Nov 17 08:29:36 2026\n")
        self.assertEqual(self.removed(), ["young"])

    def test_version_not_checked_against_a_live_run_is_judged_by_age_and_says_so(self):
        r = self.listed(go_row("young", 1, version="0.42.0") + go_row("old", 51, version="0.42.0"), PS_INIT)
        self.assertEqual(self.removed(), ["old"])
        self.assertIn("note: testcontainers-go 0.42.0 is not in VERIFIED_GO", r.stdout)

    def test_session_that_is_not_a_hash_is_judged_by_age(self):
        self.listed(go_row("young", 1, session="0b0e7a54-11de-4f3a-9a53-5f0c6d1f6a10"), PS_INIT)
        self.assertEqual(self.removed(), [])
        self.assertEqual(self.calls("ps"), [])

    def test_other_languages_are_judged_by_age(self):
        from _gate_fakes import REAL_SESSION
        self.listed(tc_row("java", "running", 1, session=REAL_SESSION, lang="java", version="0.41.0"), PS_INIT)
        self.assertEqual(self.removed(), [])

    def test_process_table_that_cannot_be_trusted_removes_nothing_by_owner(self):
        for ps in ("", f"90920 Tue Nov 17 08:29:35 2026\n", PS_INIT + "garbage row\n"):
            with self.subTest(ps):
                r = self.listed(go_row("young", 1) + tc_row("exited1", "exited", 5), ps)
                self.assertEqual(self.removed()[-1:], ["exited1"])
                self.assertNotIn("young", self.removed())
                self.assertIn("note: owner check skipped", r.stdout)

    def test_process_table_is_read_after_the_containers(self):
        self.listed(go_row("young", 1), PS_INIT)
        log = [json.loads(x)["name"] for x in self.log_path.read_text(encoding="utf-8").splitlines()]
        self.assertLess(log.index("docker"), log.index("ps"))

    def test_integ_run_keeps_a_parallel_runs_containers(self):
        self.fake(go=go_replay("go_green"), docker={"ps": {"text": go_row("theirs", 30) + tc_row("dead1", "dead", 5)}})
        self.fake_ps(PS_OWNER_ALIVE)
        r = self.gate("go", "--tree", self.tree, "--integ", "--pkg", LOGGER)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.removed(), ["dead1", "dead1"])


class OwnContainerTest(Harness):
    def stopped_ai_run(self, container_ls):
        self.fake(docker={"run": {"sleep": 30}, "container": {"text": container_ls}})
        return self.gate("ai", "--tree", self.tree, "--repo", self.repo, "--timeout", "1s")

    def test_stopped_ai_run_removes_the_container_it_started(self):
        r = self.stopped_ai_run("abc123\n")
        self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
        ls = [c["argv"] for c in self.calls("docker") if c["argv"][0] == "container"][0]
        run = [c["argv"] for c in self.calls("docker") if c["argv"][0] == "run"][0]
        self.assertEqual(ls[ls.index("--filter") + 1], "label=" + run[run.index("--label") + 1])
        self.assertEqual(self.removed(), ["abc123"])
        self.assertIn("docker: removed 1 container(s) the stopped run left running", r.stdout)

    def test_stopped_ai_run_whose_container_is_gone_says_nothing(self):
        r = self.stopped_ai_run("")
        self.assertEqual(self.removed(), [])
        self.assertNotIn("docker:", r.stdout)

    def test_finished_ai_run_does_not_look_for_a_container(self):
        self.fake(docker={"run": text_replay("ai_green")})
        self.gate("ai", "--tree", self.tree, "--repo", self.repo)
        self.assertEqual([c["argv"][0] for c in self.calls("docker")], ["run"])


ROUTES_SPEC = "projects/frontend/src/app/app.routes.spec.ts"
SERVER_NOW = "TypeError: Cannot read properties of null (reading 'server_now')"
CHARACTERS_TEST = ("projects/frontend/src/app/core/data/characters.spec.ts > CharactersService — the storage mock "
                   "does not outlive this file > hands the next spec file an un-mocked localStorage it has not written to")


class FeUnhandledBaselineTest(Harness):
    """fe_full_unhandled*: real whole-project frontend runs, 4 unhandled errors from app.routes.spec.ts."""

    def baseline(self, *lines):
        p = self.tmp / "baseline.txt"
        p.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return p

    def run_fixture(self, fixture, *args, text=None):
        self.fake(npx={"text": text, "rc": 1} if text is not None else text_replay(fixture))
        return self.gate("fe", "--tree", self.tree, "--project", "frontend", *args)

    def fixture_text(self, name):
        return (FIXTURES / f"{name}.txt").read_text(encoding="utf-8")

    def allow4(self):
        return f"unhandled 4 {ROUTES_SPEC} :: {SERVER_NOW}"

    def test_no_baseline_says_every_test_ran_not_that_tests_were_cut_off(self):
        r = self.run_fixture("fe_full_unhandled")
        self.assertEqual(r.returncode, 4, r.stdout)
        self.assertIn(" INCOMPLETE ", r.first)
        self.assertIn("every test ran", r.stdout)
        self.assertNotIn("never ran", r.stdout)
        self.assertIn("server_now", r.stdout)

    def test_a_cut_off_run_still_says_tests_never_ran(self):
        head = self.fixture_text("fe_full_unhandled").split(" Test Files")[0]
        r = self.run_fixture("fe_full_unhandled", text=head)
        self.assertEqual(r.returncode, 4, r.stdout)
        self.assertIn("never ran", r.stdout)

    def test_exactly_the_listed_unhandled_errors_is_red_known(self):
        r = self.run_fixture("fe_full_unhandled", "--known-red", self.baseline(self.allow4()))
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn(" RED-KNOWN ", r.first)
        kr = self.summary_of(r)["known_red"]
        self.assertEqual(kr["unhandled"], 4)
        self.assertEqual(kr["unhandled_absent"], [])
        self.assertIn("既存 unhandled: 4", r.stdout)

    def test_listed_unhandled_and_listed_failure_is_red_known(self):
        r = self.run_fixture("fe_full_unhandled_red", "--known-red", self.baseline(self.allow4(), CHARACTERS_TEST))
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn(" RED-KNOWN ", r.first)

    def test_listed_unhandled_cannot_absorb_a_new_failure(self):
        r = self.run_fixture("fe_full_unhandled_red", "--known-red", self.baseline(self.allow4()))
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn(" RED ", r.first)
        self.assertEqual(self.summary_of(r)["known_red"]["new"], [CHARACTERS_TEST])

    def test_listed_failure_alone_cannot_absorb_unhandled_errors(self):
        r = self.run_fixture("fe_full_unhandled_red", "--known-red", self.baseline(CHARACTERS_TEST))
        self.assertEqual(r.returncode, 4, r.stdout)
        self.assertIn(" INCOMPLETE ", r.first)

    def test_more_errors_than_listed_is_incomplete(self):
        r = self.run_fixture("fe_full_unhandled", "--known-red",
                             self.baseline(f"unhandled 3 {ROUTES_SPEC} :: {SERVER_NOW}"))
        self.assertEqual(r.returncode, 4, r.stdout)
        self.assertIn("exactly 3", r.stdout)

    def test_fewer_errors_than_listed_is_incomplete(self):
        r = self.run_fixture("fe_full_unhandled", "--known-red",
                             self.baseline(f"unhandled 5 {ROUTES_SPEC} :: {SERVER_NOW}"))
        self.assertEqual(r.returncode, 4, r.stdout)
        self.assertIn("exactly 5", r.stdout)

    def test_same_count_from_another_spec_is_incomplete(self):
        text = self.fixture_text("fe_full_unhandled").replace(
            f'originated in "{ROUTES_SPEC}"', 'originated in "projects/frontend/src/app/other.spec.ts"', 1)
        r = self.run_fixture("fe_full_unhandled", "--known-red", self.baseline(self.allow4()), text=text)
        self.assertEqual(r.returncode, 4, r.stdout)
        self.assertIn("other.spec.ts", r.stdout)

    def test_same_count_with_another_message_is_incomplete(self):
        text = self.fixture_text("fe_full_unhandled").replace(SERVER_NOW, "TypeError: a different crash", 1)
        r = self.run_fixture("fe_full_unhandled", "--known-red", self.baseline(self.allow4()), text=text)
        self.assertEqual(r.returncode, 4, r.stdout)
        self.assertIn("a different crash", r.stdout)

    def test_summary_count_disagreeing_with_parsed_blocks_is_incomplete(self):
        text = re.sub(r"(Errors\s+(?:\x1b\[[0-9;]*m)*)4 errors", r"\g<1>5 errors", self.fixture_text("fe_full_unhandled"))
        self.assertNotEqual(text, self.fixture_text("fe_full_unhandled"))
        r = self.run_fixture("fe_full_unhandled", "--known-red", self.baseline(self.allow4()), text=text)
        self.assertEqual(r.returncode, 4, r.stdout)

    def test_listed_unhandled_never_satisfies_expect_red(self):
        r = self.run_fixture("fe_full_unhandled", "--known-red", self.baseline(self.allow4()), "--expect", "red")
        self.assertEqual(r.returncode, 1, r.stdout)

    def test_zero_errors_with_a_listed_entry_is_green_and_reports_it_absent(self):
        r = self.gate_green_with(self.baseline(self.allow4()))
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn(" GREEN ", r.first)
        self.assertIn("名單內但這次沒出現", r.stdout)

    def gate_green_with(self, baseline):
        self.fake(npx=text_replay("fe_green"))
        return self.gate("fe", "--tree", self.tree, "--project", "frontend", "--known-red", baseline)

    def test_malformed_unhandled_line_is_a_tool_error(self):
        for bad in ("unhandled x spec.ts :: boom", f"unhandled 4 {ROUTES_SPEC}", "unhandled 0 a.spec.ts :: boom"):
            with self.subTest(bad):
                r = self.run_fixture("fe_full_unhandled", "--known-red", self.baseline(bad))
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)


class KnownRedAutoloadTest(Harness):
    def write_tree_list(self, rel, *lines):
        p = self.tree / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("# why this is on the list\n" + "\n".join(lines) + "\n", encoding="utf-8")
        return p

    def test_whole_frontend_run_reads_the_list_in_the_tree_and_says_so(self):
        p = self.write_tree_list("angular-workspace/known-red-frontend.txt", f"unhandled 4 {ROUTES_SPEC} :: {SERVER_NOW}")
        self.fake(npx=text_replay("fe_full_unhandled"))
        r = self.gate("fe", "--tree", self.tree, "--project", "frontend")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn(" RED-KNOWN ", r.first)
        self.assertIn(f"known-red: {p}", r.stdout)
        self.assertEqual(self.summary_of(r)["known_red_file"], str(p))

    def test_each_project_only_reads_its_own_list(self):
        self.write_tree_list("angular-workspace/known-red-frontend.txt", f"unhandled 4 {ROUTES_SPEC} :: {SERVER_NOW}")
        self.fake(npx=text_replay("fe_full_unhandled"))
        r = self.gate("fe", "--tree", self.tree, "--project", "admin")
        self.assertEqual(r.returncode, 4, r.stdout)

    def test_no_known_red_flag_turns_the_list_off(self):
        self.write_tree_list("angular-workspace/known-red-frontend.txt", f"unhandled 4 {ROUTES_SPEC} :: {SERVER_NOW}")
        self.fake(npx=text_replay("fe_full_unhandled"))
        r = self.gate("fe", "--tree", self.tree, "--project", "frontend", "--no-known-red")
        self.assertEqual(r.returncode, 4, r.stdout)
        self.assertIsNone(self.summary_of(r)["known_red_file"])

    def test_explicit_list_replaces_the_one_in_the_tree(self):
        self.write_tree_list("angular-workspace/known-red-frontend.txt", f"unhandled 4 {ROUTES_SPEC} :: {SERVER_NOW}")
        other = self.tmp / "other.txt"
        other.write_text("SomeOtherTest\n", encoding="utf-8")
        self.fake(npx=text_replay("fe_full_unhandled"))
        r = self.gate("fe", "--tree", self.tree, "--project", "frontend", "--known-red", other)
        self.assertEqual(r.returncode, 4, r.stdout)
        self.assertEqual(self.summary_of(r)["known_red_file"], str(other))

    def test_a_narrow_run_does_not_report_list_entries_as_absent(self):
        self.write_tree_list("angular-workspace/known-red-frontend.txt", f"unhandled 4 {ROUTES_SPEC} :: {SERVER_NOW}", CHARACTERS_TEST)
        self.fake(npx=text_replay("fe_green"))
        r = self.gate("fe", "--tree", self.tree, "--project", "frontend", "--include", FE_SPEC)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn(" GREEN ", r.first)
        self.assertNotIn("名單內但這次沒出現", r.stdout)

    def test_a_whole_run_reports_list_entries_as_absent(self):
        self.write_tree_list("angular-workspace/known-red-frontend.txt", CHARACTERS_TEST)
        self.fake(npx=text_replay("fe_green"))
        r = self.gate("fe", "--tree", self.tree, "--project", "frontend")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("名單內但這次沒出現", r.stdout)

    def test_go_integration_reads_the_backend_list(self):
        self.write_tree_list("backend-golang/known-red-integration.txt", "TestZZFail", "TestZZSub/bad_one")
        self.fake(go=go_replay("go_red"))
        r = self.gate("go", "--tree", self.tree, "--pkg", LOGGER, "--integ")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn(" RED-KNOWN ", r.first)

    def test_go_unit_run_never_reads_the_integration_list(self):
        self.write_tree_list("backend-golang/known-red-integration.txt", "TestZZFail", "TestZZSub/bad_one")
        self.fake(go=go_replay("go_red"))
        r = self.gate("go", "--tree", self.tree, "--pkg", LOGGER)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn(" RED ", r.first)

    def test_empty_list_in_the_tree_is_a_tool_error(self):
        self.write_tree_list("angular-workspace/known-red-frontend.txt")
        self.fake(npx=text_replay("fe_green"))
        r = self.gate("fe", "--tree", self.tree, "--project", "frontend")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)


class FullNameKnownRedInGoTest(Harness):
    """A list line absorbs its exact full name; only an explicit `TestX/*` reaches further."""

    def run_with(self, fixture, *names, pkg=LOGGER):
        p = self.tmp / "known.txt"
        p.write_text("\n".join(names) + "\n", encoding="utf-8")
        self.fake(go=go_replay(fixture))
        return self.gate("go", "--tree", self.tree, "--pkg", pkg, "--known-red", p)

    def test_listed_parent_does_not_absorb_a_new_subtest(self):
        r = self.run_with("go_new_subtest", "TestParent")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn(" RED ", r.first)
        self.assertEqual(sorted(self.summary_of(r)["known_red"]["new"]), ["TestParent/new_regression", "TestParent/old"])

    def test_listed_subtest_leaves_its_sibling_red(self):
        r = self.run_with("go_new_subtest", "TestParent/old")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertEqual(self.summary_of(r)["known_red"]["new"], ["TestParent/new_regression"])

    def test_star_absorbs_every_subtest_when_written_out(self):
        r = self.run_with("go_new_subtest", "TestParent/*")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn(" RED-KNOWN ", r.first)
        self.assertEqual(sorted(self.summary_of(r)["known_red"]["existing"]), ["TestParent/new_regression", "TestParent/old"])

    def test_star_also_absorbs_the_parents_own_failure(self):
        r = self.run_with("go_parent_own_fail", "TestOwn/*", "TestLogged/*", "TestRollup/*")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("TestOwn", self.summary_of(r)["known_red"]["existing"])

    def test_star_does_not_reach_a_name_that_only_shares_the_prefix(self):
        r = self.run_with("go_new_subtest", "TestPar/*")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertEqual(self.summary_of(r)["known_red"]["existing"], [])

    def test_absent_and_passed_understand_the_star(self):
        r = self.run_with("go_red", "TestZZFail", "TestZZSub/*", "TestGone/*", "TestZZSub/ok/*")
        kr = self.summary_of(r)["known_red"]
        self.assertEqual(kr["absent"], ["TestGone/*"])
        self.assertEqual(kr["passed"], ["TestZZSub/ok/*"])
        self.assertEqual(kr["new"], [])

    def test_a_star_with_a_passing_and_a_failing_subtest_is_neither_passed_nor_absent(self):
        kr = self.summary_of(self.run_with("go_red", "TestZZFail", "TestZZSub/*"))["known_red"]
        self.assertEqual(kr["passed"], [])
        self.assertEqual(kr["absent"], [])


class FullNameKnownRedInFeTest(Harness):
    NAME = "projects/frontend/src/app/zz-probe-fe_red.spec.ts > zz probe > fails one"

    def run_with(self, *names):
        p = self.tmp / "known.txt"
        p.write_text("\n".join(names) + "\n", encoding="utf-8")
        self.fake(npx=text_replay("fe_red"))
        return self.gate("fe", "--tree", self.tree, "--project", "frontend", "--known-red", p)

    def test_a_path_prefix_absorbs_nothing(self):
        for line in ("projects", "projects/frontend/src/app", "projects/frontend/src/app/zz-probe-fe_red.spec.ts",
                     "projects/*", "projects/frontend/src/app/*"):
            with self.subTest(line):
                r = self.run_with(line)
                self.assertEqual(r.returncode, 1, r.stdout)
                self.assertIn(" RED ", r.first)
                self.assertEqual(self.summary_of(r)["known_red"]["existing"], [])

    def test_one_full_name_absorbs_only_itself(self):
        r = self.run_with(self.NAME)
        self.assertEqual(r.returncode, 1, r.stdout)
        kr = self.summary_of(r)["known_red"]
        self.assertEqual(kr["existing"], [self.NAME])
        self.assertEqual(len(kr["new"]), 1)


class ZeroTestsBeatKnownRedTest(Harness):
    def known(self, *names):
        p = self.tmp / "known.txt"
        p.write_text("\n".join(names) + "\n", encoding="utf-8")
        return p

    def test_package_with_zero_tests_is_no_tests_even_when_every_red_is_listed(self):
        self.fake(go=go_replay("go_known_and_empty_pkg"))
        r = self.gate("go", "--tree", self.tree, "--pkg", LOGGER, "--pkg", "./internal/tag", "--known-red", self.known("TestListed"))
        self.assertEqual(r.returncode, 3, r.stdout)
        self.assertIn(" NO-TESTS ", r.first)
        self.assertIn("./internal/tag", r.stdout)

    def test_unmatched_run_is_no_tests_even_when_every_red_is_listed(self):
        self.fake(go=go_replay("go_known_run_partial"))
        r = self.gate("go", "--tree", self.tree, "--pkg", LOGGER, "--run", "TestListed", "--run", "TestMissingRegression",
                      "--known-red", self.known("TestListed"))
        self.assertEqual(r.returncode, 3, r.stdout)
        self.assertIn(" NO-TESTS ", r.first)
        self.assertEqual(self.summary_of(r)["run_unmatched"], ["TestMissingRegression"])

    def test_a_real_new_red_stays_red(self):
        self.fake(go=go_replay("go_known_and_empty_pkg"))
        r = self.gate("go", "--tree", self.tree, "--pkg", LOGGER, "--pkg", "./internal/tag", "--known-red", self.known("TestOther"))
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn(" RED ", r.first)

    def test_expect_red_does_not_turn_it_into_a_pass(self):
        self.fake(go=go_replay("go_known_and_empty_pkg"))
        r = self.gate("go", "--tree", self.tree, "--pkg", LOGGER, "--pkg", "./internal/tag", "--known-red", self.known("TestListed"),
                      "--expect", "red")
        self.assertEqual(r.returncode, 3, r.stdout)


class SkippedRunPatternTest(Harness):
    def go(self, fixture, *patterns):
        self.fake(go=go_replay(fixture))
        args = []
        for p in patterns:
            args += ["--run", p]
        return self.gate("go", "--tree", self.tree, "--pkg", LOGGER, *args)

    def test_pattern_that_only_hits_a_skipped_test_is_no_tests(self):
        for fixture, patterns, unmatched in (
                ("go_run_only_skip", ["^TestTarget$"], ["^TestTarget$"]),
                ("go_run_skip_and_plain", ["^TestTarget$", "^TestPlain$"], ["^TestTarget$"]),
                ("go_run_sub_skip", ["^TestMixed$/^a$"], ["^TestMixed$/^a$"])):
            with self.subTest(fixture):
                r = self.go(fixture, *patterns)
                self.assertEqual(r.returncode, 3, r.stdout)
                self.assertIn(" NO-TESTS ", r.first)
                self.assertIn("只命中被略過的測試", r.stdout)
                self.assertEqual(self.summary_of(r)["run_unmatched"], unmatched)

    def test_naming_a_skipped_test_does_not_count_because_a_longer_name_also_matched(self):
        r = self.go("go_run_skip_named", "TestTarget")
        self.assertEqual(r.returncode, 3, r.stdout)
        self.assertIn(" NO-TESTS ", r.first)
        self.assertIn("TestTarget", self.summary_of(r)["no_tests"][0])

    def test_a_parent_whose_subtests_were_all_skipped_ran_nothing(self):
        r = self.go("go_run_hollow_parent", "^TestHollow$")
        self.assertEqual(r.returncode, 3, r.stdout)
        self.assertIn("只命中被略過的測試", r.stdout)

    def test_a_pattern_with_one_skipped_subtest_and_one_run_is_green(self):
        r = self.go("go_run_mixed_subs", "^TestMixed$")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertRegex(r.first, r" GREEN pass=2 fail=0 skip=1 ")

    def test_the_longer_name_itself_is_green(self):
        r = self.go("go_run_skip_named", "TestTargetB")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn(" GREEN ", r.first)

    def test_whole_package_gate_with_some_skips_is_unchanged(self):
        r = self.go("go_skip_partial_whole")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertRegex(r.first, r" GREEN pass=1 fail=0 skip=1 ")


class ParentOwnFailureTest(Harness):
    def go(self, *names, text=None):
        args = []
        if names:
            p = self.tmp / "known.txt"
            p.write_text("\n".join(names) + "\n", encoding="utf-8")
            args = ["--known-red", p]
        self.fake(go={"text": text, "rc": 1} if text is not None else go_replay("go_parent_own_fail"))
        return self.gate("go", "--tree", self.tree, "--pkg", LOGGER, *args)

    def test_a_listed_subtest_does_not_hide_the_parents_own_failure(self):
        r = self.go("TestOwn/old", "TestLogged", "TestLogged/old", "TestRollup/old")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn(" RED ", r.first)
        self.assertEqual(self.summary_of(r)["known_red"]["new"], ["TestOwn"])
        self.assertIn("the parent body failed on its own", r.stdout)

    def test_failed_names_keep_rollups_out_and_own_failures_in(self):
        s = self.summary_of(self.go())
        self.assertEqual(sorted(s["failed"]), ["TestLogged", "TestLogged/old", "TestOwn", "TestOwn/old", "TestRollup/old"])
        self.assertEqual(s["fail"], 5)

    def test_toolchains_without_output_types_still_see_it(self):
        rows = [json.loads(x) for x in (FIXTURES / "go_parent_own_fail.jsonl").read_text(encoding="utf-8").splitlines()]
        for row in rows:
            row.pop("OutputType", None)
        s = self.summary_of(self.go(text="\n".join(json.dumps(x) for x in rows) + "\n"))
        self.assertEqual(sorted(s["failed"]), ["TestLogged", "TestLogged/old", "TestOwn", "TestOwn/old", "TestRollup/old"])


    def test_a_tagged_failure_without_a_go_file_name_still_counts(self):
        text = (FIXTURES / "go_parent_own_fail.jsonl").read_text(encoding="utf-8").replace("z_test.go:4:", "<autogenerated>:1:")
        self.assertIn("<autogenerated>:1: the parent", text)
        self.assertIn("TestOwn", self.summary_of(self.go(text=text))["failed"])


class RunPipeTest(Harness):
    def test_a_plain_alternation_is_read_as_one_run_per_name(self):
        for pattern, names in (("TestA|TestB", ["TestA", "TestB"]), ("^TestA$|^TestB$", ["^TestA$", "^TestB$"]),
                               ("TestA.*|TestB_Sub", ["TestA.*", "TestB_Sub"])):
            with self.subTest(pattern):
                self.assertEqual(gate.parse_args(["go", "--tree", "/t", "--run", pattern, "--run", "TestC"]).run,
                                 names + ["TestC"])

    def test_go_still_gets_the_alternation_and_each_name_is_checked_on_its_own(self):
        self.fake(go=go_replay("go_multi_partial"))
        out = self.fresh_out()
        r = self.gate("go", "--tree", self.tree, "--pkg", LOGGER, "--out", out, "--run", "TestZZOk|TestTypo")
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        a = self.calls("go")[-1]["argv"]
        self.assertEqual(a[a.index("-run") + 1], "TestZZOk|TestTypo")
        self.assertEqual(json.loads(pathlib.Path(str(out) + ".summary.json").read_text(encoding="utf-8"))["run_unmatched"],
                         ["TestTypo"])

    def test_a_pipe_that_may_not_separate_whole_names_is_left_alone(self):
        for pattern in ("TestX/(a|b)", "TestX/a|TestY", "Test(A|B)", "Test[|]A", r"TestA\|B", "TestA||TestB", "|TestA", "TestA| "):
            with self.subTest(pattern):
                self.assertEqual(gate.parse_args(["go", "--tree", "/t", "--run", pattern]).run, [pattern])

    def test_pipe_in_run_is_a_tool_error_naming_the_repeatable_flag(self):
        self.fake(go=go_replay("go_green"))
        for args in (["--run", "TestX/a|TestY"], ["--run=Test(A|B)"], ["--run", "TestOK", "--run", "TestX/(a|b)"],
                     ["--run", "TestA||TestB"]):
            with self.subTest(args):
                out = self.fresh_out()
                r = self.gate("go", "--tree", self.tree, "--pkg", LOGGER, "--out", out, *args)
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertIn("GATE TOOL-ERROR", r.first)
                self.assertIn("--run A --run B", r.stdout)
                self.assertEqual(json.loads(pathlib.Path(str(out) + ".summary.json").read_text(encoding="utf-8"))["verdict"], "TOOL-ERROR")
        self.assertEqual(self.calls("go"), [])


class GoTagsTest(Harness):
    def test_tags_reach_vet_and_build(self):
        self.fake(go={"text": "", "rc": 0})
        for flag, sub in (("--vet", "vet"), ("--build", "build")):
            with self.subTest(flag):
                r = self.gate("go", "--tree", self.tree, "--pkg", LOGGER, flag, "--tags", "smoke")
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                argv = self.calls("go")[-1]["argv"]
                self.assertEqual(argv[0], sub)
                self.assertEqual(argv[argv.index("-tags") + 1], "smoke")

    def test_other_combinations_are_tool_errors(self):
        self.fake(go={"text": "", "rc": 0})
        for args in (["--tags", "smoke"],
                     ["--tags", "smoke", "--integ"],
                     ["--tags", "smoke", "--all"],
                     ["--vet", "--tags", "smoke", "--integ"],
                     ["--build", "--tags", "smoke", "--tags-off"],
                     ["--vet", "--tags="]):
            with self.subTest(args):
                r = self.gate("go", "--tree", self.tree, "--pkg", LOGGER, *args)
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertIn("--tags", r.stdout)
        self.assertEqual(self.calls("go"), [])


class KnownRedFlagAndMessageTest(Harness):
    def baseline(self, line):
        p = self.tmp / "baseline.txt"
        p.write_text(line + "\n", encoding="utf-8")
        return p

    def test_both_known_red_flags_are_a_tool_error(self):
        p = self.baseline("TestZZFail")
        self.fake(go=go_replay("go_red"))
        out = self.fresh_out()
        r = self.gate("go", "--tree", self.tree, "--pkg", LOGGER, "--known-red", p, "--no-known-red", "--out", out)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("--no-known-red", r.stdout)
        self.assertEqual(self.calls("go"), [])
        self.assertTrue(pathlib.Path(str(out) + ".summary.json").exists())

    def test_unhandled_message_must_equal_the_whole_line(self):
        spec = "projects/frontend/src/app/zz-probe-fe_unhandled.spec.ts"
        self.fake(npx=text_replay("fe_unhandled"))
        for line, code in ((f"unhandled 1 {spec} :: Error", 4),
                           (f"unhandled 1 {spec} :: late boom", 4),
                           (f"unhandled 1 {spec} :: Error: late boom", 0)):
            with self.subTest(line):
                r = self.gate("fe", "--tree", self.tree, "--project", "frontend", "--known-red", self.baseline(line))
                self.assertEqual(r.returncode, code, r.stdout)

    def test_an_include_run_expects_only_the_listed_errors_of_the_specs_it_includes(self):
        spec = "projects/frontend/src/app/zz-probe-fe_unhandled.spec.ts"
        (self.tree / "angular-workspace" / spec).write_text("// spec\n", encoding="utf-8")
        self.fake(npx=text_replay("fe_unhandled"))
        listed = self.baseline(f"unhandled 1 {spec} :: Error: late boom\n"
                               "unhandled 1 projects/frontend/src/app/other.spec.ts :: Error: elsewhere")
        r = self.gate("fe", "--tree", self.tree, "--project", "frontend", "--known-red", listed, "--include", spec)
        self.assertEqual(r.returncode, 0, r.stdout)
        # every spec ran here, so the other spec's error not showing up needs a look
        r = self.gate("fe", "--tree", self.tree, "--project", "frontend", "--known-red", listed)
        self.assertEqual(r.returncode, 4, r.stdout)

    def test_a_glob_pathlib_refuses_is_a_tool_error(self):
        r = self.gate("fe", "--tree", self.tree, "--project", "frontend", "--include", "projects/frontend/src/app/**.spec.ts")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("--include", r.stdout)
        self.assertNotIn("Traceback", r.stdout + r.stderr)

    def test_an_abbreviated_flag_is_refused(self):
        r = self.gate("go", "--tree", self.tree, "--pkg", LOGGER, "--tim=5m")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertEqual(self.calls("go"), [])


class PackagesSummaryTest(Harness):
    def go(self, fixture, *args):
        (self.tree / "backend-golang/go.mod").write_text("module deepweave/backend-golang\n\ngo 1.22\n", encoding="utf-8")
        self.fake(go=go_replay(fixture))
        return self.gate("go", "--tree", self.tree, *args)

    def test_counts_are_pass_plus_fail_per_package_relative_to_the_module(self):
        r = self.go("go_packages")
        s = self.summary_of(r)
        self.assertEqual(r.returncode, 0, r.stdout)
        got = s["packages"]
        self.assertEqual(got["."], 1)
        self.assertEqual(got["./internal/logger"], 4)
        for empty in ("./internal/tag", "./internal/skiponly", "./internal/tmain"):
            self.assertEqual(got.get(empty, 0), 0, empty)
        self.assertEqual(sum(got.values()), s["pass"] + s["fail"])

    def test_failures_count_and_rollups_do_not(self):
        s = self.summary_of(self.go("go_red", "--pkg", LOGGER))
        self.assertEqual(s["packages"], {"./internal/logger": s["pass"] + s["fail"]})

    def test_module_line_with_a_comment_is_understood(self):
        (self.tree / "backend-golang/go.mod").write_text('module "deepweave/backend-golang" // quoted\n', encoding="utf-8")
        self.fake(go=go_replay("go_red"))
        s = self.summary_of(self.gate("go", "--tree", self.tree, "--pkg", LOGGER))
        self.assertIn("./internal/logger", s["packages"])

    def test_without_a_module_line_no_relative_key_can_be_read_as_covered(self):
        self.fake(go=go_replay("go_red"))
        s = self.summary_of(self.gate("go", "--tree", self.tree, "--pkg", LOGGER))
        self.assertEqual(s["packages"].get("./internal/logger", 0), 0)

    def test_only_go_test_runs_fill_it(self):
        self.fake(go={"text": "", "rc": 0}, npx=text_replay("fe_green"))
        for args in (["go", "--tree", self.tree, "--pkg", LOGGER, "--build"],
                     ["go", "--tree", self.tree, "--pkg", LOGGER, "--vet"],
                     ["fe", "--tree", self.tree, "--project", "frontend"]):
            with self.subTest(args[-1]):
                self.assertIsNone(self.summary_of(self.gate(*args)).get("packages"))


@unittest.skipUnless(shutil.which("go"), "real go toolchain required")
class RealGoVerdictTest(Harness):
    """The same symptoms the review reproduced, against the real go tool instead of a replay."""

    def setUp(self):
        super().setUp()
        self.env["PATH"] = os.environ["PATH"]
        self.env.pop("GOROOT", None)
        self.write("go.mod", "module m\n\ngo 1.22\n")
        self.write("internal/logger/z_test.go", """package logger

import "testing"

func TestParent(t *testing.T) {
	t.Run("old", func(t *testing.T) { t.Fatal("known") })
	t.Run("new_regression", func(t *testing.T) { t.Fatal("new") })
}
func TestOwn(t *testing.T) {
	t.Error("own")
	t.Run("old", func(t *testing.T) { t.Fatal("known") })
}
func TestTarget(t *testing.T) { t.Skip("no") }
func TestTargetB(t *testing.T) {}
func TestPlain(t *testing.T) {}
""")
        self.write("internal/tag/tag.go", "package tag\n")

    def write(self, rel, text):
        p = self.tree / "backend-golang" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def go(self, *args, known=None):
        extra = []
        if known:
            k = self.fresh_out("known.txt")
            k.write_text(known + "\n", encoding="utf-8")
            extra = ["--known-red", k]
        return self.gate("go", "--tree", self.tree, *args, *extra, timeout=180)

    def test_listed_parent_does_not_absorb_a_new_subtest(self):
        r = self.go("--pkg", LOGGER, "--run", "TestParent", known="TestParent")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn(" RED ", r.first)

    def test_star_with_a_zero_test_package_is_no_tests(self):
        r = self.go("--pkg", LOGGER, "--pkg", "./internal/tag", "--run", "TestParent", known="TestParent/*")
        self.assertEqual(r.returncode, 3, r.stdout)

    def test_run_on_skipped_tests_is_no_tests(self):
        self.assertEqual(self.go("--pkg", LOGGER, "--run", "TestTarget").returncode, 3)
        self.assertEqual(self.go("--pkg", LOGGER, "--run", "^TestTarget$", "--run", "^TestPlain$").returncode, 3)

    def test_parent_with_its_own_failure_is_red(self):
        r = self.go("--pkg", LOGGER, "--run", "TestOwn", known="TestOwn/old")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertEqual(self.summary_of(r)["known_red"]["new"], ["TestOwn"])

    def test_packages_on_a_wildcard(self):
        s = self.summary_of(self.go("--pkg", "./internal/...", "--run", "TestPlain"))
        self.assertEqual(s["packages"]["./internal/logger"], 1)
        self.assertEqual(s["packages"].get("./internal/tag", 0), 0)

    def test_tags_make_vet_compile_a_tagged_file(self):
        self.write("internal/tag/smoke.go", "//go:build smoke\n\npackage tag\n\nconst X = !!!\n")
        self.assertEqual(self.go("--pkg", "./internal/tag", "--vet").returncode, 0)
        r = self.go("--pkg", "./internal/tag", "--vet", "--tags", "smoke")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn(" BUILD-FAIL ", r.first)
        r = self.go("--pkg", "./internal/tag", "--build", "--tags", "smoke")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn(" BUILD-FAIL ", r.first)


class FixtureSanityTest(unittest.TestCase):
    def test_every_fixture_has_an_exit_code_and_no_host_paths(self):
        for p in FIXTURES.iterdir():
            if p.suffix == ".rc":
                continue
            fixture_rc(p.stem)
            self.assertNotIn("/Users/huntwu/Desktop", p.read_text(encoding="utf-8"), p.name)


class AwaitTest(Harness):
    """`gate.py --await OUT` returns the background run's own report; a run that died is never read as a verdict."""

    def spawn_gate(self, out):
        p = subprocess.Popen([sys.executable, str(GATE), "go", "--tree", str(self.tree), "--pkg", LOGGER, "--out", str(out)],
                             env=self.env, stdout=subprocess.PIPE, text=True)
        self.addCleanup(p.stdout.close)
        self.addCleanup(lambda: p.poll() is None and p.kill())
        deadline = time.time() + 10
        while time.time() < deadline and not self.calls("go"):
            time.sleep(0.05)
        self.assertTrue(self.calls("go"), "go never started")
        return p

    def kill_go(self):
        for c in self.calls("go"):
            if _alive(c["pid"]):
                os.kill(c["pid"], signal.SIGKILL)

    def test_await_prints_the_runs_report_and_exit(self):
        self.fake(go={**go_replay("go_red"), "sleep": 2})
        out = self.fresh_out()
        p = self.spawn_gate(out)
        r = self.gate("--await", out)
        self.assertIsNotNone(p.poll(), "await returned while the run was still going")
        run_out, _ = p.communicate(timeout=30)
        self.assertEqual(p.returncode, 1, run_out)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual(r.first, run_out.splitlines()[0])
        self.assertIn(" RED ", r.first)

    def test_await_on_a_killed_run_says_it_ended_without_a_result(self):
        self.fake(go={"text": "", "sleep": 60})
        out = self.fresh_out()
        p = self.spawn_gate(out)
        self.addCleanup(self.kill_go)
        waiter = subprocess.Popen([sys.executable, str(GATE), "--await", str(out)], env=self.env,
                                  stdout=subprocess.PIPE, text=True)
        self.addCleanup(waiter.stdout.close)
        time.sleep(0.5)
        self.assertIsNone(waiter.poll())
        p.kill()
        p.communicate(timeout=30)
        text, _ = waiter.communicate(timeout=30)
        self.assertEqual(waiter.returncode, 2, text)
        self.assertTrue(text.startswith("GATE AWAIT-ENDED"), text)


CHECK_GREEN = "console.log('ok');\n"
CHECK_RED = "console.error('drift: site gone'); process.exit(1);\n"
NODE_TEST_GREEN = "import test from 'node:test';\ntest('fine', () => {});\n"


@unittest.skipUnless(shutil.which("node"), "fe-checks runs the real node")
class FeChecksTest(Harness):
    def scripts(self, tree, **files):
        d = tree / "angular-workspace" / "scripts"
        d.mkdir(parents=True, exist_ok=True)
        for name, text in files.items():
            (d / name.replace("_", "-")).write_text(text, encoding="utf-8")

    def checks(self, *args):
        return self.gate("fe-checks", "--tree", self.tree, *args)

    def test_every_check_and_test_runs_even_after_a_red_one(self):
        self.scripts(self.tree, **{"check_a.mjs": CHECK_RED, "check_b.mjs": CHECK_GREEN,
                                   "orphan.test.mjs": NODE_TEST_GREEN})
        r = self.checks()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertRegex(r.first, r"^GATE fe-checks RED pass=2 fail=1 ")
        s = self.summary_of(r)
        self.assertEqual(s["failed"], ["check-a.mjs"])
        self.assertIn("drift: site gone", s["failures"][0]["lines"][-1])

    def test_items_run_side_by_side_and_report_in_name_order(self):
        # WHY: each waits for the other's marker, so both are green only when they were running at the same time.
        meet = ("import fs from 'node:fs';\nconst me = process.argv[1];\n"
                "const other = me.includes('check-a') ? me.replace('check-a', 'check-b') : me.replace('check-b', 'check-a');\n"
                "fs.writeFileSync(me + '.started', '');\nconst until = Date.now() + 20000;\n"
                "while (!fs.existsSync(other + '.started')) {\n"
                "  if (Date.now() > until) { console.error('alone'); process.exit(1); }\n"
                "  await new Promise((r) => setTimeout(r, 20));\n}\nconsole.log('met ' + me.slice(-11));\n")
        self.scripts(self.tree, **{"check_a.mjs": meet, "check_b.mjs": meet})
        r = self.checks()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        text = pathlib.Path(self.summary_of(r)["out"]).read_text(encoding="utf-8")
        blocks = re.findall(r"(?m)^=== fe-check (\S+)\nmet (\S+)\n=== fe-check-exit (\S+) 0$", text)
        self.assertEqual(blocks, [("check-a.mjs", "check-a.mjs", "check-a.mjs"), ("check-b.mjs", "check-b.mjs", "check-b.mjs")])

    def test_all_green_counts_each_file(self):
        self.scripts(self.tree, **{"check_a.mjs": CHECK_GREEN, "x.test.mjs": NODE_TEST_GREEN})
        r = self.checks()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertRegex(r.first, r"^GATE fe-checks GREEN pass=2 fail=0 ")

    def test_no_scripts_is_a_tool_error(self):
        r = self.checks()
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)

    def test_red_in_the_baseline_too_is_red_known(self):
        base = self.tmp / "base"
        self.scripts(self.tree, **{"check_a.mjs": CHECK_RED, "check_b.mjs": CHECK_GREEN})
        self.scripts(base, **{"check_a.mjs": CHECK_RED, "check_b.mjs": CHECK_GREEN})
        r = self.checks("--baseline-tree", base)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertRegex(r.first, r"^GATE fe-checks RED-KNOWN ")
        self.assertEqual(self.summary_of(r)["known_red"]["existing"], ["check-a.mjs"])

    def test_red_only_after_the_slice_is_new(self):
        base = self.tmp / "base"
        self.scripts(self.tree, **{"check_a.mjs": CHECK_RED})
        self.scripts(base, **{"check_a.mjs": CHECK_GREEN})
        r = self.checks("--baseline-tree", base)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual(self.summary_of(r)["known_red"]["new"], ["check-a.mjs"])
        self.assertIn("新增紅", r.stdout)

    def test_a_check_the_baseline_lacks_is_new_even_though_running_it_there_fails(self):
        base = self.tmp / "base"
        self.scripts(self.tree, **{"check_new.mjs": CHECK_RED, "check_b.mjs": CHECK_GREEN})
        self.scripts(base, **{"check_b.mjs": CHECK_GREEN})
        r = self.checks("--baseline-tree", base)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual(self.summary_of(r)["known_red"]["new"], ["check-new.mjs"])

    def test_a_baseline_without_any_check_files_every_red_as_new(self):
        base = self.tmp / "base"
        (base / "angular-workspace").mkdir(parents=True)
        self.scripts(self.tree, **{"check_first.mjs": CHECK_RED})
        r = self.checks("--baseline-tree", base)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual(self.summary_of(r)["known_red"]["new"], ["check-first.mjs"])

    def test_baseline_without_an_install_borrows_node_modules_and_gives_it_back(self):
        base = self.tmp / "base"
        pkg = self.tree / "angular-workspace/node_modules/probe-pkg"
        pkg.mkdir(parents=True)
        (pkg / "package.json").write_text('{"name":"probe-pkg","type":"module","main":"index.js"}', encoding="utf-8")
        (pkg / "index.js").write_text("export const marker = 1;\n", encoding="utf-8")
        self.scripts(self.tree, **{"check_a.mjs": CHECK_RED})
        self.scripts(base, **{"check_a.mjs": "import { marker } from 'probe-pkg';\nprocess.exit(marker === 1 ? 0 : 3);\n"})
        r = self.checks("--baseline-tree", base)
        # WHY: green in the baseline is only reachable through the import; a failed import exits red there, which
        # would file the tree's red as existing (RED-KNOWN) instead.
        self.assertRegex(r.first, r"^GATE fe-checks RED ", r.stdout + r.stderr)
        self.assertEqual(self.summary_of(r)["known_red"]["new"], ["check-a.mjs"])
        self.assertFalse(os.path.lexists(base / "angular-workspace/node_modules"))

    def test_ng_prefers_the_workspace_binary(self):
        import gate  # the rest of this file runs gate.py as a process; this checks one helper directly
        ws = self.tree / "angular-workspace"
        self.assertEqual(gate._ng(str(ws)), ["npx", "ng"])
        binp = ws / "node_modules/.bin/ng"
        binp.parent.mkdir(parents=True)
        binp.write_text("#!/bin/sh\n", encoding="utf-8")
        binp.chmod(0o755)
        self.assertEqual(gate._ng(str(ws)), [str(binp)])


if __name__ == "__main__":
    unittest.main()
