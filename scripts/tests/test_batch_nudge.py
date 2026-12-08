# -*- coding: utf-8 -*-
"""batch_nudge.py: when a subagent gets told to batch its reads, and the report that counts what it did next.

Usage: python3 -m unittest discover -s scripts/tests -p 'test_batch_nudge.py' -v
"""
import io
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import batch_nudge  # noqa: E402

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "batch_nudge.py"


def read(path, result="x"):
    return {"tool_name": "Read", "tool_input": {"file_path": path}, "tool_use_id": "t", "tool_response": result}


def bash(cmd, result=""):
    return {"tool_name": "Bash", "tool_input": {"command": cmd}, "tool_use_id": "t", "tool_response": result}


class HookTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.object(batch_nudge, "STATE_DIR", self.tmp.name)
        p.start()
        self.addCleanup(p.stop)

    def batch(self, calls, agent: "str | None" = "a1", session="s1"):
        data = {"hook_event_name": "PostToolBatch", "session_id": session, "tool_calls": calls}
        if agent:
            data["agent_id"] = agent
        out = io.StringIO()
        with mock.patch.object(sys, "stdin", io.StringIO(json.dumps(data))), mock.patch.object(sys, "stdout", out):
            batch_nudge.hook()
        text = out.getvalue().strip()
        return json.loads(text)["hookSpecificOutput"]["additionalContext"] if text else None

    def test_second_independent_single_read_is_nudged(self):
        self.assertIsNone(self.batch([read("/r/a.go", "package a")]))
        msg = self.batch([read("/r/b.go")])
        assert msg is not None
        self.assertTrue(msg.startswith("batch-nudge:"))
        self.assertIn("b.go", msg)

    def test_read_of_a_file_named_in_the_previous_result_is_not_nudged(self):
        self.batch([bash("grep -rln Foo /r/internal", "/r/internal/x/foo.go\n/r/internal/y/bar.go")])
        self.assertIsNone(self.batch([read("/r/internal/x/foo.go")]))

    def test_next_range_of_the_same_file_is_not_nudged(self):
        self.batch([read("/r/a.go", "line 1")])
        self.assertIsNone(self.batch([read("/r/a.go", "line 900")]))

    def test_a_batched_message_breaks_the_chain(self):
        self.batch([read("/r/a.go")])
        self.assertIsNone(self.batch([read("/r/b.go"), read("/r/c.go")]))
        self.assertIsNone(self.batch([read("/r/d.go")]))

    def test_a_write_breaks_the_chain(self):
        self.batch([read("/r/a.go")])
        self.assertIsNone(self.batch([bash("sed -i s/a/b/ /r/a.go")]))
        self.assertIsNone(self.batch([read("/r/d.go")]))

    def test_read_only_bash_counts_as_a_read(self):
        self.batch([bash("sed -n 1,40p /r/a.go", "x")])
        self.assertIsNotNone(self.batch([bash("git log --oneline -3", "abc fix")]))

    def test_at_most_one_nudge_per_cooldown(self):
        self.batch([read("/r/f0.go")])
        sent = [self.batch([read(f"/r/f{i}.go")]) for i in range(1, batch_nudge.COOLDOWN + 2)]
        hits = [i for i, m in enumerate(sent, start=2) if m]
        self.assertEqual(hits, [2, 2 + batch_nudge.COOLDOWN])

    def test_agents_keep_separate_chains(self):
        self.batch([read("/r/a.go")], agent="a1")
        self.assertIsNone(self.batch([read("/r/b.go")], agent="a2"))
        self.assertIsNotNone(self.batch([read("/r/c.go")], agent="a1"))

    def test_main_session_is_never_nudged(self):
        self.batch([read("/r/a.go")], agent=None)
        self.assertIsNone(self.batch([read("/r/b.go")], agent=None))
        self.assertEqual(os.listdir(self.tmp.name), [])

    def test_bad_input_exits_zero_without_output(self):
        env = dict(os.environ, HOME=self.tmp.name)
        for stdin in ("not json", json.dumps({"agent_id": "a", "tool_calls": "oops"}), ""):
            with self.subTest(stdin=stdin[:10]):
                r = subprocess.run([sys.executable, str(SCRIPT)], input=stdin, capture_output=True, text=True,
                                   env=env, timeout=20)
                self.assertEqual((r.returncode, r.stdout), (0, ""))


class ReportTest(unittest.TestCase):
    def write_agent(self, root, entries, agent_type="tdd-guide"):
        d = pathlib.Path(root) / "sess" / "subagents"
        d.mkdir(parents=True)
        (d / "agent-x.jsonl").write_text("\n".join(json.dumps(e) for e in entries) + "\n", encoding="utf-8")
        (d / "agent-x.meta.json").write_text(json.dumps({"agentType": agent_type}), encoding="utf-8")

    @staticmethod
    def asst(mid, ncalls):
        return {"type": "assistant", "message": {"id": mid, "content": [{"type": "tool_use"}] * ncalls}}

    @staticmethod
    def nudge():
        return {"type": "attachment", "attachment": {"type": "hook_additional_context", "content": ["batch-nudge: x"]}}

    def test_counts_nudges_and_whether_the_next_message_batched(self):
        result = {"type": "user", "message": {"content": [{"type": "tool_result"}]}}
        other = {"type": "attachment", "attachment": {"type": "hook_additional_context", "content": ["ts-lint: x"]}}
        with tempfile.TemporaryDirectory() as root:
            self.write_agent(root, [
                self.asst("m1", 1), result, self.asst("m2", 1), result, self.nudge(),
                # next message's two calls are separate entries with a result between them
                self.asst("m3", 1), result, self.asst("m3", 1), result, other,
                self.asst("m4", 1), result, self.nudge(),
                self.asst("m5", 1), result, self.asst("m6", 2),
            ])
            out = io.StringIO()
            with mock.patch.object(sys, "stdout", out):
                batch_nudge.report(1, project_dir=root)
        line = [x for x in out.getvalue().splitlines() if "tdd-guide" in x][0]
        self.assertEqual(line.split()[1:3], ["2", "1/2"])


if __name__ == "__main__":
    unittest.main()
