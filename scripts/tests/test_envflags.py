# -*- coding: utf-8 -*-
"""Tests for envflags.py on transcripts built in a temp dir.

Usage:
  python3 -m unittest discover -s scripts/tests -p 'test_envflags.py' -v
"""
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = pathlib.Path(__file__).resolve().parents[1]
SID = "aaaaaaaa-1111-2222-3333-444444444444"


def assistant(content, stop="tool_use", ts="2026-12-10T03:00:00.000Z", mid="m1"):
    return {"timestamp": ts, "message": {"role": "assistant", "id": mid, "stop_reason": stop, "content": content}}


def tool(name, **inp):
    return {"type": "tool_use", "name": name, "input": inp}


class EnvflagsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name) / "projects"
        self.sub = self.root / "-fake-repo" / SID / "subagents"
        self.agents = pathlib.Path(self.tmp.name) / "agents"
        self.agents.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def agent(self, aid, typ, entries, workflow=False):
        d = self.sub / "workflows" / "wf_1" if workflow else self.sub
        d.mkdir(parents=True, exist_ok=True)
        (d / f"agent-{aid}.jsonl").write_text("\n".join(json.dumps(e) for e in entries) + "\n", encoding="utf-8")
        (d / f"agent-{aid}.meta.json").write_text(json.dumps({"agentType": typ}), encoding="utf-8")

    def run_tool(self, *args):
        p = subprocess.run([sys.executable, str(SCRIPTS / "envflags.py"), *args, "--projects-root", str(self.root),
                            "--checkout", "/fake/repo", "--agents-dir", str(self.agents)],
                           capture_output=True, text=True, timeout=60, env=dict(os.environ, TZ="UTC"))
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout

    def seed(self):
        self.agent("a1", "tdd-guide", [
            assistant([tool("Bash", command="go test")]),
            assistant([tool("SubagentHandback", message="S1 done.\nEnvironment problems: none")], mid="m2")])
        self.agent("a2", "tdd-guide", [
            assistant([tool("SubagentHandback",
                            message="S2 done.\nEnvironment problems: Write to report-s2.md was refused "
                                    "(\"Subagents should return findings as text\"); put the report in the hand-back.")],
                      ts="2026-12-10T04:00:00.000Z")])
        self.agent("a3", "go-reviewer", [
            assistant([tool("StructuredOutput", summary="1 HIGH",
                            report_markdown="## go lane\n...\n\n環境異常：`go vet` 回空輸出、exit 0，改用 grep")])],
            workflow=True)
        self.agent("a4", "lane-reviewer", [
            assistant([{"type": "text", "text": "3 findings, report at lane-spec.md"}], stop="end_turn")])
        self.agent("a5", "pr-test-analyzer", [
            assistant([tool("Bash", command="ls out/")])])

    def test_each_delivery_is_classified_and_cut_runs_are_counted_apart(self):
        self.seed()
        out = self.run_tool("--days", "1")
        self.assertEqual(out.splitlines()[0],
                         "ENVFLAGS deliveries=4 flagged=2 none=1 missing=1 no_delivery=1 at_cap=0 files=5")

    def test_flagged_lines_are_printed_with_agent_type_newest_first(self):
        self.seed()
        lines = [ln for ln in self.run_tool("--days", "1").splitlines() if ln.startswith("2026-12-10T")]
        self.assertEqual(len(lines), 2)
        self.assertIn("tdd-guide a2 Write to report-s2.md was refused", lines[0])
        self.assertIn("go-reviewer a3 `go vet` 回空輸出", lines[1])

    def test_resumed_agent_counts_each_hand_back(self):
        self.agent("a6", "ui-lane-reviewer", [
            assistant([tool("SubagentHandback", message="walk 1.\nEnvironment problems: none")]),
            assistant([tool("Bash", command="node run_kit.mjs")], mid="m2"),
            assistant([tool("SubagentHandback", message="walk 2.\nEnvironment problems: port 4201 already taken")],
                      mid="m3")])
        out = self.run_tool("--days", "1")
        self.assertTrue(out.startswith("ENVFLAGS deliveries=2 flagged=1 none=1 missing=0 no_delivery=0"), out)

    def test_work_that_reached_the_turn_limit_is_counted_whether_or_not_it_delivered_later(self):
        (self.agents / "pr-test-analyzer.md").write_text("---\nname: pr-test-analyzer\nmaxTurns: 3\n---\n", encoding="utf-8")
        (self.agents / "ui-lane-reviewer.md").write_text("---\nname: ui-lane-reviewer\nmaxTurns: 3\n---\n", encoding="utf-8")
        bash = lambda n: assistant([tool("Bash", command="x")], mid=f"m{n}")  # noqa: E731
        self.agent("c1", "pr-test-analyzer", [bash(1), bash(2), bash(3)])
        self.agent("c2", "ui-lane-reviewer", [bash(1), bash(2), bash(3), bash(4),
                                              assistant([tool("SubagentHandback", message="late")], mid="m5")])
        self.agent("c3", "ui-lane-reviewer", [bash(1), assistant([tool("SubagentHandback", message="ok")], mid="m2"),
                                              bash(3), assistant([tool("SubagentHandback", message="ok")], mid="m4")])
        out = self.run_tool("--days", "1")
        self.assertTrue(out.startswith("ENVFLAGS deliveries=3 flagged=0 none=0 missing=3 no_delivery=1 at_cap=2 "), out)

    def test_detail_on_the_following_lines_is_kept(self):
        self.agent("a7", "doc-slice", [
            assistant([tool("SubagentHandback",
                            message="done\nEnvironment problems:\n- `just sqlc` missing from PATH\n- used the tree's bin")])])
        out = self.run_tool("--days", "1")
        self.assertIn("doc-slice a7 - `just sqlc` missing from PATH - used the tree's bin", out)

    def test_agent_filter_keeps_only_named_types(self):
        self.seed()
        out = self.run_tool("--days", "1", "--agent", "go-reviewer")
        self.assertTrue(out.startswith("ENVFLAGS deliveries=1 flagged=1 none=0 missing=0 no_delivery=0 at_cap=0 files=1"), out)

    def test_bad_since_exits_2(self):
        p = subprocess.run([sys.executable, str(SCRIPTS / "envflags.py"), "--since", "yesterday"],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 2)


if __name__ == "__main__":
    unittest.main()
