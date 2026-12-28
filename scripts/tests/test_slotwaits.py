# -*- coding: utf-8 -*-
"""Tests for slotwaits.py on transcripts built in a temp dir.

Usage:
  python3 -m unittest discover -s scripts/tests -p 'test_slotwaits.py' -v
"""
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import types
import unittest

SCRIPTS = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
import gate  # noqa: E402
import slotwaits  # noqa: E402


def call(uid, command, result, day="2026-12-20"):
    ts = f"{day}T03:00:00.000Z"
    return [{"timestamp": ts, "message": {"role": "assistant", "content": [
                {"type": "tool_use", "id": uid, "name": "Bash", "input": {"command": command}}]}},
            {"timestamp": ts, "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": uid, "content": result}]}}]


class SlotwaitsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        (self.root / "-fake-repo").mkdir()

    def run_tool(self, calls, *args):
        rows = [json.dumps(e) for c in calls for e in c]
        (self.root / "-fake-repo/s.jsonl").write_text("\n".join(rows) + "\n", encoding="utf-8")
        p = subprocess.run([sys.executable, str(SCRIPTS / "slotwaits.py"), "--since", "2026-12-14", "--until", "2026-12-28",
                            "--projects-root", str(self.root), "--checkout", "/fake/repo", "--all-worktrees", *args],
                           capture_output=True, text=True, timeout=60, env=dict(os.environ, TZ="UTC"))
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout.splitlines()

    def test_waits_are_split_by_pool_and_a_reread_counts_once(self):
        out = self.run_tool([
            call("a", "gate.py go --integ --pkg ./internal/x", "GATE go GREEN\ndocker slot: waited 1800s"),
            call("b", "cat out.txt", "docker slot: waited 1800s"),
            call("c", "gate.py go --all", "docker slot: waited 360s"),
            call("d", "gate.py fe --project frontend", "fe slot: waited 720s"),
            call("g", "gate.py fe --project frontend --include a.spec.ts", "fe slot: waited 36s"),
            call("e", "gate.py go --integ --pkg ./internal/y",
                 "GATE go SLOT-TIMEOUT\ngave up after 600s waiting for a docker slot; 6/6 busy"),
            call("f", "gate.py go --integ --pkg ./internal/z", "docker slot: waited 9999s", day="2026-12-28")])
        self.assertEqual(out[0], "SLOTWAITS hours=1.0 waits=4 gave_up=1 days=14 per_day=0.07")
        self.assertEqual([" ".join(x.split()[:-5]) for x in out[1:]],
                         ["docker", "fe", "docker gave_up", "fe-narrow"])

    def test_nothing_waited_is_a_zero_row_not_an_error(self):
        self.assertEqual(self.run_tool([call("a", "gate.py go", "GATE go GREEN")]),
                         ["SLOTWAITS hours=0.0 waits=0 gave_up=0 days=14 per_day=0.00"])

    def test_it_reads_what_gate_prints(self):
        lines = gate._slot_wait_lines({"slot_wait": 12.3, "mode": "go"})
        self.assertRegex("\n".join(lines), slotwaits.WAITED)


if __name__ == "__main__":
    unittest.main()
