# -*- coding: utf-8 -*-
"""Tests for wf_reports.py — landing Workflow reports and per-lane status files from a journal.

Usage:
  python3 -m unittest discover -s scripts/tests -p 'test_wf_reports.py' -v
"""
import hashlib
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "wf_reports.py"


class _Base(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = pathlib.Path(self._td.name)
        self.out = self.tmp / "review"
        self.journal = self.tmp / "journal.jsonl"

    def tearDown(self):
        self._td.cleanup()

    def write_journal(self, *events):
        self.journal.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")

    def run_wf(self, *extra):
        r = subprocess.run([sys.executable, str(SCRIPT), "--journal", str(self.journal),
                            "--out-dir", str(self.out), *extra], capture_output=True, text=True, timeout=60)
        return r, r.stdout + r.stderr

    def status(self, label):
        return json.loads((self.out / f"{label}.status.json").read_text())


class WfReportsTest(_Base):
    def test_started_and_result_lands_report_and_ok_status(self):
        self.write_journal({"type": "started", "agentId": "a1", "label": "lane-go"},
                           {"type": "result", "agentId": "a1", "result": {"report_markdown": "### [LOW] x\n"}})
        r, out = self.run_wf()
        self.assertEqual(r.returncode, 0, out)
        self.assertEqual((self.out / "lane-go.md").read_text(), "### [LOW] x\n")
        st = self.status("lane-go")
        self.assertEqual((st["source"], st["agent_id"], st["rc"], st["ok"]), ("workflow", "a1", 0, True))
        self.assertEqual(st["journal"], str(self.journal.resolve()))
        self.assertEqual(st["report"], str((self.out / "lane-go.md").resolve()))
        self.assertIsNone(st["error"])
        self.assertIn("finished", st)
        self.assertNotIn("counts", st)

    def test_schema_counts_kept_in_status_for_reviewcov(self):
        counts = {"critical": 0, "high": 1, "medium": 0, "low": 2}
        self.write_journal({"type": "started", "agentId": "a1", "label": "lane-go"},
                           {"type": "result", "agentId": "a1",
                            "result": {"report_markdown": "### [HIGH] x\n", "counts": counts}})
        r, out = self.run_wf()
        self.assertEqual(r.returncode, 0, out)
        self.assertEqual(self.status("lane-go")["counts"], counts)

    def test_result_without_started_event_and_unknown_only_label_fail(self):
        self.write_journal({"type": "started", "agentId": "a1", "label": "lane-go"},
                           {"type": "result", "agentId": "a1", "result": {"report_markdown": "### [LOW] x\n"}},
                           {"type": "result", "agentId": "a2", "result": {"report_markdown": "### [CRITICAL] y\n"}})
        r, out = self.run_wf()
        self.assertEqual(r.returncode, 1, out)
        self.assertIn("a2: result has no started event", out)
        r, out = self.run_wf("--only", "lane-gp")
        self.assertEqual(r.returncode, 1, out)
        self.assertIn("--only lane-gp: no such label", out)

    def test_started_without_result_writes_failed_status(self):
        self.out.mkdir()
        (self.out / "lane-go.md").write_text("old round\n")
        self.write_journal({"type": "started", "agentId": "a1", "label": "lane-go"})
        r, out = self.run_wf()
        self.assertEqual(r.returncode, 1, out)
        self.assertIn("MISSING", out)
        st = self.status("lane-go")
        self.assertEqual((st["rc"], st["ok"], st["report"]), (1, False, None))
        self.assertIn("no result", st["error"])
        self.assertEqual((self.out / "lane-go.md").read_text(), "old round\n")

    def test_result_without_field_writes_failed_status(self):
        self.write_journal({"type": "started", "agentId": "a1", "label": "lane-go"},
                           {"type": "result", "agentId": "a1", "result": {"summary": "x"}})
        r, out = self.run_wf()
        self.assertEqual(r.returncode, 1, out)
        self.assertEqual(self.status("lane-go")["rc"], 1)

    def test_task_stem_never_started_is_missing(self):
        (self.out / "tasks").mkdir(parents=True)
        for n in ("go", "ts"):
            (self.out / "tasks" / f"{n}.md").write_text("dispatch\n")
        self.write_journal({"type": "started", "agentId": "a1", "label": "lane-go"},
                           {"type": "result", "agentId": "a1", "result": {"report_markdown": "ok\n"}})
        r, out = self.run_wf()
        self.assertEqual(r.returncode, 1, out)
        self.assertRegex(out, r"MISSING lane-ts.*never started")
        st = self.status("lane-ts")
        self.assertEqual((st["rc"], st["ok"]), (1, False))
        self.assertIn("never started", st["error"])
        self.assertTrue(self.status("lane-go")["ok"])

    def test_only_excludes_never_started_task_stems(self):
        (self.out / "tasks").mkdir(parents=True)
        for n in ("go", "ts"):
            (self.out / "tasks" / f"{n}.md").write_text("dispatch\n")
        self.write_journal({"type": "started", "agentId": "a1", "label": "lane-go"},
                           {"type": "result", "agentId": "a1", "result": {"report_markdown": "ok\n"}})
        r, out = self.run_wf("--only", "lane-go")
        self.assertEqual(r.returncode, 0, out)
        self.assertFalse((self.out / "lane-ts.status.json").exists())

    def test_a_lane_in_a_workflow_of_its_own_survives_the_landing_of_the_others(self):
        (self.out / "tasks").mkdir(parents=True)
        (self.out / "baseline.sha256").write_text("", encoding="utf-8")
        for n in ("go", "test"):
            (self.out / "tasks" / f"{n}.md").write_text("dispatch\n")
        others, own = self.journal, self.tmp / "own.jsonl"

        def land(journal, label, *extra):
            self.journal = journal
            self.write_journal({"type": "started", "agentId": label, "label": label},
                               {"type": "result", "agentId": label, "result": {"report_markdown": "ok\n"}})
            return self.run_wf(*extra)

        r, out = land(others, "lane-go", "--late", "test")
        self.assertEqual(r.returncode, 0, out)
        self.assertFalse((self.out / "lane-test.status.json").exists())
        self.assertEqual(land(own, "lane-test", "--only", "lane-test")[0].returncode, 0)
        r, out = land(others, "lane-go")  # landed again, and nobody says --late any more
        self.assertEqual(r.returncode, 0, out)
        self.assertTrue(self.status("lane-test")["ok"])
        # a new freeze makes it the report of an earlier round
        os.utime(self.out / "lane-test.md", (1, 1))
        r, out = land(others, "lane-go")
        self.assertRegex(out, r"MISSING lane-test.*never started")


class EarlyLaneTest(_Base):
    """A lane launched before the review snapshot is frozen, on a tree of its own."""

    def setUp(self):
        super().setUp()
        self.tree = self.tmp / "tree"
        self.tree.mkdir()
        self.git("init", "-q")
        for rel in ("a.go", "gone.go"):
            (self.tree / rel).write_text("old\n", encoding="utf-8")
        self.git("add", ".")
        self.git("commit", "-qm", "init")
        (self.tree / "a.go").write_text("new\n", encoding="utf-8")
        (self.tree / "b_test.go").write_text("added\n", encoding="utf-8")
        (self.tree / "gone.go").unlink()
        (self.out / "tasks").mkdir(parents=True)
        for n in ("go", "test"):
            (self.out / "tasks" / f"{n}.md").write_text("dispatch\n")

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.tree), "-c", "user.email=t@t", "-c", "user.name=t", *args], check=True, capture_output=True)

    def land(self, label, text="### [LOW] x\n", *extra):
        self.write_journal({"type": "started", "agentId": label, "label": label},
                           *([{"type": "result", "agentId": label, "result": {"report_markdown": text}}] if text else []))
        return self.run_wf(*extra)

    def test_early_run_keeps_what_the_lane_read_and_expects_no_other_lane(self):
        r, out = self.land("lane-test", "### [LOW] early\n", "--early-tree", str(self.tree))
        self.assertEqual(r.returncode, 0, out)
        self.assertFalse((self.out / "lane-go.status.json").exists())
        st = self.status("lane-test")
        self.assertEqual((st["ok"], st["baseline"]), (True, "lane-test.baseline.sha256"))
        sha = lambda text: hashlib.sha256(text.encode()).hexdigest()
        self.assertEqual((self.out / st["baseline"]).read_text(),
                         f"{sha('new' + chr(10))}  a.go\n{sha('added' + chr(10))}  b_test.go\nDELETED  gone.go\n")

    def test_the_later_fan_out_leaves_an_early_lane_alone(self):
        self.land("lane-test", "### [LOW] early\n", "--early-tree", str(self.tree))
        before = self.status("lane-test")
        r, out = self.land("lane-go")
        self.assertEqual(r.returncode, 0, out)
        self.assertEqual(self.status("lane-test"), before)
        self.assertEqual((self.out / "lane-test.md").read_text(), "### [LOW] early\n")

    def test_an_early_lane_that_died_is_missing_in_the_later_fan_out(self):
        r, _ = self.land("lane-test", None, "--early-tree", str(self.tree))
        self.assertEqual(r.returncode, 1)
        r, out = self.land("lane-go")
        self.assertEqual(r.returncode, 1, out)
        self.assertRegex(out, r"MISSING lane-test.*never started")
        self.assertFalse(self.status("lane-test")["ok"])

    def test_a_lane_run_again_on_the_snapshot_is_no_longer_early(self):
        self.land("lane-test", "### [LOW] early\n", "--early-tree", str(self.tree))
        self.land("lane-test", "### [LOW] again\n", "--only", "lane-test")
        self.assertNotIn("baseline", self.status("lane-test"))

    def test_a_patch_folder_is_not_a_tree(self):
        (self.tmp / "patches").mkdir()
        r, out = self.land("lane-test", "### [LOW] early\n", "--early-tree", str(self.tmp / "patches"))
        self.assertEqual(r.returncode, 2, out)
        self.assertFalse((self.out / "lane-test.md").exists())


if __name__ == "__main__":
    unittest.main()
