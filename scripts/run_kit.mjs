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
// Output: <evidence>/<round>/run/{summary.json,<n>-<step>.json,console.log[,trace.zip]}; stdout one line per step,
// ending with a `rerun: --steps a,b` line when any failed.
// Exit: 0 every step ok; 1 a step failed, threw, or returned ok:false; 2 setup failed (browser, login, fingerprint, files).
import fs from 'node:fs';
import path from 'node:path';
import { DEFAULT_ACTION_TIMEOUT_MS, PLAYWRIGHT_DEFAULT_TIMEOUT_MS, launch } from './walk_lib.mjs';

function arg(name, def) {
  const i = process.argv.indexOf(`--${name}`);
  if (i < 0) return def;
  const v = process.argv[i + 1];
  return v === undefined || v.startsWith('--') ? true : v;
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

const cfgAll = arg('cfg') ? JSON.parse(arg('cfg')) : {};
let plan;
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
  if (!fs.existsSync(path.join(kit, p.step))) { console.error(`missing ${p.step} in ${kit}`); process.exit(2); }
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

function brief(v, n = 220) {
  const s = typeof v === 'string' ? v : JSON.stringify(v);
  return s && s.length > n ? `${s.slice(0, n)}…` : s;
}

const consoleLog = fs.createWriteStream(path.join(runDir, 'console.log'));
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
    onLog: (line) => consoleLog.write(`${line}\n`),
  });
} catch (e) {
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

const summary = { round, kit, engine: browser.browserType().name(), device: arg('device') || null, startedAt: new Date().toISOString(), steps: [] };
let setupFailed = false;
try {
  if (arg('base-url')) await page.goto(String(arg('base-url')));
  summary.login = await run('login.js', {});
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
  await page.screenshot({ path: path.join(runDir, 'setup-FAIL.png') }).catch(() => {});
}

if (!setupFailed) {
  for (const [i, p] of plan.entries()) {
    const tag = `${String(i + 1).padStart(2, '0')}-${p.step.replace(/\.js$/, '')}`;
    const before = pngs();
    const t0 = Date.now();
    const row = { n: i + 1, step: p.step, cfg: p.cfg };
    try {
      row.result = await run(p.step, p.cfg);
      row.status = row.result && row.result.ok === false ? 'FAIL' : row.result && row.result.ok === true ? 'PASS' : 'DONE';
    } catch (e) {
      row.status = 'ERROR';
      row.error = String(e && e.stack || e).slice(0, 2000);
      const shot = path.join(runDir, `${tag}-ERROR.png`);
      await page.screenshot({ path: shot }).catch(() => {});
      row.errorShot = shot;
    }
    row.seconds = Math.round((Date.now() - t0) / 100) / 10;
    row.screenshots = [...pngs()].filter(([f, m]) => before.get(f) !== m).map(([f]) => f);
    fs.writeFileSync(path.join(runDir, `${tag}.json`), JSON.stringify(row, null, 2));
    summary.steps.push(row);
    // WHY: one short line per step — the agent reads this stdout, the full JSON stays on disk.
    const head = row.error ? row.error.replace(/\x1b\[[0-9;]*m/g, '').split('\n')[0] : row.result;
    console.log(`${row.status.padEnd(5)} ${tag} ${row.seconds}s shots=${row.screenshots.length} ${brief(head)}`);
  }
}

if (arg('trace')) await context.tracing.stop({ path: path.join(runDir, 'trace.zip') });
await browser.close();
consoleLog.end();
summary.finishedAt = new Date().toISOString();
fs.writeFileSync(path.join(runDir, 'summary.json'), JSON.stringify(summary, null, 2));
const bad = summary.steps.filter((s) => s.status === 'FAIL' || s.status === 'ERROR');
const done = summary.steps.filter((s) => s.status === 'DONE');
if (setupFailed) console.log(`SETUP FAILED: ${brief(summary.setupError, 400)}`);
console.log(`summary ${path.join(runDir, 'summary.json')}  pass=${summary.steps.length - bad.length - done.length} done(no ok field)=${done.length} fail=${bad.length}`);
if (bad.length) console.log(`rerun: --steps ${[...new Set(bad.map((s) => s.step))].join(',')}`);
process.exit(setupFailed ? 2 : bad.length ? 1 : 0);
