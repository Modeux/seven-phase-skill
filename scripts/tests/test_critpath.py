# -*- coding: utf-8 -*-
"""critpath.py: whose time counts as alone, which tasks are measured, and where confirmed findings are read from.

Usage: python3 -m unittest discover -s scripts/tests -p 'test_critpath.py' -v
"""
import datetime
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "critpath.py"
REVIEW = """# box

## 去重地圖
| 編號 | 宣稱嚴重度 | 一句話 | 位置 | 來源 |
|---|---|---|---|---|
| R1 | HIGH | a | a.go:1 | go#1 |
| R2 | MEDIUM | b | b.go:1 | go#2 |
| R3 | MEDIUM | c | c.go:1 | go#3 |
| L1 | LOW | d | d.go:1 | go#4 |

## 收斂裁決
| 編號 | 裁決 | 最終嚴重度 |
|---|---|---|
| R1 | confirmed | HIGH |
| R2 | false positive | MEDIUM |
| R3 | confirmed | MEDIUM |
| L1 | confirmed | LOW |
"""


class CritPathTest(unittest.TestCase):
    """Times are minutes from 2026-12-10 00:00."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.root = pathlib.Path(self._td.name).resolve()
        self.records, self.repo, self.n = self.root / "records", self.root / "repo", 0
        self.records.mkdir()
        self.repo.mkdir()
        self.git("init", "-q")

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.repo), "-c", "user.email=t@t", "-c", "user.name=t", *args], check=True, capture_output=True)

    @staticmethod
    def line(kind, minute, content):
        at = datetime.datetime(2026, 12, 10, tzinfo=datetime.timezone.utc) + datetime.timedelta(minutes=minute)
        return json.dumps({"type": kind, "timestamp": at.isoformat().replace("+00:00", "Z"), "message": {"content": content}})

    def call(self, start, end, tool, **inp):
        self.n += 1
        return [(start, self.line("assistant", start, [{"type": "tool_use", "id": str(self.n), "name": tool, "input": inp}])),
                (end, self.line("user", end, [{"type": "tool_result", "tool_use_id": str(self.n)}]))]

    def agent(self, role, folder, start, end, slug="box"):
        """One agent at work on tmp/<slug>/<folder>/ from start to end."""
        d = self.records / "s1" / "subagents"
        d.mkdir(parents=True, exist_ok=True)
        rows = [(start, self.line("user", start, f"read tmp/{slug}/{folder}/brief.md"))] + self.call(start, end, "Read", file_path="/r/a.go")
        (d / f"agent-a{self.n}.jsonl").write_text("\n".join(x for _, x in rows) + "\n", encoding="utf-8")
        (d / f"agent-a{self.n}.meta.json").write_text(json.dumps({"agentType": role}), encoding="utf-8")

    def main(self, *calls, session="s1"):
        rows = sorted((r for c in calls for r in c), key=lambda r: r[0])
        (self.records / f"{session}.jsonl").write_text("\n".join(x for _, x in rows) + "\n", encoding="utf-8")

    def bash(self, start, end, folder="impl", slug="box"):
        return self.call(start, end, "Bash", command=f"python3 gate.py go --out tmp/{slug}/{folder}/x.out")

    def box(self, slug="box", at=0):
        """A finished task: two slices, a walk, a review lane, a verifier."""
        for role, folder, a, b in (("tdd-guide", "impl", 0, 60), ("tdd-guide", "impl", 0, 50), ("ui-lane-reviewer", "walk", 90, 150),
                                   ("go-reviewer", "review", 170, 200), ("converge-verifier", "converge", 200, 220)):
            self.agent(role, folder, at + a, at + b, slug)

    def run_it(self, *args):
        r = subprocess.run([sys.executable, str(SCRIPT), "--project-dir", str(self.records), "--repo", str(self.repo), *args], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_main_alone_is_clock_time_of_phases_5_to_7_without_any_agent(self):
        self.box()
        self.main(self.bash(60, 90), self.bash(60, 80),                    # two calls side by side: 30 minutes on the clock
                  self.bash(10, 20),                                       # while the slices run
                  self.bash(-30, -10, folder="plan-review"),               # phase 4
                  self.call(150, 170, "AskUserQuestion", questions="tmp/box/converge/q"))  # the owner is thinking
        self.assertRegex(self.run_it(), r"(?m)^main alone.* 0\.5 h = 15% of 3\.3 h")

    def test_what_main_does_alone_adds_up_over_the_phases(self):
        self.box()
        self.main(self.bash(60, 90), self.bash(220, 280, folder="converge"))
        out = self.run_it()
        self.assertRegex(out, r"(?m)^main alone.* 1\.5 h = ")
        self.assertRegex(out, r"(?m)^what the main session does alone.*: 跑測試 1\.5$")

    def test_a_walk_is_alone_only_while_no_other_agent_runs(self):
        self.box()
        self.agent("pr-test-analyzer", "review", 100, 130)
        self.main(self.bash(95, 140))  # the main session next to a walk does not keep it company
        self.assertRegex(self.run_it(), r"(?m)^walk alone.* 0\.5 h = 50% of 1\.0 h .*1 task, 1 walk\)")

    def test_a_task_counts_once_it_was_built_reviewed_and_converged(self):
        self.box()
        for slug, roles in (("no-review", ["tdd-guide", "tdd-guide", "converge-verifier"]), ("one-slice", ["tdd-guide", "go-reviewer", "converge-verifier"]),
                            ("not-converged", ["tdd-guide", "tdd-guide", "go-reviewer"])):
            for role in roles:
                self.agent(role, "converge" if role.startswith("converge") else "impl", 0, 10, slug)
        self.main(self.bash(60, 90))
        out = self.run_it("--tasks")
        self.assertIn("CRITPATH tasks=1 ", out)
        self.assertRegex(out, r"(?m)^\s*box ")

    def test_since_goes_by_the_day_a_task_started_even_when_its_first_records_are_gone(self):
        self.box()
        self.box("later", at=3 * 1440)
        self.main(self.bash(60, 90), self.bash(3 * 1440 + 60, 3 * 1440 + 90, slug="later"))
        self.assertIn("CRITPATH tasks=2 ", self.run_it())
        self.assertIn("CRITPATH tasks=1 ", self.run_it("--since", "2026-12-12"))
        ledger = self.repo / "tmp" / "progress" / "timebook"
        ledger.mkdir(parents=True)
        (ledger / "tasks.csv").write_text("task,start\nlater,2026-11-20\n", encoding="utf-8")
        self.assertIn("CRITPATH tasks=0 ", self.run_it("--since", "2026-12-12"))

    def test_confirmed_findings_are_read_from_the_tree_and_then_from_history(self):
        self.box()
        self.agent("tdd-guide", "converge", 220, 260)  # the slice that fixes them is not work the review looked at
        self.main(self.bash(60, 90))
        self.assertRegex(self.run_it(), r"(?m)^confirmed MEDIUM\+ .*no verdict table")
        plan = self.repo / ".claude" / "PRPs" / "plans" / "box"
        plan.mkdir(parents=True)
        (plan / "REVIEW.md").write_text(REVIEW, encoding="utf-8")
        want = r"(?m)^confirmed MEDIUM\+ .* 2 in 1 task\b.* 1\.1 per hour"  # R1 and R3 over 110 minutes of tdd-guide
        self.assertRegex(self.run_it(), want)
        self.git("add", ".")
        self.git("commit", "-qm", "docs(prps): box 七階段記錄")
        self.git("rm", "-rq", ".claude")
        self.git("commit", "-qm", "docs(prps): 清掉 box")
        self.assertRegex(self.run_it(), want)


if __name__ == "__main__":
    unittest.main()
