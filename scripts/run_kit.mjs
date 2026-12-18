#!/usr/bin/env node
// Replays a walk kit (assets/walk-kit.md) in one process: login.js, then each step-*.js, on one page.
// The model reads summary.json and the screenshots afterwards instead of driving every step itself.
//
//   node run_kit.mjs --kit <kit dir> --round round5 [--steps step-01-drawer.js,step-13-...js | --plan plan.json]
//                    [--cfg '{"step-03-depart-threshold.js":{"motion":"reduce"}}'] [--base-url http://localhost:4312]
//                    [--fingerprint '<css selector>' [--fingerprint-timeout 15]] [--viewport 1280x800] [--headed] [--trace] [--step-timeout 240]
//                    [--action-timeout 10] [--engine chromium|webkit|firefox] [--device 'iPhone 14'] [--api <origin>]
//                    [--repo <repo root>] [--evidence <dir>]
//
// plan.json: [{"step": "step-03-depart-threshold.js", "cfg": {"motion": "reduce"}}, ...] — the same step may repeat.
// Output: <evidence>/<round>/run/{summary.json,<n>-<step>.json,console.log[,trace.zip]}; stdout starts with
// `KIT START run=<run dir> id=<run id>`, then one line per step, ending with a `rerun: --steps a,b` line when any failed.
// Exit: 0 every step ok; 1 a step failed, threw, or returned ok:false; 2 setup failed (browser, login, fingerprint, files).
//
//   node run_kit.mjs --await <file that run's stdout goes to> [--await-max 165]
//
// Waits, in one blocking call, for a run started in the background, then prints `KIT ENDED id=… exit=N steps: …`,
// what that run printed, and exits with its code. The file is the one the background launch named (`Output is being
// written to: …`) or your own `> file` redirect. Past --await-max seconds it prints `KIT AWAIT-RUNNING` and exits
// 124: call it again. `KIT AWAIT-ENDED` (exit 2): the run died without a result. `KIT AWAIT-NO-RUN` (exit 2): the
// file never showed a `KIT START` line. A --steps rerun into the same round is told apart by its run id. Give every
// launch a file of its own: until a reused one is truncated it still names the run before, whose start and finish
// times `KIT ENDED` prints.
// One run per round at a time: a second one while the first is alive prints `KIT BUSY` and exits 2, since both
// write the same summary.json, step files and screenshots.
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { isDeepStrictEqual } from 'node:util';
import { performance } from 'node:perf_hooks';
import { DEFAULT_ACTION_TIMEOUT_MS, PLAYWRIGHT_DEFAULT_TIMEOUT_MS, launch, measure, startTiming } from './walk_lib.mjs';

function arg(name, def) {
  const i = process.argv.indexOf(`--${name}`);
  if (i < 0) return def;
  const v = process.argv[i + 1];
  return v === undefined || v.startsWith('--') ? true : v;
}

// WHY 165: a subagent's foreground command is moved to the background at 180 s, which would leave the wait running
// unseen and the caller guessing again.
const AWAIT_DEFAULT_MAX_S = 165;
// WHY 60: the first stdout line comes after Node has loaded Playwright, seconds on a loaded machine.
const AWAIT_START_GRACE_S = 60;
const AWAIT_TAIL_LINES = 20;
if (arg('await')) process.exit(await awaitRun(String(arg('await')), Number(arg('await-max', AWAIT_DEFAULT_MAX_S))));

if (arg('query')) {
  // WHY: a large query piped to a file must drain stdout before Node exits.
  try {
    const text = JSON.stringify(query(arg('query')), null, 2);
    await new Promise((resolve) => process.stdout.write(text + '\n', resolve));
  } catch (e) { console.error(e.message); process.exit(2); }
  process.exit(0);
}

const kit = path.resolve(arg('kit', ''));
const round = arg('round', '');
if (!arg('kit') || !round) {
  console.error('usage: --kit <dir> --round <name> [--steps a,b | --plan plan.json] (see header)');
  process.exit(2);
}
// WHY: evidence defaults to the kit's parent because the kit scripts already write screenshots to
// <walk dir>/<round>/ — the summary must sit next to the pictures it points at.
const evidence = path.resolve(arg('evidence', path.dirname(kit)));
const roundDir = path.join(evidence, round);
const runDir = path.join(roundDir, 'run');
fs.mkdirSync(runDir, { recursive: true });

// INVARIANT: running.json is in place before `KIT START` is printed, and index.json is written before running.json
// goes. A waiter that has read the line therefore finds a live marker or this run's index, never a gap between.
const runId = `${Date.now().toString(36)}-${process.pid}`;
const runningFile = path.join(runDir, 'running.json');
claimRound();
console.log(`KIT START run=${runDir} id=${runId}`);
const summary = { round, kit, runId, engine: arg('engine'), device: arg('device') || null, startedAt: new Date().toISOString(), steps: [] };
const started = performance.now();
let plan = [];
let active, fatal, signal, setupTimer, consoleLog, savedJSON;
const logErrors = [];
const failedEvidence = [];
if (arg('trace')) summary.trace = 'trace.zip';
const summaryFile = path.join(runDir, 'summary.json');
process.on('uncaughtExceptionMonitor', (e) => { fatal = String(e?.stack || e); });
process.once('exit', (code) => saveIndex(code));
process.once('SIGTERM', () => {
  signal = { name: 'SIGTERM', step: active?.row.n ?? null };
  saveIndex(null);
  // INVARIANT: leave Playwright's own SIGTERM cleanup and exit status alone, or restore the default signal action.
  if (!process.listenerCount('SIGTERM')) process.kill(process.pid, 'SIGTERM');
});
// WHY: --steps often overwrites the same round. Never infer this run's plan from leftover numbered files.
const prior = readSummary(summaryFile);

function saveIndex(exitCode) {
  try {
    // WHY: compare the JSON that was actually saved. Some kits return objects with getters or a custom toJSON.
    const data = savedJSON ? JSON.parse(savedJSON) : { ...summary, steps: [...summary.steps] };
    const { steps } = data;
    if (active) {
      const { row, before, timer } = active;
      const timing = timer.snapshot();
      let screenshots = [];
      try { screenshots = changedShots(before); } catch (e) { failedEvidence.push(e.message); }
      steps.push({ n: row.n, step: row.step, cfg: row.cfg, timing, seconds: timing.elapsedMs / 1000, status: 'INTERRUPTED',
        error: row.error || fatal || signal?.name || `exit ${exitCode}`, screenshots });
    }
    if (Array.isArray(plan)) {
      for (const p of plan.slice(steps.length)) {
        steps.push({ n: steps.length + 1, step: String(p?.step ?? '?'), cfg: p?.cfg, status: 'NOT_RUN' });
      }
    }
    data.setupTiming ??= setupTimer?.snapshot();
    data.timing ??= totalTiming(data);
    const index = makeIndex(runDir, data, { written: !!savedJSON, logErrors, prior, signal, fatal, exitCode });
    if (!consoleLog) failedEvidence.push('console.log');
    index.missing.push(...failedEvidence.filter((f) => !index.missing.includes(f)));
    const file = path.join(runDir, 'index.json');
    fs.writeFileSync(`${file}.${process.pid}`, JSON.stringify(index, null, 2));
    fs.renameSync(`${file}.${process.pid}`, file);
  } catch (e) {
    // INVARIANT: an index failure must not turn a failed kit green or change its exit code.
    console.error(`index.json: ${e.message}`);
  }
  // INVARIANT: the marker goes only when the process is really leaving. On SIGTERM this index is a safeguard written
  // while Playwright still cleans up; a waiter let through there would report a run that is not over.
  if (exitCode === null) return;
  try {
    if (readJSONFile(runningFile)?.runId === runId) fs.unlinkSync(runningFile);
  } catch { /* a dead pid tells a waiter the same */ }
}

// INVARIANT: a hard link either fails or puts the whole marker in place, so two starts can never both hold a round
// and no reader sees half a marker.
function claimRound() {
  const mine = `${runningFile}.${process.pid}`;
  fs.writeFileSync(mine, JSON.stringify({ runId, pid: process.pid, startedAt: new Date().toISOString() }));
  for (;;) {
    try {
      fs.linkSync(mine, runningFile);
      fs.unlinkSync(mine);
      return;
    } catch (e) { if (e.code !== 'EEXIST') throw e; }
    const holder = readJSONFile(runningFile);
    if (holder && pidAlive(holder.pid) && isThatRun(holder)) {
      fs.unlinkSync(mine);
      console.log(`KIT BUSY run=${runDir}: run ${holder.runId} (pid ${holder.pid}, since ${holder.startedAt}) is still writing this round; wait for it with --await, or pass another --round`);
      process.exit(2);
    }
    const dead = `${mine}.dead`;
    try { fs.renameSync(runningFile, dead); } catch (e) { if (e.code === 'ENOENT') continue; throw e; }
    // WHY: two starts can both find the dead marker, and the slower one may have moved away the faster one's new one.
    const moved = readJSONFile(dead);
    if (moved && moved.runId !== holder?.runId) { try { fs.linkSync(dead, runningFile); } catch { /* already replaced */ } }
    fs.unlinkSync(dead);
  }
}

function readJSONFile(file) {
  try { return JSON.parse(fs.readFileSync(file, 'utf8')); } catch { return null; }
}

function pidAlive(pid) {
  try { process.kill(pid, 0); return true; } catch (e) { return e.code === 'EPERM'; }
}

// WHY: a killed run leaves its marker, and its pid can go to another program, which would read as still running for
// as long as that program lives. A process born after the marker was written is not the one that wrote it.
function isThatRun({ pid, startedAt }) {
  try {
    const born = Date.parse(execFileSync('ps', ['-o', 'lstart=', '-p', String(pid)],
      { encoding: 'utf8', env: { ...process.env, LC_ALL: 'C' }, stdio: ['ignore', 'pipe', 'ignore'] }).trim());
    return !(born > Date.parse(startedAt) + 2000);
  } catch { return true; }
}

async function awaitRun(file, maxS) {
  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const max = Number.isFinite(maxS) && maxS > 0 ? maxS : AWAIT_DEFAULT_MAX_S;
  const deadline = Date.now() + max * 1000;
  const graceEnd = Date.now() + Math.min(AWAIT_START_GRACE_S, max) * 1000;
  const stdoutOf = () => { try { return fs.readFileSync(file, 'utf8'); } catch { return ''; } };
  let start;
  for (;;) {
    const text = stdoutOf();
    // WHY the stdout file, not the round directory: --steps reruns reuse a round, so the directory alone cannot
    // tell this run's index.json from the one before it. Only an index carrying this line's id is reported. The last
    // line counts (a file appended to holds several runs), and only once its newline is there.
    start = [...text.matchAll(/^KIT START run=(.+) id=(\S+)\r?\n/gm)].at(-1);
    if (start) break;
    if (Date.now() >= graceEnd || /^KIT BUSY .*\n/m.test(text)) {
      console.log(`KIT AWAIT-NO-RUN ${file}: no "KIT START" line; pass the file that run's stdout goes to`);
      for (const line of text.trim().split('\n').slice(-5)) if (line) console.log(line);
      return 2;
    }
    await sleep(250);
  }
  const [, dir, id] = start;
  let sameProcess;
  for (;;) {
    const marker = readJSONFile(path.join(dir, 'running.json'));
    if (!(marker?.runId === id && pidAlive(marker.pid) && (sameProcess ??= isThatRun(marker)))) break;
    if (Date.now() >= deadline) {
      console.log(`KIT AWAIT-RUNNING id=${id} run=${dir}: still running after ${max}s, call --await again`);
      return 124;
    }
    await sleep(250);
  }
  const index = readJSONFile(path.join(dir, 'index.json'));
  if (index?.runId !== id) {
    const now = index?.runId ? `index.json there belongs to run ${index.runId}` : 'no index.json there';
    console.log(`KIT AWAIT-ENDED id=${id} run=${dir}: the run ended without leaving its result (${now}); not a result`);
    return 2;
  }
  const tally = {};
  for (const s of index.steps || []) tally[s.status] = (tally[s.status] || 0) + 1;
  const steps = Object.entries(tally).map(([k, n]) => `${k}=${n}`).join(' ') || 'none';
  console.log(`KIT ENDED id=${id} exit=${index.exitCode} complete=${index.complete} started=${index.startedAt} finished=${index.finishedAt} steps: ${steps} index=${path.join(dir, 'index.json')}`);
  // WHY: the tail alone could drop an early failure, and steps that never ran print no line of their own.
  const lines = stdoutOf().trim().split('\n');
  const last = lines.length - AWAIT_TAIL_LINES;
  for (const [i, line] of lines.entries()) if (i >= last || /^(FAIL|ERROR|SETUP FAILED)\b/.test(line)) console.log(line);
  for (const s of index.steps || []) if (!s.completed && s.status !== 'ERROR') console.log(`${s.status} ${tagOf(s)} ${s.reason || ''}`.trim());
  return Number.isInteger(index.exitCode) ? index.exitCode : 1;
}

function totalTiming(data) {
  const elapsedMs = Math.round(performance.now() - started);
  const focusMs = Math.round(data.steps.reduce((ms, row) => ms + (row.timing?.focusMs || 0), data.setupTiming?.focusMs || 0));
  return { elapsedMs, focusMs, focusPercent: elapsedMs ? Math.round(1000 * focusMs / elapsedMs) / 10 : null };
}

const cfgAll = arg('cfg') ? JSON.parse(arg('cfg')) : {};
if (arg('plan')) plan = JSON.parse(fs.readFileSync(arg('plan'), 'utf8'));
else {
  const s = arg('steps', 'all');
  const names = s === 'all' || s === true
    ? fs.readdirSync(kit).filter((f) => /^step-.*\.js$/.test(f)).sort()
    : String(s).split(',').map((x) => x.trim()).filter(Boolean);
  plan = names.map((step) => ({ step }));
}
plan = plan.map((p) => ({ ...p, cfg: { ...(cfgAll[p.step] || {}), ...(p.cfg || {}) } }));
for (const p of [{ step: 'login.js' }, ...plan]) {
  if (!fs.existsSync(path.join(kit, p.step))) {
    fatal = `missing ${p.step} in ${kit}`;
    console.error(fatal);
    process.exit(2);
  }
}

// INVARIANT: kit scripts stay single function expressions, `async (page, walk) => {...}`; `async (page) => {...}`
// from kits older than walk_lib.mjs still runs. The runner only appends an Object.assign after the single-line
// `const CFG = {...};`; a multi-line CFG is left alone (the step then runs on its defaults).
function load(file, cfg) {
  let src = fs.readFileSync(path.join(kit, file), 'utf8').trim().replace(/;\s*$/, '');
  src = src.replace(/^(\s*const CFG = \{.*\};.*)$/m, '$1\n  Object.assign(CFG, globalThis.__WALK_CFG__ || {});');
  globalThis.__WALK_CFG__ = cfg;
  // eslint-disable-next-line no-new-func
  return new Function(`return (${src}\n);`)();
}

function pngs() {
  const out = new Map();
  const walk = (d) => {
    if (!fs.existsSync(d)) return;
    for (const e of fs.readdirSync(d, { withFileTypes: true })) {
      const p = path.join(d, e.name);
      if (e.isDirectory()) { if (p !== runDir) walk(p); } else if (/\.png$/i.test(e.name)) out.set(p, fs.statSync(p).mtimeMs);
    }
  };
  walk(roundDir);
  return out;
}

function changedShots(before) {
  return [...pngs()].filter(([f, m]) => before.get(f) !== m).map(([f]) => f);
}

function brief(v, n = 220) {
  const s = typeof v === 'string' ? v : JSON.stringify(v);
  return s && s.length > n ? `${s.slice(0, n)}…` : s;
}

consoleLog = fs.createWriteStream(path.join(runDir, 'console.log'));
const actionTimeoutMs = arg('action-timeout') ? Number(arg('action-timeout')) * 1000 : DEFAULT_ACTION_TIMEOUT_MS;
let session;
try {
  session = await launch({
    kit,
    roundDir,
    repo: arg('repo') ? path.resolve(arg('repo')) : undefined,
    engine: arg('engine'),
    device: arg('device'),
    viewport: arg('viewport', '1280x800'),
    headed: !!arg('headed'),
    // INVARIANT: login.js is what proves the session works, so a replay never starts from a saved one.
    storageState: false,
    actionTimeoutMs,
    config: { app: arg('base-url'), api: arg('api') },
    onLog: (line) => {
      if (/^\[(error|pageerror)\]/.test(line)) logErrors.push(line);
      consoleLog.write(`${line}\n`);
    },
  });
} catch (e) {
  fatal = e.message;
  console.error(`SETUP FAILED: ${e.message}`);
  process.exit(2);
}
const { browser, context, page, walk } = session;
if (arg('trace')) await context.tracing.start({ screenshots: true, snapshots: true });

const timeoutMs = Number(arg('step-timeout', 240)) * 1000;
async function run(file, cfg) {
  const fn = load(file, { round, ...cfg });
  // WHY by signature: a step that declares `walk` was written for the short default and names its long waits.
  // Older kits have soft waits (`.catch(() => null)`) tuned to 30 s, and shortening those flips results silently.
  context.setDefaultTimeout(fn.length >= 2 ? actionTimeoutMs : PLAYWRIGHT_DEFAULT_TIMEOUT_MS);
  walk.beginStep();
  let timer;
  try {
    return await Promise.race([fn(page, walk), new Promise((_, rej) => { timer = setTimeout(() => rej(new Error(`timeout ${timeoutMs / 1000}s`)), timeoutMs); })]);
  } finally { clearTimeout(timer); }
}

summary.engine = browser.browserType().name();
summary.startedAt = new Date().toISOString();
setupTimer = startTiming();
let setupFailed = false;
try {
  if (arg('base-url')) await setupTimer.run(() => measure('reloadMs', () => page.goto(String(arg('base-url')))));
  summary.login = await setupTimer.run(() => run('login.js', {}));
  // WHY: the agent's own probe scripts reuse this instead of logging in again (history 11-03).
  // INVARIANT: holds a dev session token — stays under the evidence dir (repo tmp/, gitignored).
  summary.storageState = path.join(runDir, 'storage-state.json');
  await context.storageState({ path: summary.storageState });
  if (arg('fingerprint')) {
    const fp = String(arg('fingerprint'));
    // WHY a wait, not a count: the app paints after login.js returns, and a one-shot count failed the right tree
    // with exit 2 (history 11-27). A wrong tree still fails, after the timeout.
    const timeout = Number(arg('fingerprint-timeout', 15)) * 1000;
    const found = await page.locator(fp).first().waitFor({ state: 'attached', timeout }).then(() => true, () => false);
    summary.fingerprint = { selector: fp, found, url: page.url() };
    if (!found) throw new Error(`fingerprint ${fp} not on ${page.url()} after ${timeout / 1000}s — wrong tree or server`);
  }
} catch (e) {
  setupFailed = true;
  summary.setupError = String(e && e.stack || e);
  await setupTimer.run(() => measure('screenshotMs', () => page.screenshot({ path: path.join(runDir, 'setup-FAIL.png') })))
    .catch(() => { failedEvidence.push('setup-FAIL.png'); });
}
summary.setupTiming = setupTimer.snapshot();

if (!setupFailed) {
  for (const [i, p] of plan.entries()) {
    const tag = tagOf({ n: i + 1, step: p.step });
    const before = pngs();
    const t0 = Date.now();
    const row = { n: i + 1, step: p.step, cfg: p.cfg };
    const timer = startTiming();
    active = { row, timer, before };
    try {
      row.result = await timer.run(() => run(p.step, p.cfg));
      row.status = row.result && row.result.ok === false ? 'FAIL' : row.result && row.result.ok === true ? 'PASS' : 'DONE';
    } catch (e) {
      row.status = 'ERROR';
      row.error = String(e && e.stack || e).slice(0, 2000);
      const shot = path.join(runDir, `${tag}-ERROR.png`);
      await timer.run(() => measure('screenshotMs', () => page.screenshot({ path: shot })))
        .catch(() => { failedEvidence.push(path.basename(shot)); });
      row.errorShot = shot;
    }
    row.seconds = Math.round((Date.now() - t0) / 100) / 10;
    row.timing = timer.snapshot();
    row.screenshots = changedShots(before);
    fs.writeFileSync(path.join(runDir, `${tag}.json`), JSON.stringify(row, null, 2));
    summary.steps.push(row);
    active = null;
    // WHY: one short line per step — the agent reads this stdout, the full JSON stays on disk.
    const head = row.error ? row.error.replace(/\x1b\[[0-9;]*m/g, '').split('\n')[0] : row.result;
    console.log(`${row.status.padEnd(5)} ${tag} ${row.seconds}s shots=${row.screenshots.length} ${brief(head)}`);
  }
}

if (arg('trace')) await context.tracing.stop({ path: path.join(runDir, 'trace.zip') });
await browser.close();
consoleLog.end();
summary.finishedAt = new Date().toISOString();
summary.timing = totalTiming(summary);
const output = JSON.stringify(summary, null, 2);
fs.writeFileSync(summaryFile, output);
savedJSON = output;
const bad = summary.steps.filter((s) => s.status === 'FAIL' || s.status === 'ERROR');
const done = summary.steps.filter((s) => s.status === 'DONE');
if (setupFailed) console.log(`SETUP FAILED: ${brief(summary.setupError, 400)}`);
console.log(`summary ${path.join(runDir, 'summary.json')}  pass=${summary.steps.length - bad.length - done.length} done(no ok field)=${done.length} fail=${bad.length}`);
if (bad.length) console.log(`rerun: --steps ${[...new Set(bad.map((s) => s.step))].join(',')}`);
process.exit(setupFailed ? 2 : bad.length ? 1 : 0);

function readSummary(file) {
  try {
    const data = JSON.parse(fs.readFileSync(file, 'utf8'));
    if (Array.isArray(data?.steps) && data.steps.every((s) => typeof s?.step === 'string')) return data;
  } catch { /* WHY: only the current summary is required. Old rounds may have been archived. */ }
}

function isFile(file) {
  try { return fs.statSync(file).isFile(); } catch { return false; }
}

function tagOf({ n, step }) {
  return `${String(n).padStart(2, '0')}-${step.replace(/\.js$/, '')}`;
}

// WHY: result.ok is only the step's verdict. A PASS can still contain a caught walk.at error, a
// navigated drop or a failed assertion deep inside an array. Preserve paths and actual values.
function findings(result, shots) {
  const out = Object.create(null);
  function visit(value, prefix = '', assertion = false) {
    if (!value || typeof value !== 'object') return;
    for (const [key, v] of Object.entries(value)) {
      const field = prefix ? `${prefix}.${key}` : key;
      if (shots && /shot/i.test(key)) {
        for (const f of Array.isArray(v) ? v : [v]) {
          if (typeof f === 'string' && /\.(png|jpe?g|webp)$/i.test(f) && !f.includes('://')) shots.add(f);
        }
      }
      const check = /^(checks?|assertions?|asserts?|expectations?)$/i.test(key);
      const verdict = /^(ok|pass|passed|success|sane)$/i.test(key);
      const issue = /^(fails?|failed|failures?|failedChecks|problems?|errs?|errors?|pageErrors?|consoleErrors?|skipped|missing|symptom|violations?)$/i.test(key)
        || /^(focusDrops?|drops|plainDrops|droppedToBody|blockedWrites.*|writesAborted|blocked|covered)$/i.test(key);
      const populated = Array.isArray(v) ? v.length : v && (typeof v !== 'object' || Object.keys(v).length);
      if ((issue && populated) || (key === 'status' && /^(FAIL|FAILED|ERROR|DONE|SKIP|UNKNOWN)$/i.test(v))) out[field] = v;
      else if ((assertion || check || verdict) && v !== true && (v === null || typeof v !== 'object')) {
        out[field] = v;
        for (const name of ['actual', 'expected', 'reason', 'message', 'field', key + 'Actual']) {
          if (Object.hasOwn(value, name)) out[prefix ? `${prefix}.${name}` : name] = value[name];
        }
        if (assertion && !verdict && Object.hasOwn(result, key)) out[key] = result[key];
        if (assertion && Object.hasOwn(result, key + 'Actual')) out[key + 'Actual'] = result[key + 'Actual'];
      } else visit(v, field, assertion || check);
    }
  }
  visit(result);
  if (Object.keys(out).length) {
    for (const k of ['actual', 'expected']) if (Object.hasOwn(result, k)) out[k] = result[k];
  }
  return out;
}

function indexStep(dir, row) {
  const { n, step, cfg, status = 'UNKNOWN', seconds = null, error, timing } = row;
  const completed = ['PASS', 'FAIL', 'DONE'].includes(status);
  const file = `${tagOf(row)}.json`;
  const shots = new Set(row.screenshots || []);
  if (row.errorShot) shots.add(row.errorShot);
  const issues = findings(row.result, shots);
  const screenshots = [...new Set([...shots].map((s) => path.relative(dir, path.resolve(dir, '..', s))))];
  const missing = [file, ...screenshots].filter((f) => !isFile(path.resolve(dir, f)));
  if (['NOT_RUN', 'INTERRUPTED'].includes(status) && !missing.includes(file)) missing.push(file);
  const item = { n, step, cfg, status, completed, seconds, file, screenshots, timing };
  if (missing.length) item.missing = missing;
  if (error) item.error = error;
  if (Object.keys(issues).length) item.findings = issues;
  if (status === 'FAIL') {
    item.reason = row.result?.reason || row.result?.message || row.result?.symptom || row.result?.fails?.[0] || 'result.ok=false';
    // WHY: older repro steps define no checks. Keep the measurements for short ones, and point at every
    // result key for larger ones rather than inventing an assertion from the first false boolean.
    if (!Object.keys(issues).some((k) => k !== 'ok' && !/^(errors|focusDrops|blockedWrites)/.test(k))) {
      const { ok, ...observed } = row.result || {};
      if (JSON.stringify(observed).length < 1200) item.observed = observed;
      else item.resultFields = Object.keys(observed);
    }
  } else if (status === 'DONE') item.reason = 'no boolean result.ok';
  else if (!completed) item.reason = error?.split('\n')[0] || status;
  return item;
}

function previous(dir, data, prior) {
  if (!data.kit || !data.engine) return;
  let best;
  function consider(s) {
    if (s && s.kit === data.kit && s.engine === data.engine && s.device === data.device
        && Date.parse(s.finishedAt) <= Date.parse(data.startedAt)
        && (!best || Date.parse(s.finishedAt) > Date.parse(best.finishedAt))) best = s;
  }
  consider(prior);
  const parent = path.resolve(dir, '../..');
  let entries;
  try { entries = fs.readdirSync(parent, { withFileTypes: true }); } catch { return best; }
  for (const e of entries) {
    if (!e.isDirectory()) continue;
    const other = path.join(parent, e.name, 'run');
    if (other !== dir) consider(readSummary(path.join(other, 'summary.json')));
  }
  return best;
}

// WHY: --plan can reorder or repeat the same filename, including repeats with identical CFG.
function compare(before, steps) {
  const probes = (row) => row.timing?.states?.map(({ state, buttons, entries, drops, blockedWrites, complete }) =>
    ({ state, buttons, entries, drops, blockedWrites, complete }));
  const unmatched = [...before.steps];
  const changes = [];
  for (const row of steps) {
    const i = unmatched.findIndex((p) => p.step === row.step && isDeepStrictEqual(p.cfg ?? {}, row.cfg ?? {}));
    if (i < 0) {
      changes.push({ n: row.n, step: row.step, added: row.status });
      continue;
    }
    const [old] = unmatched.splice(i, 1);
    const a = old.result ?? {}, b = row.result ?? {};
    const probeChanged = old.timing && row.timing && !isDeepStrictEqual(probes(old), probes(row));
    if (old.status !== row.status || old.error !== row.error || probeChanged || !isDeepStrictEqual(old.result, row.result)) {
      const fields = [...new Set([...Object.keys(a), ...Object.keys(b)])].filter((k) => !isDeepStrictEqual(a[k], b[k]));
      changes.push({ n: row.n, step: row.step, previousN: old.n, from: old.status, to: row.status, fields,
        previousError: old.error, previousFindings: findings(a), previousProbes: probeChanged ? probes(old) : undefined });
    }
  }
  for (const p of unmatched) changes.push({ previousN: p.n, step: p.step, removed: p.status });
  return { round: before.round, finishedAt: before.finishedAt, setupError: before.setupError, changes };
}

function makeIndex(dir, data, { written = true, prior, logErrors, signal, fatal, exitCode } = {}) {
  const { round, engine, device, startedAt, finishedAt, setupError, fingerprint, timing, setupTiming } = data;
  const missing = [];
  const index = { version: 1, round, runId: data.runId, engine, device, startedAt, finishedAt: finishedAt || null, exitCode,
    complete: !!finishedAt && written && !signal && !setupError && !fatal && data.steps.length > 0,
    signal, fatal, setupError, fingerprint, timing, setupTiming, summary: 'summary.json', missing };
  if (!written) missing.push(index.summary);
  if (setupError) index.setupShot = 'setup-FAIL.png';
  if (data.storageState) index.storageState = path.relative(dir, data.storageState);
  for (const f of ['console.log', index.setupShot, index.storageState, data.trace].filter(Boolean)) {
    if (!isFile(path.resolve(dir, f))) missing.push(f);
  }
  if (data.trace) index.trace = data.trace;
  if (!written && data.kit) {
    for (const f of ['login.js', ...data.steps.map((s) => s.step)]) {
      const script = path.join(data.kit, f);
      if (!isFile(script)) missing.push(script);
    }
  }
  if (!logErrors) {
    const file = path.join(dir, 'console.log');
    logErrors = isFile(file) ? fs.readFileSync(file, 'utf8').split(/\r?\n/).filter((s) => /^\[(error|pageerror)\]/.test(s)) : [];
  }
  const messages = Object.create(null);
  for (const line of logErrors) messages[line] = (messages[line] || 0) + 1;
  index.console = { file: 'console.log', errorCount: logErrors.length, messages };
  const login = findings(data.login);
  if (Object.keys(login).length) index.login = login;
  index.steps = data.steps.map((row, i) => indexStep(dir, { n: i + 1, ...row }));
  if (!index.steps.length) index.noSteps = true;
  if (index.steps.some((s) => !s.completed)) index.complete = false;
  const old = previous(dir, data, prior);
  if (old) index.previous = compare(old, data.steps);
  return index;
}

function selectFields(result, fields) {
  if (fields === '*') return { result };
  const values = Object.create(null);
  const absent = [];
  function pick(value, parts, name) {
    if (!parts.length) { values[name] = value; return; }
    const [part, ...rest] = parts;
    const keys = part === '*' && value && typeof value === 'object' ? Object.keys(value) : [part];
    for (const k of keys) {
      const key = name ? `${name}.${k}` : k;
      if (value != null && Object.hasOwn(value, k)) pick(value[k], rest, key);
      else absent.push([key, ...rest].join('.'));
    }
  }
  for (const f of fields.split(',')) pick(result, f.trim().split('.'), '');
  return absent.length ? { values, absent } : { values };
}

function query(input) {
  if (typeof input !== 'string') throw new Error('usage: --query <run dir|summary.json|index.json> [--steps 1,step-b.js] [--fields checks,rows.*.result]');
  const dir = path.resolve(/\.json$/.test(input) ? path.dirname(input) : input);
  const file = path.join(dir, 'index.json');
  let index = isFile(file) ? JSON.parse(fs.readFileSync(file, 'utf8')) : null;
  const data = index?.missing.includes('summary.json') ? null : readSummary(path.join(dir, 'summary.json'));
  // INVARIANT: never answer from two runs at once. A later run that is still going or died before its index has
  // already replaced some of the step files and screenshots this index points at.
  const later = index && [readJSONFile(path.join(dir, 'running.json')), data].find((x) => x && x.runId !== index.runId);
  if (later) throw new Error(`${dir}: index.json is run ${index.runId}'s, but run ${later.runId} has written here since and left no index; run the kit again into a fresh --round`);
  if (!index) {
    if (!data) return { version: 1, complete: false, fatal: 'missing or invalid summary.json', missing: ['summary.json'], steps: [] };
    index = makeIndex(dir, data);
  } else {
    // WHY: cleanup can remove evidence after a replay. Never remove a missing flag because an old file exists.
    function recheck(item, files) {
      for (const f of files.filter(Boolean)) {
        if (!isFile(path.resolve(dir, f)) && !item.missing?.includes(f)) (item.missing ??= []).push(f);
      }
    }
    recheck(index, [index.summary, index.console.file, index.storageState, index.setupShot, index.trace]);
    for (const s of index.steps) recheck(s, [s.file, ...s.screenshots]);
  }
  if (arg('previous')) {
    const before = readSummary(arg('previous'));
    if (!before || !data) throw new Error('--previous needs two readable summary.json files');
    index.previous = compare(before, data.steps);
  }
  const steps = arg('steps', 'all');
  if (steps !== 'all') {
    const names = String(steps).split(',').map((s) => s.trim());
    const matches = (s, name) => [String(s.n), s.step, tagOf(s), s.file].includes(name);
    const unknown = names.filter((name) => !index.steps.some((s) => matches(s, name)));
    if (unknown.length) throw new Error(`unknown steps: ${unknown.join(', ')}`);
    index.steps = index.steps.filter((s) => names.some((name) => matches(s, name)));
    if (index.previous) index.previous.changes = index.previous.changes.filter((c) => index.steps.some((s) => c.n === s.n));
  }
  const fields = arg('fields');
  if (fields) {
    if (typeof fields !== 'string') throw new Error('expected --fields <path,...|*>');
    for (const s of index.steps) {
      let row = data?.steps.find((r) => r.n === s.n && r.step === s.step);
      if (!row && !s.missing?.includes(s.file)) row = JSON.parse(fs.readFileSync(path.join(dir, s.file), 'utf8'));
      Object.assign(s, selectFields(row?.result, fields));
    }
  }
  return index;
}
