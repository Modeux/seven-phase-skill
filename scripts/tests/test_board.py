# -*- coding: utf-8 -*-
"""board.py process items: ACCEPTANCE.md due rows and last retro, tasks recorded since it, instruction-file sizes.

Usage: python3 -m unittest discover -s scripts/tests -p 'test_board.py' -v
"""
import datetime
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import board  # noqa: E402

LEDGER = """# 流程改動驗收帳

## 待驗
| 到期 | 改動 | 指令 | 判準 | 出處 |
|---|---|---|---|---|
| 2026-10-19 | graphify 掛點（第 1／4 階段） | 手動 `a\\|b` | x | s |
| 事件：下一個 UI 包；最晚 2026-10-31 | 排程四改 | w | x | s |
| 下一個大包 | 沒寫日期的列 | w | x | s |
| 2026-11-07 | 驗收帳 | w | x | s |

## 結案
| 日期 | 改動 | 判定 | 證據 | 處置 |
|---|---|---|---|---|
| 2026-12-01 | 不該被當成待驗 | 有用 | e | d |

## 檢討紀錄
| 日期 | 範圍 | 報告 | 採用 |
|---|---|---|---|
| 2026-10-03 | a | r | x |
| 2026-10-17 | b | r | x |
"""


def g(cwd, *args, env=None):
    return subprocess.run(["git", "-C", str(cwd), "-c", "user.email=t@t", "-c", "user.name=t", *args],
                          check=True, capture_output=True, text=True, env=env).stdout


class AcceptanceTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = pathlib.Path(self._tmp.name) / "ACCEPTANCE.md"
        self.path.write_text(LEDGER, encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def test_due_rows_use_the_last_date_and_a_missing_date_counts_as_due(self):
        acc = board.read_acceptance(self.path, today=datetime.date(2026, 10, 31))
        self.assertEqual([p["what"] for p in acc["pending"]], ["graphify 掛點", "排程四改", "沒寫日期的列", "驗收帳"])
        self.assertEqual([p["what"] for p in acc["due"]], ["graphify 掛點", "排程四改", "沒寫日期的列"])

    def test_the_due_day_itself_is_due_and_the_day_before_is_not(self):
        due = lambda d: [p["what"] for p in board.read_acceptance(self.path, today=d)["due"]]  # noqa: E731
        self.assertNotIn("graphify 掛點", due(datetime.date(2026, 10, 18)))
        self.assertIn("graphify 掛點", due(datetime.date(2026, 10, 19)))

    def test_closed_rows_are_not_pending_and_last_retro_is_the_latest_date(self):
        acc = board.read_acceptance(self.path, today=datetime.date(2026, 10, 17))
        self.assertNotIn("不該被當成待驗", [p["what"] for p in acc["pending"]])
        self.assertEqual(acc["last_retro"], datetime.date(2026, 10, 17))

    def test_missing_file_is_none(self):
        self.assertIsNone(board.read_acceptance(pathlib.Path(self._tmp.name) / "nope.md"))


class RepoTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = pathlib.Path(self._tmp.name).resolve()
        g(self.repo, "init", "-q", "-b", "dev")
        (self.repo / ".gitignore").write_text("tmp/\n", encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, rel, size):
        p = self.repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x" * size, encoding="utf-8")

    def commit(self, subject, day):
        env = {**os.environ, "GIT_AUTHOR_DATE": f"{day}T12:00:00", "GIT_COMMITTER_DATE": f"{day}T12:00:00"}
        g(self.repo, "add", "-A", env=env)
        g(self.repo, "commit", "-q", "--allow-empty", "-m", subject, env=env)

    def test_tasks_since_counts_distinct_record_commits_after_the_retro_day(self):
        self.commit("docs(prps): before 七階段記錄", "2026-10-16")
        self.commit("docs(prps): same-day 七階段記錄（精簡路）", "2026-10-17")
        self.commit("docs(prps): a 包 2a 七階段記錄", "2026-10-18")
        self.commit("docs(prps): a 七階段記錄", "2026-10-19")
        self.commit("docs(prps): b 狀態改為待部署", "2026-10-19")
        self.commit("feat(b): code", "2026-10-19")
        self.commit("docs(prps): c 七階段記錄（精簡路）", "2026-10-20")
        self.assertEqual(board.tasks_since(self.repo, "dev", datetime.date(2026, 10, 17)), ["c", "a"])
        self.assertEqual(board.tasks_since(self.repo, "dev", None), [])

    def test_doc_report_flags_over_cap_and_fast_growth_since_the_retro_but_not_small_files(self):
        self.write("CLAUDE.md", 1_000)
        self.write("a/CLAUDE.md", 10_000)
        self.write(".claude/rules/x/big.md", 30_000)
        self.write("docs/NOT.md", 90_000)
        self.commit("init", "2026-10-10")
        self.write("CLAUDE.md", 2_500)                      # +150% but only +1.5KB: not flagged
        self.write("a/CLAUDE.md", 12_500)                   # +25% and +2.5KB: grew too fast
        self.write(".claude/rules/x/big.md", 41_000)        # over the cap
        self.write("tmp/wt/CLAUDE.md", 99_000)              # gitignored copy skipped
        self.commit("grow", "2026-10-12")
        self.write("a/CLAUDE.md", 12_200)                   # uncommitted edit: vs HEAD differs, still +22%
        rep = board.doc_report(self.repo, "dev", datetime.date(2026, 10, 10))
        rows = {r["path"]: r for r in rep["rows"]}
        self.assertEqual(sorted(rows), [".claude/rules/x/big.md", "CLAUDE.md", "a/CLAUDE.md"])
        self.assertEqual({p: r["flag"] for p, r in rows.items()},
                         {".claude/rules/x/big.md": "過大", "CLAUDE.md": "", "a/CLAUDE.md": "長太快"})
        self.assertEqual((rows["a/CLAUDE.md"]["head"], rows["a/CLAUDE.md"]["then"]), (12_500, 10_000))
        self.assertEqual(rep["total_then"], 41_000)

    def text(self, rel, body):
        p = self.repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8")

    def test_coload_sums_what_attaches_when_one_file_is_read_and_groups_files_with_the_same_set(self):
        scoped = lambda glob, n: f'---\npaths:\n  - "{glob}"\n---\n' + "x" * n  # noqa: E731
        self.write("CLAUDE.md", 5_000)                                   # root: always loaded, not counted
        self.text(".claude/rules/always.md", "y" * 7_000)                # no paths: always loaded, not counted
        self.write("app/CLAUDE.md", 1_000)
        self.write("app/journey/CLAUDE.md", 2_000)
        self.text(".claude/rules/fe/wide.md", scoped("app/journey/**", 30_000))
        self.text(".claude/rules/fe/split.md", scoped("app/journey/**", 80_000))   # split off, same glob: still loads
        self.text(".claude/rules/fe/narrow.md", scoped("app/journey/scene*", 400))
        for rel in ("app/journey/scene.ts", "app/journey/card.ts", "app/journey/card.css", "app/home.ts", "lib/x.go"):
            self.write(rel, 10)
        rep = board.coload_report(self.repo)
        by_first = {r["files"][0]: r for r in rep["sets"]}
        self.assertEqual(sorted(by_first), ["app/home.ts", "app/journey/card.css", "app/journey/scene.ts"])
        self.assertEqual(by_first["app/journey/card.css"]["files"], ["app/journey/card.css", "app/journey/card.ts"])
        self.assertEqual(by_first["app/journey/card.css"]["bytes"], 1_000 + 2_000 + 30_000 + 80_000)
        self.assertEqual(by_first["app/journey/scene.ts"]["bytes"], 1_000 + 2_000 + 30_000 + 80_000 + 400)
        self.assertEqual(by_first["app/journey/scene.ts"]["members"][:2],
                         [".claude/rules/fe/split.md", ".claude/rules/fe/wide.md"])
        self.assertEqual(by_first["app/home.ts"]["bytes"], 1_000)
        self.assertEqual((rep["over_sets"], rep["over_files"]), (2, 3))
        out = board.render_coload(rep)
        self.assertIn("3 檔／2 組", out)
        self.assertIn("fe/split.md 80,000", out)

    def test_coload_leaves_out_the_frontmatter_and_block_comments_that_never_reach_context(self):
        self.text("a/CLAUDE.md", "keep\n<!--\n" + "z" * 9_000 + "\n-->\nkeep\n`<!-- inline -->` stays\n")
        self.write("a/f.go", 10)
        rep = board.coload_report(self.repo)
        self.assertEqual(rep["sets"][0]["bytes"], len("keep\n\nkeep\n`<!-- inline -->` stays\n"))

    def test_doc_report_lists_untracked_rule_files(self):
        self.write("CLAUDE.md", 100)
        self.commit("init", "2026-10-10")
        self.write(".claude/rules/x/new.md", 500)
        rows = {r["path"]: r for r in board.doc_report(self.repo, "dev", None)["rows"]}
        self.assertIn(".claude/rules/x/new.md", rows)
        self.assertIsNone(rows[".claude/rules/x/new.md"]["head"])


class CliTest(unittest.TestCase):
    """`--help` and a mistyped option must not fall through to a full run, which rewrites board.html and the ledger."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = pathlib.Path(self._tmp.name).resolve()
        g(self.repo, "init", "-q", "-b", "dev")
        task = self.repo / ".claude/PRPs/plans/demo"
        task.mkdir(parents=True)
        (task / "PROGRESS.md").write_text("---\nstatus: doing\nnext: x\n---\n# demo\n", encoding="utf-8")
        g(self.repo, "add", "-A")
        g(self.repo, "commit", "-q", "-m", "init")

    def tearDown(self):
        self._tmp.cleanup()

    def run_board(self, *args):
        script = str(pathlib.Path(__file__).resolve().parents[1] / "board.py")
        return subprocess.run([sys.executable, script, *args], cwd=self.repo, capture_output=True, text=True)

    def written(self):
        return sorted(p.name for p in (self.repo / "tmp/progress").glob("*"))

    def test_a_plain_run_writes_the_board(self):
        # Control: this fixture reaches the write path, so "writes nothing" below is not vacuously true.
        r = self.run_board()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("board.html", self.written())

    def test_help_prints_the_usage_and_writes_nothing(self):
        for flag in ("--help", "-h"):
            r = self.run_board(flag)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("--docsize", r.stdout)
            self.assertIn("--verified", r.stdout)
            self.assertEqual(self.written(), [], flag)

    def test_the_old_deployed_flag_names_its_replacement_and_writes_nothing(self):
        r = self.run_board("--deployed", "all")
        self.assertEqual(r.returncode, 2)
        self.assertIn("--verified", r.stderr)
        self.assertEqual(self.written(), [])

    def test_an_unknown_option_exits_2_and_writes_nothing(self):
        r = self.run_board("--halp")
        self.assertEqual(r.returncode, 2)
        self.assertIn("--halp", r.stderr)
        self.assertEqual(self.written(), [])

    def test_the_session_start_hook_still_runs_when_an_unknown_option_rides_along(self):
        r = self.run_board("--hook", "session-start", "--halp")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("hookSpecificOutput", r.stdout)


class PullAndProdTest(unittest.TestCase):
    """SKILL.md「排序與拉動」(owner 12-02): the board says when the next task must be a pull, splits 等部署驗收 by
    whether the feat commit is on prod, and says when live-but-unverified tasks pile up past 5."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = pathlib.Path(self._tmp.name).resolve()
        g(self.repo, "init", "-q", "-b", "dev")
        self.backlog(81)
        self.commit("init", "2026-12-01")

    def tearDown(self):
        self._tmp.cleanup()

    def backlog(self, n):
        p = self.repo / board.BACKLOG
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("## 重要\n" + "".join(f"- [ ] **i{k}** — x\n" for k in range(n)) + "## 有感\n", encoding="utf-8")

    def commit(self, subject, day):
        env = {**os.environ, "GIT_AUTHOR_DATE": f"{day}T13:00:00", "GIT_COMMITTER_DATE": f"{day}T13:00:00"}
        g(self.repo, "add", "-A", env=env)
        g(self.repo, "commit", "-q", "--allow-empty", "-m", subject, env=env)
        return g(self.repo, "rev-parse", "--short=9", "HEAD").strip()

    def task(self, slug, status="deploy", commit=""):
        d = self.repo / board.PLANS / slug
        d.mkdir(parents=True, exist_ok=True)
        fm = f"status: {status}\nnext: x\n" + (f"commit: {commit}\n" if commit else "")
        (d / "PROGRESS.md").write_text(f"---\n{fm}---\n# {slug}\n", encoding="utf-8")

    def run_board(self, *args):
        script = str(pathlib.Path(__file__).resolve().parents[1] / "board.py")
        r = subprocess.run([sys.executable, script, *args], cwd=self.repo, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_pull_is_due_after_two_new_features_and_a_pull_record_resets_the_count(self):
        self.commit("docs(prps): before-policy 七階段記錄", "2026-12-01")
        self.commit("docs(prps): a 七階段記錄", "2026-12-03")
        self.assertFalse(board.pull_state(self.repo, "dev", 81)["due"])
        self.commit("docs(prps): b 七階段記錄（精簡路）", "2026-12-04")
        st = board.pull_state(self.repo, "dev", 81)
        self.assertEqual((st["since"], st["due"], st["min_items"]), (["b", "a"], True, 3))
        self.commit("docs(prps): c 七階段記錄（拉動：關 3 條重要）", "2026-12-05")
        self.assertEqual(board.pull_state(self.repo, "dev", 81)["since"], [])
        self.assertEqual(board.pull_state(self.repo, "dev", 80)["min_items"], 1)

    def test_deploy_tasks_split_by_whether_the_feat_commit_is_on_prod_deployed(self):
        on = self.commit("feat(x): shipped", "2026-12-03")
        g(self.repo, "branch", "prod-deployed")
        off = self.commit("feat(y): not yet", "2026-12-04")
        self.task("shipped", commit=on)
        self.task("waiting", commit=off)
        out = self.run_board()
        line = next(x for x in out.splitlines() if x.startswith("■ 等部署驗收"))
        self.assertIn("已上線待驗收 1：shipped", line)
        self.assertIn("未上線 1：waiting", line)

    def test_a_rebased_feat_commit_still_reads_live_by_subject(self):
        old = self.commit("feat(x): shipped", "2026-12-03")
        g(self.repo, "branch", "prod-deployed")
        g(self.repo, "reset", "-q", "--hard", "HEAD~1")
        self.commit("feat(x): shipped", "2026-12-04")  # same subject, new hash (pull.rebase)
        self.task("shipped", commit=g(self.repo, "rev-parse", "--short=9", "HEAD").strip())
        self.assertNotEqual(old, g(self.repo, "rev-parse", "--short=9", "HEAD").strip())
        self.assertIn("已上線待驗收 1：shipped", self.run_board())

    def test_without_a_prod_marker_the_board_says_it_cannot_tell(self):
        self.task("waiting", commit=self.commit("feat(y): x", "2026-12-03"))
        self.assertIn("沒有 prod-deployed 標記", self.run_board())

    def test_more_than_five_live_unverified_asks_to_verify_first_and_five_does_not(self):
        hashes = [self.commit(f"feat(t{k}): x", "2026-12-03") for k in range(6)]
        g(self.repo, "branch", "prod-deployed")
        for k, h in enumerate(hashes[:5]):
            self.task(f"t{k}", commit=h)
        self.assertNotIn("■ 先驗收", self.run_board())
        self.task("t5", commit=hashes[5])
        self.assertIn("■ 先驗收：已上線待驗收 6 個", self.run_board())

    def test_ledger_keeps_the_feat_commit_after_the_dir_is_deleted(self):
        h = self.commit("feat(z): x", "2026-12-03")
        g(self.repo, "branch", "prod-deployed")
        self.task("gone-task", commit=h)
        self.run_board()
        shutil.rmtree(self.repo / board.PLANS / "gone-task")
        self.task("other", status="doing")
        line = next(x for x in self.run_board().splitlines() if x.startswith(f"■ {board.GONE_LABEL}"))
        self.assertIn("已上線待驗收 1：gone-task", line)
        self.run_board("--verified", "gone-task")
        self.assertFalse(any(x.startswith(f"■ {board.GONE_LABEL}") for x in self.run_board().splitlines()))


if __name__ == "__main__":
    unittest.main()
