# -*- coding: utf-8 -*-
"""stall_watch.py: which agents wake the main session, and which are left alone.

Usage: python3 -m unittest discover -s scripts/tests -p 'test_stall_watch.py' -v
"""
import contextlib
import io
import json
import pathlib
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import stall_watch as sw  # noqa: E402

DEAD = "GATE fe INCOMPLETE pass=3146 fail=0 skip=0 {s}s out=/t/{n}.out"
GREEN = "GATE fe GREEN pass=23000 fail=0 skip=0 {s}s out=/t/{n}.out"


class Base(unittest.TestCase):
    """A main transcript and its agents on disk, `m` minutes counted from the launch."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.root = pathlib.Path(self._td.name).resolve()
        self.main = self.root / "s1.jsonl"
        self.main.write_text("", encoding="utf-8")
        self.t0 = int(time.time()) - 3 * 3600
        for name, value in (("STATE_DIR", str(self.root / "state")), ("POLL_S", 0)):
            p = mock.patch.object(sw, name, value)
            p.start()
            self.addCleanup(p.stop)

    def stamp(self, m):
        return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(self.t0 + m * 60))

    def write(self, path, *entries):
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.writelines(json.dumps(e, ensure_ascii=False) + "\n" for e in entries)

    def path(self, aid, wf=None):
        return self.root / "s1" / "subagents" / (f"workflows/{wf}" if wf else "") / f"agent-{aid}.jsonl"

    def agent(self, aid, start=0, end=None, results=(), kind="lane-reviewer", wf=None):
        p = self.path(aid, wf)
        self.write(p, {"type": "user", "timestamp": self.stamp(start - 60), "message": {"content": "an old message of the owner, replayed"}},
                   self.says(start))
        p.with_name(p.name.replace(".jsonl", ".meta.json")).write_text(json.dumps({"agentType": kind, "description": f"lane-{aid}"}), encoding="utf-8")
        for m, text in results:
            self.write(p, self.result(m, text))
        if end is not None:
            self.hand_back(p, end)
        return p

    def says(self, m, **extra):
        return {"type": "assistant", "timestamp": self.stamp(m), "message": {"content": [{"type": "text", "text": "working"}]}, **extra}

    def result(self, m, text, tid="b1"):
        return {"type": "user", "timestamp": self.stamp(m),
                "message": {"content": [{"type": "tool_result", "tool_use_id": tid, "content": [{"type": "text", "text": text}]}]}}

    def hand_back(self, p, m, tool="StructuredOutput"):
        self.write(p, {"type": "assistant", "timestamp": self.stamp(m), "message": {"content": [{"type": "tool_use", "id": "h", "name": tool, "input": {}}]}},
                   self.result(m, "delivered", "h"))

    def told(self, m):
        s = sw.Session(str(self.main))
        s.read()
        return [(a.reason, a.run.agent.id) for a in sw.judge(s.runs(), self.t0 + m * 60)]


class JudgeTest(Base):
    def wave(self, n=4):
        for i in range(n):
            self.agent(f"p{i}", end=10)

    def test_runs_that_keep_dying_are_reported_although_the_agent_is_busy(self):
        # 12-28: the frontend suite died of its heap limit again and again, under a new --out each time
        self.agent("t", results=[(70, DEAD.format(s=90, n="fe-b")), (76, DEAD.format(s=91, n="fe-c"))])
        self.assertEqual(self.told(75), [])
        self.assertEqual(self.told(77), [("dead", "t")])

    def test_a_result_in_between_or_two_quick_slips_are_not_a_streak(self):
        self.agent("a", results=[(5, DEAD.format(s=1, n="a")), (9, GREEN.format(s=2, n="b")), (15, DEAD.format(s=3, n="c"))])
        self.agent("b", results=[(5, "GATE go NO-TESTS pass=0 fail=0 skip=0 1s out=/t/a.out"), (6, "GATE go BUILD-FAIL pass=0 fail=0 skip=0 2s out=/t/b.out")])
        self.assertEqual(self.told(20), [])

    def test_reading_the_same_report_again_is_not_another_dead_run(self):
        self.agent("a", results=[(5, DEAD.format(s=1, n="a")), (15, DEAD.format(s=1, n="a"))])
        self.assertEqual(self.told(20), [])

    def test_a_mutation_run_counts_as_dead_only_when_most_of_it_is_invalid(self):
        self.agent("bad", results=[(5, "MUTATE KILLED=1 SURVIVED=2 INVALID=28 exit=2 out=/t/a.out"), (15, "MUTATE KILLED=0 SURVIVED=0 INVALID=9 exit=2 out=/t/b.out")])
        self.agent("fine", results=[(5, "MUTATE KILLED=20 SURVIVED=2 INVALID=1 exit=1 out=/t/a.out"), (15, "MUTATE KILLED=9 SURVIVED=0 INVALID=2 exit=1 out=/t/b.out")])
        self.assertEqual(self.told(16), [("dead", "bad")])

    def test_slow_needs_an_hour_and_a_wave_that_is_long_done(self):
        self.wave()
        self.agent("slow")
        self.assertEqual(self.told(59), [])
        self.assertEqual(self.told(61), [("slow", "slow")])

    def test_slow_is_measured_against_its_own_wave(self):
        for i in range(4):
            self.agent(f"p{i}", end=40)
        self.agent("same")
        self.agent("later", start=60)
        self.agent("buddy", start=60, end=65)
        self.assertEqual(self.told(95), [])  # 2.5 x 40 min
        self.assertEqual(self.told(170), [("slow", "same")])  # one finished peer is too few to call the later one slow

    def test_an_agent_that_is_over_is_never_reported(self):
        self.wave()
        self.agent("done", end=50)
        self.write(self.agent("quota"), {**self.says(20), "isApiErrorMessage": True})
        self.agent("killed", start=1)
        self.agent("lane", start=1, wf="wf_1")
        self.write(self.main, {"type": "user", "timestamp": self.stamp(1), "toolUseResult": {"taskId": "w9", "runId": "wf_1"}, "message": {"content": []}},
                   *({"type": "queue-operation", "timestamp": self.stamp(30),
                      "content": f"<task-notification>\n<task-id>{i}</task-id>\n<status>killed</status>\n</task-notification>"} for i in ("killed", "w9")))
        self.assertEqual(self.told(170), [])

    def test_an_agent_that_only_waits_for_its_own_run_is_still_running(self):
        # the harness says "completed" each time such an agent stops to wait, then it goes on
        self.wave()
        p = self.agent("t", results=[(5, DEAD.format(s=1, n="a"))])
        self.write(self.main, {"type": "queue-operation", "timestamp": self.stamp(6), "content":
                               '<task-notification>\n<task-id>t</task-id>\n<status>completed</status>\n<summary>Agent "x" is waiting on its own '
                               'background work</summary>\n</task-notification>'})
        s = sw.Session(str(self.main))
        s.read()  # a watcher is reading while it waits
        self.write(p, self.says(12), self.result(13, DEAD.format(s=2, n="b")))
        s.read()
        self.assertEqual([a.reason for a in sw.judge(s.runs(), self.t0 + 61 * 60)], ["dead", "slow"])

    def test_an_agent_sent_on_a_second_errand_is_timed_from_there(self):
        self.wave()
        p = self.agent("again", end=8)
        self.write(p, {"type": "user", "timestamp": self.stamp(100), "message": {"content": "one more thing"}}, self.says(101))
        self.assertEqual(self.told(150), [])
        self.write(p, self.result(151, DEAD.format(s=1, n="a")), self.result(156, DEAD.format(s=2, n="b")))
        self.assertEqual(self.told(157), [("dead", "again")])

    def test_a_line_still_being_written_is_read_once_it_is_whole(self):
        p = self.agent("t", results=[(5, DEAD.format(s=1, n="a"))])
        s = sw.Session(str(self.main))
        line = json.dumps(self.result(15, DEAD.format(s=2, n="b"))) + "\n"
        with open(p, "a", encoding="utf-8") as f:
            f.write(line[:60])
            f.flush()
            s.read()
            self.assertEqual(sw.judge(s.runs(), self.t0 + 1200), [])
            f.write(line[60:])
            f.flush()
            s.read()
        self.assertEqual(len(sw.judge(s.runs(), self.t0 + 1200)), 1)


class HookTest(Base):
    def stop(self, *tasks, **extra):
        data = {"hook_event_name": "Stop", "session_id": "s1", "transcript_path": str(self.main), "stop_hook_active": False,
                "background_tasks": list(tasks), **extra}
        err = io.StringIO()
        with mock.patch.object(sys, "stdin", io.StringIO(json.dumps(data))), contextlib.redirect_stderr(err):
            code = sw.hook()
        return code, err.getvalue()

    def task(self, tid, kind="subagent"):
        return {"id": tid, "type": kind, "status": "running"}

    def dying(self, aid="t"):
        return self.agent(aid, results=[(150, DEAD.format(s=1, n="a")), (160, DEAD.format(s=2, n="b"))])

    def test_wakes_once_with_what_to_look_at_then_waits_in_silence(self):
        p = self.dying()
        code, said = self.stop(self.task("t"))
        self.assertEqual(code, 2)
        self.assertTrue(said.startswith("stall-watch:"), said)
        self.assertIn("lane-t", said)
        self.assertIn("/t/b.out", said)
        self.hand_back(p, 170)
        self.assertEqual(self.stop(self.task("t"), stop_hook_active=True), (0, ""))

    def test_an_agent_reported_before_stays_quiet_while_another_is_not(self):
        self.dying("t")
        self.assertEqual(self.stop(self.task("t"))[0], 2)
        self.dying("u")
        code, said = self.stop(self.task("t"), self.task("u"))
        self.assertEqual(code, 2)
        self.assertIn("lane-u", said)
        self.assertNotIn("lane-t", said)

    def test_a_reopened_session_ignores_agents_the_harness_no_longer_runs(self):
        self.dying("old")
        self.agent("new")
        with mock.patch.object(sw, "MAX_LIFE_S", 0.2):
            self.assertEqual(self.stop(self.task("new")), (0, ""))

    def note(self, aid, m, summary):
        self.write(self.main, {"type": "queue-operation", "timestamp": self.stamp(m), "content":
                               f"<task-notification>\n<task-id>{aid}</task-id>\n<status>completed</status>\n<summary>{summary}</summary>\n</task-notification>"})

    def test_an_agent_waiting_for_its_own_run_is_watched_although_the_harness_does_not_list_it(self):
        self.dying("t")
        self.note("t", 165, 'Agent "x" is waiting on its own background work')
        self.assertEqual(self.stop()[0], 2)
        self.dying("u")
        self.note("u", 165, 'Agent "y" is waiting on its own background work')
        self.agent("other")
        code, said = self.stop(self.task("other"))
        self.assertEqual(code, 2)
        self.assertIn("lane-u", said)

    def test_a_wait_that_ended_is_over(self):
        self.dying("t")
        self.note("t", 165, 'Agent "x" is waiting on its own background work')
        self.note("t", 170, 'Agent "x" finished')
        self.assertEqual(self.stop(), (0, ""))

    def test_a_workflow_lane_is_watched_through_its_task_id(self):
        self.agent("t", results=[(150, DEAD.format(s=1, n="a")), (160, DEAD.format(s=2, n="b"))], wf="wf_1")
        self.write(self.main, {"type": "user", "timestamp": self.stamp(0), "toolUseResult": {"taskId": "w9", "runId": "wf_1"}, "message": {"content": []}})
        self.assertEqual(self.stop(self.task("w9", "workflow"))[0], 2)

    def test_one_watcher_per_session(self):
        self.dying()
        import fcntl
        (self.root / "state").mkdir()
        with open(self.root / "state" / "s1.lock", "w") as held:
            fcntl.flock(held, fcntl.LOCK_SH)  # shared, so that only a watcher asking for the lock alone is turned away
            self.assertEqual(self.stop(self.task("t")), (0, ""))
        self.assertEqual(self.stop(self.task("t"))[0], 2)

    def test_nothing_to_watch_or_a_broken_input_never_wakes(self):
        self.dying()
        self.assertEqual(self.stop(), (0, ""))
        self.assertEqual(self.stop(self.task("b1", "shell")), (0, ""))
        self.assertEqual(self.stop(self.task("t"), agent_id="x"), (0, ""))
        with mock.patch.object(sys, "stdin", io.StringIO("not json")), mock.patch.object(sys, "argv", ["stall_watch.py"]):
            self.assertEqual(sw.main(), 0)

    def test_report_counts_what_was_delivered_not_every_mention(self):
        self.dying()
        said = self.stop(self.task("t"))[1]
        text = f'<task-notification>\n<summary>Stop hook feedback</summary>\n</task-notification>\n<system-reminder>\nStop hook blocking error from command "Stop": {said}'
        self.write(self.main, {"type": "queue-operation", "timestamp": self.stamp(161), "content": text},
                   {"type": "user", "timestamp": self.stamp(161), "message": {"role": "user", "content": text}},
                   self.result(162, "cat stall_watch.py\n" + text))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            sw.report(1, str(self.root))
        self.assertIn("1 alerts in 1 sessions", out.getvalue())
        self.assertIn("lane-t", out.getvalue())


if __name__ == "__main__":
    unittest.main()
