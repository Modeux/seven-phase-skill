# -*- coding: utf-8 -*-
"""Tests for synth.py — phase-6 synthesis dispatch without hand work (real wf_reports.py and reviewcov.py).

Usage:
  python3 -m unittest discover -s scripts/tests -p 'test_synth.py' -v
"""
import datetime
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import time
import unittest

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "synth.py"
REPORT = "### [HIGH] {t}\n- 位置：internal/x/{t}.go:12\n\nbody\n"


class SynthTest(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = pathlib.Path(self._td.name)
        self.review = self.tmp / "slug" / "review"
        (self.review / "tasks").mkdir(parents=True)
        for lane in ("go", "ts"):
            (self.review / "tasks" / f"{lane}.md").write_text(f"# lane {lane}\n", encoding="utf-8")
        self.journal = self.tmp / "journal.jsonl"
        self.journal.write_text("".join(json.dumps(e) + "\n" for e in [
            {"type": "started", "agentId": "a1", "label": "lane-go"},
            {"type": "result", "agentId": "a1", "result": {"report_markdown": REPORT.format(t="g1"),
                                                            "counts": {"critical": 0, "high": 1, "medium": 0, "low": 0}}},
            {"type": "started", "agentId": "a2", "label": "lane-ts"},
            {"type": "result", "agentId": "a2", "result": {"report_markdown": REPORT.format(t="t1")}},
        ]), encoding="utf-8")
        # external lane codex: done; grok: CLI still running (log, no status)
        (self.review / "ext-codex.log").write_text("ran\n", encoding="utf-8")
        (self.review / "lane-codex.md").write_text(REPORT.format(t="c1"), encoding="utf-8")
        (self.review / "lane-codex.status.json").write_text(json.dumps(
            {"rc": 0, "ok": True, "source": "codex", "finished": "2026-11-07T10:00:00+00:00"}), encoding="utf-8")
        (self.review / "ext-grok.log").write_text("still running\n", encoding="utf-8")
        self.review_md = self.tmp / "REVIEW.md"

    def tearDown(self):
        self._td.cleanup()

    def run_synth(self, *extra, journal=True):
        cmd = [sys.executable, str(SCRIPT), "--review-dir", str(self.review), "--review-md", str(self.review_md)]
        if journal:
            cmd += ["--journal", str(self.journal)]
        r = subprocess.run(cmd + list(extra), capture_output=True, text=True, timeout=120)
        return r, r.stdout + r.stderr

    def test_pending_external_lane_exits_3_and_writes_nothing(self):
        r, out = self.run_synth()
        self.assertEqual(r.returncode, 3, out)
        self.assertIn("grok", out)
        self.assertFalse((self.review / "synth-task.md").exists())
        # the Workflow reports still landed, so a rerun needs no --journal
        self.assertEqual((self.review / "lane-go.md").read_text(encoding="utf-8"), REPORT.format(t="g1"))

    def test_waived_external_lane_writes_task_file_with_ids_and_lane_states(self):
        r, out = self.run_synth("--waive", "grok=80 分鐘零輸出，換鏡頭 perf", "--note", "ts 第一次 429 中斷後重跑", "--section", "第二輪")
        self.assertEqual(r.returncode, 0, out)
        task = (self.review / "synth-task.md").read_text(encoding="utf-8")
        self.assertIn(str(self.review_md), task)
        self.assertIn("3 條每一條", task)  # go#1, ts#1, codex#1
        self.assertIn("| grok | 外審 | 免：80 分鐘零輸出，換鏡頭 perf |", task)
        self.assertIn("| go | 內審 | ok | C0／H1／M0／L0 |", task)
        self.assertIn("| codex | 外審 | ok | — |", task)
        self.assertIn("ts 第一次 429 中斷後重跑", task)
        self.assertIn("第二輪", task)
        self.assertIn("--section 第二輪 --waive=grok=80 分鐘零輸出，換鏡頭 perf", task)
        self.assertNotIn("{{", task)
        self.assertIn('Agent(subagent_type="doc-slice"', out)
        self.assertTrue((self.review / "findings-index.json").is_file())

    def test_missing_internal_lane_exits_1_and_removes_stale_task_file(self):
        self.journal.write_text(json.dumps({"type": "started", "agentId": "a1", "label": "lane-go"}) + "\n"
                                + json.dumps({"type": "result", "agentId": "a1", "result": {"report_markdown": REPORT.format(t="g1")}}) + "\n",
                                encoding="utf-8")
        (self.review / "synth-task.md").write_text("stale\n", encoding="utf-8")
        r, out = self.run_synth("--waive", "grok=x")
        self.assertEqual(r.returncode, 1, out)
        self.assertIn("ts", out)
        self.assertFalse((self.review / "synth-task.md").exists())

    def test_rerun_without_journal_after_external_lands(self):
        self.run_synth()
        (self.review / "lane-grok.md").write_text(REPORT.format(t="k1"), encoding="utf-8")
        (self.review / "lane-grok.status.json").write_text(json.dumps({"rc": 0, "ok": True, "finished": "2026-11-07T10:30:00+00:00"}), encoding="utf-8")
        r, out = self.run_synth(journal=False)
        self.assertEqual(r.returncode, 0, out)
        self.assertIn("4 條每一條", (self.review / "synth-task.md").read_text(encoding="utf-8"))

    def test_a_rule_file_nobody_answered_for_stops_the_synthesis(self):
        (self.review / "rules.json").write_text('{".claude/rules/gateway/x.md": "go"}', encoding="utf-8")
        r, out = self.run_synth("--waive", "grok=x")
        self.assertEqual(r.returncode, 1, out)
        self.assertRegex(out, r"rules-missing\s+go .*gateway/x\.md")
        self.assertFalse((self.review / "synth-task.md").exists())

    def test_rule_files_never_handed_out_stop_it_too_unless_the_review_is_older(self):
        listed = self.review / "files.txt"
        listed.write_text("backend-golang/a.go\n", encoding="utf-8")
        for day, code in ((29, 1), (27, 0)):
            with self.subTest(day=day):
                when = datetime.datetime(2026, 12, day, 12).timestamp()
                os.utime(listed, (when, when))
                r, out = self.run_synth("--waive", "grok=x")
                self.assertEqual(r.returncode, code, out)
                self.assertIn("rulesfor.py --assign", out)
                self.assertEqual((self.review / "synth-task.md").exists(), code == 0)

    def late_test_lane(self, *names):
        for n in names or ("test",):
            (self.review / "tasks" / f"{n}.md").write_text(f"# lane {n}\n", encoding="utf-8")
        (self.review / "ext-grok.log").unlink()

    def test_a_late_lane_does_not_hold_the_synthesis_and_the_final_check_still_wants_it(self):
        self.late_test_lane()
        r, out = self.run_synth("--late", "test")
        self.assertEqual(r.returncode, 0, out)
        task = (self.review / "synth-task.md").read_text(encoding="utf-8")
        self.assertRegex(task, r"\| test \| 內審 \| 晚到：")
        final = [x for x in out.splitlines() if x.startswith("late:")]
        self.assertEqual(len(final), 1, out)
        self.assertNotIn("--waive", final[0])
        # the command it prints for later fails while the lane is out, whatever the map says
        self.review_md.write_text("## 去重地圖\n| 編號 | 宣稱嚴重度 | 一句話 | 位置 | 來源 |\n|---|---|---|---|---|\n"
                                  "| R1 | HIGH | x | a.go:1 | go#1, ts#1, codex#1 |\n", encoding="utf-8")
        cmd = final[0][final[0].index("python3 "):].split()
        gate = subprocess.run([sys.executable, *cmd[1:]], capture_output=True, text=True, timeout=120)
        self.assertNotEqual(gate.returncode, 0, gate.stdout)
        self.assertRegex(gate.stdout, r"(?m)^test\s+missing")

    def test_a_late_lane_that_has_landed_counts_like_any_other(self):
        self.late_test_lane()
        (self.review / "lane-test.md").write_text(REPORT.format(t="q1"), encoding="utf-8")
        r, out = self.run_synth("--late", "test")
        self.assertEqual(r.returncode, 0, out)
        self.assertIn("4 條每一條", (self.review / "synth-task.md").read_text(encoding="utf-8"))
        self.assertNotIn("late:", out)

    def test_late_said_only_after_a_first_try_still_works(self):
        self.late_test_lane()
        self.assertEqual(self.run_synth()[0].returncode, 1)  # this writes the lane down as never started
        for journal in (True, False):
            r, out = self.run_synth("--late", "test", journal=journal)
            self.assertEqual(r.returncode, 0, out)

    def test_a_late_recheck_takes_the_stale_lane_it_completes_with_it(self):
        self.late_test_lane("test", "test-delta")
        (self.review / "baseline.sha256").write_text("aa  x.go\n", encoding="utf-8")
        (self.review / "lane-test.baseline.sha256").write_text("bb  x.go\n", encoding="utf-8")
        (self.review / "lane-test.md").write_text(REPORT.format(t="q1"), encoding="utf-8")
        (self.review / "lane-test.status.json").write_text(json.dumps(
            {"rc": 0, "ok": True, "source": "workflow", "agent_id": "a9", "baseline": "lane-test.baseline.sha256"}), encoding="utf-8")
        os.utime(self.review / "baseline.sha256", (1, 1))
        r, out = self.run_synth("--late", "test-delta")
        self.assertEqual(r.returncode, 0, out)
        self.assertRegex(out, r"(?m)^late: test、test-delta ")

    def test_late_does_not_excuse_a_lane_that_failed_or_a_name_nobody_dispatched(self):
        self.late_test_lane()
        (self.review / "lane-test.status.json").write_text(json.dumps({"rc": 1, "ok": False, "source": "workflow", "agent_id": "a9"}), encoding="utf-8")
        r, out = self.run_synth("--late", "test")
        self.assertEqual(r.returncode, 1, out)
        r, out = self.run_synth("--late", "tset")
        self.assertEqual(r.returncode, 2, out)

    def test_bad_waive_is_usage_error(self):
        r, out = self.run_synth("--waive", "grok")
        self.assertEqual(r.returncode, 2, out)

    def early(self, **files):
        """A test lane landed before the freeze; the snapshot then holds `files`."""
        (self.review / "tasks" / "test.md").write_text("# lane test\n", encoding="utf-8")
        (self.review / "lane-test.md").write_text(REPORT.format(t="e1"), encoding="utf-8")
        (self.review / "lane-test.status.json").write_text(json.dumps(
            {"rc": 0, "ok": True, "source": "workflow", "baseline": "lane-test.baseline.sha256"}), encoding="utf-8")
        (self.review / "lane-test.baseline.sha256").write_text("1  a.go\n1  b.go\n", encoding="utf-8")
        (self.review / "baseline.sha256").write_text("".join(f"{d}  {p}\n" for p, d in files.items()), encoding="utf-8")
        os.utime(self.review / "baseline.sha256", (time.time() - 60,) * 2)
        os.utime(self.review / "lane-test.md", (time.time() - 3600,) * 2)

    def test_an_early_lane_is_kept_and_what_changed_since_reaches_the_synthesis(self):
        self.early(**{"a.go": "1", "b.go": "2"})
        r, out = self.run_synth("--waive", "grok=x")
        self.assertEqual(r.returncode, 1, out)
        self.assertRegex(out, r"stale\s+test .*b\.go")
        (self.review / "tasks" / "test-delta.md").write_text("# lane test-delta\n", encoding="utf-8")
        with open(self.journal, "a", encoding="utf-8") as f:
            f.write(json.dumps({"type": "started", "agentId": "a3", "label": "lane-test-delta"}) + "\n"
                    + json.dumps({"type": "result", "agentId": "a3", "result": {"report_markdown": REPORT.format(t="d1")}}) + "\n")
        r, out = self.run_synth("--waive", "grok=x")
        self.assertEqual(r.returncode, 0, out)
        task = (self.review / "synth-task.md").read_text(encoding="utf-8")
        self.assertIn("5 條每一條", task)  # go, ts, codex, test, test-delta
        self.assertRegex(task, r"test 的報告寫在凍結快照之前.*：b\.go")


if __name__ == "__main__":
    unittest.main()
