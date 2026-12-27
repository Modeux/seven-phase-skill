# -*- coding: utf-8 -*-
"""rulesfor: which rule files a set of paths loads (mkbrief's 適用的規則), and who reviews them (--assign).

Usage: python3 -m unittest discover -s scripts/tests -p 'test_rulesfor.py' -v
"""
import json
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import rulesfor  # noqa: E402


def write(root, rel, text):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


class RulesForTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        write(self.root, "CLAUDE.md", "# root\n")
        write(self.root, "web/CLAUDE.md", "# web\n## Build\n")
        write(self.root, ".claude/rules/fe/a11y.md",
              '---\npaths:\n  - "web/**/*.html"\n  - "web/**/*.spec.ts"\n---\n# a11y\n## Focus\n## Live region\n')
        write(self.root, ".claude/rules/go/worker.md",
              '---\npaths:\n  - "srv/worker/*_turn.go"\n---\n# worker\n## Turn\n')
        write(self.root, ".claude/rules/common/always.md", "# no paths\n")

    def tearDown(self):
        self.tmp.cleanup()

    def test_star_does_not_cross_directories_but_double_star_does(self):
        got = rulesfor.hits(self.root, ["web/a/b/x.html", "srv/worker/sub/j_turn.go"])
        self.assertIn(".claude/rules/fe/a11y.md", got)
        self.assertNotIn(".claude/rules/go/worker.md", got)

    def test_double_star_slash_matches_zero_directories(self):
        self.assertIn(".claude/rules/fe/a11y.md", rulesfor.hits(self.root, ["web/x.spec.ts"]))

    def test_ts_source_alone_misses_the_html_and_spec_scoped_rule(self):
        # WHY: the gap this script closes — planning reads x.ts, a11y.md only loads on .html/.spec.ts.
        self.assertNotIn(".claude/rules/fe/a11y.md", rulesfor.hits(self.root, ["web/x.ts"]))

    def test_subdirectory_claude_md_listed_root_and_pathless_rules_skipped(self):
        got = rulesfor.hits(self.root, ["web/x.html"])
        self.assertIn("web/CLAUDE.md", got)
        self.assertNotIn("CLAUDE.md", got)
        self.assertNotIn(".claude/rules/common/always.md", got)


class BraceTest(unittest.TestCase):
    """The harness expands `{a,b}`; without it two of the repo's rule files matched nothing at all."""

    def test_each_alternative_matches_with_its_own_wildcards(self):
        rx = rulesfor.glob_re("srv/{chat,internal/*}/**/*.{go,sql}")
        for path in ("srv/chat/a.go", "srv/internal/x/y/b.sql"):
            self.assertTrue(rx.match(path), path)
        for path in ("srv/other/a.go", "srv/chat/a.ts", "srv/chat/a.go.md", "srv/{chat,internal/x}/a.go"):
            self.assertFalse(rx.match(path), path)

    def test_a_brace_without_its_pair_is_an_ordinary_character(self):
        self.assertTrue(rulesfor.glob_re("a/{b.md").match("a/{b.md"))


class AssignTest(unittest.TestCase):
    """--assign: every rule file the change hits is one lane's job, written where that lane reads it."""
    GO, TS = "backend-golang/internal/x/a.go", "angular-workspace/projects/frontend/src/a.ts"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name, "snap")
        self.review = pathlib.Path(self.tmp.name, "slug/review")
        (self.root / ".claude/rules").mkdir(parents=True)
        (self.review / "tasks").mkdir(parents=True)
        self.files(self.GO, self.TS)

    def files(self, *paths):
        write(self.review, "files.txt", "".join(p + "\n" for p in paths))

    def rule(self, rel, glob, kb=1):
        head = f'---\npaths:\n  - "{glob}"\n---\n'
        write(self.root, rel, head + "x" * (kb * 1024 - len(head)))
        return rel

    def lanes(self, *names):
        for n in names:
            write(self.review, f"tasks/{n}.md", f"# 鏡頭：{n}\n- 範圍：全部\n")

    def report(self, lane, *checked):
        write(self.review, f"lane-{lane}.md", "## 已查證無問題\n- 其他\n\n## 規則核對\n"
              + "".join(f"- `{r}`：全部 → 沒問題\n" for r in checked))

    def assign(self, *extra):
        return subprocess.run([sys.executable, str(pathlib.Path(rulesfor.__file__).resolve()), "--assign", str(self.review),
                               "--root", str(self.root), *extra], capture_output=True, text=True, encoding="utf-8")

    def given(self):
        p = self.assign()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        return json.loads((self.review / "rules.json").read_text(encoding="utf-8"))

    def sheet(self, lane):
        return (self.review / f"tasks/{lane}.md").read_text(encoding="utf-8")

    def test_every_rule_is_in_exactly_one_sheet_the_one_rules_json_names(self):
        rules = [self.rule(f".claude/rules/gateway/r{i}.md", "backend-golang/**", kb=i + 1) for i in range(7)]
        write(self.root, "backend-golang/internal/x/CLAUDE.md", "# x\n")
        rules.append("backend-golang/internal/x/CLAUDE.md")
        self.lanes("go", "silent", "spec", "comment")
        given = self.given()
        self.assertEqual(sorted(given), sorted(rules))
        for rule, lane in given.items():
            self.assertEqual([n for n in ("go", "silent", "spec", "comment") if f"`{rule}`" in self.sheet(n)], [lane], rule)

    def test_the_sheet_keeps_what_was_written_by_hand_and_says_where_to_read(self):
        self.rule(".claude/rules/gateway/r.md", "backend-golang/**")
        self.lanes("go")
        self.given()
        text = self.sheet("go")
        self.assertTrue(text.startswith("# 鏡頭：go\n- 範圍：全部\n"), text)
        for said in (f"`{self.root}/`", "Read", "## 規則核對", self.GO):
            self.assertIn(said, text)
        self.assertNotIn(self.TS, text)

    def test_a_rule_goes_to_the_lane_that_reads_that_kind_of_code(self):
        wanted = {self.rule(".claude/rules/frontend/chat.md", "angular-workspace/**"): "typescript",
                  self.rule(".claude/rules/frontend/a11y.md", "angular-workspace/**"): "a11y",
                  # WHY this name: `age-` is inside `image-`, and the age rules are security's.
                  self.rule(".claude/rules/gateway/chat-image-publish.md", "backend-golang/**"): "go-core",
                  self.rule(".claude/rules/gateway/migrations-sqlc.md", "db/**"): "database",
                  self.rule(".claude/rules/frontend/age-gate.md", "angular-workspace/**"): "security",
                  self.rule(".claude/rules/python/fastapi.md", "ai-service/**"): "python"}
        self.files(self.GO, self.TS, "db/queries/x.sql", "ai-service/app/x.py")
        self.lanes("a11y", "comment", "database", "go-core", "python", "security", "typescript")
        self.assertEqual(self.given(), wanted)

    def test_without_the_specialist_the_next_best_kind_of_lane_gets_it(self):
        rule = self.rule(".claude/rules/frontend/age-gate.md", "angular-workspace/**")
        self.lanes("comment", "go", "ts")
        self.assertEqual(self.given(), {rule: "ts"})

    def test_a_full_specialist_passes_the_rest_on(self):
        for i in range(3):
            self.rule(f".claude/rules/gateway/r{i}.md", "backend-golang/**", kb=40)
        self.lanes("go", "comment")
        self.assertEqual(sorted(self.given().values()), ["comment", "go", "go"])

    def test_more_rules_than_all_lanes_have_room_for_are_still_all_given_out_evenly(self):
        for i in range(8):
            self.rule(f".claude/rules/gateway/r{i}.md", "backend-golang/**", kb=40)
        self.lanes("go", "comment")
        self.assertEqual(sorted(self.given().values()), ["comment"] * 4 + ["go"] * 4)

    def test_lanes_that_test_or_measure_or_have_already_reported_get_nothing(self):
        for i in range(6):
            self.rule(f".claude/rules/gateway/r{i}.md", "backend-golang/**", kb=60)
        self.lanes("silent", "test", "tests-go", "pr-test", "prtest", "test-delta", "go-delta", "ui", "uiux", "go")
        self.report("go")
        before = {n: self.sheet(n) for n in ("test", "tests-go", "pr-test", "prtest", "test-delta", "go-delta", "ui", "uiux", "go")}
        self.assertEqual(set(self.given().values()), {"silent"})
        self.assertEqual({n: self.sheet(n) for n in before}, before)

    def test_running_it_again_replaces_the_section(self):
        self.rule(".claude/rules/gateway/r.md", "backend-golang/**")
        self.lanes("go")
        self.given()
        write(self.review, "tasks/go.md", self.sheet("go") + "- 補：手寫在後面的一行\n")
        self.given()
        text = self.sheet("go")
        self.assertEqual(text.count("## 歸你核對的規則"), 1)
        self.assertEqual(text.count("- 補：手寫在後面的一行"), 1)
        (self.root / ".claude/rules/gateway/r.md").unlink()
        self.given()
        self.assertNotIn("規則", self.sheet("go"))

    def test_a_later_lane_gets_only_what_no_report_covers(self):
        done, left = (self.rule(f".claude/rules/gateway/{n}.md", "backend-golang/**") for n in ("done", "left"))
        self.lanes("go")
        self.given()
        self.report("go", done)
        sheet = self.sheet("go")
        self.lanes("rules")
        self.assertEqual(self.given(), {done: "go", left: "rules"})
        self.assertNotIn(done, self.sheet("rules"))
        self.assertEqual(self.sheet("go"), sheet)

    def test_a_lane_whose_run_failed_is_still_to_come_whatever_its_old_report_says(self):
        rule = self.rule(".claude/rules/gateway/r.md", "backend-golang/**")
        self.lanes("go")
        write(self.review, "lane-go.status.json", '{"rc": 1, "ok": false}')
        for label, answered in (("nothing about the rule", ()), ("the rule is fine", (rule,))):
            with self.subTest(label):
                self.report("go", *answered)
                self.assertEqual(self.given(), {rule: "go"})
                self.assertIn(rule, self.sheet("go"))

    def test_nothing_hit_is_recorded_as_nothing_to_do(self):
        self.lanes("go")
        self.assertEqual(self.given(), {})
        self.assertNotIn("規則", self.sheet("go"))

    def test_no_lane_to_give_them_to_is_an_error_that_says_what_to_add(self):
        self.rule(".claude/rules/gateway/r.md", "backend-golang/**")
        self.lanes("test", "ui")
        p = self.assign()
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertIn("tasks/rules.md", p.stderr)
        self.assertFalse((self.review / "rules.json").exists())

    def test_a_review_that_was_not_frozen_is_an_error(self):
        self.lanes("go")
        (self.review / "files.txt").unlink()
        self.assertEqual(self.assign().returncode, 2)

    def test_the_tree_the_lanes_read_has_to_be_named(self):
        self.lanes("go")
        p = subprocess.run([sys.executable, str(pathlib.Path(rulesfor.__file__).resolve()), "--assign", str(self.review)],
                           cwd=self.root, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertIn("--root", p.stderr)

    def test_a_report_that_answers_every_line_of_its_sheet_passes_the_review_gate(self):
        for i in range(3):
            self.rule(f".claude/rules/gateway/r{i}.md", "backend-golang/**")
        self.lanes("go")
        self.given()
        asked = re.findall(r"^- `([^`]+)`（", self.sheet("go"), re.M)
        self.assertEqual(len(asked), 3)
        gate = [sys.executable, str(pathlib.Path(rulesfor.__file__).with_name("reviewcov.py")), str(self.review)]
        self.report("go", *asked[1:])
        p = subprocess.run(gate, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn(asked[0], p.stdout)
        self.report("go", *asked)
        p = subprocess.run(gate, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)


class WrongRootTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        self.script = pathlib.Path(rulesfor.__file__).resolve()

    def cli(self, *args):
        return subprocess.run([sys.executable, str(self.script), "--root", str(self.root), *args],
                              capture_output=True, text=True, encoding="utf-8")

    def test_listing_on_a_root_without_rules_is_an_error_not_an_empty_list(self):
        p = self.cli("a/b.go")
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertEqual(p.stdout, "")


if __name__ == "__main__":
    unittest.main()
