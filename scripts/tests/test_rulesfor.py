# -*- coding: utf-8 -*-
"""rulesfor: which rule files a set of paths loads (mkbrief's 會自動載入的規則).

Usage: python3 -m unittest discover -s scripts/tests -p 'test_rulesfor.py' -v
"""
import pathlib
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
