# -*- coding: utf-8 -*-
"""run_kit.mjs and walk_lib.mjs in a real browser: kits written before the library keep working, new steps
fail fast but can still wait on purpose, and the shared helpers report what a walk relies on.

Usage: python3 -m unittest discover -s scripts/tests -p 'test_run_kit.py' -v
"""
import http.server
import json
import os
import pathlib
import re
import shutil
import signal
import struct
import subprocess
import tempfile
import threading
import time
import unittest

SCRIPTS = pathlib.Path(__file__).resolve().parent.parent
RUN_KIT = SCRIPTS / "run_kit.mjs"
WALK_LIB = SCRIPTS / "walk_lib.mjs"
REPO = pathlib.Path(os.environ.get("SEVEN_PHASE_PLAYWRIGHT_FROM", "~/Desktop/deepweave/deepweave/angular-workspace")).expanduser().parent
LOGIN = """async (page) => { await page.setContent('<div id="fp">ok</div>'); return { ok: true }; }"""


class FakeApp(http.server.BaseHTTPRequestHandler):
    logins = []

    def _send(self, body, ctype="application/json"):
        data = body.encode()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/api/v1/me":
            self._send(json.dumps({"authorization": self.headers.get("Authorization")}))
        else:
            self._send('<!doctype html><div id="ready">app</div>', "text/html")

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        FakeApp.logins.append(json.loads(body))
        self._send(json.dumps({"data": {"token": "tok-1", "user": {"id": "u1"}}}))

    def log_message(self, format, *args):
        pass


@unittest.skipUnless((REPO / "angular-workspace" / "node_modules" / "@playwright").exists(), "needs @playwright/test")
class KitCase(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.kit = self.tmp / "kit"
        self.kit.mkdir()
        (self.kit / "login.js").write_text(LOGIN)

    def step(self, name, src):
        (self.kit / name).write_text(src)

    def config(self, **cfg):
        (self.kit / "walk.config.json").write_text(json.dumps(cfg))

    def run_kit(self, *args, env=None):
        p = subprocess.run(["node", str(RUN_KIT), "--kit", str(self.kit), "--round", "r1", "--repo", str(REPO), *args],
                           capture_output=True, text=True, timeout=120, cwd=self.tmp, env={**os.environ, **(env or {})})
        summary = self.tmp / "r1" / "run" / "summary.json"
        return p, json.loads(summary.read_text()) if summary.exists() else {}

    def only_row(self, *args, env=None):
        p, summary = self.run_kit(*args, env=env)
        self.assertIn("steps", summary, p.stderr + p.stdout)
        self.assertEqual(len(summary["steps"]), 1)
        return summary["steps"][0]


class IndexCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = pathlib.Path(temp.name)
        self.kit = self.root / "kit"
        self.kit.mkdir()
        self.run_dir = self.root / "r1" / "run"
        self.run_dir.mkdir(parents=True)
        self.summary = self.run_dir / "summary.json"
        self.index = self.run_dir / "index.json"
        self.command = ["node", str(RUN_KIT), "--kit", str(self.kit), "--round", "r1", "--repo", str(self.root)]

    def query(self, *args):
        p = subprocess.run(["node", str(RUN_KIT), "--query", str(self.run_dir), *args],
                           text=True, capture_output=True, timeout=10)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)

    def replay(self, *args):
        return subprocess.run([*self.command, *args], cwd=self.root, capture_output=True, text=True, timeout=15)

    def fake_browser(self):
        # WHY: the real browser cannot expose the exact wait, viewport and route call sequence, or a deterministic pending goto.
        pw = self.root / "angular-workspace/node_modules/@playwright/test"
        pw.mkdir(parents=True)
        (self.kit / "login.js").write_text("async () => ({ok:true})")
        (pw / "index.js").write_text("""
          const fs = require('node:fs');
          const calls = [];
          const pause = () => new Promise(resolve => setTimeout(resolve, 3));
          let guard;
          const page = {
            calls, on() {}, url: () => 'http://example.test/', viewportSize: () => ({width:1280,height:800}),
            async route(p, g) { calls.push('guard'); guard = g; },
            async unroute() { calls.push('unguard'); guard = null; },
            async waitForLoadState(state, opts) { calls.push([state,opts.timeout]); await pause(); },
            async goto(url, opts) { calls.push(opts.waitUntil); await pause(); },
            locator: () => ({ evaluateAll: async () => ['one','two'], nth: () => ({focus: async () => calls.push('focus')}) }),
            keyboard: { async press(key) {
              calls.push(key);
              guard({request: () => ({method: () => 'POST', url: () => 'http://example.test/save'}),
                     abort: () => calls.push('abort')});
              await pause();
            }},
            async evaluate(fn) { if (String(fn).includes('activeElement')) return 'BODY'; calls.push('settle'); },
            async setViewportSize(v) { calls.push(v.width); await pause(); },
            async screenshot(opts) { fs.writeFileSync(opts.path, 'shot'); await pause(); },
          };
          const context = {setDefaultTimeout(){}, setDefaultNavigationTimeout(){}, newPage: async () => page,
                           storageState: async opts => fs.writeFileSync(opts.path, '{}')};
          exports.chromium = {launch: async () => ({newContext: async () => context, close: async () => {},
                                                   browserType: () => ({name: () => 'chromium'})})};
        """)


class IndexContract(IndexCase):
    def test_old_partial_evidence_nested_failures_and_missing_files_are_read_only(self):
        result = {"ok": True, "checks": {"top": False, "unknown": None}, "actual": {"top": 0},
                  "rows": [{"result": {"checks": {"saved": False}, "focusDrops": [{"button": "送出"}],
                                       "blockedWritesOther": ["POST /save"]}}, {"error": "not measured"}],
                  "errors": ["bad page"], "fails": ["assertion"], "problems": ["clipped"]}
        self.summary.write_text(json.dumps({"round": "r1", "steps": [
            {"n": 1, "step": "step-a.js", "status": "PASS", "seconds": 2.4, "result": result,
             "screenshots": [str(self.root / "gone.png")]},
            {"n": 2, "step": "step-b.js", "status": "ERROR", "error": "boom", "errorShot": str(self.run_dir / "error.png")},
            {"n": 3, "step": "step-c.js", "status": "DONE"}]}))
        (self.run_dir / "console.log").write_text("[error] a\n[error] a\n[pageerror] broke\n[warning] b\n")
        before = {f: f.read_bytes() for f in self.run_dir.iterdir()}
        idx = self.query()
        self.assertEqual(before, {f: f.read_bytes() for f in self.run_dir.iterdir()})
        self.assertEqual(idx["console"]["errorCount"], 3)
        self.assertEqual(idx["console"]["messages"]["[error] a"], 2)
        a, b, c = idx["steps"]
        self.assertEqual(a["seconds"], 2.4)
        self.assertEqual(a["status"], "PASS")
        self.assertEqual(set(a["missing"]), {"01-step-a.json", "../../gone.png"})
        self.assertIn("error.png", b["missing"])
        self.assertFalse(b["completed"])
        self.assertEqual(b["error"], "boom")
        self.assertIn("no boolean", c["reason"])
        f = a["findings"]
        self.assertIs(f["checks.top"], False)
        self.assertIsNone(f["checks.unknown"])
        self.assertEqual(f["actual"]["top"], 0)
        self.assertIs(f["rows.0.result.checks.saved"], False)
        self.assertEqual(f["rows.1.error"], "not measured")
        self.assertEqual(f["rows.0.result.focusDrops"], [{"button": "送出"}])
        self.assertEqual(f["rows.0.result.blockedWritesOther"], ["POST /save"])
        for key in ("errors", "fails", "problems"):
            self.assertEqual(f[key], result[key])

    def test_r17_queries_return_fields_without_220_character_truncation(self):
        contrast = {"light": {"title": {"ratioPixels": 3.8}}, "dark": {"title": {"ratioPixels": 4.5}}}
        layout = [{"width": 320, "result": {"fields": [{"inputToIdle": 10}]}}]
        results = [
            {"checks": {"bSent": True}, "prep": {"big": "x" * 300}, "db2": "off", "errors": []},
            {"s1": {"controls": [1], "masterDescribedBy": None}, "out": contrast, "fails": ["contrast"]},
            {"checks": {"visualOrder": False}, "ys": [12], "problems": [], "res": {"light": layout}},
            {"seconds": 103, "plainDrops": 0, "blockedWrites": ["POST /td"], "idleLines": 7,
             "prep": {"save": 200}, "focusDrops": [{"button": "登出", "crossed": "1280→1023"}]},
            {"a": {"toastsAtA": [], "bannerRect": [2]}, "back": {"bannerRect": [1]}, "covered": ["bar"],
             "errs": [], "rows": layout, "during": "pending"}]
        self.summary.write_text(json.dumps({"round": "r1", "fingerprint": {"found": True}, "steps": [
            {"n": i, "step": f"step-{i}.js", "status": "DONE", "result": r} for i, r in enumerate(results, 1)]}))
        self.assertEqual([r["result"] for r in self.query("--steps", "1,step-2.js", "--fields", "*")["steps"]], results[:2])
        fields = "checks,prep,db2,errors,s1.controls,s1.masterDescribedBy,out.*.*.ratioPixels,fails,ys,problems," \
                 "res.light.*.result.fields.*.inputToIdle,seconds,plainDrops,blockedWrites,idleLines,focusDrops," \
                 "a.toastsAtA,a.bannerRect,back.bannerRect,covered,errs,rows.*.width,rows.*.result,during"
        idx = self.query("--fields", fields)
        self.assertTrue(idx["fingerprint"]["found"])
        a, b, c, d, e = (row["values"] for row in idx["steps"])
        self.assertEqual(a, results[0])
        self.assertEqual(b["out.dark.title.ratioPixels"], 4.5)
        self.assertIsNone(b["s1.masterDescribedBy"])
        self.assertEqual(c["res.light.0.result.fields.0.inputToIdle"], 10)
        self.assertEqual(d, results[3])
        self.assertEqual(e["rows.0.result"], layout[0]["result"])
        self.assertEqual(e["back.bannerRect"], [1])
        self.assertEqual(e["during"], "pending")
        self.assertIn("prep", idx["steps"][-1]["absent"])

    def test_missing_kit_files_and_invalid_plan_still_indexed(self):
        p = self.replay("--steps", "step-a.js,step-b.js")
        self.assertEqual(p.returncode, 2)
        idx = self.query()
        self.assertEqual([r["status"] for r in idx["steps"]], ["NOT_RUN", "NOT_RUN"])
        for filename in ("login.js", "step-a.js", "step-b.js"):
            self.assertIn(str(self.kit / filename), idx["missing"])
        self.assertIn("summary.json", idx["missing"])
        plan = self.root / "bad.json"
        plan.write_text("{")
        p = self.replay("--plan", str(plan))
        self.assertEqual(p.returncode, 1)
        self.assertIn("SyntaxError", self.query()["fatal"])

    def test_timing_preserves_the_probe_sequence_and_keeps_unreturned_evidence(self):
        self.fake_browser()
        (self.kit / "step-focus.js").write_text("""
          async (page, walk) => {
            await walk.focusProbe('open', async () => {
              await walk.go('http://example.test/', {reload:true});
              await walk.shot('open');
            }, [840]);
            return {ok:true, calls:page.calls};
          }""")
        p = self.replay()
        self.assertEqual(p.returncode, 0, p.stderr)
        summary = json.loads(self.summary.read_text())
        row = summary["steps"][0]
        one = [["networkidle", 5000], "domcontentloaded", "focus"]
        self.assertEqual(row["result"]["calls"], ["guard"] + (one + ["Enter", "abort", "settle"] +
                         one + [839, "settle", 1280, "settle"]) * 2 + ["unguard"])
        timing = row["timing"]
        self.assertEqual(timing, json.loads((self.run_dir / "01-step-focus.json").read_text())["timing"])
        self.assertEqual(timing, self.query()["steps"][0]["timing"])
        self.assertEqual(summary["timing"], self.query()["timing"])
        self.assertGreater(summary["timing"]["focusMs"], 0)
        state, = timing["states"]
        self.assertEqual((state["state"], state["buttons"], state["entries"], state["reentries"]), ("open", 2, 4, 3))
        self.assertTrue(state["complete"])
        for key in ("networkIdleMs", "reloadMs", "keyMs", "viewportMs", "screenshotMs", "enterMs"):
            self.assertGreater(state[key], 0, key)
            self.assertEqual(timing[key], state[key])
        self.assertEqual(state["blockedWrites"], ["POST /save"])
        self.assertEqual(len(state["drops"]), 4)

    def test_timeout_and_unjudged_steps_do_not_change_exit_or_stdout(self):
        self.fake_browser()
        (self.kit / "step-a.js").write_text("""async (page, walk) => {
          await walk.focusProbe('stalled', () => new Promise(() => {}));
        }""")
        (self.kit / "step-b.js").write_text("async () => ({x:1})")
        p = self.replay("--step-timeout", "0.1")
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertRegex(p.stdout, r'DONE  02-step-b [0-9.]+s shots=0 \{"x":1\}')
        self.assertTrue(p.stdout.endswith("rerun: --steps step-a.js\n"))
        a, b = self.query()["steps"]
        self.assertIn("timeout 0.1s", a["error"])
        self.assertIn("01-step-a-ERROR.png", a["screenshots"])
        state, = a["timing"]["states"]
        self.assertFalse(state["complete"])
        self.assertGreater(state["enterMs"], 0)
        self.assertIsNone(state["buttons"])
        self.assertEqual(b["timing"]["states"], [])
        self.assertEqual(b["status"], "DONE")

    def test_sigterm_keeps_completed_interrupted_and_unstarted_steps_despite_old_summary(self):
        self.fake_browser()
        for name in "abc":
            (self.kit / f"step-{name}.js").write_text("async () => ({ok:true})")
        self.assertEqual(self.replay().returncode, 0)
        (self.kit / "step-b.js").write_text("""async (page, walk) => {
          await walk.shot('before-term');
          process.kill(process.pid, 'SIGTERM');
          await new Promise(() => {});
        }""")
        p = self.replay("--step-timeout", "3")
        self.assertEqual(p.returncode, -signal.SIGTERM, p.stderr)
        idx = self.query("--fields", "*")
        self.assertFalse(idx["complete"])
        self.assertEqual(idx["signal"], {"name": "SIGTERM", "step": 2})
        self.assertIn("summary.json", idx["missing"])
        a, b, c = idx["steps"]
        self.assertEqual([a["status"], b["status"], c["status"]], ["PASS", "INTERRUPTED", "NOT_RUN"])
        self.assertEqual(a["result"], {"ok": True})
        self.assertNotIn("result", c)
        self.assertIn("../before-term.png", b["screenshots"])
        self.assertIn(b["file"], b["missing"])

    def test_previous_same_round_matches_repeated_step_by_cfg_and_occurrence(self):
        self.fake_browser()
        js = self.kit / "step-a.js"
        js.write_text("async () => ({ok:false,checks:{saved:false}})")
        plan = self.root / "plan.json"

        def replay_plan(nums):
            plan.write_text(json.dumps([{"step": js.name, "cfg": {"i": n}} for n in nums]))
            return self.replay("--plan", str(plan))

        self.assertEqual(replay_plan([1, 2, 1]).returncode, 1)
        self.assertNotIn("previous", self.query())
        js.write_text("async () => ({ok:true,checks:{saved:true}})")
        self.assertEqual(replay_plan([2, 1, 1]).returncode, 0)
        changes = self.query()["previous"]["changes"]
        self.assertEqual([c["previousN"] for c in changes], [2, 1, 3])
        self.assertEqual(changes[0]["from"], "FAIL")
        self.assertEqual(changes[0]["to"], "PASS")
        self.assertIs(changes[0]["previousFindings"]["checks.saved"], False)

    def test_previous_ignores_future_and_other_engine_and_can_be_pinned_for_full_replays(self):
        for name, minute, engine in [("r0", 1, "chromium"), ("probe", 2, "chromium"), ("other", 3, "webkit"),
                                     ("r1", 4, "chromium"), ("later", 5, "chromium")]:
            dest = self.root / name / "run"
            dest.mkdir(parents=True, exist_ok=True)
            row = {"n": 1, "step": "step-a.js", "status": "PASS", "result": {"ok": True, "delta": minute}}
            (dest / "summary.json").write_text(json.dumps({
                "round": name, "kit": str(self.kit), "engine": engine, "steps": [row],
                "startedAt": f"2026-12-18T10:0{minute}:01Z", "finishedAt": f"2026-12-18T10:0{minute}:02Z"}))
        self.assertEqual(self.query()["previous"]["round"], "probe")
        old = self.query("--previous", str(self.root / "r0/run/summary.json"))["previous"]
        self.assertEqual(old["round"], "r0")
        self.assertEqual(old["changes"][0]["fields"], ["delta"])

    def test_setup_failure_does_not_reuse_old_evidence_or_hide_unrun_steps(self):
        self.fake_browser()
        (self.kit / "step-a.js").write_text("async () => ({ok:true})")
        self.assertEqual(self.replay().returncode, 0)
        (self.kit / "login.js").write_text("async () => { throw new Error('login rejected'); }")
        p = self.replay()
        self.assertEqual(p.returncode, 2)
        self.assertIn("SETUP FAILED: Error: login rejected", p.stdout)
        self.assertEqual(json.loads(self.summary.read_text())["steps"], [])
        idx = self.query("--fields", "*")
        self.assertIn("login rejected", idx["setupError"])
        self.assertFalse(idx["complete"])
        self.assertGreater(idx["setupTiming"]["screenshotMs"], 0)
        self.assertNotIn("result", idx["steps"][0])
        self.assertIn("01-step-a.json", idx["steps"][0]["missing"])
        (self.run_dir / idx["setupShot"]).unlink()
        self.assertIn("setup-FAIL.png", self.query()["missing"])


class AwaitContract(IndexCase):
    """--await answers for the run whose stdout file it is given, and only for that run."""

    def start(self, name, wait_ms=0, ok=True):
        # as a subagent launches a kit: in the background, its stdout in a file
        (self.kit / "step-a.js").write_text(
            "async () => { await new Promise(r => setTimeout(r, %d)); return {ok:%s}; }" % (wait_ms, str(ok).lower()))
        out = self.root / name
        fh = out.open("w")
        self.addCleanup(fh.close)
        proc = subprocess.Popen(self.command, cwd=self.root, stdout=fh, stderr=subprocess.STDOUT)

        def stop():
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=10)
        self.addCleanup(stop)
        return proc, out

    def await_run(self, out, max_s=60):
        return subprocess.run(["node", str(RUN_KIT), "--await", str(out), "--await-max", str(max_s)],
                              text=True, capture_output=True, timeout=90)

    def started_id(self, out):
        deadline = time.time() + 30
        while time.time() < deadline:
            m = re.search(r"^KIT START run=.+ id=(\S+)$", out.read_text(), re.M)
            if m:
                return m.group(1)
            time.sleep(0.05)
        self.fail("no KIT START line: " + out.read_text())

    def test_await_blocks_until_that_run_ends_and_exits_with_its_code(self):
        self.fake_browser()
        proc, out = self.start("bg.out", wait_ms=1200, ok=False)
        p = self.await_run(out)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertEqual(proc.wait(timeout=10), 1)
        self.assertRegex(p.stdout.splitlines()[0], r"^KIT ENDED id=\S+ exit=1 complete=\S+ started=\S+ finished=\S+ steps: FAIL=1 index=.+/r1/run/index\.json$")
        self.assertIn("rerun: --steps step-a.js", p.stdout)
        self.assertFalse((self.run_dir / "running.json").exists())
        self.assertEqual(json.loads(self.index.read_text())["runId"], self.started_id(out))

    def test_await_past_its_max_says_still_running_and_answers_on_the_next_call(self):
        self.fake_browser()
        proc, out = self.start("bg.out", wait_ms=3000)
        self.started_id(out)
        p = self.await_run(out, max_s=1)
        self.assertEqual(p.returncode, 124, p.stdout + p.stderr)
        self.assertTrue(p.stdout.startswith("KIT AWAIT-RUNNING id="), p.stdout)
        p = self.await_run(out)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn(" steps: PASS=1 ", p.stdout.splitlines()[0])

    def test_await_is_never_answered_with_an_earlier_run_of_the_same_round(self):
        self.fake_browser()
        _, out_a = self.start("a.out")
        self.assertEqual(self.await_run(out_a).returncode, 0)
        id_a = self.started_id(out_a)
        _, out_b = self.start("b.out", wait_ms=1500, ok=False)
        # asked at once: the index.json on disk is still run A's, and run B may not have printed a line yet
        p = self.await_run(out_b)
        id_b = self.started_id(out_b)
        self.assertNotEqual(id_a, id_b)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertTrue(p.stdout.startswith(f"KIT ENDED id={id_b} exit=1 "), p.stdout)
        stale = self.await_run(out_a)
        self.assertEqual(stale.returncode, 2, stale.stdout + stale.stderr)
        self.assertTrue(stale.stdout.startswith(f"KIT AWAIT-ENDED id={id_a} "), stale.stdout)
        self.assertIn(f"belongs to run {id_b}", stale.stdout)

    def test_a_killed_run_and_a_file_that_is_no_run_are_not_results(self):
        self.fake_browser()
        proc, out = self.start("bg.out", wait_ms=20000)
        run_id = self.started_id(out)
        proc.kill()
        proc.wait(timeout=10)
        marker = json.loads((self.run_dir / "running.json").read_text())
        self.assertEqual(marker["runId"], run_id)
        p = self.await_run(out)
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertTrue(p.stdout.startswith(f"KIT AWAIT-ENDED id={run_id} "), p.stdout)
        other = self.root / "not-a-run.txt"
        other.write_text("PASS  01-step-a 0.1s\n")
        p = self.await_run(other, max_s=1)
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertTrue(p.stdout.startswith("KIT AWAIT-NO-RUN "), p.stdout)

    def test_a_second_run_into_a_round_that_is_still_being_written_is_refused(self):
        self.fake_browser()
        proc, out_a = self.start("a.out", wait_ms=2500)
        id_a = self.started_id(out_a)
        b, out_b = self.start("b.out")
        self.assertEqual(b.wait(timeout=30), 2, out_b.read_text())
        self.assertTrue(out_b.read_text().startswith(f"KIT BUSY run={self.run_dir}: run {id_a} "), out_b.read_text())
        refused = self.await_run(out_b)
        self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
        self.assertIn("KIT BUSY", refused.stdout)
        p = self.await_run(out_a)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertTrue(p.stdout.startswith(f"KIT ENDED id={id_a} exit=0 "), p.stdout)
        self.assertEqual(proc.wait(timeout=10), 0)
        self.assertEqual([f.name for f in self.run_dir.glob("running.json*")], [])

    def test_of_many_starts_at_once_one_holds_the_round(self):
        self.fake_browser()
        # a killed run's marker is in the way, so every start has to clear it first
        (self.run_dir / "running.json").write_text(json.dumps({"runId": "dead", "pid": 2 ** 30, "startedAt": "2026-12-18T00:00:00Z"}))
        runs = [self.start(f"{i}.out", wait_ms=4000) for i in range(6)]
        codes = sorted(proc.wait(timeout=60) for proc, _ in runs)
        self.assertEqual(codes, [0, 2, 2, 2, 2, 2], [out.read_text() for _, out in runs])

    def test_a_marker_whose_pid_now_belongs_to_another_program_is_not_a_live_run(self):
        self.fake_browser()
        marker = {"runId": "old", "pid": os.getpid(), "startedAt": "2020-01-01T00:00:00Z"}  # this process is younger
        (self.run_dir / "running.json").write_text(json.dumps(marker))
        out = self.root / "old.out"
        out.write_text(f"KIT START run={self.run_dir} id=old\n")
        p = self.await_run(out, max_s=3)
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertTrue(p.stdout.startswith("KIT AWAIT-ENDED id=old "), p.stdout)
        self.assertEqual(self.replay().returncode, 0)

    def test_a_run_told_to_stop_is_not_over_until_its_process_is(self):
        self.fake_browser()
        # another SIGTERM listener, as Playwright's own cleanup is, holds the process a while after the index is saved
        (self.kit / "login.js").write_text(
            "async () => { process.on('SIGTERM', () => setTimeout(() => process.exit(143), 2500)); return {ok:true}; }")
        proc, out = self.start("bg.out", wait_ms=20000)
        deadline = time.time() + 30
        while not (self.run_dir / "console.log").exists() and time.time() < deadline:
            time.sleep(0.05)
        time.sleep(0.5)  # login.js has registered its listener
        proc.send_signal(signal.SIGTERM)
        while not self.index.exists() and time.time() < deadline:
            time.sleep(0.02)
        self.assertIsNone(json.loads(self.index.read_text())["exitCode"])
        p = self.await_run(out, max_s=1)
        self.assertEqual(p.returncode, 124, p.stdout + p.stderr)
        p = self.await_run(out)
        self.assertEqual(p.returncode, 143, p.stdout + p.stderr)
        self.assertIn(" exit=143 ", p.stdout.splitlines()[0])
        self.assertIn("INTERRUPTED 01-step-a", p.stdout)

    def test_a_file_that_several_runs_were_appended_to_answers_for_the_last(self):
        self.fake_browser()
        _, out_a = self.start("a.out")
        self.assertEqual(self.await_run(out_a).returncode, 0)
        _, out_b = self.start("b.out")
        self.assertEqual(self.await_run(out_b).returncode, 0)
        both = self.root / "both.out"
        both.write_text(out_a.read_text() + out_b.read_text())
        p = self.await_run(both)
        self.assertTrue(p.stdout.startswith(f"KIT ENDED id={self.started_id(out_b)} "), p.stdout)
        both.write_text(out_b.read_text() + "KIT START run=/nowhere id=half")  # no newline yet: not a line to act on
        p = self.await_run(both)
        self.assertTrue(p.stdout.startswith(f"KIT ENDED id={self.started_id(out_b)} "), p.stdout)

    def test_a_failure_far_above_the_tail_is_still_reported(self):
        self.fake_browser()
        (self.kit / "step-0.js").write_text("async () => ({ok:false})")
        for i in range(1, 31):
            (self.kit / f"step-{i:02}x.js").write_text("async () => ({ok:true})")
        _, out = self.start("bg.out")
        p = self.await_run(out)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("\nFAIL  01-step-0 ", p.stdout)
        self.assertLess(len(p.stdout.splitlines()), 25)

    def test_query_refuses_a_round_a_later_run_has_started_to_overwrite(self):
        self.fake_browser()
        _, out_a = self.start("a.out")
        self.assertEqual(self.await_run(out_a).returncode, 0)
        self.assertEqual(self.query()["runId"], self.started_id(out_a))
        proc, out_b = self.start("b.out", wait_ms=20000)
        id_b = self.started_id(out_b)
        for when in ("running", "killed"):
            with self.subTest(when):
                p = subprocess.run(["node", str(RUN_KIT), "--query", str(self.run_dir)], text=True, capture_output=True, timeout=10)
                self.assertEqual(p.returncode, 2, p.stdout)
                self.assertIn(f"run {id_b} has written here since", p.stderr)
            proc.kill()
            proc.wait(timeout=10)


class StepContract(KitCase):
    def test_step_written_before_the_library_keeps_the_long_default_timeout(self):
        # A live kit with a soft wait would flip results silently if the runner shortened its waits.
        self.step("step-old.js", "async (page) => { await page.locator('#missing').click(); return { ok: true }; }")
        row = self.only_row("--action-timeout", "1", "--step-timeout", "3")
        self.assertEqual(row["status"], "ERROR")
        self.assertIn("timeout 3s", row["error"])
        self.assertNotIn("1000ms", row["error"])

    def test_library_step_fails_a_missing_element_at_the_short_default(self):
        self.step("step-new.js", "async (page, walk) => { await page.locator('#missing').click(); return { ok: true }; }")
        row = self.only_row("--action-timeout", "1")
        self.assertEqual(row["status"], "ERROR")
        self.assertIn("Timeout 1000ms", row["error"])
        self.assertLess(row["seconds"], 8)

    def test_explicit_timeout_outlasts_the_short_default(self):
        # Slow things are real (generation, media): naming a timeout must still wait for them.
        self.step("step-late.js", """async (page, walk) => {
          await page.setContent('<script>setTimeout(() => { document.body.innerHTML = "<div id=late>here</div>"; }, 1500)</script>');
          await page.locator('#late').waitFor({ timeout: 6000 });
          return { ok: true };
        }""")
        self.assertEqual(self.only_row("--action-timeout", "1")["status"], "PASS")

    def test_cfg_override_reaches_a_library_step(self):
        self.step("step-cfg.js", """async (page, walk) => {
          const CFG = { x: 1, round: 'default' };
          return { ok: CFG.x === 5 && CFG.round === 'r1', x: CFG.x, round: CFG.round };
        }""")
        row = self.only_row("--cfg", '{"step-cfg.js":{"x":5}}')
        self.assertEqual(row["status"], "PASS", row)

    def test_failed_steps_are_listed_for_a_targeted_rerun(self):
        self.step("step-1.js", "async () => ({ ok: true })")
        self.step("step-2.js", "async () => ({ ok: false })")
        self.step("step-3.js", "async () => { throw new Error('boom'); }")
        p, _ = self.run_kit()
        self.assertEqual(p.returncode, 1)
        self.assertIn("rerun: --steps step-2.js,step-3.js", p.stdout)

    def test_a_clean_run_prints_no_rerun_line(self):
        self.step("step-1.js", "async () => ({ ok: true })")
        p, _ = self.run_kit()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertNotIn("rerun:", p.stdout)

    def test_wrong_tree_fingerprint_is_a_setup_failure(self):
        self.step("step-1.js", "async () => ({ ok: true })")
        p, summary = self.run_kit("--fingerprint", "#not-this-change", "--fingerprint-timeout", "2")
        self.assertEqual(p.returncode, 2)
        self.assertEqual(summary["steps"], [])
        self.assertIn("#not-this-change", summary["setupError"])
        idx = json.loads((self.tmp / "r1/run/index.json").read_text())
        self.assertEqual(idx["setupError"], summary["setupError"])
        self.assertEqual(idx["steps"][0]["status"], "NOT_RUN")
        self.assertEqual(idx["setupShot"], "setup-FAIL.png")
        self.assertGreater(idx["setupTiming"]["screenshotMs"], 0)

    def test_fingerprint_painted_after_login_returns_is_waited_for(self):
        # An app paints after login.js returns; a one-shot count() failed the right tree with exit 2 (history 11-27).
        (self.kit / "login.js").write_text("""async (page) => {
          await page.setContent('<script>setTimeout(() => { document.body.innerHTML = "<div id=fp-late>ok</div>"; }, 1500)</script>');
          return { ok: true };
        }""")
        self.step("step-1.js", "async () => ({ ok: true })")
        p, summary = self.run_kit("--fingerprint", "#fp-late")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertTrue(summary["fingerprint"]["found"])

    def test_unknown_device_is_a_setup_failure(self):
        self.step("step-1.js", "async () => ({ ok: true })")
        p, _ = self.run_kit("--device", "Nokia 3310")
        self.assertEqual(p.returncode, 2)
        self.assertIn("Nokia 3310", p.stderr + p.stdout)
        self.assertIn("Nokia 3310", json.loads((self.tmp / "r1/run/index.json").read_text())["fatal"])

    def test_device_brings_touch_and_its_viewport(self):
        self.step("step-d.js", """async (page) => ({
          ok: true,
          touch: await page.evaluate(() => navigator.maxTouchPoints),
          width: page.viewportSize().width,
          engine: page.context().browser().browserType().name(),
        })""")
        row = self.only_row("--engine", "chromium", "--device", "iPhone 14")
        self.assertGreater(row["result"]["touch"], 0)
        self.assertEqual(row["result"]["width"], 390)
        self.assertEqual(row["result"]["engine"], "chromium")

    def test_engine_flag_selects_webkit(self):
        self.step("step-e.js", "async (page) => ({ ok: true, engine: page.context().browser().browserType().name() })")
        p, summary = self.run_kit("--engine", "webkit")
        if p.returncode == 2:
            self.skipTest("webkit not launchable here: " + (p.stderr + p.stdout)[:200])
        self.assertEqual(summary["steps"][0]["result"]["engine"], "webkit")


class Measurements(KitCase):
    def walk(self, body, *args):
        self.step("step-m.js", "async (page, walk) => {\n" + body + "\n}")
        row = self.only_row(*args)
        self.assertEqual(row["status"], "PASS", row)
        return row["result"]

    def test_focus_probe_reports_a_button_that_removes_itself_and_one_lost_across_a_breakpoint(self):
        got = self.walk("""
          const HTML = `<style>@media (max-width: 840px) { #wide { display: none; } }</style>
            <button id="ok">stays</button>
            <button id="gone" onclick="this.remove()">removes itself</button>
            <button id="wide">wide only</button>`;
          const drops = await walk.focusProbe('s', () => page.setContent(HTML), [840]);
          return { ok: true, drops };
        """)
        by = {(d["button"], "crossed" in d) for d in got["drops"]}
        self.assertIn(("removes itself", False), by)
        self.assertIn(("wide only", True), by)
        self.assertFalse([d for d in got["drops"] if d["button"] == "stays"], got["drops"])
        self.assertEqual([d["crossed"] for d in got["drops"] if d["button"] == "wide only"], ["1280→839"])
        row = json.loads((self.tmp / "r1/run/index.json").read_text())["steps"][0]
        state, = row["timing"]["states"]
        self.assertEqual(state["drops"], got["drops"])
        self.assertEqual((state["buttons"], state["entries"], state["reentries"]), (3, 6, 5))
        self.assertGreater(state["keyMs"], 0)
        self.assertGreater(state["viewportMs"], 0)

    def test_focus_probe_defaults_to_the_configured_breakpoints(self):
        # A step that forgets the argument must not silently skip the viewport-crossing check.
        self.config(breakpoints=[840])
        got = self.walk("""
          const HTML = `<style>@media (max-width: 840px) { #wide { display: none; } }</style><button id="wide">wide only</button>`;
          return { ok: true, drops: await walk.focusProbe('s', () => page.setContent(HTML)) };
        """)
        self.assertEqual([d.get("crossed") for d in got["drops"]], ["1280→839"])

    def test_overflow_names_the_element_past_the_viewport_but_not_one_in_a_scroller(self):
        got = self.walk("""
          await page.setContent(`<body style="margin:0">
            <div id="rail" style="overflow-x:auto;width:200px"><div style="width:3000px;height:10px"></div></div>
            <div id="wide" style="width:2000px;height:10px"></div></body>`);
          const dirty = await walk.overflow();
          await page.setContent('<body style="margin:0"><div style="width:100px;height:10px"></div></body>');
          return { ok: true, dirty, clean: await walk.overflow() };
        """)
        self.assertTrue(got["dirty"]["overflowing"])
        names = [o["el"] for o in got["dirty"]["offenders"]]
        self.assertTrue(any("#wide" in n for n in names), names)
        self.assertFalse(any("#rail" in n for n in names), names)
        self.assertFalse(got["clean"]["overflowing"])
        self.assertEqual(got["clean"]["offenders"], [])

    def test_overflow_ignores_a_closed_drawer_and_lists_only_the_outermost_offender(self):
        # Real page: a closed off-canvas sidebar and its children filled the list while nothing overflowed.
        got = self.walk("""
          await page.setContent(`<body style="margin:0">
            <aside id="drawer" style="position:fixed;left:1300px;top:0;width:300px;height:100px"><a id="link" style="display:block;height:10px">x</a></aside>
            <div id="anchor" style="position:absolute;left:-1px;width:1px;height:1px"></div>
            </body>`);
          const closed = await walk.overflow();
          await page.setContent(`<body style="margin:0">
            <div id="outer" style="width:2000px;height:20px"><div id="inner" style="width:1900px;height:10px"></div></div>
            </body>`);
          return { ok: true, closed, nested: await walk.overflow() };
        """)
        self.assertEqual(got["closed"]["offenders"], [])
        self.assertEqual([o["el"] for o in got["nested"]["offenders"]], ["div#outer"])

    def test_hit_names_what_covers_a_button(self):
        got = self.walk("""
          await page.setContent(`<button id="b" style="position:absolute;left:10px;top:10px;width:80px;height:40px">x</button>
            <button id="free" style="position:absolute;left:200px;top:10px;width:80px;height:40px">y</button>
            <div id="overlay" style="position:absolute;left:0;top:0;width:150px;height:150px"></div>`);
          return { ok: true, covered: await walk.hit('#b'), free: await walk.hit('#free') };
        """)
        self.assertFalse(got["covered"]["ok"])
        self.assertIn("#overlay", got["covered"]["covering"])
        self.assertTrue(got["free"]["ok"])

    def test_rect_and_style_read_the_element_and_a_missing_one_is_null_not_a_wait(self):
        got = self.walk("""
          await page.setContent('<div id="box" style="position:absolute;left:5px;top:6px;width:70px;height:20px;color:rgb(1, 2, 3)"></div>');
          return { ok: true, rect: await walk.rect('#box'), style: await walk.style('#box', ['color']), none: await walk.rect('#nope') };
        """, "--action-timeout", "30")
        self.assertEqual(got["rect"], {"x": 5, "y": 6, "w": 70, "h": 20})
        self.assertEqual(got["style"], {"color": "rgb(1, 2, 3)"})
        self.assertIsNone(got["none"])

    def test_shot_clips_to_the_element_and_lands_in_the_round_listed_by_the_runner(self):
        self.step("step-s.js", """async (page, walk) => {
          await page.setContent('<div id="box" style="width:100px;height:50px;background:red"></div>');
          return { ok: true, el: await walk.shot('el', '#box'), view: await walk.shot('view') };
        }""")
        row = self.only_row()
        self.assertEqual(row["status"], "PASS", row)

        def width(path):
            return struct.unpack(">I", pathlib.Path(path).read_bytes()[16:20])[0]

        self.assertEqual(width(row["result"]["el"]), 100)
        self.assertEqual(width(row["result"]["view"]), 1280)
        self.assertEqual(sorted(pathlib.Path(s).name for s in row["screenshots"]), ["el.png", "view.png"])
        self.assertGreater(row["timing"]["screenshotMs"], 0)

    def test_sql_goes_to_the_configured_container_and_database(self):
        # The walk database is separate on purpose; a helper that hits the shared dev DB reads the wrong rows.
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        calls = self.tmp / "docker-args"
        fake = bin_dir / "docker"
        fake.write_text(f'#!/bin/bash\nprintf "%s\\n" "$@" > {calls}\necho "1|x"\n')
        fake.chmod(0o755)
        self.config(pg="my-pg", db="walkdb")
        self.step("step-q.js", "async (page, walk) => ({ ok: true, out: walk.sql('SELECT 1') })")
        row = self.only_row(env={"PATH": f"{bin_dir}:{os.environ['PATH']}"})
        self.assertEqual(row["result"]["out"], "1|x", row)
        args = calls.read_text().split("\n")
        self.assertEqual(args[:3], ["exec", "-i", "my-pg"])
        self.assertEqual(args[args.index("-d") + 1], "walkdb")
        self.assertEqual(args[args.index("-c") + 1], "SELECT 1")
        self.assertIn("ON_ERROR_STOP=1", args)


class AgainstAnApp(KitCase):
    def setUp(self):
        super().setUp()
        FakeApp.logins = []
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeApp)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.shutdown)
        self.origin = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.config(app=self.origin, api=self.origin)

    def test_sign_in_is_in_place_before_the_page_loads_and_api_calls_carry_the_token(self):
        self.step("step-a.js", """async (page, walk) => {
          await walk.signIn('viewer@example.test');
          await walk.go('/', '#ready');
          return {
            ok: true,
            token: await page.evaluate(() => localStorage.getItem('dw_token')),
            user: await page.evaluate(() => localStorage.getItem('dw_user')),
            me: await walk.api('/api/v1/me'),
          };
        }""")
        row = self.only_row()
        self.assertEqual(row["status"], "PASS", row)
        self.assertEqual(row["result"]["token"], "tok-1")
        self.assertEqual(json.loads(row["result"]["user"]), {"id": "u1"})
        self.assertEqual(row["result"]["me"]["body"]["authorization"], "Bearer tok-1")
        self.assertEqual(FakeApp.logins[0]["email"], "viewer@example.test")
        self.assertTrue(FakeApp.logins[0]["password"])

    def test_loading_a_path_again_in_the_same_step_must_say_reload(self):
        # go() is a full page load; one review recorded the second load of a room as an in-app "back" (history 11-27).
        self.step("step-a.js", """async (page, walk) => {
          await walk.go('/room/a', '#ready');
          await walk.go('/list', '#ready');
          await walk.go('/room/a?from=list', '#ready');
          return { ok: true };
        }""")
        row = self.only_row()
        self.assertEqual(row["status"], "ERROR", row)
        self.assertIn("/room/a", row["error"])
        self.assertIn("reload: true", row["error"])

    def test_an_explicit_reload_or_a_new_step_may_load_the_path_again(self):
        self.step("step-a.js", """async (page, walk) => {
          await walk.go('/room/a', '#ready');
          await walk.go('/room/a', '#ready', { reload: true });
          await walk.go('/room/a', { waitFor: '#ready', reload: true });
          return { ok: true };
        }""")
        self.step("step-b.js", "async (page, walk) => { await walk.go('/room/a', '#ready'); return { ok: true }; }")
        p, summary = self.run_kit()
        self.assertEqual([s["status"] for s in summary["steps"]], ["PASS", "PASS"], p.stdout + p.stderr)
        for row in summary["steps"]:
            self.assertGreater(row["timing"]["reloadMs"], 0)
            self.assertGreater(row["timing"]["networkIdleMs"], 0)

    def test_failed_sign_in_is_an_error_not_an_anonymous_walk(self):
        self.step("step-a.js", "async (page, walk) => { await walk.signIn('x@example.test'); return { ok: true }; }")
        self.config(app=self.origin, api="http://127.0.0.1:1")
        row = self.only_row()
        self.assertEqual(row["status"], "ERROR")

    def test_node_probe_reuses_the_session_run_kit_saved(self):
        (self.kit / "login.js").write_text("""async (page, walk) => {
          await walk.signIn('viewer@example.test');
          await walk.go('/', '#ready');
          return { ok: true };
        }""")
        self.step("step-1.js", "async () => ({ ok: true })")
        p, _ = self.run_kit()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        logins_after_kit = len(FakeApp.logins)
        probe = self.tmp / "probe.mjs"
        probe.write_text(f"""
          import {{ launch }} from {json.dumps(str(WALK_LIB))};
          const {{ page, walk, close }} = await launch({{ kit: process.argv[2], round: 'r1', repo: process.argv[3] }});
          await page.goto(walk.cfg.app + '/');
          console.log(await page.evaluate(() => localStorage.getItem('dw_token')));
          await close();
        """)
        out = subprocess.run(["node", str(probe), str(self.kit), str(REPO)], capture_output=True, text=True, timeout=60, cwd=self.tmp)
        self.assertEqual(out.stdout.strip(), "tok-1", out.stderr)
        self.assertEqual(len(FakeApp.logins), logins_after_kit)


if __name__ == "__main__":
    unittest.main()
