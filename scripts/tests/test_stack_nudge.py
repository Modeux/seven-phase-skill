# -*- coding: utf-8 -*-
"""stack_nudge.py: when the main session is told to prepare the next step before it waits, and when it is left alone.

Usage: python3 -m unittest discover -s scripts/tests -p 'test_stack_nudge.py' -v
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
import stack_nudge  # noqa: E402

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "stack_nudge.py"


def call(name, **inp):
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t", "name": name, "input": inp}]}}


def agent(jid, kind="tdd-guide", status="running"):
    return {"id": jid, "type": "subagent", "status": status, "description": "S1", "agent_type": kind}


WORKFLOW = {"id": "w1", "type": "workflow", "status": "running", "description": "review lanes", "name": "review"}


class HookTest(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.root = pathlib.Path(self._td.name).resolve() / "repo"
        self.transcript = self.root.parent / "s1.jsonl"
        state = self.root.parent / "state"
        p = mock.patch.object(stack_nudge, "STATE_DIR", str(state))
        p.start()
        self.addCleanup(p.stop)
        self.progress("doing")
        self.record(self.launch())

    def progress(self, status, root=None, slug="feed-box"):
        f = (root or self.root) / ".claude" / "PRPs" / "plans" / slug / "PROGRESS.md"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(f"---\nstatus: {status}\nnext: x\n---\n# {slug}\n", encoding="utf-8")
        return f

    def launch(self, root=None, slug="feed-box"):
        return call("Agent", subagent_type="tdd-guide", prompt=f"讀 {root or self.root}/tmp/{slug}/slices/S1-brief.md")

    def record(self, *entries):
        with open(self.transcript, "a", encoding="utf-8") as f:
            f.writelines(json.dumps(e, ensure_ascii=False) + "\n" for e in entries)

    def stop(self, *jobs, text="派出去了。", active=False, cwd=None, **extra):
        data = {"hook_event_name": "Stop", "session_id": "s1", "transcript_path": str(self.transcript),
                "cwd": str(cwd or self.root), "stop_hook_active": active, "last_assistant_message": text,
                "background_tasks": list(jobs), "session_crons": [], **extra}
        out = io.StringIO()
        with mock.patch.object(sys, "stdin", io.StringIO(json.dumps(data))), mock.patch.object(sys, "stdout", out):
            stack_nudge.hook()
        said = out.getvalue().strip()
        if not said:
            return None
        got = json.loads(said)["hookSpecificOutput"]
        self.assertEqual(got["hookEventName"], "Stop")
        return got["additionalContext"]

    def test_waiting_on_a_fresh_wave_with_nothing_prepared_is_nudged(self):
        msg = self.stop(agent("a1"), agent("a2"))
        assert msg is not None
        self.assertTrue(msg.startswith("stack-nudge:"))
        self.assertIn("2 顆", msg)
        self.assertIn("下一波", msg)

    def test_a_wave_is_judged_once(self):
        self.assertIsNotNone(self.stop(agent("a1"), agent("a2")))
        self.assertIsNone(self.stop(agent("a1"), agent("a2")))
        self.assertIsNone(self.stop(agent("a2")))

    def test_the_next_wave_is_judged_again(self):
        self.stop(agent("a1"))
        self.record(self.launch())
        self.assertIsNotNone(self.stop(agent("a1"), agent("b1")))

    def test_a_brief_written_after_the_launch_keeps_it_quiet_for_the_whole_wave(self):
        self.record(call("Write", file_path=f"{self.root}/tmp/feed-box/slices/S2-brief.md", content="x"))
        self.assertIsNone(self.stop(agent("a1")))
        self.assertIsNone(self.stop(agent("a1")))

    def test_a_brief_written_before_the_launch_does_not_count(self):
        self.transcript.write_text("", encoding="utf-8")
        self.record(call("Write", file_path=f"{self.root}/tmp/feed-box/slices/S1-brief.md", content="x"), self.launch())
        self.assertIsNotNone(self.stop(agent("a1")))

    def test_mkbrief_counts_as_preparing_and_reading_a_brief_does_not(self):
        self.record(call("Bash", command=f"cat {self.root}/tmp/feed-box/slices/S1-brief.md"))
        self.assertIsNotNone(self.stop(agent("a1")))
        self.record(self.launch(), call("Bash", command="python3 ~/s/mkbrief.py --manifest w2.txt"))
        self.assertIsNone(self.stop(agent("b1")))

    def test_records_alone_are_not_the_next_step(self):
        self.record(call("Edit", file_path=f"{self.root}/.claude/PRPs/plans/feed-box/PROGRESS.md", old_string="a", new_string="b"))
        self.assertIsNotNone(self.stop(agent("a1")))

    def test_a_checkpoint_is_never_pushed_past(self):
        self.assertIsNone(self.stop(agent("a1"), text="第 5 階段做完了。\n\n```\n/compact 摘要…\n```"))
        self.record(self.launch())
        for status in ("owner", "blocked", "deploy", "done"):
            with self.subTest(status):
                self.progress(status)
                self.assertIsNone(self.stop(agent("n-" + status)))

    def test_a_stop_that_a_hook_already_continued_is_left_alone(self):
        self.assertIsNone(self.stop(agent("a1"), active=True))
        self.assertIsNotNone(self.stop(agent("a1")))

    def test_only_running_phase_5_to_7_work_counts(self):
        for job in (agent("e1", "code-explorer"), agent("l1", "lane-reviewer"), agent("d1", status="completed"),
                    {"id": "b1", "type": "shell", "status": "running", "command": "gate.py go --all"}):
            with self.subTest(job["id"]):
                self.assertIsNone(self.stop(job))
        self.assertIsNone(self.stop())

    def test_each_kind_of_wave_gets_its_own_next_step(self):
        walk = self.stop(agent("u1", "ui-lane-reviewer"))
        self.record(self.launch())
        lanes = self.stop(WORKFLOW)
        assert walk is not None and lanes is not None
        self.assertIn("第 6 階段", walk)
        self.assertIn("只寫不派", walk)
        self.assertIn("第 7 階段", lanes)
        self.assertNotEqual(walk, lanes)

    def test_the_section_the_reminder_names_is_in_every_phase_it_speaks_in(self):
        for name in ("5-implement.md", "6-review.md", "7-converge.md"):
            with self.subTest(name):
                self.assertIn(f"\n## {stack_nudge.SECTION}\n", (SCRIPT.parents[1] / "phases" / name).read_text(encoding="utf-8"))

    def test_a_task_in_a_worktree_is_found_from_the_main_checkout(self):
        tree = self.root / ".claude" / "worktrees" / "w"
        self.progress("deploy", slug="home")
        self.progress("doing", root=tree, slug="home")
        self.record(self.launch(root=tree, slug="home"))
        self.assertIsNotNone(self.stop(agent("a1")))

    def test_work_outside_a_task_is_left_alone(self):
        self.record(call("Agent", subagent_type="doc-slice", prompt="整理 /Users/x/notes.md"))
        self.transcript.write_text(self.transcript.read_text(encoding="utf-8").splitlines()[-1] + "\n", encoding="utf-8")
        self.assertIsNone(self.stop(agent("a1", "doc-slice")))

    def test_a_subagent_is_never_nudged(self):
        self.assertIsNone(self.stop(agent("a1"), agent_id="x"))

    def test_bad_input_exits_zero_without_output(self):
        env = dict(os.environ, HOME=self._td.name)
        for stdin in ("not json", "", json.dumps({"hook_event_name": "Stop", "background_tasks": "oops"}),
                      json.dumps({"hook_event_name": "Stop", "session_id": "z", "transcript_path": "/nope", "background_tasks": [agent("a1")]})):
            with self.subTest(stdin=stdin[:24]):
                r = subprocess.run([sys.executable, str(SCRIPT)], input=stdin, capture_output=True, text=True, env=env, timeout=20)
                self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)


class ReportTest(unittest.TestCase):
    @staticmethod
    def nudge():
        return {"type": "attachment", "attachment": {"type": "hook_additional_context", "hookName": "Stop", "content": ["stack-nudge: x"]}}

    @staticmethod
    def notice():
        return {"type": "user", "message": {"content": "<task-notification>\n<task-id>a1</task-id>"}}

    def test_counts_reminders_and_whether_the_next_step_was_prepared_before_the_wave_came_back(self):
        brief = call("Write", file_path="/r/tmp/s/slices/S2-brief.md", content="x")
        other = {"type": "attachment", "attachment": {"type": "hook_additional_context", "content": ["batch-nudge: x"]}}
        with tempfile.TemporaryDirectory() as root:
            (pathlib.Path(root) / "a.jsonl").write_text("\n".join(json.dumps(e) for e in [
                self.nudge(), brief, self.notice(),
                self.nudge(), call("Read", file_path="/r/a.go"), self.notice(), brief,  # written only after the wave was back
                other, self.nudge(), call("Bash", command="python3 mkbrief.py")]) + "\n", encoding="utf-8")
            out = io.StringIO()
            with mock.patch.object(sys, "stdout", out):
                stack_nudge.report(1, project_dir=root)
        self.assertIn("3 reminders in 1 sessions; next step prepared after 2 (67%)", out.getvalue())


if __name__ == "__main__":
    unittest.main()
