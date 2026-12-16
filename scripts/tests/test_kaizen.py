# -*- coding: utf-8 -*-
"""kaizen.py: which method a call counts as, how overlapping runs share the clock, and what the ledger keeps.

Usage: python3 -m unittest discover -s scripts/tests -p 'test_kaizen.py' -v
"""
import json
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import kaizen  # noqa: E402

REPO = "/Users/x/app/.claude/worktrees/chat/"


def bash(cmd):
    return kaizen.method("Bash", {"command": cmd})


class MethodTest(unittest.TestCase):
    def test_edits_count_by_the_file_inside_the_repo_not_by_the_worktree_path(self):
        for path, want in ((REPO + "backend-golang/internal/chat/a.go", "寫程式"), (REPO + "tmp/slug/slices/s1/wt/backend-golang/internal/chat/a.go", "寫程式"),
                           (REPO + "backend-golang/internal/chat/a_test.go", "寫測試"), (REPO + "angular-workspace/projects/frontend/src/app/a.spec.ts", "寫測試"),
                           (REPO + ".claude/PRPs/plans/slug/PLAN.md", "寫文件"), (REPO + "backend-golang/internal/chat/CLAUDE.md", "寫文件"),
                           (REPO + "tmp/slug/probe.py", "小程式與查資料")):
            with self.subTest(path):
                self.assertEqual(kaizen.method("Edit", {"file_path": path}), want)

    def test_a_search_behind_cd_or_assignments_is_still_reading(self):
        for cmd in ("grep -rn foo .", "cd /r && grep -n foo a.go", "cd /r\nsed -n 1,40p a.go", "S=/r/tmp/x; cd $S; cat a.go | head", "git -C /r log --oneline -3",
                    "for f in a b; do grep -c x $f; done"):
            with self.subTest(cmd):
                self.assertEqual(bash(cmd), "讀程式")

    def test_other_commands(self):
        for cmd, want in (("python3 ~/s/gate.py go --pkg chat", "跑測試"), ("cd /r && env -u GOROOT go test ./internal/chat/...", "跑測試"), ("sleep 60; tail out", "空等"),
                          ("node run_kit.mjs --engine webkit", "看畫面"), ("sed -i '' s/a/b/ /r/backend-golang/internal/a_test.go", "寫測試"),
                          ("cat > /tmp/x.py <<'E'\nprint(1)\nE", "小程式與查資料"), ("git commit -m x", "整理檔案"), ("python3 ~/s/mkbrief.py --slug x", "派工")):
            with self.subTest(cmd):
                self.assertEqual(bash(cmd), want)

    def test_looking_at_a_screenshot_is_not_reading_code(self):
        self.assertEqual(kaizen.method("Read", {"file_path": "/r/tmp/slug/shot.png"}), "看畫面")
        self.assertEqual(kaizen.method("Read", {"file_path": "/r/a.go"}), "讀程式")


class ClockTest(unittest.TestCase):
    def test_overlapping_runs_share_the_clock(self):
        c = kaizen.clock([(0, 100, "6 審查", "讀程式", True), (0, 100, "6 審查", "跑測試", True)])
        self.assertEqual((c["6 審查", "讀程式"], c["6 審查", "跑測試"]), (50, 50))

    def test_a_zero_length_segment_does_not_run_for_ever(self):
        c = kaizen.clock([(10, 10, "其他", "空等", True), (0, 100, "5 寫程式", "寫程式", True)])
        self.assertEqual(dict(c), {("5 寫程式", "寫程式"): 100})

    def test_the_main_session_yields_to_running_agents(self):
        c = kaizen.clock([(0, 100, "5 寫程式", "空等", False), (20, 60, "5 寫程式", "寫程式", True)])
        self.assertEqual((c["5 寫程式", "寫程式"], c["5 寫程式", "空等"]), (40, 60))


class ScanTest(unittest.TestCase):
    @staticmethod
    def rec(kind, sec, content, **msg):
        return json.dumps({"type": kind, "timestamp": f"2026-12-16T00:{sec // 60:02d}:{sec % 60:02d}Z", "message": {"content": content, **msg}})

    def test_thinking_counts_toward_the_action_it_leads_to_and_tools_count_their_own_run(self):
        path = "/r/tmp/slug/impl/wt/backend-golang/a.go"
        segs, _, task, _, first = kaizen.scan([
            self.rec("user", 0, "do it in tmp/slug/impl/"), self.rec("assistant", 30, [{"type": "thinking", "thinking": ""}]),
            self.rec("assistant", 40, [{"type": "tool_use", "id": "1", "name": "Edit", "input": {"file_path": path}}]), self.rec("user", 41, [{"type": "tool_result", "tool_use_id": "1"}]),
            self.rec("assistant", 45, [{"type": "tool_use", "id": "2", "name": "Bash", "input": {"command": "go test ./..."}}]), self.rec("user", 105, [{"type": "tool_result", "tool_use_id": "2"}])], True)
        self.assertEqual([(round(b - a), k) for a, b, k, _ in segs], [(40, "寫程式"), (1, "寫程式"), (4, "跑測試"), (60, "跑測試")])
        self.assertEqual(task, ("slug", "impl"))
        self.assertIsNotNone(first)

    def test_a_long_silence_is_nobody_working(self):
        segs, *_ = kaizen.scan([self.rec("user", 0, "tmp/slug/impl/"), self.rec("assistant", 1500, [{"type": "tool_use", "id": "1", "name": "Read", "input": {"file_path": "/r/a.go"}}])], True)
        self.assertEqual(segs, [])

    def read(self, path, text):
        return kaizen.scan([self.rec("user", 0, "tmp/slug/impl/"), self.rec("assistant", 5, [{"type": "tool_use", "id": "1", "name": "Read", "input": {"file_path": path}}]),
                            self.rec("user", 6, [{"type": "tool_result", "tool_use_id": "1", "content": text}])], True)[3]

    def test_only_the_same_line_of_the_same_file_counts_as_read_again(self):
        first = self.read("/r/backend-golang/a.go", "     1\tfoo\n     2\tbarbar\n\n<system-reminder>not a file line</system-reminder>")
        self.assertEqual(sorted(first.values()), [3, 6])
        again = lambda path, text: sum(n for k, n in self.read(path, text).items() if k in first)
        self.assertEqual(again("/r/.claude/worktrees/w/backend-golang/a.go", "   812\tbarbar\n   813\tnew"), 6)  # moved by an edit, seen in another worktree
        self.assertEqual(again("/r/backend-golang/a.go", "   500\tanother part"), 0)
        self.assertEqual(again("/r/backend-golang/b.go", "     1\tfoo"), 0)


class KeepTest(unittest.TestCase):
    def test_a_row_whose_records_are_gone_keeps_the_larger_measurement(self):
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d) / "tasks.csv"
            kaizen.keep(p, [{"task": "a", "start": "2026-12-01", "h": 9.0}, {"task": "b", "start": "2026-12-02", "h": 1.0}], "task", "h")
            out = kaizen.keep(p, [{"task": "a", "start": "2026-12-01", "h": 2.0}, {"task": "b", "start": "2026-12-02", "h": 3.0}], "task", "h")
            self.assertEqual([(r["task"], r["h"]) for r in out], [("a", "9.0"), ("b", "3.0")])


if __name__ == "__main__":
    unittest.main()
