# -*- coding: utf-8 -*-
"""gocmp: a run that ran less, more, or ended otherwise is never called the same.

Usage: python3 -m unittest discover -s scripts/tests -p 'test_gocmp.py' -v
"""
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "gocmp.py"
A, B = "deepweave/backend-golang/cmd/server", "deepweave/backend-golang/internal/tag"
BASE = {A: ["PASS: TestX", "PASS: TestX/one", "FAIL: TestOld"], B: ["SKIP: TestT"]}


class GoCmpTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = pathlib.Path(tmp.name)

    def run_file(self, name, sections, **summary):
        """sections: [(package, ["PASS: TestX", ...])]; a sliced run has one section per slice."""
        out = self.dir / name
        out.write_text("".join(f"=== package {p} ===\n" + "".join(f"=== RUN   {t[6:]}\n--- {t} (0.0{i}s)\n" for i, t in enumerate(ts))
                               for p, ts in sections), encoding="utf-8")
        s = {"mode": "go", "tree": "/t", "verdict": "RED-KNOWN", "seconds": 9.5, "pass": 2, "fail": 1, "skip": 1,
             "failed": ["TestOld"], "incomplete": [], "no_tests": [], "build": [], "packages": {"./cmd/server": 3},
             "known_red": {"existing": ["TestOld"], "new": []}, "tree_state": "abc", "cmd": "go test -json ./...",
             "shards": None if name == "n.out" else self.slices(3), **summary}
        pathlib.Path(str(out) + ".summary.json").write_text(json.dumps(s), encoding="utf-8")
        return out

    def slices(self, *counts):
        """`shards` of a run that made this many slices of each package."""
        return {"p": 8, "sliced": [{"pkg": f"./p{i}", "slices": [1.0] * n} for i, n in enumerate(counts)]}

    def cmp(self, *outs):
        return subprocess.run([sys.executable, str(SCRIPT), *map(str, outs)], capture_output=True, text=True)

    def test_slices_in_another_order_at_another_speed_are_the_same_run(self):
        base = self.run_file("n.out", list(BASE.items()))
        sliced = self.run_file("s.out", [(B, BASE[B]), (A, BASE[A][2:]), (A, BASE[A][:2])], seconds=3)
        for runs in ((base, sliced), (sliced, base)):
            r = self.cmp(*runs)
            self.assertEqual((r.returncode, r.stdout.splitlines()[-1]), (0, "VERDICT ALL SAME"), r.stdout + r.stderr)
        self.assertIn("./p0 x3", r.stdout)

    def test_the_same_result_proves_nothing_unless_one_run_was_sliced_and_the_other_was_not(self):
        base = self.run_file("n.out", list(BASE.items()))
        for what, shards in (("neither was sliced", None), ("one slice is the plain run", self.slices(1)),
                             ("one of two packages was not split", self.slices(3, 1)), ("nothing was split", self.slices())):
            with self.subTest(what):
                r = self.cmp(base, self.run_file("o.out", list(BASE.items()), shards=shards))
                self.assertEqual(r.returncode, 2, r.stdout)
                self.assertRegex(r.stdout.splitlines()[-1], r"^VERDICT NOTHING PROVED: ")
        both = self.run_file("a.out", list(BASE.items())), self.run_file("b.out", list(BASE.items()))
        self.assertEqual(self.cmp(*both).returncode, 2)

    def test_two_runs_that_were_both_cut_short_prove_nothing(self):
        for verdict in ("INCOMPLETE", "BUILD-FAIL", "NO-TESTS"):
            with self.subTest(verdict):
                runs = [self.run_file(n, list(BASE.items()), verdict=verdict) for n in ("n.out", "o.out")]
                self.assertEqual(self.cmp(*runs).returncode, 2)

    def test_a_difference_is_one_even_when_the_runs_could_not_have_proved_anything(self):
        base = self.run_file("n.out", list(BASE.items()))
        self.assertEqual(self.cmp(base, self.run_file("o.out", [(A, BASE[A])], shards=None)).returncode, 1)

    def test_any_test_that_ran_less_more_or_ended_otherwise_is_named(self):
        base = self.run_file("n.out", list(BASE.items()))
        cases = [("a missing subtest", [(A, ["PASS: TestX", "FAIL: TestOld"]), (B, BASE[B])], f"{A} TestX/one PASS: 1 -> 0"),
                 ("a test run twice", [(A, BASE[A]), (A, ["PASS: TestX"]), (B, BASE[B])], f"{A} TestX PASS: 1 -> 2"),
                 ("another end", [(A, BASE[A]), (B, ["PASS: TestT"])], f"{B} TestT SKIP: 1 -> 0"),
                 ("the same name in another package", [(A, BASE[A] + ["SKIP: TestT"]), (B, [])], f"{B} TestT SKIP: 1 -> 0")]
        for what, sections, line in cases:
            with self.subTest(what):
                r = self.cmp(base, self.run_file("o.out", sections))
                self.assertEqual(r.returncode, 1)
                self.assertIn(line, r.stdout)
                self.assertIn("VERDICT 1 OF 1 DIFFER", r.stdout)

    def test_a_summary_that_disagrees_is_a_difference_even_when_every_test_matches(self):
        base = self.run_file("n.out", list(BASE.items()))
        for key, value in (("verdict", "INCOMPLETE"), ("fail", 2), ("packages", {}), ("incomplete", ["x"]),
                           ("known_red", {"existing": [], "new": ["TestOld"]})):
            with self.subTest(key):
                r = self.cmp(base, self.run_file("o.out", list(BASE.items()), **{key: value}))
                self.assertEqual(r.returncode, 1, r.stdout)
                self.assertIn(f"summary {key}", r.stdout)

    def test_a_result_behind_a_tests_own_text_counts(self):
        base = self.run_file("n.out", [(A, ["PASS: TestX"])])
        other = self.run_file("o.out", [(A, ["PASS: TestX"])])
        other.write_text(f"=== package {A} ===\nno newline--- PASS: TestX (0.00s)\n", encoding="utf-8")
        self.assertEqual(self.cmp(base, other).returncode, 0)

    def test_what_cannot_be_compared_is_exit_2(self):
        base = self.run_file("n.out", list(BASE.items()))
        for what, other in (("no such file", self.dir / "nope.out"), ("another tree", self.run_file("t.out", list(BASE.items()), tree="/u")),
                            ("not Go", self.run_file("f.out", list(BASE.items()), mode="fe")),
                            ("edited in between", self.run_file("w.out", list(BASE.items()), tree_state="abd")),
                            ("nobody knows whether it was edited", self.run_file("u.out", list(BASE.items()), tree_state=None)),
                            ("another command", self.run_file("c.out", list(BASE.items()), cmd="go test -json -race ./..."))):
            with self.subTest(what):
                r = self.cmp(base, other)
                self.assertEqual((r.returncode, r.stdout), (2, ""))
        seeded = self.run_file("s.out", list(BASE.items()), cmd="go test -json -shuffle 11 ./...")
        self.assertEqual(self.cmp(base, seeded).returncode, 0, "a seed changes the order, not what runs")
        self.assertEqual(self.cmp(self.run_file("e.out", []), base).returncode, 2)


if __name__ == "__main__":
    unittest.main()
