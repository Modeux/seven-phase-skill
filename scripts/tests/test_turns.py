# -*- coding: utf-8 -*-
"""turns.py: which Bash commands count as reads for batch%.

Usage: python3 -m unittest discover -s scripts/tests -p 'test_turns.py' -v
"""
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import turns  # noqa: E402


def bash(cmd):
    return turns.tool_label({"name": "Bash", "input": {"command": cmd}})


class ToolLabelTest(unittest.TestCase):
    def test_reads_count(self):
        for cmd in ("sed -n 1,40p a.py", "cat x | head -5", "grep -n foo a.go 2>/dev/null", "git log --oneline -3",
                    "cd /r && git diff --stat", "find . -name '*.ts' | wc -l", "ls -la 2>&1 | tail -3",
                    "graphify query \"x\" --context call"):
            with self.subTest(cmd):
                self.assertEqual(bash(cmd), "Bash:ro")

    def test_anything_that_writes_or_runs_is_not_a_read(self):
        for cmd in ("cat a > b", "grep x a | tee out", "sed -i '' s/a/b/ f", "find . -name x -delete",
                    "find . -exec rm {} \\;", "python3 gate.py fe", "ls && rm x", "git commit -m x", "npx ng test"):
            with self.subTest(cmd):
                self.assertEqual(bash(cmd), "Bash")

    def test_other_tools_keep_their_name(self):
        self.assertEqual(turns.tool_label({"name": "Read"}), "Read")
        self.assertIn("Bash:ro", turns.READ_ONLY)


if __name__ == "__main__":
    unittest.main()
