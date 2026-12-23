# -*- coding: utf-8 -*-
"""_gotimes: what earlier Go runs measured is only ever a hint, so a missing, old or broken record is an empty one.

Usage: python3 -m unittest discover -s scripts/tests -p 'test_gotimes.py' -v
"""
import json
import os
import pathlib
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import _gotimes  # noqa: E402

DAY = 86400


class GoTimesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = pathlib.Path(tmp.name)

    def add(self, secs, days_ago=0.0, module="m", mode="all", pkg="./a", name="TestA"):
        with unittest.mock.patch.object(_gotimes.time, "time", return_value=time.time() - days_ago * DAY):
            _gotimes.record(self.dir, module, mode, {pkg: {name: secs}})

    def test_it_gives_the_median_of_the_last_five_runs(self):
        for secs in (900, 1, 2, 30, 4, 5):
            self.add(secs)
        self.assertEqual(_gotimes.load(self.dir, "m", "all"), {"./a": {"TestA": 4}})

    def test_projects_modes_packages_and_tests_do_not_mix(self):
        self.add(1)
        self.add(2, name="TestB")
        self.add(3, pkg="./b")
        self.add(4, mode="one")
        self.add(5, module="other")
        self.assertEqual(_gotimes.load(self.dir, "m", "all"), {"./a": {"TestA": 1, "TestB": 2}, "./b": {"TestA": 3}})
        self.assertEqual(_gotimes.load(self.dir, "m", "one"), {"./a": {"TestA": 4}})

    def test_a_sample_older_than_two_weeks_counts_for_nothing_and_leaves_the_file(self):
        self.add(100, days_ago=15)
        self.add(7, days_ago=13, name="TestB")
        self.assertEqual(_gotimes.load(self.dir, "m", "all"), {"./a": {"TestB": 7}})
        self.add(1, name="TestC")
        self.assertNotIn("TestA", (self.dir / _gotimes.FILE).read_text(encoding="utf-8"))

    def test_an_unreadable_or_foreign_file_is_an_empty_record_and_the_next_run_replaces_it(self):
        one = '{"m all": {"./a": {"TestA": [[%s, %s]]}}}'
        for text in ("{not json", "[]", '{"m all": 3}', one % ('"x"', '"y"'), one % ("9" * 400, 1), one % (int(time.time()), "9" * 400),
                     one % (int(time.time()), "NaN"), one % (int(time.time()), "Infinity"), one % (int(time.time()), -5), "[" * 200000):
            with self.subTest(text[:60]):
                (self.dir / _gotimes.FILE).write_text(text, encoding="utf-8")
                self.assertEqual(_gotimes.load(self.dir, "m", "all"), {})
                self.add(3)
                self.assertEqual(_gotimes.load(self.dir, "m", "all"), {"./a": {"TestA": 3}})

    def test_a_directory_that_cannot_be_used_is_silent(self):
        nope = self.dir / "file"
        nope.write_text("", encoding="utf-8")
        _gotimes.record(nope, "m", "all", {"./a": {"TestA": 1}})
        self.assertEqual(_gotimes.load(nope, "m", "all"), {})

    def test_runs_that_end_together_all_count(self):
        ts = [threading.Thread(target=self.add, args=(i,), kwargs={"name": f"Test{i}"}) for i in range(8)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertEqual(_gotimes.load(self.dir, "m", "all"), {"./a": {f"Test{i}": i for i in range(8)}})
        self.assertEqual(sorted(x for x in os.listdir(self.dir) if "tmp" in x), [])
        json.loads((self.dir / _gotimes.FILE).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
