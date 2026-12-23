# -*- coding: utf-8 -*-
"""mutate: manifest parsing, verdict mapping, overlay vs in-tree, and the restore guarantee under real kills.

Usage: python3 -m unittest discover -s scripts/tests -p 'test_mutate.py' -v
"""
import argparse
import hashlib
import json
import os
import pathlib
import shutil
import signal
import stat
import subprocess
import sys
import textwrap
import threading
import types
import time
import unittest
import unittest.mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from _gate_fakes import GATE, MUTATE, FIXTURES, Harness, go_replay, text_replay  # noqa: E402

FE_REL = "angular-workspace/projects/frontend/src/app/x.ts"
GO_REL = "backend-golang/internal/logger/x.go"
SQL_REL = "backend-golang/internal/logger/q.sql"
PY_REL = "ai-service/app/x.py"
FE_TEST = "fe --project frontend --include projects/frontend/src/app/site-content.spec.ts"
GO_TEST = "go --pkg ./internal/logger"
GO_RED_ALONE = "^TestZZFail$|^TestZZSub$"  # the go_red replay's failures, as the rerun of the killers alone names them
# the go_red replay with the same tests passing: go_green has none of them, and gate.py calls a --run that matched none NO-TESTS
GO_ZZ_GREEN = {"file": None, "rc": 0, "text": (FIXTURES / "go_red.jsonl").read_text(encoding="utf-8")
               .replace('"Action":"fail"', '"Action":"pass"').replace("--- FAIL", "--- PASS")}


def sha(p):
    return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()


def alive(pid):
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def wait_until(cond, seconds=15):
    deadline = time.time() + seconds
    while time.time() < deadline:
        if cond():
            return True
        time.sleep(0.05)
    return False


class MutateHarness(Harness):
    def setUp(self):
        super().setUp()
        self.main = self.tmp / "main"
        self.main.mkdir()
        self.make_layout(self.main)
        (self.main / FE_REL).write_text("const v = 'ORIGINAL';\nconst w = 'twin';\nconst u = 'twin';\n", encoding="utf-8")
        (self.main / GO_REL).write_text("package logger\n\nconst V = \"ORIGINAL\"\n", encoding="utf-8")
        (self.main / SQL_REL).write_text("select 'ORIGINAL';\n", encoding="utf-8")
        (self.main / PY_REL).write_text("V = 'ORIGINAL'\n", encoding="utf-8")
        (self.main / ".gitignore").write_text("node_modules/\ntmp/\n", encoding="utf-8")
        # WHY: a kill only the whole run made is repeated with just its killers, so the files that the replayed
        # failures name have to exist.
        (self.main / "backend-golang/go.mod").write_text("module deepweave/backend-golang\n\ngo 1.23\n", encoding="utf-8")
        (self.main / "ai-service/tests/test_zz_probe.py").write_text("# test\n", encoding="utf-8")
        (self.main / "angular-workspace/projects/frontend/src/app/zz-probe-fe_red.spec.ts").write_text("// spec\n", encoding="utf-8")
        self.git(self.main, "init", "-q", "-b", "main")
        self.git(self.main, "add", "-A")
        self.git(self.main, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "init")
        self.wt = self.tmp / "wt"
        self.git(self.main, "worktree", "add", "-q", "--detach", str(self.wt))
        self.make_layout(self.wt)
        self.fe_file = self.wt / FE_REL
        self.go_file = self.wt / GO_REL
        self.orig_fe = sha(self.fe_file)
        self.orig_go = sha(self.go_file)
        self.out = self.fresh_out()
        self.fake_fe_on("MUTANT", "fe_red")
        self.fake(go={"when": [{"path": str(self.go_file), "contains": "MUTANT", "use": go_replay("go_red")}], **go_replay("go_green")})

    def fake(self, **tools):
        """Harness.fake, where a fake go also answers the rerun of go_red's killers alone: green, or its `when` replay."""
        go = tools.get("go")
        if go and not any(GO_RED_ALONE in r["has"] for r in go.get("argv", [])):
            plain = {k: v for k, v in go.items() if k != "argv"}
            tools["go"] = {**go, "argv": [{"has": ["-run", GO_RED_ALONE], "use": {**plain, **GO_ZZ_GREEN}}, *go.get("argv", [])]}
        super().fake(**tools)

    def git(self, cwd, *args):
        return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout

    def fake_fe_on(self, needle, fixture, tree=None, **extra):
        path = str((tree or self.wt) / FE_REL)
        self.fake(npx={"when": [{"path": path, "contains": needle, "use": {**text_replay(fixture), **extra}}], **text_replay("fe_green")})

    def manifest(self, body):
        p = self.fresh_out("m.txt")
        p.write_text(textwrap.dedent(body), encoding="utf-8")
        return p

    def fe_block(self, name="M-a", old="'ORIGINAL'", new="'MUTANT'", path=FE_REL, test=FE_TEST):
        return f"=== {name} flips the value\ntest: {test}\nfile: {path}\n<<<<<<< old\n{old}\n=======\n{new}\n>>>>>>> new\n"

    def go_block(self, name="G-a", old='"ORIGINAL"', new='"MUTANT"', path=GO_REL, test=GO_TEST):
        return f"=== {name} flips the go value\ntest: {test}\nfile: {path}\n<<<<<<< old\n{old}\n=======\n{new}\n>>>>>>> new\n"

    def mutate(self, manifest, *args, tree=None, out=None, timeout=60):
        r = self.run_tool(MUTATE, "--tree", tree or self.wt, "--manifest", manifest, "--out", out or self.out, *args, timeout=timeout)
        return r

    def spawn(self, manifest, *args, out=None):
        p = subprocess.Popen([sys.executable, str(MUTATE), "--tree", str(self.wt), "--manifest", str(manifest), "--out", str(out or self.out), *args],
                             env=self.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.addCleanup(p.stdout.close)
        self.addCleanup(lambda: p.poll() is None and p.kill())
        return p

    def kill_fake_children(self):
        for c in self.calls():
            if alive(c["pid"]):
                os.kill(c["pid"], signal.SIGKILL)

    def assert_clean_tree(self):
        self.assertEqual(self.git(self.wt, "status", "--porcelain"), "")


class ManifestTest(MutateHarness):
    def test_text_blocks_defaults_and_multifile(self):
        import mutate
        p = self.manifest(f"""\
            # comment
            test: {FE_TEST}

            === M-a first one
            file: a.ts
            <<<<<<< old
            line one
            line two
            =======
            new one
            >>>>>>> new
            file: b.ts
            <<<<<<< old
            x
            =======
            >>>>>>> new

            === M-b second
            test: {GO_TEST}
            file: c.go
            <<<<<<< old
            y
            =======
            z
            >>>>>>> new
            """)
        ms = mutate.load_manifest(p)
        self.assertEqual([m.name for m in ms], ["M-a", "M-b"])
        self.assertEqual(ms[0].desc, "first one")
        self.assertEqual(ms[0].test[0], "fe")
        self.assertEqual(ms[1].test, GO_TEST.split())
        self.assertEqual([(h.path, h.old, h.new) for h in ms[0].hunks],
                         [("a.ts", "line one\nline two", "new one"), ("b.ts", "x", "")])

    def test_json_form(self):
        import mutate
        p = self.fresh_out("m.json")
        p.write_text(json.dumps({"test": FE_TEST, "mutations": [
            {"name": "J-a", "desc": "d", "files": [{"path": "a.ts", "old": "=======\n", "new": "x"}]},
            {"name": "J-b", "test": GO_TEST.split(), "files": [{"path": "b.go", "old": "o", "new": "n"}]}]}), encoding="utf-8")
        ms = mutate.load_manifest(p)
        self.assertEqual(ms[0].hunks[0].old, "=======\n")
        self.assertEqual(ms[1].test, GO_TEST.split())

    def test_malformed_manifests_are_tool_errors_and_touch_nothing(self):
        bad = {
            "empty": "# nothing\n",
            "no test": "=== M-a d\nfile: a.ts\n<<<<<<< old\nx\n=======\ny\n>>>>>>> new\n",
            "no file": f"=== M-a d\ntest: {FE_TEST}\n",
            "unterminated": f"=== M-a d\ntest: {FE_TEST}\nfile: a.ts\n<<<<<<< old\nx\n",
            "no separator": f"=== M-a d\ntest: {FE_TEST}\nfile: a.ts\n<<<<<<< old\nx\n>>>>>>> new\n",
            "stray text": f"hello\n=== M-a d\ntest: {FE_TEST}\nfile: a.ts\n<<<<<<< old\nx\n=======\ny\n>>>>>>> new\n",
            "dup names": self.fe_block() + self.fe_block(),
            "ambiguous separator": f"=== M-a d\ntest: {FE_TEST}\nfile: a.ts\n<<<<<<< old\nx\n=======\ny\n=======\nz\n>>>>>>> new\n",
            "test mode not mutable": self.fe_block(test="fe-build --project frontend"),
            "go build not mutable": self.go_block(test="go --pkg ./internal/logger --build"),
            "test overrides tree": self.fe_block(test=f"fe --tree /x --project frontend"),
            "test overrides out": self.fe_block(test=f"{FE_TEST} --out /x"),
            "test overrides expect": self.fe_block(test=f"{FE_TEST} --expect red"),
            "bad gate args": self.fe_block(test="fe --project nosuch"),
            "file outside tree": self.fe_block(path="../main/" + FE_REL),
        }
        for label, body in bad.items():
            with self.subTest(label):
                p = self.fresh_out("m.txt")
                p.write_text(body, encoding="utf-8")
                r = self.mutate(p)
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertEqual(sha(self.fe_file), self.orig_fe)
        self.assertEqual(self.calls(), [])

    def test_missing_manifest_and_tree_are_tool_errors(self):
        self.assertEqual(self.mutate(self.tmp / "nope.txt").returncode, 2)
        m = self.manifest(self.fe_block())
        self.assertEqual(self.mutate(m, tree=self.tmp / "nope").returncode, 2)


class VerdictMappingTest(MutateHarness):
    def test_red_is_killed_and_names_the_killer(self):
        r = self.mutate(self.manifest(self.fe_block()))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        first = r.stdout.splitlines()[0]
        self.assertIn("KILLED=1", first)
        self.assertIn("SURVIVED=0", first)
        self.assertIn("INVALID=0", first)
        self.assertIn(f"out={self.out}", first)
        self.assertRegex(r.stdout, r"M-a\s+\|?\s*KILLED")
        self.assertIn("fails one", r.stdout)
        self.assertEqual(sha(self.fe_file), self.orig_fe)
        self.assert_clean_tree()

    def test_green_is_survived(self):
        r = self.mutate(self.manifest(self.fe_block(old="'twin';\nconst u", new="'twin2';\nconst u")))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("SURVIVED=1", r.stdout.splitlines()[0])
        self.assertEqual(sha(self.fe_file), self.orig_fe)

    def test_non_red_outcomes_are_invalid_never_killed(self):
        for fixture in ("fe_compile_error", "fe_no_tests", "fe_all_skip", "fe_unhandled", "fe_collect_error"):
            with self.subTest(fixture):
                self.fake_fe_on("MUTANT", fixture)
                out = self.fresh_out()
                r = self.mutate(self.manifest(self.fe_block()), out=out)
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertIn("INVALID=1", r.stdout.splitlines()[0])
                self.assertIn("KILLED=0", r.stdout.splitlines()[0])
                self.assertEqual(sha(self.fe_file), self.orig_fe)

    def test_killed_child_is_invalid_and_the_file_is_restored(self):
        self.fake_fe_on("MUTANT", "fe_green", sleep=30)
        p = self.spawn(self.manifest(self.fe_block()))
        self.assertTrue(wait_until(lambda: "MUTANT" in self.fe_file.read_text(encoding="utf-8")))
        self.assertTrue(wait_until(lambda: len(self.calls("npx")) >= 2))
        os.kill(self.calls("npx")[-1]["pid"], signal.SIGKILL)
        out, _ = p.communicate(timeout=30)
        self.assertEqual(p.returncode, 2, out)
        self.assertIn("INVALID=1", out.splitlines()[0])
        self.assertEqual(sha(self.fe_file), self.orig_fe)

    def test_only_known_reds_under_mutation_is_survived(self):
        k = self.fresh_out("k.txt")
        k.write_text("projects/frontend/src/app/zz-probe-fe_red.spec.ts > zz probe > fails one\n"
                     "projects/frontend/src/app/zz-probe-fe_red.spec.ts > zz probe > nested > fails two\n", encoding="utf-8")
        r = self.mutate(self.manifest(self.fe_block(test=f"{FE_TEST} --known-red {k}")))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("SURVIVED=1", r.stdout.splitlines()[0])

    def test_baseline_red_makes_a_kill_meaningless(self):
        self.fake(npx=text_replay("fe_red"))
        r = self.mutate(self.manifest(self.fe_block()))
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("INVALID=1", r.stdout.splitlines()[0])
        self.assertIn("baseline", r.stdout.lower())
        self.assertEqual(len(self.calls("npx")), 1)

    def test_baseline_can_be_skipped_explicitly(self):
        self.fake(npx=text_replay("fe_red"))
        r = self.mutate(self.manifest(self.fe_block()), "--no-baseline")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(len(self.calls("npx")), 1)

    def test_baseline_runs_once_per_distinct_test(self):
        body = self.fe_block("M-a") + self.fe_block("M-b", old="const w", new="const MUTANT")
        r = self.mutate(self.manifest(body))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(len(self.calls("npx")), 3)

    def test_exit_code_precedence_invalid_over_survived(self):
        body = (self.fe_block("M-a") + self.fe_block("M-b", old="const w", new="const w2")
                + self.fe_block("M-c", old="not in file", new="x"))
        r = self.mutate(self.manifest(body))
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("KILLED=1 SURVIVED=1 INVALID=1", r.stdout.splitlines()[0])


class OldTextRuleTest(MutateHarness):
    def test_zero_or_many_matches_are_invalid_and_do_not_touch_the_file(self):
        for old in ("no such text", "'twin'"):
            with self.subTest(old):
                out = self.fresh_out()
                r = self.mutate(self.manifest(self.fe_block(old=old)), out=out)
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertIn("INVALID=1", r.stdout.splitlines()[0])
                self.assertEqual(sha(self.fe_file), self.orig_fe)
        self.assertLessEqual(len(self.calls("npx")), 0)

    def test_missing_file_and_noop_mutation_are_invalid(self):
        self.assertEqual(self.mutate(self.manifest(self.fe_block(path="angular-workspace/nope.ts"))).returncode, 2)
        self.assertEqual(self.mutate(self.manifest(self.fe_block(old="'ORIGINAL'", new="'ORIGINAL'")), out=self.fresh_out()).returncode, 2)

    def test_one_bad_file_in_a_multifile_mutation_touches_neither(self):
        body = self.fe_block() + f"file: {SQL_REL}\n<<<<<<< old\nnot there\n=======\nx\n>>>>>>> new\n"
        sql = self.wt / SQL_REL
        before = sha(sql)
        r = self.mutate(self.manifest(body))
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertEqual(sha(self.fe_file), self.orig_fe)
        self.assertEqual(sha(sql), before)
        self.assertEqual(self.calls("npx"), [])

    def test_multi_file_mutation_applies_both_and_restores_both(self):
        sql = self.wt / SQL_REL
        before = sha(sql)
        self.fake(npx={"when": [{"path": str(sql), "contains": "SECOND", "use": {"when": [], **text_replay("fe_red")}}], **text_replay("fe_green")})
        body = self.fe_block() + f"file: {SQL_REL}\n<<<<<<< old\n'ORIGINAL'\n=======\n'SECOND'\n>>>>>>> new\n"
        r = self.mutate(self.manifest(body))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(sha(self.fe_file), self.orig_fe)
        self.assertEqual(sha(sql), before)

    def test_absolute_path_inside_the_tree_is_accepted(self):
        r = self.mutate(self.manifest(self.fe_block(path=str(self.fe_file))))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_mode_and_non_utf8_bytes_survive_restore(self):
        raw = b"const v = 'ORIGINAL'; // \xff\xfe latin\n"
        self.fe_file.write_bytes(raw)
        self.fe_file.chmod(0o755)
        r = self.mutate(self.manifest(self.fe_block()))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.fe_file.read_bytes(), raw)
        self.assertTrue(stat.S_IMODE(self.fe_file.stat().st_mode) & stat.S_IXUSR)


class OverlayTest(MutateHarness):
    def test_go_mutation_uses_overlay_and_never_writes_the_tree(self):
        mtime = self.go_file.stat().st_mtime_ns
        r = self.mutate(self.manifest(self.go_block()))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.go_file.stat().st_mtime_ns, mtime)
        self.assert_clean_tree()
        argv = self.calls("go")[-1]["argv"]
        replace = json.load(open(argv[argv.index("-overlay") + 1], encoding="utf-8"))["Replace"]
        self.assertEqual(list(replace), [str(self.go_file)])
        self.assertIn("MUTANT", pathlib.Path(replace[str(self.go_file)]).read_text(encoding="utf-8"))
        self.assertFalse(pathlib.Path(str(self.out) + ".journal").exists())

    def test_overlay_survived(self):
        r = self.mutate(self.manifest(self.go_block(old="package logger", new="package logger // x")))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)

    def write_guard(self, rel="backend-golang/internal/logger/guard_test.go", body='parser.ParseFile(fset, "x.go", nil, 0)'):
        p = self.wt / rel
        p.write_text(f"package logger\n\nfunc g() {{ {body} }}\n", encoding="utf-8")
        return rel

    def test_overlay_warns_when_a_test_in_the_package_reads_go_source_from_disk(self):
        rel = self.write_guard()
        r = self.mutate(self.manifest(self.go_block() + self.go_block(name="G-b", old="package logger", new="package logger // x")))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        lines = r.stdout.splitlines()
        self.assertTrue(lines[0].startswith("MUTATE KILLED=1 SURVIVED=1 INVALID=0 exit=1"), r.stdout)
        warns = [x for x in lines if x.startswith("WARN overlay-blind")]
        self.assertEqual(len(warns), 1, r.stdout)
        self.assertIn(rel, warns[0])
        self.assertIn("Mutations: G-a, G-b", warns[0])
        self.assertFalse(any("WARN" in x for x in lines if x.startswith(("G-a |", "G-b |"))), r.stdout)
        self.assertEqual(pathlib.Path(self.out).read_text(encoding="utf-8").count("\nwarn: overlay-blind"), 2)
        summary = json.load(open(str(self.out) + ".summary.json", encoding="utf-8"))
        self.assertTrue(all(rel in m["warn"] for m in summary["mutations"]), summary)

    def test_overlay_warning_follows_the_gated_package_not_only_the_mutated_file(self):
        rel = self.write_guard(body='packages.Load(cfg, "./...")')
        other = "backend-golang/internal/tag/t.go"
        (self.wt / other).write_text("package tag\n\nconst V = \"ORIGINAL\"\n", encoding="utf-8")
        self.fake(go={"when": [{"path": str(self.wt / other), "contains": "MUTANT", "use": go_replay("go_red")}], **go_replay("go_green")})
        r = self.mutate(self.manifest(self.go_block(path=other)))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(rel, r.stdout)

    def test_no_overlay_warning_for_testdata_readers_or_in_tree_mutations(self):
        self.write_guard(body='os.ReadFile("testdata/a.golden")')
        r = self.mutate(self.manifest(self.go_block()))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("WARN", r.stdout)
        self.write_guard(body='parser.ParseFile(fset, "another.go", nil, 0)')
        r = self.mutate(self.manifest(self.go_block()), out=self.fresh_out())
        self.assertNotIn("WARN", r.stdout, "a guard that parses a different file saw nothing it should have")
        self.assertEqual(json.load(open(str(self.out) + ".summary.json", encoding="utf-8"))["mutations"][0]["warn"], "")
        self.write_guard(body='os.ReadFile("x.go")')
        sql = self.wt / SQL_REL
        self.fake(go={"when": [{"path": str(sql), "contains": "MUTANT", "use": go_replay("go_red")}], **go_replay("go_green")})
        r = self.mutate(self.manifest(self.go_block(path=SQL_REL, old="'ORIGINAL'", new="'MUTANT'")), out=self.fresh_out())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("WARN", r.stdout)
        r = self.mutate(self.manifest(self.go_block()), out=self.fresh_out())
        self.assertIn("WARN overlay-blind", r.stdout)

    def test_overlay_works_on_the_main_checkout(self):
        self.fake(go={"when": [{"path": str(self.main / GO_REL), "contains": "MUTANT", "use": go_replay("go_red")}], **go_replay("go_green")})
        r = self.mutate(self.manifest(self.go_block()), tree=self.main)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_test_line_overlay_is_merged(self):
        probe = self.fresh_out("probe.go.src")
        probe.write_text("package logger\n", encoding="utf-8")
        ov = self.fresh_out("o.json")
        key = str(self.wt / "backend-golang/internal/logger/zz_test.go")
        ov.write_text(json.dumps({"Replace": {key: str(probe)}}), encoding="utf-8")
        r = self.mutate(self.manifest(self.go_block(test=f"{GO_TEST} --overlay {ov}")))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        argv = self.calls("go")[-1]["argv"]
        replace = json.load(open(argv[argv.index("-overlay") + 1], encoding="utf-8"))["Replace"]
        self.assertEqual(sorted(replace), sorted([key, str(self.go_file)]))

    def test_test_line_overlay_conflict_is_invalid(self):
        ov = self.fresh_out("o.json")
        ov.write_text(json.dumps({"Replace": {str(self.go_file): "/x"}}), encoding="utf-8")
        r = self.mutate(self.manifest(self.go_block(test=f"{GO_TEST} --overlay {ov}")))
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)

    def test_non_go_file_with_go_test_goes_in_tree(self):
        sql = self.wt / SQL_REL
        before = sha(sql)
        self.fake(go={"when": [{"path": str(sql), "contains": "MUTANT", "use": go_replay("go_red")}], **go_replay("go_green")})
        r = self.mutate(self.manifest(self.go_block(path=SQL_REL, old="'ORIGINAL'", new="'MUTANT'")))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("-overlay", self.calls("go")[-1]["argv"])
        self.assertEqual(sha(sql), before)

    def test_go_file_edited_during_the_run_is_invalid(self):
        self.fake(go={"when": [{"path": str(self.go_file), "contains": "MUTANT", "use": {**go_replay("go_red"), "sleep": 3}}], **go_replay("go_green")})
        p = self.spawn(self.manifest(self.go_block()))
        self.assertTrue(wait_until(lambda: len(self.calls("go")) >= 2))
        self.go_file.write_text("package logger\n\nconst V = \"HUMAN EDIT\"\n", encoding="utf-8")
        out, _ = p.communicate(timeout=30)
        self.assertEqual(p.returncode, 2, out)
        self.assertIn("INVALID=1", out.splitlines()[0])
        self.assertIn("HUMAN EDIT", self.go_file.read_text(encoding="utf-8"))


@unittest.skipUnless(shutil.which("go"), "real go toolchain required")
class RealGoOverlayTest(MutateHarness):
    """INVARIANT coverage that a fake cannot give: the overlay keys must be what the real go tool resolves."""

    def setUp(self):
        super().setUp()
        self.env["PATH"] = os.environ["PATH"]
        be = self.wt / "backend-golang"
        (be / "go.mod").write_text("module m\n\ngo 1.23\n", encoding="utf-8")
        (be / "internal/logger/x_test.go").write_text(
            'package logger\n\nimport "testing"\n\nfunc TestV(t *testing.T) {\n\tif V != "ORIGINAL" {\n\t\tt.Fatalf("V=%s", V)\n\t}\n}\n', encoding="utf-8")
        self.git(self.wt, "add", "-A")
        self.git(self.wt, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "gomod")

    def test_killed_and_survived_without_touching_the_tree(self):
        body = (self.go_block("G-kill") + self.go_block("G-live", old="package logger", new="package logger // live")
                + self.go_block("G-nocompile", old='"ORIGINAL"', new='ORIGINAL'))
        r = self.mutate(self.manifest(body), timeout=180)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("KILLED=1 SURVIVED=1 INVALID=1", r.stdout.splitlines()[0])
        self.assertRegex(r.stdout, r"G-kill\s+\|?\s*KILLED")
        self.assertRegex(r.stdout, r"G-live\s+\|?\s*SURVIVED")
        self.assertRegex(r.stdout, r"G-nocompile\s+\|?\s*INVALID[^\n]*undefined: ORIGINAL")
        self.assert_clean_tree()

    def test_overlay_applies_when_the_tree_is_reached_through_a_symlink(self):
        link = self.tmp / "link-to-wt"
        link.symlink_to(self.wt)
        r = self.mutate(self.manifest(self.go_block()), tree=link, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_run_gate_green_red_timeout_on_a_real_module(self):
        self.assertEqual(self.gate("go", "--tree", self.wt, "--pkg", "./internal/logger", timeout=120).returncode, 0)
        r = self.gate("go", "--tree", self.wt, "--pkg", "./internal/logger", "--run", "NoSuch", timeout=120)
        self.assertEqual(r.returncode, 3, r.stdout)


class MainCheckoutTest(MutateHarness):
    def test_in_tree_mutation_on_main_is_refused_without_flag(self):
        self.fake_fe_on("MUTANT", "fe_red", tree=self.main)
        r = self.mutate(self.manifest(self.fe_block()), tree=self.main)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("--allow-main", r.stdout + r.stderr)
        self.assertEqual(self.calls(), [])

    def test_allow_main_runs_and_restores(self):
        self.fake_fe_on("MUTANT", "fe_red", tree=self.main)
        before = sha(self.main / FE_REL)
        r = self.mutate(self.manifest(self.fe_block()), "--allow-main", tree=self.main)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(sha(self.main / FE_REL), before)

    def test_not_a_git_toplevel_is_a_tool_error(self):
        r = self.mutate(self.manifest(self.fe_block()), tree=self.tree)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        r = self.mutate(self.manifest(self.fe_block()), tree=self.wt / "backend-golang")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)


class RestoreGuaranteeTest(MutateHarness):
    def sleeping_fe(self):
        self.fake_fe_on("MUTANT", "fe_green", sleep=60)

    def mutated(self):
        return "MUTANT" in self.fe_file.read_text(encoding="utf-8")

    def start_and_wait_mutated(self, *args, out=None):
        self.sleeping_fe()
        started = len(self.calls("npx"))
        p = self.spawn(self.manifest(self.fe_block()), *args, out=out)
        self.assertTrue(wait_until(self.mutated), "never mutated")
        # WHY: baseline plus the mutated run; killing before the child logs itself would orphan it past cleanup.
        self.assertTrue(wait_until(lambda: len(self.calls("npx")) >= started + 2), "test child never started")
        self.addCleanup(self.kill_fake_children)
        return p

    def test_journal_holds_the_original_before_the_tree_changes(self):
        p = self.start_and_wait_mutated()
        journal = pathlib.Path(str(self.out) + ".journal")
        data = json.loads((journal / "journal.json").read_text(encoding="utf-8"))
        entry = data["entries"][0]
        self.assertEqual(entry["path"], FE_REL)
        self.assertEqual(entry["sha_orig"], self.orig_fe)
        self.assertEqual(sha(journal / entry["backup"]), self.orig_fe)
        p.send_signal(signal.SIGTERM)
        p.communicate(timeout=30)

    def test_sigterm_and_sigint_restore_and_clear_the_journal(self):
        for sig in (signal.SIGTERM, signal.SIGINT):
            with self.subTest(sig=sig):
                out = self.fresh_out()
                p = self.start_and_wait_mutated(out=out)
                self.assertTrue(wait_until(lambda: self.calls("npx") and alive(self.calls("npx")[-1]["pid"])))
                time.sleep(0.3)
                child = self.calls("npx")[-1]["pid"]
                p.send_signal(sig)
                text, _ = p.communicate(timeout=30)
                self.assertEqual(p.returncode, 2, text)
                self.assertEqual(sha(self.fe_file), self.orig_fe)
                self.assertFalse(pathlib.Path(str(out) + ".journal").exists())
                self.assertTrue(wait_until(lambda: not alive(child)), "test child survived")
                self.assert_clean_tree()
                # INVARIANT: a clean interrupt leaves nothing to recover, so the next run may start.
                self.fake_fe_on("MUTANT", "fe_red")
                self.assertEqual(self.mutate(self.manifest(self.fe_block()), out=self.fresh_out()).returncode, 0)

    def test_sigkill_leaves_a_journal_that_blocks_new_runs_until_recover(self):
        p = self.start_and_wait_mutated()
        p.kill()
        p.communicate(timeout=30)
        self.kill_fake_children()
        self.assertTrue(self.mutated())
        self.fake_fe_on("MUTANT", "fe_red")
        before_calls = len(self.calls())

        for label, r in (("same out", self.mutate(self.manifest(self.fe_block()))),
                         ("different out", self.mutate(self.manifest(self.fe_block()), out=self.fresh_out())),
                         ("overlay only", self.mutate(self.manifest(self.go_block()), out=self.fresh_out()))):
            with self.subTest(label):
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertIn("--recover", r.stdout + r.stderr)
        self.assertEqual(len(self.calls()), before_calls)
        self.assertTrue(self.mutated())

        r = self.run_tool(MUTATE, "--tree", self.wt, "--recover")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(sha(self.fe_file), self.orig_fe)
        self.assert_clean_tree()
        self.assertFalse(pathlib.Path(str(self.out) + ".journal").exists())
        self.assertEqual(self.mutate(self.manifest(self.fe_block()), out=self.fresh_out()).returncode, 0)

    def test_recover_removes_a_temp_file_stranded_by_a_kill_mid_write(self):
        p = self.start_and_wait_mutated()
        p.kill()
        p.communicate(timeout=30)
        self.kill_fake_children()
        stray = self.fe_file.parent / ".mutate-tmp-abc123"
        stray.write_text("half a write", encoding="utf-8")
        r = self.run_tool(MUTATE, "--tree", self.wt, "--recover")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse(stray.exists())
        self.assert_clean_tree()

    def test_earlier_summary_at_the_same_out_does_not_outlive_a_kill(self):
        self.mutate(self.manifest(self.fe_block()))
        summary = pathlib.Path(str(self.out) + ".summary.json")
        self.assertTrue(summary.exists())
        p = self.start_and_wait_mutated()
        self.assertFalse(summary.exists())
        p.send_signal(signal.SIGTERM)
        p.communicate(timeout=30)

    def test_recover_with_nothing_to_do_is_an_error(self):
        r = self.run_tool(MUTATE, "--tree", self.wt, "--recover")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)

    def test_recover_when_kill_landed_after_restore_is_a_noop_success(self):
        p = self.start_and_wait_mutated()
        p.kill()
        p.communicate(timeout=30)
        self.kill_fake_children()
        self.fe_file.write_bytes(subprocess.run(["git", "-C", str(self.wt), "show", f"HEAD:{FE_REL}"], capture_output=True, check=True).stdout)
        r = self.run_tool(MUTATE, "--tree", self.wt, "--recover")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(sha(self.fe_file), self.orig_fe)

    def test_someone_else_edit_is_not_clobbered(self):
        p = self.start_and_wait_mutated()
        p.kill()
        p.communicate(timeout=30)
        self.kill_fake_children()
        self.fe_file.write_text("human edit\n", encoding="utf-8")
        r = self.run_tool(MUTATE, "--tree", self.wt, "--recover")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertEqual(self.fe_file.read_text(encoding="utf-8"), "human edit\n")
        self.assertIn("--force", r.stdout + r.stderr)
        r = self.run_tool(MUTATE, "--tree", self.wt, "--recover", "--force")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(sha(self.fe_file), self.orig_fe)

    def test_edit_during_a_live_run_stops_and_keeps_the_journal(self):
        self.fake_fe_on("MUTANT", "fe_green", sleep=3)
        p = self.spawn(self.manifest(self.fe_block() + self.fe_block("M-b", old="const w", new="const w2")))
        self.assertTrue(wait_until(self.mutated))
        self.fe_file.write_text("human edit\n", encoding="utf-8")
        out, _ = p.communicate(timeout=30)
        self.assertEqual(p.returncode, 2, out)
        self.assertEqual(self.fe_file.read_text(encoding="utf-8"), "human edit\n")
        self.assertTrue(pathlib.Path(str(self.out) + ".journal").exists())
        self.assertIn("--recover", out)

    def test_every_other_run_is_refused_while_a_mutation_is_live(self):
        p = self.start_and_wait_mutated()
        r = self.mutate(self.manifest(self.fe_block()), out=self.fresh_out())
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        # WHY: an overlay run reads the rest of the tree, which right now contains someone's mutant.
        r = self.mutate(self.manifest(self.go_block()), out=self.fresh_out())
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        r = self.run_tool(MUTATE, "--tree", self.wt, "--recover")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertTrue(self.mutated(), "a live run's mutation was restored underneath it")
        p.send_signal(signal.SIGTERM)
        p.communicate(timeout=30)
        self.assertEqual(sha(self.fe_file), self.orig_fe)

    def test_interrupt_stops_remaining_mutations(self):
        self.sleeping_fe()
        body = self.fe_block("M-a") + self.fe_block("M-b", old="const w", new="const MUTANT")
        p = self.spawn(self.manifest(body))
        self.assertTrue(wait_until(self.mutated))
        time.sleep(0.3)
        p.send_signal(signal.SIGTERM)
        p.communicate(timeout=30)
        self.addCleanup(self.kill_fake_children)
        self.assertEqual(sha(self.fe_file), self.orig_fe)
        self.assertLessEqual(len(self.calls("npx")), 2)


    def killed_midrun(self, *args, out=None):
        p = self.start_and_wait_mutated(*args, out=out)
        p.kill()
        p.communicate(timeout=30)
        self.kill_fake_children()

    def test_killed_run_is_pending_and_the_gate_cli_refuses_with_the_recover_command(self):
        import gate
        gate_out = self.fresh_out()
        self.assertEqual(self.gate("go", "--tree", self.wt, "--pkg", "./internal/logger", "--out", gate_out).returncode, 0)
        self.assertIsNone(gate.pending_mutation(self.wt))
        self.killed_midrun()
        self.assertEqual(os.path.realpath(gate.pending_mutation(self.wt)), os.path.realpath(str(self.out) + ".journal"))
        calls = len(self.calls("go"))
        r = self.gate("go", "--tree", self.wt, "--pkg", "./internal/logger", "--out", gate_out)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn(f"mutate.py --tree {self.wt} --recover", r.stdout)
        self.assertEqual(len(self.calls("go")), calls)
        s = json.loads(pathlib.Path(str(gate_out) + ".summary.json").read_text(encoding="utf-8"))
        self.assertEqual(s["verdict"], "TOOL-ERROR")
        self.assertEqual(self.run_tool(MUTATE, "--tree", self.wt, "--recover").returncode, 0)
        self.assertIsNone(gate.pending_mutation(self.wt))
        self.assertEqual(self.gate("go", "--tree", self.wt, "--pkg", "./internal/logger", "--out", gate_out).returncode, 0)

    def test_pending_mutation_belongs_to_one_worktree(self):
        import gate
        self.killed_midrun()
        self.assertIsNotNone(gate.pending_mutation(self.wt))
        self.assertIsNone(gate.pending_mutation(self.main))
        self.assertIsNone(gate.pending_mutation(self.tmp / "nope"))
        self.assertIsNone(gate.pending_mutation(self.tree))

    def test_run_gate_does_not_check_for_a_pending_mutation(self):
        import gate
        self.killed_midrun()
        env = dict(os.environ)
        os.environ.update(self.env)
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(env)))
        s = gate.run_gate(["go", "--tree", str(self.wt), "--pkg", "./internal/logger", "--out", str(self.fresh_out())])
        self.assertEqual(s["verdict"], "GREEN")

    def test_recover_refuses_a_journal_that_belongs_to_another_tree(self):
        wt2 = self.tmp / "wt2"
        self.git(self.main, "worktree", "add", "-q", "--detach", str(wt2))
        self.killed_midrun()
        for extra in ((), ("--force",)):
            with self.subTest(extra):
                r = self.run_tool(MUTATE, "--tree", wt2, "--recover", "--out", self.out, *extra)
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertIn(str(self.wt), r.stdout)
                self.assertTrue(pathlib.Path(str(self.out) + ".journal", "journal.json").exists())
                self.assertTrue(self.mutated())
        r = self.run_tool(MUTATE, "--tree", self.wt, "--recover")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(sha(self.fe_file), self.orig_fe)

    def test_recover_through_a_symlink_to_the_same_tree_is_accepted(self):
        link = self.tmp / "link-to-wt"
        link.symlink_to(self.wt)
        self.killed_midrun()
        r = self.run_tool(MUTATE, "--tree", link, "--recover")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(sha(self.fe_file), self.orig_fe)

    def test_lost_journal_says_so_and_force_clears_the_deadlock(self):
        import gate
        self.killed_midrun()
        shutil.rmtree(str(self.out) + ".journal")
        for label, r in (("recover", self.run_tool(MUTATE, "--tree", self.wt, "--recover")),
                         ("next run", self.mutate(self.manifest(self.fe_block()), out=self.fresh_out()))):
            with self.subTest(label):
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertIn("原檔備份不見了", r.stdout)
                self.assertIn(f"git -C {self.wt} status", r.stdout)
                self.assertIn("--recover --force", r.stdout)
        self.assertTrue(self.mutated())
        self.assertIsNotNone(gate.pending_mutation(self.wt))

        r = self.run_tool(MUTATE, "--tree", self.wt, "--recover", "--force")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(f"git -C {self.wt} status", r.stdout)
        self.assertNotIn("RECOVER OK", r.stdout)
        self.assertTrue(self.mutated(), "--force has no backup to restore from")
        self.assertIsNone(gate.pending_mutation(self.wt))

    def test_a_live_run_says_wait_and_not_recover(self):
        p = self.start_and_wait_mutated()
        r = self.mutate(self.manifest(self.go_block()), out=self.fresh_out())
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("another mutate.py", r.stdout)
        self.assertNotIn("--recover", r.stdout)
        p.send_signal(signal.SIGTERM)
        p.communicate(timeout=30)

    def test_recover_compares_the_journal_tree_by_realpath(self):
        link = self.tmp / "link-to-wt"
        link.symlink_to(self.wt)
        self.killed_midrun()
        doc_path = pathlib.Path(str(self.out) + ".journal", "journal.json")
        doc = json.loads(doc_path.read_text(encoding="utf-8"))
        doc["tree"] = str(link)
        doc_path.write_text(json.dumps(doc), encoding="utf-8")
        r = self.run_tool(MUTATE, "--tree", self.wt, "--recover")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(sha(self.fe_file), self.orig_fe)

    def test_unreadable_journal_is_treated_as_lost(self):
        self.killed_midrun()
        pathlib.Path(str(self.out) + ".journal", "journal.json").write_text("{not json", encoding="utf-8")
        r = self.run_tool(MUTATE, "--tree", self.wt, "--recover")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertIn("原檔備份不見了", r.stdout)
        self.assertEqual(self.run_tool(MUTATE, "--tree", self.wt, "--recover", "--force").returncode, 0)

    def test_journal_corrupted_during_the_run_is_a_failed_restore(self):
        journal = pathlib.Path(str(self.out) + ".journal", "journal.json")
        self.fake(npx={"when": [{"path": str(self.fe_file), "contains": "MUTANT",
                                 "use": {**text_replay("fe_red"), "shell": ["sh", "-c", f"printf garbage > {journal}"]}}],
                       **text_replay("fe_green")})
        r = self.mutate(self.manifest(self.fe_block()))
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertRegex(r.stdout.splitlines()[0], r"^MUTATE KILLED=0 SURVIVED=0 INVALID=1 exit=2 ")
        self.assertIn("RESTORE FAILED", r.stdout)
        self.assertIn(FE_REL, r.stdout)

    def test_failure_writing_the_journal_is_invalid_and_touches_nothing(self):
        git_dir = self.git(self.wt, "rev-parse", "--absolute-git-dir").strip()
        self.addCleanup(lambda: os.chmod(git_dir, 0o755))
        self.fake(npx={"shell": ["chmod", "555", git_dir], **text_replay("fe_green")})
        r = self.mutate(self.manifest(self.fe_block()))
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertIn("INVALID=1", r.stdout.splitlines()[0])
        self.assertIn("journal", r.stdout)
        self.assertFalse(pathlib.Path(str(self.out) + ".journal").exists())
        self.assertEqual(sha(self.fe_file), self.orig_fe)

    def test_partial_journal_from_a_kill_before_the_pointer_can_be_cleared(self):
        partial = pathlib.Path(str(self.out) + ".journal", "files")
        partial.mkdir(parents=True)
        r = self.mutate(self.manifest(self.fe_block()))
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        r = self.run_tool(MUTATE, "--tree", self.wt, "--recover", "--out", self.out)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        r = self.run_tool(MUTATE, "--tree", self.wt, "--recover", "--out", self.out, "--force")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse(partial.parent.exists())
        self.assertEqual(self.mutate(self.manifest(self.fe_block())).returncode, 0)

    def test_restore_oserror_is_a_mutate_line_exit_2_naming_the_file(self):
        parent = self.fe_file.parent
        self.addCleanup(lambda: os.chmod(parent, 0o755))
        self.fake(npx={"when": [{"path": str(self.fe_file), "contains": "MUTANT",
                                 "use": {**text_replay("fe_red"), "shell": ["chmod", "555", str(parent)]}}],
                       **text_replay("fe_green")})
        r = self.mutate(self.manifest(self.fe_block()))
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertRegex(r.stdout.splitlines()[0], r"^MUTATE KILLED=0 SURVIVED=0 INVALID=1 exit=2 ")
        self.assertIn("RESTORE FAILED", r.stdout)
        self.assertIn(FE_REL, r.stdout)
        self.assertTrue(self.mutated())
        s = json.loads(pathlib.Path(str(self.out) + ".summary.json").read_text(encoding="utf-8"))
        self.assertIn(FE_REL, s["restore_error"])
        os.chmod(parent, 0o755)
        self.assertEqual(self.run_tool(MUTATE, "--tree", self.wt, "--recover").returncode, 0)
        self.assertEqual(sha(self.fe_file), self.orig_fe)

    def test_recover_oserror_names_the_file_and_is_not_a_traceback(self):
        parent = self.fe_file.parent
        self.killed_midrun()
        self.addCleanup(lambda: os.chmod(parent, 0o755))
        os.chmod(parent, 0o555)
        r = self.run_tool(MUTATE, "--tree", self.wt, "--recover")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertIn("MUTATE RECOVER FAILED", r.stdout)
        self.assertIn(FE_REL, r.stdout)
        os.chmod(parent, 0o755)
        self.assertEqual(self.run_tool(MUTATE, "--tree", self.wt, "--recover").returncode, 0)

    def test_failure_writing_the_mutant_is_invalid_and_leaves_no_journal(self):
        parent = self.fe_file.parent
        self.addCleanup(lambda: os.chmod(parent, 0o755))
        self.fake(npx={"shell": ["chmod", "555", str(parent)], **text_replay("fe_green")})
        r = self.mutate(self.manifest(self.fe_block()))
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertIn("INVALID=1", r.stdout.splitlines()[0])
        self.assertFalse(pathlib.Path(str(self.out) + ".journal").exists())
        self.assertEqual(sha(self.fe_file), self.orig_fe)


class TreeLockTest(MutateHarness):
    def test_overlay_run_is_refused_during_an_in_tree_runs_baseline(self):
        self.fake_fe_on("MUTANT", "fe_red")
        self.fake(npx={**self.cfg["npx"], "sleep": 3})
        p = self.spawn(self.manifest(self.fe_block()))
        self.assertTrue(wait_until(lambda: self.calls("npx")), "in-tree run never started")
        self.assertNotIn("MUTANT", self.fe_file.read_text(encoding="utf-8"))
        r = self.mutate(self.manifest(self.go_block()), out=self.fresh_out())
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("another mutate.py", r.stdout)
        self.assertEqual(self.calls("go"), [])
        p.communicate(timeout=30)
        self.assertEqual(p.returncode, 0)

    def test_in_tree_run_is_refused_while_an_overlay_run_is_live(self):
        self.fake(go={**self.cfg["go"], "sleep": 3})
        p = self.spawn(self.manifest(self.go_block()))
        self.assertTrue(wait_until(lambda: self.calls("go")), "overlay run never started")
        r = self.mutate(self.manifest(self.fe_block()), out=self.fresh_out())
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("another mutate.py", r.stdout)
        self.assertEqual(self.calls("npx"), [])
        self.assertEqual(sha(self.fe_file), self.orig_fe)
        p.communicate(timeout=30)

    def test_two_overlay_runs_share_the_tree(self):
        self.fake(go={**self.cfg["go"], "sleep": 2})
        p = self.spawn(self.manifest(self.go_block()))
        self.assertTrue(wait_until(lambda: self.calls("go")), "overlay run never started")
        r = self.mutate(self.manifest(self.go_block()), out=self.fresh_out())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        p.communicate(timeout=30)
        self.assertEqual(p.returncode, 0)


class EditBeforeMutationTest(MutateHarness):
    def appending(self, path):
        return {"shell": ["sh", "-c", f"printf '// OWNER EDIT\\n' >> {path}"], **text_replay("fe_green")}

    def test_edit_during_baseline_is_invalid_and_the_edit_survives(self):
        self.fake(npx=self.appending(self.fe_file))
        r = self.mutate(self.manifest(self.fe_block()))
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("KILLED=0 SURVIVED=0 INVALID=1", r.stdout.splitlines()[0])
        self.assertIn(FE_REL, r.stdout)
        self.assertTrue(self.fe_file.read_text(encoding="utf-8").endswith("// OWNER EDIT\n"))
        self.assertEqual(len(self.calls("npx")), 1, "the mutant must not have been tested")
        self.assertFalse(pathlib.Path(str(self.out) + ".journal").exists())

    def test_edit_to_one_file_of_a_multifile_mutation_writes_neither(self):
        sql = self.wt / SQL_REL
        self.fake(npx=self.appending(sql))
        body = self.fe_block() + f"file: {SQL_REL}\n<<<<<<< old\n'ORIGINAL'\n=======\n'SECOND'\n>>>>>>> new\n"
        r = self.mutate(self.manifest(body))
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertEqual(sha(self.fe_file), self.orig_fe)
        self.assertIn("// OWNER EDIT", sql.read_text(encoding="utf-8"))
        self.assertNotIn("SECOND", sql.read_text(encoding="utf-8"))


class PytestAndHelpRulesTest(MutateHarness):
    def py_block(self, test=None):
        test = test or f"ai --repo {self.repo}"
        return f"=== P-a d\ntest: {test}\nfile: {PY_REL}\n<<<<<<< old\n'ORIGINAL'\n=======\n'MUTANT'\n>>>>>>> new\n"

    def fake_pytest_on_mutant(self, text, rc=1):
        p = self.fresh_out("pytest.txt")
        p.write_text(text, encoding="utf-8")
        self.fake(docker={"run": {"when": [{"path": str(self.wt / PY_REL), "contains": "MUTANT", "use": {"file": str(p), "rc": rc}}],
                                  **text_replay("ai_green")}})

    def test_lint_kinds_cannot_kill_a_mutant(self):
        for flag in ("--kind mypy", "--kind ruff", "--kind=ruff"):
            with self.subTest(flag):
                r = self.mutate(self.manifest(self.py_block(f"ai --repo {self.repo} {flag}")))
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertIn("MUTATE TOOL-ERROR", r.stdout)
        self.assertEqual(self.calls(), [])

    def test_a_mutant_that_does_not_load_is_invalid_not_killed(self):
        for name, message in (("SyntaxError", "invalid syntax"), ("IndentationError", "unexpected indent"),
                              ("ImportError", "cannot import name 'V'"), ("ModuleNotFoundError", "No module named 'app.x'")):
            with self.subTest(name):
                self.fake_pytest_on_mutant(f"F                                                  [100%]\n=== FAILURES ===\nE     {name}: {message}\n"
                                           f"=== short test summary info ===\nFAILED tests/test_config.py::test_lazy - {name}: {message}\n1 failed in 0.03s\n")
                out = self.fresh_out()
                r = self.mutate(self.manifest(self.py_block()), out=out)
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertIn("KILLED=0 SURVIVED=0 INVALID=1", r.stdout.splitlines()[0])
                self.assertIn(name, r.stdout)

    def test_a_load_error_cut_from_the_summary_line_still_counts(self):
        self.fake_pytest_on_mutant("F                                                  [100%]\n=== FAILURES ===\n"
                                   "E     ModuleNotFoundError: No module named 'app.x'\n=== short test summary info ===\n"
                                   "FAILED tests/test_config.py::test_lazy - Modu...\n1 failed in 0.03s\n")
        r = self.mutate(self.manifest(self.py_block()))
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("INVALID=1", r.stdout.splitlines()[0])

    def test_an_assertion_failure_stays_killed(self):
        self.fake(docker={"run": {"when": [{"path": str(self.wt / PY_REL), "contains": "MUTANT", "use": text_replay("ai_red")}],
                                  **text_replay("ai_green")}})
        r = self.mutate(self.manifest(self.py_block()))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("KILLED=1", r.stdout.splitlines()[0])

    def test_load_error_words_in_a_go_failure_stay_killed(self):
        text = (FIXTURES / "go_red.jsonl").read_text(encoding="utf-8").replace("boom: want 1 got 2", "ImportError: want 1 got 2")
        self.assertIn("ImportError", text)
        self.fake(go={"when": [{"path": str(self.go_file), "contains": "MUTANT", "use": {"text": text, "rc": 1}}], **go_replay("go_green")})
        r = self.mutate(self.manifest(self.go_block()))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("KILLED=1", r.stdout.splitlines()[0])

    def test_help_in_a_test_line_is_refused_instead_of_exiting_zero(self):
        for flag in ("-h", "--help", "--he"):
            with self.subTest(flag):
                r = self.mutate(self.manifest(self.go_block(test=f"{GO_TEST} {flag}")))
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertTrue(r.stdout.startswith("MUTATE TOOL-ERROR"), r.stdout)
        self.assertEqual(self.calls(), [])

    def test_a_crash_is_exit_2_because_exit_1_means_survived(self):
        p = self.fresh_out("m.json")
        p.write_text(json.dumps({"test": FE_TEST, "mutations": [{"name": "J", "files": [{"path": "a.ts"}]}]}), encoding="utf-8")
        r = self.mutate(p)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertTrue(r.stdout.startswith("MUTATE TOOL-ERROR"), r.stdout)


class SelectionAndOutputTest(MutateHarness):
    def test_only_selects_and_unknown_name_is_a_tool_error(self):
        body = self.fe_block("M-a") + self.fe_block("M-b", old="not there", new="x")
        r = self.mutate(self.manifest(body), "--only", "M-a")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("KILLED=1 SURVIVED=0 INVALID=0", r.stdout.splitlines()[0])
        r = self.mutate(self.manifest(body), "--only", "M-z", out=self.fresh_out())
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)

    def test_out_file_is_full_evidence_per_mutation(self):
        self.mutate(self.manifest(self.fe_block() + self.fe_block("M-b", old="const w", new="const w2")))
        text = self.out.read_text(encoding="utf-8")
        for needle in ("M-a", "flips the value", "KILLED", "M-b", "SURVIVED", "'ORIGINAL'", "'MUTANT'",
                       FE_REL, "expected 1 to be 2", self.orig_fe, "--include"):
            self.assertIn(needle, text)

    def test_summary_json(self):
        self.mutate(self.manifest(self.fe_block() + self.fe_block("M-b", old="not there", new="x")))
        s = json.loads(pathlib.Path(str(self.out) + ".summary.json").read_text(encoding="utf-8"))
        self.assertEqual(s["killed"], 1)
        self.assertEqual(s["invalid"], 1)
        self.assertEqual(s["survived"], 0)
        self.assertEqual(s["exit"], 2)
        rows = {m["name"]: m for m in s["mutations"]}
        self.assertEqual(rows["M-a"]["result"], "KILLED")
        self.assertTrue(rows["M-a"]["killed_by"])
        self.assertEqual(rows["M-b"]["result"], "INVALID")

    def test_stdout_stays_short(self):
        body = "".join(self.fe_block(f"M-{i}", old="not there", new="x") for i in range(40))
        r = self.mutate(self.manifest(body))
        self.assertLessEqual(len(r.stdout.splitlines()), 30)
        self.assertIn("INVALID=40", r.stdout.splitlines()[0])

    def test_python_mutation_runs_in_tree_through_the_container(self):
        py = self.wt / PY_REL
        before = sha(py)
        self.fake(docker={"run": {"when": [{"path": str(py), "contains": "MUTANT", "use": text_replay("ai_red")}], **text_replay("ai_green")}})
        body = (f"=== P-a d\ntest: ai --repo {self.repo} tests/test_config.py\nfile: {PY_REL}\n"
                "<<<<<<< old\n'ORIGINAL'\n=======\n'MUTANT'\n>>>>>>> new\n")
        r = self.mutate(self.manifest(body))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(sha(py), before)
        self.assertIn("test_bad", r.stdout)


class AwaitTest(MutateHarness):
    """`--await OUT`: one blocking call that returns the run's own report, in place of polling the evidence dir."""

    def awaiting(self, *args, out=None, timeout=90):
        return self.run_tool(MUTATE, "--await", out or self.out, *args, timeout=timeout)

    def spawn_await(self, out=None):
        p = subprocess.Popen([sys.executable, str(MUTATE), "--await", str(out or self.out)],
                             env=self.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.addCleanup(p.stdout.close)
        self.addCleanup(lambda: p.poll() is None and p.kill())
        return p

    def mutated(self):
        return "MUTANT" in self.fe_file.read_text(encoding="utf-8")

    def live_kill_run(self, seconds):
        """A run whose mutated gate goes red only after `seconds`; returns once the mutant is in the tree."""
        self.fake_fe_on("MUTANT", "fe_red", sleep=seconds)
        p = self.spawn(self.manifest(self.fe_block()))
        self.addCleanup(self.kill_fake_children)
        self.assertTrue(wait_until(self.mutated), "never mutated")
        return p

    def test_await_blocks_until_the_run_ends_and_prints_the_runs_report_and_exit(self):
        p = self.live_kill_run(2)
        r = self.awaiting()
        self.assertIsNotNone(p.poll(), "await returned while the run was still going")
        run_out, _ = p.communicate(timeout=30)
        self.assertEqual(p.returncode, 0, run_out)
        self.assertEqual(r.returncode, p.returncode, r.stdout + r.stderr)
        self.assertEqual(r.stdout.splitlines()[0], run_out.splitlines()[0])
        self.assertIn("M-a | KILLED", r.stdout)

    def test_await_past_its_limit_says_still_running_and_leaves_the_run_alone(self):
        p = self.live_kill_run(30)
        t0 = time.monotonic()
        r = self.awaiting("--await-max", "1")
        self.assertLess(time.monotonic() - t0, 15)
        self.assertEqual(r.returncode, 124, r.stdout + r.stderr)
        self.assertTrue(r.stdout.startswith("MUTATE AWAIT-RUNNING"), r.stdout)
        self.assertIsNone(p.poll())
        p.send_signal(signal.SIGTERM)
        p.communicate(timeout=30)
        self.assert_clean_tree()

    def test_a_killed_run_is_never_reported_as_finished_even_with_an_earlier_result_at_the_same_out(self):
        self.fake_fe_on("MUTANT", "fe_green")
        first = self.mutate(self.manifest(self.fe_block()))
        self.assertIn("SURVIVED=1", first.stdout)
        # WHY: the baseline hangs, so the second run dies before writing anything; only the first run's report exists.
        self.fake(npx={**text_replay("fe_green"), "sleep": 60})
        p = self.spawn(self.manifest(self.fe_block()))
        self.addCleanup(self.kill_fake_children)
        self.assertTrue(wait_until(lambda: len(self.calls("npx")) >= 3), "second baseline never started")
        waiter = self.spawn_await()
        time.sleep(0.5)
        self.assertIsNone(waiter.poll(), "await returned the earlier run's report while the new run was live")
        p.kill()
        p.communicate(timeout=30)
        out, _ = waiter.communicate(timeout=30)
        self.assertEqual(waiter.returncode, 2, out)
        self.assertTrue(out.startswith("MUTATE AWAIT-ENDED"), out)
        self.assertNotIn("SURVIVED=1", out)

    def test_a_run_killed_midway_is_not_read_as_its_partial_result(self):
        self.fake_fe_on("MUTANT", "fe_green", sleep=60)
        p = self.spawn(self.manifest(self.go_block() + self.fe_block()), "--jobs", "1")  # one job keeps manifest order
        self.addCleanup(self.kill_fake_children)
        self.addCleanup(lambda: self.run_tool(MUTATE, "--tree", self.wt, "--recover"))
        self.assertTrue(wait_until(self.mutated), "second mutation never started")
        p.kill()
        p.communicate(timeout=30)
        r = self.awaiting()
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertTrue(r.stdout.startswith("MUTATE AWAIT-ENDED"), r.stdout)
        self.assertIn("1 of 2", r.stdout)

    def test_a_run_killed_before_it_wrote_anything_does_not_inherit_the_earlier_summary(self):
        self.fake_fe_on("MUTANT", "fe_green")
        self.assertIn("SURVIVED=1", self.mutate(self.manifest(self.fe_block())).stdout)
        # WHY: a run that dies between taking the --out and clearing the old summary; simulated by a bare holder.
        hold = ("import sys, time; sys.path.insert(0, sys.argv[1]); import _runlock; _runlock.hold(sys.argv[2]); "
                "print('held', flush=True); time.sleep(60)")
        h = subprocess.Popen([sys.executable, "-c", hold, str(MUTATE.parent), str(self.out)], stdout=subprocess.PIPE, text=True)
        self.addCleanup(h.stdout.close)
        self.assertEqual(h.stdout.readline().strip(), "held")
        h.kill()
        h.wait(timeout=10)
        r = self.awaiting()
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertTrue(r.stdout.startswith("MUTATE AWAIT-ENDED"), r.stdout)
        self.assertNotIn("SURVIVED=1", r.stdout)

    def test_await_with_no_run_at_that_out_fails_fast(self):
        t0 = time.monotonic()
        r = self.awaiting("--await-max", "1", out=self.fresh_out())
        self.assertLess(time.monotonic() - t0, 15)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertTrue(r.stdout.startswith("MUTATE AWAIT-NO-RUN"), r.stdout)

    def test_second_run_on_a_live_out_is_refused_and_the_first_report_stands(self):
        p = self.live_kill_run(2)
        other = self.mutate(self.manifest(self.go_block()), tree=self.main)
        self.assertEqual(other.returncode, 2, other.stdout + other.stderr)
        self.assertIn("another run is still writing", other.stdout)
        r = self.awaiting()
        p.communicate(timeout=30)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("M-a | KILLED", r.stdout)
        self.assertNotIn("G-a", r.stdout)

    def test_a_tool_error_reaches_the_awaiter(self):
        bad = self.manifest("=== M-a no file block\n")
        run = self.mutate(bad)
        self.assertEqual(run.returncode, 2, run.stdout)
        r = self.awaiting()
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertEqual(r.stdout.splitlines()[0], run.stdout.splitlines()[0])
        self.assertTrue(r.stdout.startswith("MUTATE TOOL-ERROR"), r.stdout)

    def test_a_crash_reaches_the_awaiter_as_a_tool_error(self):
        import argparse
        import mutate

        def crash(args, out):
            raise ValueError("boom")
        orig, mutate._run = mutate._run, crash
        self.addCleanup(setattr, mutate, "_run", orig)
        with self.assertRaises(ValueError):
            mutate.run(argparse.Namespace(manifest="unused", out=str(self.out)))
        summary = json.loads(pathlib.Path(str(self.out) + ".summary.json").read_text(encoding="utf-8"))
        self.assertEqual((summary["tool_error"], summary["exit"]), ("ValueError: boom", 2))


GO_NARROW = "--run ^Test"  # matches tests that run in both the go_green and the go_red replay
FE_WHOLE = "fe --project frontend"
FE_NARROW = "--include projects/frontend/src/app/site-content.spec.ts"


class NarrowTest(MutateHarness):
    """`narrow:` runs a subset of `test:` first: a kill there stands, a miss goes to `test:` itself."""

    def narrow_block(self, name="N-a", narrow=GO_NARROW, test=GO_TEST, path=GO_REL, old='"ORIGINAL"', new='"MUTANT"'):
        return (f"=== {name} flips the value\ntest: {test}\nnarrow: {narrow}\nfile: {path}\n"
                f"<<<<<<< old\n{old}\n=======\n{new}\n>>>>>>> new\n")

    def fake_go(self, subset_mutant, whole_mutant, alone_mutant="go_red"):
        def on_mutant(fixture):
            return [{"path": str(self.go_file), "contains": "MUTANT", "use": go_replay(fixture)}]
        self.fake(go={"argv": [{"has": ["-run", GO_RED_ALONE], "use": {"when": on_mutant(alone_mutant), **GO_ZZ_GREEN}},
                               {"has": ["-run"], "use": {"when": on_mutant(subset_mutant), **go_replay("go_green")}}],
                      "when": on_mutant(whole_mutant), **go_replay("go_green")})

    def go_tests(self):
        """(subset runs, whole-package runs) of `go test`, in call order; reruns of the killers alone are in neither."""
        runs = [c["argv"] for c in self.calls("go") if c["argv"][:1] == ["test"] and GO_RED_ALONE not in c["argv"]]
        return [a for a in runs if "-run" in a], [a for a in runs if "-run" not in a]

    def alone_runs(self):
        return [c["argv"] for c in self.calls("go") if GO_RED_ALONE in c["argv"]]

    def narrow_line(self, text):
        return next((x for x in text.splitlines() if x.startswith("NARROW ")), "")

    def expect_line(self, suffix="", **counts):
        keys = ("tried", "killed", "fell_back", "disagreed", "invalid", "checked", "skipped", "unnarrowed",
                "fb_survived", "fb_missed", "fb_unusable")
        return "NARROW " + " ".join(f"{k}={counts.get(k, 0)}" for k in keys) + suffix

    def json_manifest(self, doc):
        p = self.fresh_out("m.json")
        p.write_text(json.dumps(doc), encoding="utf-8")
        return p

    def summary_row(self, out=None):
        return json.loads(pathlib.Path(str(out or self.out) + ".summary.json").read_text(encoding="utf-8"))["mutations"][0]

    def test_narrow_may_only_add_a_filter_to_a_test_line_that_has_none(self):
        import mutate
        ms = mutate.load_manifest(self.manifest(self.narrow_block()))
        self.assertEqual((ms[0].narrow, ms[0].filters), (GO_TEST.split() + ["--run", "^Test"], ("^Test",)))
        files = [{"path": FE_REL, "old": "o", "new": "n"}]
        p = self.json_manifest({"test": FE_WHOLE, "mutations": [{"name": "J-a", "narrow": FE_NARROW, "files": files}]})
        self.assertEqual(mutate.load_manifest(p)[0].narrow, FE_WHOLE.split() + FE_NARROW.split())
        ai_whole = f"ai --repo {self.repo}"
        ai = mutate.load_manifest(self.manifest(self.narrow_block(test=ai_whole, narrow="tests/test_config.py", path=PY_REL)))
        self.assertEqual(ai[0].narrow, ai_whole.split() + ["tests/test_config.py"])
        fe = {"test": FE_WHOLE, "path": FE_REL, "old": "'ORIGINAL'", "new": "'MUTANT'"}
        bad = {
            "before any mutation": f"narrow: {GO_NARROW}\n" + self.go_block(),
            "twice in one mutation": self.narrow_block().replace("file:", f"narrow: {GO_NARROW}\nfile:", 1),
            "unclosed quote": self.narrow_block(narrow="--run '^TestA"),
            "adds nothing": self.narrow_block(narrow=""),
            "go test already picks tests": self.narrow_block(test=f"{GO_TEST} --run TestNewHandler"),
            "fe test already picks specs": self.narrow_block(**{**fe, "test": FE_TEST}, narrow=FE_NARROW),
            "changes more than the filter": self.narrow_block(narrow=f"{GO_NARROW} --race"),
            "another mode's filter": self.narrow_block(narrow=FE_NARROW),
            "a flag mutate.py owns": self.narrow_block(narrow=f"{GO_NARROW} --out /x"),
            "an abbreviated filter flag": self.narrow_block(narrow="--ru ^TestA"),
            "an empty --run": self.narrow_block(narrow="--run="),
            "an empty value among others": self.narrow_block(narrow="--run '' --run ^TestA"),
            "a | inside one --run": self.narrow_block(narrow="--run 'TestA|TestB'"),
            "an abbreviated test: flag": self.narrow_block(test=f"{GO_TEST} --tim=5m"),
            "fe spec of another project": self.narrow_block(**fe, narrow="--include projects/admin/src/app/x.spec.ts"),
            "fe path that climbs out": self.narrow_block(**fe, narrow="--include projects/frontend/../admin/x.spec.ts"),
            "fe path that climbs out of src": self.narrow_block(**fe, narrow="--include projects/frontend/src/../other.spec.ts"),
            "fe spec outside src": self.narrow_block(**fe, narrow="--include projects/frontend/e2e/x.spec.ts"),
            "fe spec under node_modules": self.narrow_block(
                **fe, narrow="--include projects/frontend/src/node_modules/foo/foo.spec.ts"),
            "fe spec under a hidden directory": self.narrow_block(**fe, narrow="--include projects/frontend/src/.cache/x.spec.ts"),
            "fe glob": self.narrow_block(**fe, narrow="--include 'projects/frontend/src/app/**.spec.ts'"),
            "fe directory": self.narrow_block(**fe, narrow="--include projects/frontend/src/app"),
            "fe .test.ts file": self.narrow_block(**fe, narrow="--include projects/frontend/src/app/x.test.ts"),
            "ai test already picks paths": self.narrow_block(test=f"{ai_whole} tests", narrow="tests/test_config.py", path=PY_REL),
            "ai path outside tests/": self.narrow_block(test=ai_whole, narrow="tests/../app/x.py", path=PY_REL),
            "ai file pytest would not collect": self.narrow_block(test=ai_whole, narrow="tests/memory_spec.py::test_a", path=PY_REL),
            "ai under a directory pytest skips": self.narrow_block(test=ai_whole, narrow="tests/build/test_only.py::test_a", path=PY_REL),
            "ai under a hidden directory": self.narrow_block(test=ai_whole, narrow="tests/.scratch/test_only.py", path=PY_REL),
            "ai a pytest flag": self.narrow_block(test=ai_whole, narrow="-k test_config", path=PY_REL),
            "a name that is another mutation's subset output": self.narrow_block(name="N-a.narrow"),
            "a name that is a baseline output": self.narrow_block(name="baseline-0"),
            "a name that climbs out": self.narrow_block(name="../x"),
        }
        manifests = {label: self.manifest(body) for label, body in bad.items()}
        go_files = [{"path": GO_REL, "old": "o", "new": "n"}]
        manifests.update({label: self.json_manifest(doc) for label, doc in {
            "JSON narrow: true": {"test": GO_TEST, "mutations": [{"name": "J-b", "narrow": True, "files": go_files}]},
            "JSON test: false, with a default": {"test": GO_TEST, "mutations": [{"name": "J-c", "test": False, "files": go_files}]},
            "JSON mutation that is not an object": {"mutations": [None]},
            "JSON mutations that are not a list": {"mutations": 1},
            "JSON file block without a path": {"mutations": [{"name": "J-d", "test": GO_TEST, "files": [{"old": "o", "new": "n"}]}]},
        }.items()})
        for label, manifest in manifests.items():
            with self.subTest(label):
                out = self.fresh_out()
                r = self.mutate(manifest, out=out)
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertTrue(r.stdout.startswith("MUTATE TOOL-ERROR"), r.stdout)
                if label.startswith(("fe ", "ai ")) and "already picks" not in label and "flag" not in label:
                    # WHY: a path that does not exist is refused later anyway; this must be the scope rule's refusal.
                    self.assertIn("is not something test: alone runs", r.stdout)
                self.assertNotIn("Traceback", r.stdout + r.stderr)
                # WHY: an awaiter reads only the summary; a crash would leave none and read as a killed run.
                self.assertIn("tool_error", json.loads(pathlib.Path(str(out) + ".summary.json").read_text(encoding="utf-8")))
        self.assertEqual(self.calls(), [])

    def test_a_subset_kill_stands_after_the_first_one_per_test_line_is_rerun_on_it(self):
        self.fake_go(subset_mutant="go_red", whole_mutant="go_red")
        body = self.narrow_block("N-a") + self.narrow_block("N-b", old="package logger", new="package logger // MUTANT")
        r = self.mutate(self.manifest(body))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("KILLED=2 SURVIVED=0 INVALID=0", r.stdout.splitlines()[0])
        subset, whole = self.go_tests()
        # one shared unmutated subset run and both mutants; test: unmutated once and N-a's mutant, never N-b's
        self.assertEqual((len(subset), len(whole)), (3, 2))
        self.assertEqual(r.stdout.splitlines()[1], self.expect_line(tried=2, killed=2, checked=1))

    def test_once_the_test_line_survives_a_subset_kill_its_later_mutants_skip_the_subset(self):
        self.fake_go(subset_mutant="go_red", whole_mutant="go_green")
        body = self.narrow_block("N-a") + self.narrow_block("N-b", old="package logger", new="package logger // MUTANT")
        r = self.mutate(self.manifest(body))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("KILLED=0 SURVIVED=2 INVALID=0", r.stdout.splitlines()[0])
        # two at a time, both may have run the subset before test: lets the first one through; neither may stand on it
        line = self.narrow_line(r.stdout)
        self.assertIn(line, [self.expect_line(f"; test: disagreed: {n}", tried=1, disagreed=1, checked=1, skipped=1)
                             for n in ("N-a", "N-b")])
        self.log_path.write_text("", encoding="utf-8")
        r = self.mutate(self.manifest(body), "--jobs", "1", out=self.fresh_out())
        self.assertIn("KILLED=0 SURVIVED=2 INVALID=0", r.stdout.splitlines()[0])
        subset, whole = self.go_tests()
        self.assertEqual((len(subset), len(whole)), (2, 3))  # N-b never ran under the subset
        self.assertEqual(self.narrow_line(r.stdout),
                         self.expect_line("; test: disagreed: N-a", tried=1, disagreed=1, checked=1, skipped=1))

    def test_a_test_line_red_before_any_mutant_leaves_every_subset_kill_invalid(self):
        mutant = [{"path": str(self.go_file), "contains": "MUTANT", "use": go_replay("go_red")}]
        self.fake(go={"argv": [{"has": ["-run"], "use": {"when": mutant, **go_replay("go_green")}}], **go_replay("go_red")})
        body = self.narrow_block("N-a") + self.narrow_block("N-b", old="package logger", new="package logger // MUTANT")
        r = self.mutate(self.manifest(body))
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("KILLED=0 SURVIVED=0 INVALID=2", r.stdout.splitlines()[0])
        subset, whole = self.go_tests()
        self.assertEqual((len(subset), len(whole)), (3, 1))  # test: ran once, unmutated, and never saw a mutant
        self.assertEqual(self.narrow_line(r.stdout), self.expect_line(tried=2, invalid=2))
        self.assertIn("baseline RED", self.summary_row()["narrow_check_reason"])

    def test_a_rerun_on_the_test_line_that_cannot_decide_is_the_verdict_and_no_check(self):
        import mutate
        body = self.narrow_block("N-a") + self.narrow_block("N-b", old="package logger", new="package logger // MUTANT")
        ms = mutate.load_manifest(self.manifest(body))
        runner = mutate.Runner(None, mutate.Tree(str(self.wt)), self.out)
        tried = []

        def subset_kills_then_the_rerun_fails_to_restore(m, entries, test, out_name):
            tried.append(out_name)
            if out_name.endswith(".narrow"):
                return mutate.Attempt("KILLED", ["TestZZFail"], "", None, True, False)
            return mutate.Attempt("INVALID", [], "restore of x.go did not verify", None, True, False)
        runner.attempt = subset_kills_then_the_rerun_fails_to_restore
        rows = [runner.process(m) for m in ms]
        self.assertEqual(tried, ["N-a.narrow", "N-a", "N-b.narrow", "N-b"])  # an undecided rerun checks nothing
        self.assertEqual([(r["result"], r["narrow_check"], r["reason"]) for r in rows],
                         [("INVALID", "INVALID", "restore of x.go did not verify")] * 2)
        self.assertEqual(mutate._narrow_lines(rows), [self.expect_line(tried=2, invalid=2)])

    def test_a_subset_the_gate_refused_hands_the_mutant_to_the_test_line(self):
        import mutate
        m = mutate.load_manifest(self.manifest(self.narrow_block()))[0]
        runner = mutate.Runner(None, mutate.Tree(str(self.wt)), self.out)
        tried = []

        def subset_refused(m, entries, test, out_name):
            tried.append(out_name)
            if out_name.endswith(".narrow"):
                return mutate.Attempt("INVALID", [], "tool error: --include x: no such path", None, True, True)
            return mutate.Attempt("KILLED", ["TestZZFail"], "", None, True, False)
        runner.attempt = subset_refused
        row = runner.process(m)
        self.assertEqual((tried, row["result"], row["fell_back"]), (["N-a.narrow", "N-a"], "KILLED", True))

    def test_a_kill_only_by_parents_of_known_red_tests_goes_to_the_test_line(self):
        listed = self.fresh_out("known-red.txt")
        self.fake_go(subset_mutant="go_red", whole_mutant="go_green")
        cases = {"every killer is a parent of a listed test": ("TestZZFail/old\nTestZZSub/bad_one/old\n",
                                                                 self.expect_line("; decided by test: N-a", tried=1, fell_back=1,
                                                                                  fb_unusable=1),
                                                                 "parents of known-red tests"),
                 "one killer is not": ("TestZZFail/old\n",
                                       self.expect_line("; test: disagreed: N-a", tried=1, disagreed=1, checked=1), "")}
        for label, (names, line, reason) in cases.items():
            with self.subTest(label):
                listed.write_text(names, encoding="utf-8")
                out = self.fresh_out()
                r = self.mutate(self.manifest(self.narrow_block(test=f"{GO_TEST} --known-red {listed}")), out=out)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertEqual(self.narrow_line(r.stdout), line)
                self.assertIn(reason, self.summary_row(out)["narrow_reason"])

    def test_a_miss_in_the_subset_is_decided_by_the_test_line(self):
        self.fake_go(subset_mutant="go_green", whole_mutant="go_red")
        r = self.mutate(self.manifest(self.narrow_block()))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("KILLED=1 SURVIVED=0 INVALID=0", r.stdout.splitlines()[0])
        subset, whole = self.go_tests()
        self.assertEqual((len(subset), len(whole)), (2, 2))  # each command proves itself green unmutated first
        line = self.narrow_line(r.stdout)
        self.assertEqual(line, self.expect_line("; decided by test: N-a", tried=1, fell_back=1, fb_missed=1))
        row = self.summary_row()
        self.assertEqual((row["result"], row["narrow_result"], row["fell_back"], row["narrow"]),
                         ("KILLED", "SURVIVED", True, "--run '^Test'"))
        self.assertEqual(self.narrow_line(self.run_tool(MUTATE, "--await", self.out).stdout), line)
        # WHY: a rerun of some mutants must not count again in a tally that greps `NARROW tried=`
        out = self.fresh_out()
        self.mutate(self.manifest(self.narrow_block()), "--only", "N-a", out=out)
        self.assertTrue(self.narrow_line(self.run_tool(MUTATE, "--await", out).stdout).startswith("NARROW (--only) tried=1 "))

    def test_a_subset_that_judged_nothing_hands_the_mutant_to_the_test_line(self):
        cases = {"not green unmutated": ("go_red", "--run ^TestNoSuchName", (1, 2)),
                 "ran no test on the mutant": ("go_all_skip", GO_NARROW, (2, 2))}
        for label, (subset_mutant, narrow, runs) in cases.items():
            with self.subTest(label):
                self.log_path.write_text("", encoding="utf-8")
                self.fake_go(subset_mutant=subset_mutant, whole_mutant="go_red")
                out = self.fresh_out()
                r = self.mutate(self.manifest(self.narrow_block(narrow=narrow)), out=out)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertEqual(tuple(map(len, self.go_tests())), runs)
                self.assertEqual(self.narrow_line(r.stdout),
                                 self.expect_line("; decided by test: N-a", tried=1, fell_back=1, fb_unusable=1))

    def test_a_mutant_the_test_line_lets_through_as_well_is_counted_apart_from_a_missed_one(self):
        self.fake_go(subset_mutant="go_green", whole_mutant="go_green")
        r = self.mutate(self.manifest(self.narrow_block()))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("KILLED=0 SURVIVED=1 INVALID=0", r.stdout.splitlines()[0])
        self.assertEqual(self.narrow_line(r.stdout),
                         self.expect_line("; decided by test: N-a", tried=1, fell_back=1, fb_survived=1))

    def two_packages(self, tag_test):
        tag = self.wt / "backend-golang/internal/tag"
        tag.mkdir(parents=True, exist_ok=True)
        (tag / "tag_test.go").write_text(f"//go:build integration\n\npackage tag\n\n{tag_test}", encoding="utf-8")
        (self.wt / "backend-golang/internal/logger/zz_test.go").write_text(
            "package logger\n\nfunc TestZZOk(t *testing.T) {}\n", encoding="utf-8")
        return "go --pkg ./internal/logger --pkg ./internal/tag"

    def test_a_go_subset_that_matches_in_only_some_of_the_named_packages_is_refused_before_anything_runs(self):
        self.fake_go(subset_mutant="go_red", whole_mutant="go_red")
        two = self.two_packages("func TestTagOnly(t *testing.T) {}\n")
        r = self.mutate(self.manifest(self.narrow_block(test=two, narrow="--run ^TestZZOk")))
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("N-a narrow: ^TestZZOk matches no test in ./internal/tag", r.stdout)
        self.assertNotIn("./internal/logger,", r.stdout)
        self.assertIn("only the --pkg that hold those tests", r.stdout)
        self.assertEqual(self.calls(), [])
        self.assertNotIn("MUTANT", self.go_file.read_text(encoding="utf-8"))

    def test_a_go_subset_with_a_test_in_every_named_package_runs(self):
        self.fake_go(subset_mutant="go_red", whole_mutant="go_red")
        two = self.two_packages("func TestZZOkInTag(t *testing.T) {}\n")  # behind a build tag, which still counts
        self.mutate(self.manifest(self.narrow_block(test=two, narrow="--run ^TestZZOk/sub")))
        self.assertTrue(self.go_tests()[0])

    def test_a_kill_beside_a_misspelt_run_is_no_kill_when_no_baseline_checked_the_name(self):
        self.fake(go=go_replay("go_red"))
        block = self.go_block(test=f"{GO_TEST} --run ^TestZZFail$ --run ^TestTypo$")
        r = self.mutate(self.manifest(block), "--no-baseline")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("KILLED=0 SURVIVED=0 INVALID=1", r.stdout.splitlines()[0])
        self.assertIn("--run ^TestTypo$ matched no test", self.summary_row()["reason"])

    def test_a_test_line_that_filters_by_itself_still_needs_a_test_in_every_package(self):
        (self.wt / "backend-golang/internal/tag").mkdir(parents=True, exist_ok=True)
        self.fake(go=go_replay("go_multi_partial"))
        block = ("=== T-a flips the value\ntest: go --pkg ./internal/logger --pkg ./internal/tag --run ^TestZZOk\n"
                 f"file: {GO_REL}\n<<<<<<< old\n\"ORIGINAL\"\n=======\n\"MUTANT\"\n>>>>>>> new\n")
        r = self.mutate(self.manifest(block))
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("baseline NO-TESTS", self.summary_row()["reason"])

    def test_a_mutant_that_breaks_the_subset_run_is_invalid_without_a_second_run(self):
        self.fake_go(subset_mutant="go_compile_error", whole_mutant="go_red")
        r = self.mutate(self.manifest(self.narrow_block()))
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("KILLED=0 SURVIVED=0 INVALID=1", r.stdout.splitlines()[0])
        self.assertEqual(self.go_tests()[1], [])
        self.assertEqual(self.narrow_line(r.stdout), self.expect_line(tried=1, invalid=1))

    def test_a_file_edited_before_the_subset_writes_it_is_invalid_without_a_second_run(self):
        edit = {"shell": ["sh", "-c", f"echo '// edited' >> '{self.fe_file}'"]}
        self.fake(npx={"argv": [{"has": ["--include"], "use": {**text_replay("fe_green"), **edit}}], **text_replay("fe_green")})
        r = self.mutate(self.manifest(self.narrow_block("F-a", narrow=FE_NARROW, test=FE_WHOLE, path=FE_REL,
                                                        old="'ORIGINAL'", new="'MUTANT'")))
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("changed after planning", r.stdout)
        self.assertEqual(["--include" in c["argv"] for c in self.calls("npx")], [True])  # the subset's unmutated run only
        self.assertEqual(self.narrow_line(r.stdout), self.expect_line(tried=1, invalid=1))

    def test_a_filterless_test_line_without_narrow_is_counted_as_unnarrowed(self):
        self.fake_go(subset_mutant="go_red", whole_mutant="go_red")
        r = self.mutate(self.manifest(self.go_block()))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.narrow_line(r.stdout), self.expect_line(unnarrowed=1))
        r = self.mutate(self.manifest(self.go_block(test=f"{GO_TEST} {GO_NARROW}")), out=self.fresh_out())
        self.assertEqual((r.returncode, self.narrow_line(r.stdout)), (0, ""))  # a test: that picks its tests needs none

    def test_an_interrupt_after_a_subset_miss_is_invalid_not_the_subsets_survived(self):
        import mutate
        m = mutate.load_manifest(self.manifest(self.narrow_block()))[0]
        runner = mutate.Runner(None, mutate.Tree(str(self.wt)), self.out)
        tried = []

        def subset_survives_then_a_signal_lands(m, entries, test, out_name):
            tried.append(out_name)
            runner.stop = "interrupted by SIGTERM"
            return mutate.Attempt("SURVIVED", [], "gate GREEN", None, True, False)
        runner.attempt = subset_survives_then_a_signal_lands
        row = runner.process(m)
        self.assertEqual(tried, ["N-a.narrow"])
        self.assertEqual((row["result"], row["fell_back"]), ("INVALID", False))
        self.assertEqual(mutate._narrow_lines([row]), [self.expect_line(tried=1, invalid=1)])

    def test_a_subset_with_an_unlisted_unhandled_error_is_invalid_without_a_second_run(self):
        # WHY: no list names the error, so it is new; test: would stop on it the same way. A listed one is settled
        # per included spec by gate.py (test_gate: an --include run expects only the errors of its specs).
        def on_mutant(fixture):
            return [{"path": str(self.fe_file), "contains": "MUTANT", "use": text_replay(fixture)}]
        self.fake(npx={"argv": [{"has": ["--include"], "use": {"when": on_mutant("fe_unhandled"), **text_replay("fe_green")}}],
                       "when": on_mutant("fe_red"), **text_replay("fe_green")})
        r = self.mutate(self.manifest(self.narrow_block("F-a", narrow=FE_NARROW, test=FE_WHOLE, path=FE_REL,
                                                        old="'ORIGINAL'", new="'MUTANT'")))
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertEqual(["--include" in c["argv"] for c in self.calls("npx")], [True, True])
        self.assertEqual(self.narrow_line(r.stdout), self.expect_line(tried=1, invalid=1))

    def test_a_narrow_path_that_is_missing_or_goes_through_a_symlink_is_refused(self):
        app = self.wt / "angular-workspace/projects/frontend/src/app"
        (app / "linked").symlink_to(app, target_is_directory=True)
        for label, spec in {"missing": "missing.spec.ts", "through a symlink": "linked/site-content.spec.ts"}.items():
            with self.subTest(label):
                r = self.mutate(self.manifest(self.narrow_block(
                    "F-a", narrow=f"--include projects/frontend/src/app/{spec}", test=FE_WHOLE, path=FE_REL,
                    old="'ORIGINAL'", new="'MUTANT'")), out=self.fresh_out())
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertTrue(r.stdout.startswith("MUTATE TOOL-ERROR"), r.stdout)
        self.assertEqual(self.calls(), [])

    def test_a_project_config_that_collects_otherwise_refuses_narrow(self):
        import mutate
        root = str(self.wt)
        self.assertEqual((mutate._pytest_collect_problem(root), mutate._fe_collect_problem(root, "frontend")), (None, None))
        py = self.wt / "ai-service/pyproject.toml"
        py.write_text('[tool.pytest.ini_options]\ntestpaths = ["tests"]\nasyncio_mode = "strict"\nmarkers = [\n'
                      '    "integration: x",\n]\n\n[tool.ruff]\naddopts = "not pytest"\n', encoding="utf-8")
        self.assertIsNone(mutate._pytest_collect_problem(root))
        py.write_text('[tool.pytest.ini_options]\ntestpaths = ["tests"]\naddopts = "--ignore=tests/slow"\n', encoding="utf-8")
        self.assertIn("addopts", mutate._pytest_collect_problem(root))
        py.write_text('[tool.pytest.ini_options]\ntestpaths = ["tests"]\n', encoding="utf-8")
        (self.wt / "ai-service/tests/conftest.py").write_text("collect_ignore = ['test_slow.py']\n", encoding="utf-8")
        self.assertIn("conftest.py", mutate._pytest_collect_problem(root))
        target = {"builder": "@angular/build:unit-test", "options": {}}
        ng = self.wt / "angular-workspace/angular.json"

        def write_ng():
            ng.write_text(json.dumps({"projects": {"frontend": {"sourceRoot": "projects/frontend/src",
                                                               "architect": {"test": target}}}}), encoding="utf-8")
        write_ng()
        self.assertIsNone(mutate._fe_collect_problem(root, "frontend"))
        target["configurations"] = {"ci": {"exclude": ["**/slow/**"]}}
        write_ng()
        self.assertIn("exclude", mutate._fe_collect_problem(root, "frontend"))

    def test_an_in_tree_retry_writes_and_restores_the_mutant_for_each_run(self):
        def replay(fixture):
            return {**text_replay(fixture), "shell": ["cat", str(self.fe_file)]}

        def on_mutant(fixture):
            return [{"path": str(self.fe_file), "contains": "MUTANT", "use": replay(fixture)}]
        subset = FE_NARROW.split()[1]
        self.fake(npx={"argv": [{"has": ["--include", subset], "use": {"when": on_mutant("fe_green"), **replay("fe_green")}}],
                       "when": on_mutant("fe_red"), **replay("fe_green")})
        r = self.mutate(self.manifest(self.narrow_block("F-a", narrow=FE_NARROW, test=FE_WHOLE, path=FE_REL,
                                                        old="'ORIGINAL'", new="'MUTANT'")))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("KILLED=1", r.stdout.splitlines()[0])
        runs = [("--include" in c["argv"], "MUTANT" in c["shell"]) for c in self.calls("npx")]
        # the subset, then the whole project, then the killers alone: each unmutated first, then with the mutant
        self.assertEqual(runs, [(True, False), (True, True), (False, False), (False, True), (True, False), (True, True)])
        self.assertEqual(sha(self.fe_file), self.orig_fe)
        self.assert_clean_tree()


class JobGateTest(unittest.TestCase):
    """The gate alone: how many runs go at a time, in which order, and when the second docker run gives way."""

    def gate(self, n, queue=False):
        import mutate
        self.queue = queue
        return mutate.JobGate(n, lambda: self.queue)

    def start(self, jobs, order, docker=False):
        """Enter the gate from a thread; returns (entered, let_go) events."""
        entered, let_go = threading.Event(), threading.Event()

        def body():
            with jobs.job(order, docker):
                entered.set()
                let_go.wait(20)
        t = threading.Thread(target=body, daemon=True)
        t.start()
        self.addCleanup(t.join, 20)
        self.addCleanup(let_go.set)
        return entered, let_go

    def test_never_more_than_n_at_once_and_the_smallest_order_goes_next(self):
        jobs = self.gate(2)
        a, b = self.start(jobs, 5), self.start(jobs, 5)
        self.assertTrue(a[0].wait(10) and b[0].wait(10))
        late = self.start(jobs, 9)
        self.assertTrue(wait_until(lambda: len(jobs.waiting) == 1))
        early = self.start(jobs, 1)
        self.assertTrue(wait_until(lambda: len(jobs.waiting) == 2))
        self.assertFalse(late[0].wait(0.3) or early[0].is_set())
        a[1].set()
        self.assertTrue(early[0].wait(10))
        self.assertFalse(late[0].wait(0.3))
        b[1].set()
        self.assertTrue(late[0].wait(10))

    def test_only_a_second_docker_run_gives_way_to_other_processes(self):
        jobs = self.gate(3, queue=True)
        first = self.start(jobs, 0, docker=True)
        self.assertTrue(first[0].wait(10), "the first docker run must start however busy the machine is")
        plain = self.start(jobs, 0)
        self.assertTrue(plain[0].wait(10), "a run without docker takes no slot from anyone")
        second = self.start(jobs, 1, docker=True)
        self.assertFalse(second[0].wait(1.5))
        self.queue = False
        self.assertTrue(second[0].wait(10))


class OthersQueueTest(MutateHarness):
    def test_a_waiter_counts_and_a_holder_does_not(self):
        import mutate
        slots = self.tmp / "slots"
        old = os.environ.get("DOCKERSLOT_DIR")
        os.environ["DOCKERSLOT_DIR"] = str(slots)
        self.addCleanup(lambda: os.environ.pop("DOCKERSLOT_DIR") if old is None else os.environ.__setitem__("DOCKERSLOT_DIR", old))

        def wrapped(name):
            p = subprocess.Popen([sys.executable, str(MUTATE.parent / "dockerslot.py"), "--slots", "1", "--no-sweep", "--",
                                  "sh", "-c", f"touch {self.tmp / name}; sleep 60"], env=self.env, stderr=subprocess.DEVNULL)
            self.addCleanup(p.wait)
            self.addCleanup(p.terminate)
            return p
        self.assertFalse(mutate._others_queue_for_docker())
        holder = wrapped("held")
        self.assertTrue(wait_until((self.tmp / "held").exists))
        self.assertFalse(mutate._others_queue_for_docker())
        wrapped("second")
        self.assertTrue(wait_until(mutate._others_queue_for_docker))
        # WHY: this run's own second job may be the one that waits, and it must not give way to itself.
        fd = os.open(slots / "docker-all.lock", os.O_RDWR)
        self.addCleanup(os.close, fd)
        holder.terminate()
        self.assertTrue(wait_until((self.tmp / "second").exists))
        self.assertTrue(wait_until(lambda: not mutate._others_queue_for_docker()))


class ParallelRunTest(MutateHarness):
    def meet(self, n=2):
        """A fake go run on a mutant that leaves <pid> in a folder and says whether another run was there with it."""
        d = self.tmp / "meet"
        d.mkdir(exist_ok=True)
        wait = f"touch {d}/$$; i=0; while [ $i -lt 30 ]; do [ $(ls {d} | wc -l) -ge {n} ] && echo MET && exit; sleep 0.1; i=$((i+1)); done; rm {d}/$$; echo ALONE"
        self.fake(go={"when": [{"path": str(self.go_file), "contains": "MUTANT", "use": {**go_replay("go_red"), "shell": ["sh", "-c", wait]}}],
                      **go_replay("go_green")})

    def blocks(self, *names):
        olds = ('"ORIGINAL"', "package logger", "const V")
        return "".join(self.go_block(n, old=o, new=o + " // MUTANT", test=f"{GO_TEST} {GO_NARROW}") for n, o in zip(names, olds))

    def met(self):
        return [c["shell"].strip() for c in self.calls("go") if c.get("shell")]

    def test_two_go_mutants_run_together_and_the_report_keeps_manifest_order(self):
        self.meet()
        r = self.mutate(self.manifest(self.blocks("G-b", "G-a")))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.met(), ["MET", "MET"])
        s = json.loads(pathlib.Path(str(self.out) + ".summary.json").read_text(encoding="utf-8"))
        self.assertEqual(([m["name"] for m in s["mutations"]], s["jobs"], s["done"]), (["G-b", "G-a"], 2, True))

    def test_one_job_or_a_wrapper_with_one_slot_runs_them_one_by_one(self):
        self.meet()
        args = ["--tree", self.wt, "--manifest", self.manifest(self.blocks("G-a", "G-b"))]
        r = self.run_tool(MUTATE, *args, "--out", self.out, "--jobs", "1")
        self.assertEqual((r.returncode, self.met()), (0, ["ALONE", "ALONE"]), r.stdout + r.stderr)
        self.log_path.write_text("", encoding="utf-8")
        # INVARIANT: gate runs inside a wrapper reuse its slot, so a second job there would hold no slot of its own.
        r = self.run_tool(MUTATE.parent / "dockerslot.py", "--", sys.executable, MUTATE, *args, "--out", self.fresh_out())
        self.assertEqual((r.returncode, self.met()), (0, ["ALONE", "ALONE"]), r.stdout + r.stderr)

    def test_jobs_below_one_is_a_tool_error(self):
        r = self.mutate(self.manifest(self.go_block()), "--jobs", "0")
        self.assertEqual((r.returncode, r.stdout.startswith("MUTATE TOOL-ERROR")), (2, True), r.stdout)

    def test_no_go_run_ever_sees_a_mutant_written_into_the_tree(self):
        # WHY each side waits for the other: a go run looks for the mutant for 1.5 s and the mutant stays 1 s, so an overlap
        # that the tool allows is always seen, however the two happen to start.
        look = f"i=0; while [ $i -lt 15 ]; do grep MUTANT {self.fe_file} && exit; sleep 0.1; i=$((i+1)); done"
        self.fake(go={**go_replay("go_green"), "shell": ["sh", "-c", look]})
        self.fake_fe_on("MUTANT", "fe_red", sleep=1)
        body = self.go_block("G-a", test=f"{GO_TEST} --run ^TestNew") + self.fe_block("F-a") + self.go_block(
            "G-b", old="package logger", new="package logger // MUTANT", test=f"{GO_TEST} --run ^TestNew")
        r = self.mutate(self.manifest(body))
        self.assertIn("KILLED=1 SURVIVED=2 INVALID=0", r.stdout.splitlines()[0])
        seen = [c["shell"] for c in self.calls("go")]
        self.assertEqual((len(seen), [x for x in seen if "MUTANT" in x]), (3, []))
        self.assert_clean_tree()

    def test_a_crash_in_one_mutant_stops_the_others_and_reaches_the_awaiter(self):
        import mutate
        ms = mutate.load_manifest(self.manifest(self.blocks("G-a", "G-b", "G-c")))
        runner = mutate.Runner(None, mutate.Tree(str(self.wt)), self.out, 2)
        orig = mutate.gate._stop_reason
        self.addCleanup(setattr, mutate.gate, "_stop_reason", orig)

        def crash(m):
            if m.name == "G-a":
                raise KeyError("boom")
            wait_until(lambda: runner.stop)
            return {"name": m.name}
        runner.process = crash
        with self.assertRaises(KeyError):
            mutate._process_all(runner, ms, lambda rows: None)
        self.assertEqual(runner.stop, "stopped by KeyError")


class SlotPatienceTest(MutateHarness):
    """No docker slot is not a result, and not getting one once must not void the mutants after it."""

    def runner(self, verdicts, patience="1800", busy=True):
        import mutate
        m = mutate.load_manifest(self.manifest(self.go_block(test=f"{GO_TEST} --integ --run ^TestZZ")))[0]
        runner = mutate.Runner(argparse.Namespace(no_baseline=False), mutate.Tree(str(self.wt)), self.out)
        self.asked = []

        def run_gate(argv):
            self.asked.append(argv)
            v = verdicts.pop(0)
            return {"verdict": v, "out": "o", "tree": str(self.wt), "failed": ["TestZZFail"] if v == "RED" else [], "failures": [],
                    "build": [], "incomplete": [], "no_tests": [], "mode": "go",
                    "reasons": ["gave up after 300s waiting for a docker slot; 3/3 busy"] if v == "SLOT-TIMEOUT" else []}
        for obj, name, value in ((mutate.gate, "run_gate", run_gate),
                                 (mutate.gate.dockerslot, "holders", lambda d, pool, slots: ["x"] * (slots if busy else 0))):
            self.addCleanup(setattr, obj, name, getattr(obj, name))
            setattr(obj, name, value)
        os.environ["MUTATE_SLOT_PATIENCE_S"] = patience
        self.addCleanup(os.environ.pop, "MUTATE_SLOT_PATIENCE_S", None)
        return runner, m

    def test_it_keeps_trying_until_it_gets_a_slot(self):
        runner, m = self.runner(["SLOT-TIMEOUT", "SLOT-TIMEOUT", "GREEN", "SLOT-TIMEOUT", "RED"])
        self.assertEqual(runner.process(m)["result"], "KILLED")
        self.assertEqual(len(self.asked), 5)

    def test_out_of_patience_is_not_run_and_the_next_mutant_still_gets_its_baseline(self):
        runner, m = self.runner(["SLOT-TIMEOUT", "GREEN", "RED"], patience="0", busy=False)
        row = runner.process(m)
        self.assertEqual(row["result"], "INVALID")
        self.assertRegex(row["reason"], r"^not run: no slot in \d+s \(gave up after 300s waiting")
        self.assertEqual(runner.process(m)["result"], "KILLED")

    def test_out_of_patience_with_every_slot_still_busy_does_not_queue_again(self):
        runner, m = self.runner(["SLOT-TIMEOUT"], patience="0", busy=True)
        self.assertEqual([runner.process(m)["result"] for _ in range(3)], ["INVALID"] * 3)
        self.assertEqual(len(self.asked), 1)

    def test_an_explicit_max_wait_is_taken_as_it_is(self):
        import mutate
        runner, _ = self.runner(["SLOT-TIMEOUT"])
        m = mutate.load_manifest(self.manifest(self.go_block(test=f"{GO_TEST} --integ --run ^TestZZ --max-wait 5")))[0]
        self.assertEqual((runner.process(m)["result"], len(self.asked)), ("INVALID", 1))


class OneSlotPerGoRunTest(MutateHarness):
    """mutate.py counts one docker slot per Go run it starts beside another; gate.py must not borrow more for it."""

    def test_a_go_run_is_never_sliced_unless_the_mutant_asks_for_every_package(self):
        import mutate
        runner = mutate.Runner(None, types.SimpleNamespace(root=str(self.wt)), self.fresh_out())
        for test, want in (("go --integ --pkg ./internal/logger", 1), ("go --integ --pkg ./internal/logger --no-shard", 1),
                           ("go --all", 0), ("fe --project frontend", 0), ("ai --repo /r", 0)):
            with self.subTest(test), unittest.mock.patch.object(runner, "run_with_patience") as run:
                runner.run_test(tuple(test.split()), "m1")
                ns, argv = run.call_args[0]
                self.assertEqual(argv.count("--no-shard"), want)
                self.assertEqual(getattr(ns, "no_shard", False), bool(want))


class KillersAloneTest(MutateHarness):
    """A kill that only an unfiltered test: made has to happen again with just the tests that failed."""

    def test_a_kill_that_does_not_happen_again_is_invalid_and_names_the_tests(self):
        for alone, code, result in ((go_replay("go_red"), 0, "KILLED"), (GO_ZZ_GREEN, 2, "INVALID")):
            with self.subTest(result):
                self.fake(go={"argv": [{"has": ["-run", GO_RED_ALONE], "use": {
                                  "when": [{"path": str(self.go_file), "contains": "MUTANT", "use": alone}], **GO_ZZ_GREEN}}],
                              "when": [{"path": str(self.go_file), "contains": "MUTANT", "use": go_replay("go_red")}], **go_replay("go_green")})
                out = self.fresh_out()
                r = self.mutate(self.manifest(self.go_block()), out=out)
                self.assertEqual(r.returncode, code, r.stdout + r.stderr)
                row = json.loads(pathlib.Path(str(out) + ".summary.json").read_text(encoding="utf-8"))["mutations"][0]
                self.assertEqual((row["result"], row["confirm"]), (result, "KILLED" if result == "KILLED" else "SURVIVED"))
                self.assertIn("rerun of the killers alone:", out.read_text(encoding="utf-8"))
                if result == "INVALID":
                    self.assertIn("TestZZFail", row["reason"])
                    self.assertIn("they did not fail again", r.stdout)

    def test_a_test_line_that_picks_its_own_tests_is_not_repeated(self):
        r = self.mutate(self.manifest(self.go_block(test=f"{GO_TEST} {GO_NARROW}")))
        self.assertEqual((r.returncode, len(self.calls("go"))), (0, 2), r.stdout)

    def test_the_command_names_only_the_tests_that_newly_failed(self):
        import mutate
        go_fail = [{"name": n, "pkg": f"deepweave/backend-golang/internal/{p}"} for n, p in
                   (("TestA/x", "logger"), ("TestA/y", "logger"), ("TestB", "tag"), ("TestOld", "tag"))]
        known = {"new": ["TestA/x", "TestA/y", "TestB"]}
        s = {"tree": str(self.wt), "failures": go_fail, "known_red": known}
        want = ["--pkg", "./internal/logger", "--pkg", "./internal/tag", "--run", "^TestA$", "--run", "^TestB$"]
        for test, kept in (("go --pkg ./internal/logger --pkg=./internal/tag --integ", ["go", "--integ"]),
                           ("go --all --no-shard --timeout 30m", ["go", "--integ", "--timeout", "30m"])):
            self.assertEqual(mutate._killers_alone(tuple(test.split()), s), kept + want)
        fe = {"failures": [{"name": "projects/frontend/src/app/a.spec.ts > x > y"}, {"name": "projects/frontend/src/app/a.spec.ts > z"}]}
        self.assertEqual(mutate._killers_alone(("fe", "--project", "frontend"), fe),
                         ["fe", "--project", "frontend", "--include", "projects/frontend/src/app/a.spec.ts"])
        ai = {"failures": [{"name": "tests/test_a.py::T::test_x[1]"}, {"name": "tests/test_a.py::T::test_x[2]"}]}
        self.assertEqual(mutate._killers_alone(("ai",), ai), ["ai", "tests/test_a.py::T::test_x"])
        for mode, name in (("fe", "Unhandled error: boom"), ("ai", "tests/test_a.py")):
            self.assertIsNone(mutate._killers_alone((mode,), {"failures": [{"name": name}]}))


class TimedOutTest(MutateHarness):
    """vitest fails a test for taking 5 s, which a busy machine does by itself: such a run counts only what fails twice."""
    SPEC = "projects/frontend/src/app/site-content.spec.ts"
    REAL, SLOW, OTHER = f"{SPEC} > the value", f"{SPEC} > a slow one", f"{SPEC} > another"
    LIMIT = "Error: Test timed out in 5000ms."  # vitest 4.1.12's own first line
    ASSERTION = "AssertionError: expected 'MUTANT' to be 'ORIGINAL'"

    def play(self, *reds, **manifest):
        """process() rows for `reds`, what each run after a green baseline fails with: {test: message}, {} for green."""
        import mutate
        block = {"test": FE_TEST, "path": FE_REL, "old": "'ORIGINAL'", "new": "'MUTANT'", **manifest}
        narrow = f"narrow: {block.pop('narrow')}\n" if "narrow" in block else ""
        text = self.fe_block(**{k: v for k, v in block.items() if k != "known"}).replace("\nfile:", f"\n{narrow}file:")
        m = mutate.load_manifest(self.manifest(text))[0]
        runner = mutate.Runner(argparse.Namespace(no_baseline=False), mutate.Tree(str(self.wt)), self.fresh_out())
        left, self.runs = list(reds), []

        def run_gate(argv):
            out = argv[argv.index("--out") + 1]
            name = os.path.basename(out)[:-len(".out")]
            red = {} if name.startswith("baseline-") else left.pop(0)
            if not name.startswith("baseline-"):
                self.runs.append((name, [argv[i + 1] for i, a in enumerate(argv) if a == "--include"]))
            listed = block.get("known", ())
            return {"verdict": "RED" if set(red) - set(listed) else "GREEN", "out": out, "tree": str(self.wt), "mode": argv[0],
                    "failed": list(red), "failures": [{"name": n, "pkg": "", "lines": [msg, " at x"]} for n, msg in red.items()],
                    "known_red": {"new": [n for n in red if n not in listed]} if listed else None,
                    "build": [], "incomplete": [], "no_tests": [], "reasons": []}
        self.addCleanup(setattr, mutate.gate, "run_gate", mutate.gate.run_gate)
        mutate.gate.run_gate = run_gate
        row = runner.process(m)
        self.assertEqual(left, [], "every planned run was asked for")
        self.assertEqual(sha(self.fe_file), self.orig_fe)
        self.runner = runner
        return row

    def test_only_what_fails_twice_counts_once_a_test_timed_out(self):
        slow, real = {self.SLOW: self.LIMIT}, {self.REAL: self.ASSERTION}
        for first, second, result, killers in (
                ({**real, **slow}, real, "KILLED", [self.REAL]),
                ({**real, **slow, self.OTHER: self.ASSERTION}, real, "KILLED", [self.REAL]),
                (slow, slow, "KILLED", [self.SLOW]),                                # the mutant really hangs it
                (slow, {self.SLOW: self.ASSERTION}, "KILLED", [self.SLOW]),
                (slow, {}, "INVALID", []),
                (slow, {self.OTHER: self.LIMIT}, "INVALID", []),
                ({**slow, self.OTHER: self.ASSERTION}, {}, "INVALID", [])):         # what a slow test leaves breaks the next
            with self.subTest(first=list(first), second=list(second)):
                row = self.play(first, second)
                self.assertEqual((row["result"], row["killed_by"]), (result, killers), row["reason"])
                self.assertEqual(self.runs, [("M-a", [self.SPEC]), ("M-a.confirm", [self.SPEC])])
                if result == "INVALID":
                    self.assertRegex(row["reason"], r"^killed only in a run where tests timed out, by .*; run again: they did not fail again$")
        self.assertIn("another", self.play({**real, self.OTHER: self.LIMIT}, real)["confirm_reason"])

    def test_the_first_message_decides_and_a_plain_kill_is_not_repeated(self):
        hook = {self.SLOW: "Error: Hook timed out in 10000ms."}
        self.assertEqual(self.play(hook, {})["result"], "INVALID")
        for red, known in (({self.REAL: self.ASSERTION}, ()),
                           ({self.REAL: "AssertionError: expected 'Test timed out in 5000ms' to be null"}, ()),
                           ({self.REAL: self.ASSERTION, self.SLOW: self.LIMIT}, (self.SLOW,))):  # red before the mutant too
            with self.subTest(list(red.values())):
                self.assertEqual((self.play(red, known=known)["result"], len(self.runs)), ("KILLED", 1))

    def test_a_go_failure_that_names_a_time_limit_is_not_repeated(self):
        import mutate
        s = {"mode": "go", "failures": [{"name": "TestX", "lines": [self.LIMIT]}]}
        self.assertEqual(mutate._timed_out(s), [])

    def test_a_subset_that_only_timed_out_is_no_kill(self):
        whole = {"test": FE_WHOLE, "narrow": FE_NARROW}
        row = self.play({self.SLOW: self.LIMIT}, {}, **whole)
        self.assertEqual((row["result"], row["narrow_result"]), ("INVALID", "INVALID"), row["reason"])
        self.assertEqual([n for n, _ in self.runs], ["M-a.narrow", "M-a.narrow.confirm"])

    def test_a_whole_run_whose_failures_name_no_spec_file_is_repeated_whole(self):
        odd = {"a failure outside any spec file": self.ASSERTION}
        for first, second, result in (({**odd, self.SLOW: self.LIMIT}, {}, "INVALID"), (odd, {}, "INVALID"), (odd, odd, "KILLED")):
            with self.subTest(first=list(first), second=list(second)):
                row = self.play(first, second, test=FE_WHOLE)
                self.assertEqual((row["result"], row["killed_by"]), (result, list(second)), row["reason"])
                self.assertEqual(self.runs, [("M-a", []), ("M-a.confirm", [])])

    def test_a_whole_run_that_only_timed_out_does_not_vouch_for_the_subset(self):
        whole = {"test": FE_WHOLE, "narrow": FE_NARROW}
        real, slow = {self.REAL: self.ASSERTION}, {self.SLOW: self.LIMIT}
        row = self.play(real, slow, {}, **whole)
        self.assertEqual((row["result"], row["narrow_check"], self.runner.checked), ("INVALID", "INVALID", set()), row["reason"])
        self.assertEqual(self.runs[-1], ("M-a.confirm", [self.SPEC]))
        self.play(real, real, **whole)
        self.assertEqual([n for n, _ in self.runs], ["M-a.narrow", "M-a"], "a kill both runs made needs no third")
        row = self.play(real, {**real, **slow}, real, **whole)
        self.assertEqual((row["result"], row["killed_by"], len(self.runner.checked)), ("KILLED", [self.REAL], 1), row["reason"])


if __name__ == "__main__":
    unittest.main()
