# -*- coding: utf-8 -*-
"""Where the time of every task went, and by which way of working (手法) — computed from the session records, nothing is self-reported.

Usage:
  python3 kaizen.py [--days 30]            # update the ledger, write the page, print the summary (about 45 s for a month)
  python3 kaizen.py --task <slug>          # the same, and one line about that task for the hand-in report
  python3 kaizen.py --split 2026-12-20     # tasks started before / after that day: did a change of method help?

Every minute belongs to one method: the time a tool ran, plus the model time that led to that call (30 s of thinking before an edit is
writing code). Runs that overlap share the clock, so hours add up to what a person would have waited, not to agent-hours.

Ledger: <main checkout>/tmp/progress/timebook/{runs,tasks}.csv, next to the board's ledger. Page: <main checkout>/tmp/progress/time.html.
WHY: raw records are deleted after 30 days, so a run that is gone keeps its old row, and a task keeps the row with the most hours.
Numbers and labels only: no conversation text is stored.
"""
import argparse
import bisect
import collections
import csv
import datetime
import glob
import html
import json
import os
import pathlib
import re
import statistics
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from _usage import agent_files, cost_of, main_checkout, project_dirs, read_messages  # noqa: E402

METHODS = ["讀程式", "寫程式", "寫測試", "跑測試", "看畫面", "寫文件", "小程式與查資料", "整理檔案", "空等", "派工", "交件"]
STAGES = ["1-3 研究討論", "4 計畫", "5 寫程式", "6 審查", "7 收斂與修", "其他"]
ASK = "問 owner"
ROLES = {"main": "主對話", "tdd-guide": "寫程式的", "doc-slice": "寫文件的", "ui-lane-reviewer": "走畫面的", "lane-reviewer": "檢查員", "converge-verifier": "查證的"}
GAP = 600  # a silence longer than this is nobody working (owner away, laptop closed), unless a tool was running
AWAY = 14 * 3600  # a longer wait is the next day's work, not an answer being waited for

# WHY: folders every task shares — /private/tmp/claude-<uid>/ is the harness's scratch folder, tmp/progress/ the board and this ledger,
# tmp/review-input/ what reviewers are handed. Read as tasks they took the time away from the task being worked on, so it looked faster than it was.
NOT_A_TASK = r"(?:claude-\d+|progress|review-input(?:-r\d+)?)"
TASK = re.compile(rf"tmp/(?!{NOT_A_TASK}/)([a-z0-9][a-z0-9-]+)/([A-Za-z0-9_-]+)/|PRPs/plans/([a-z0-9-]+)/([A-Za-z-]+)")
TEST_FILE = re.compile(r"_test\.go|\.spec\.ts|/test_[^/ ]*\.py|_test\.py|testdata/|\.test\.mjs|conftest")
RUN_TEST = re.compile(r"gate\.py|recv\.py|mutate\.py|ng (test|build|lint)|go (test|build|vet)|just (test|lint|sqlc|migrate)|pytest|golangci"
                      r"|tsc\b|audit-pgx|check-[a-z0-9-]+\.mjs")
SCREEN = re.compile(r"run_kit|playwright|screenshot|walk_env|ng serve")
WAIT = re.compile(r"\bsleep \d|--await|until |while .*(sleep|pgrep)|^wait\b")
DISPATCH = re.compile(r"mkbrief|mkpatch|mkworktree|synth\.py|wf_reports|reviewcov|run_external|planview|board\.py|merge_back|checktree")
# what may stand in front of the command that matters: cd, assignments, echo/date, comments
LEAD = re.compile(r"^\s*(cd [^;&\n]+(&&|;|\n)|[A-Za-z_]\w*=(\"[^\"]*\"|'[^']*'|\$\([^)]*\)|[^\s;&]*)\s*(;|&&|\n)?|env (-u \w+ )*"
                  r"|set -\w+( \w+)?\s*(;|&&|\n)|(echo|date|printf)[^;&\n]*(;|&&|\n)|#[^\n]*\n|export [^;&\n]*(;|&&|\n))\s*")
LOOK = re.compile(r"^(for \w+ in [^;]*;\s*do\s*)?(echo[^;]*;\s*)?(git (-C \S+ )?(--no-pager )?(log|show|diff|grep|status|blame|ls-files|rev-parse"
                  r"|branch|merge-base|stash list)|grep|rg|find|ls|cat(?! *>)|sed (-E )?-n|head|tail|wc|fd|tree|graphify|jq|awk|diff|comm|sort"
                  r"|stat|nl|less|file|which)\b")


def epoch(s):
    return datetime.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def wrote(path):
    """What kind of file an edit touched. Worktrees and private slice trees are copies of the repo: only the part inside the repo counts."""
    if re.search(r"\.md\b", path):
        return "寫文件"
    if TEST_FILE.search(path):
        return "寫測試"
    if re.search(r"(backend-golang|angular-workspace|ai-service|db|docs|ops)/", path):
        return "寫程式"
    return "小程式與查資料"


def method(name, inp):
    path = str(inp.get("file_path") or inp.get("notebook_path") or "")
    if name in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        return wrote(path)
    if name == "Read" and re.search(r"\.(png|jpe?g|webp|gif)$", path) or "playwright" in name or "browser" in name:
        return "看畫面"
    if name in ("Read", "Grep", "Glob", "LSP") or name.startswith(("Web", "mcp__plugin_context7", "mcp__angular")):
        return "讀程式"
    if name == "AskUserQuestion":
        return ASK
    if name in ("Agent", "Task", "Workflow", "SendMessage"):
        return "派工"
    if name in ("Monitor", "ScheduleWakeup", "TaskOutput", "BashOutput"):
        return "空等"
    if name in ("SubagentHandback", "StructuredOutput"):
        return "交件"
    if name != "Bash":
        return "小程式與查資料"
    cmd = inp.get("command") or ""
    if RUN_TEST.search(cmd):
        return "跑測試"
    if SCREEN.search(cmd):
        return "看畫面"
    if WAIT.search(cmd):
        return "空等"
    for _ in range(12):
        rest = LEAD.sub("", cmd, count=1)
        if rest == cmd:
            break
        cmd = rest
    if LOOK.search(cmd):
        return "讀程式"
    if re.search(r"sed -i|perl -\d*p?i", cmd):
        return wrote(cmd)
    if DISPATCH.search(cmd):
        return "派工"
    if re.match(r"(mkdir|cp|mv|rm|rmdir|touch|chmod|ln|git|rsync|tar|unzip)\b", cmd):
        return "整理檔案"
    return "小程式與查資料"


def stage(folder, role):
    d, role = folder.lower(), role.lower()
    if re.search(r"converge|fix", d) or "converge" in role:
        return "7 收斂與修"
    if re.search(r"plan-review|planreview|plan-ext", d):
        return "4 計畫"
    # WHY the tdd exception: one agent that plans, builds and fixes reads REVIEW.md too, and its hours would move to the reviewers
    if re.search(r"review|ext\b|lane", d) and not role.startswith("tdd") or re.search(r"reviewer|analyzer|hunter|a11y", role) and "ui-lane" not in role:
        return "6 審查"
    if re.search(r"impl|gate|walk|slice|sync|redo", d) or role.startswith(("tdd", "ui-lane")):
        return "5 寫程式"
    if re.search(r"plan|matrix", d):
        return "4 計畫"
    if re.search(r"spec|proto|idea|opinion|interview|research|explore|probe|judge|bake|design|ui-ext", d):
        return "1-3 研究討論"
    return "其他"


def last_path(text):
    m = None
    for m in TASK.finditer(text):
        pass
    return (m[1] or m[3], m[2] or m[4]) if m else None


def shown(content):
    """The file lines a Read put on screen, without their numbers: the same line counts as the same after an edit above it moved it."""
    text = content if isinstance(content, str) else "\n".join(b.get("text") or "" for b in content or [] if isinstance(b, dict))
    return [m[1] for m in (re.match(r"\s*\d+\t(.*)", x) for x in text.split("\n")) if m]


def began(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return next((epoch(m[1]) for m in (re.search(r'"timestamp":\s*"([^"]+)"', line) for line in fh) if m), 0.0)


def scan(lines, sub):
    """(segments [(start, end, method, (task, folder))], moments the owner spoke, (task, folder) voted, {line of a file: chars read}, first edit)."""
    segs, owner, cur, hold, prev, tools, started = [], [], ("", ""), 0.0, None, {}, not sub
    votes, reads, first_edit = collections.Counter(), collections.Counter(), None
    for line in lines:
        if '"timestamp"' not in line:
            continue
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if not isinstance(r, dict) or r.get("type") not in ("user", "assistant") or not r.get("timestamp"):
            continue
        # records copied from the parent carry the parent's earlier time; a subagent starts at its first user record
        if not started and r["type"] != "user" or not sub and r.get("isSidechain"):
            continue
        started = True
        t, msg = epoch(r["timestamp"]), r.get("message") or {}
        c = msg.get("content")
        blocks = [b for b in c if isinstance(b, dict)] if isinstance(c, list) else [{"type": "text", "text": c or ""}]
        if r["type"] == "assistant":
            kind = None
            for b in blocks:
                if b.get("type") != "tool_use":
                    continue
                inp = b.get("input") or {}
                x = last_path(json.dumps(inp, ensure_ascii=False))
                if x:
                    cur = x
                    votes[x] += 1
                k = method(b.get("name") or "", inp)
                tools[b.get("id")] = (k, t, str(inp.get("file_path") or "") if b.get("name") == "Read" else "")
                kind = kind or k
                if k in ("寫程式", "寫測試"):
                    first_edit = first_edit or t
            if prev is not None and 0 < t - prev <= GAP:
                hold += t - prev  # model time waits for the action it leads to
            if kind or msg.get("stop_reason") == "end_turn" and any((b.get("text") or "").strip() for b in blocks):
                if hold:
                    segs.append((t - hold, t, kind or "交件", cur))
                hold = 0.0
        else:
            results = [b for b in blocks if b.get("type") == "tool_result"]
            for b in results:
                k, t0, path = tools.pop(b.get("tool_use_id"), (None, None, ""))
                if k and t > t0:
                    segs.append((t0, t, k, cur))
                if path and k == "讀程式":
                    rel = re.sub(r"^.*?/(?=(backend-golang|angular-workspace|ai-service|db|docs|scripts|\.claude/rules|\.claude/PRPs)/)", "", path)
                    for text in shown(b.get("content")):
                        reads[hash((rel, text))] += len(text)
            if not results:
                text = " ".join(b.get("text") or "" for b in blocks).lstrip()
                if sub:
                    x = last_path(text[:8000])
                    if x:
                        votes[x] += 2
                        cur = cur if cur[0] else x
                elif text and not r.get("isMeta") and not text.startswith(("<", "[SYSTEM", "[Request", "Tool loaded", "Caveat")):
                    owner.append(t)
            hold = 0.0
        prev = t
    return segs, owner, (votes.most_common(1)[0][0] if votes else ("", "")), reads, first_edit


def merge(spans):
    out = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def minus(spans, cut):
    out, cut = [], merge(cut)
    for a, b in merge(spans):
        for x, y in cut:
            if y <= a or x >= b:
                continue
            if x > a:
                out.append([a, x])
            a = max(a, y)
            if a >= b:
                break
        if a < b:
            out.append([a, b])
    return out


def length(spans):
    return sum(b - a for a, b in spans)


def clock(segs):
    """Clock seconds per (stage, method): runs that overlap share each second; a main session next to running agents yields to them."""
    events = []
    for i, (a, b, _, _, _) in enumerate(segs):
        if b > a:  # a zero-length segment would be switched off before it is switched on, and then run for ever
            events += [(a, 1, i), (b, 0, i)]
    events.sort()
    live, out, prev = set(), collections.Counter(), None
    for t, on, i in events:
        if prev is not None and t > prev and live:
            use = [j for j in live if segs[j][4]] or list(live)
            for j in use:
                out[segs[j][2], segs[j][3]] += (t - prev) / len(use)
        (live.add if on else live.discard)(i)
        prev = t
    return out


def working_on(segs, t):
    """The (task, folder) a main session was on at moment t: of the last step that had ended, as one still open already names the next thing."""
    return next((c for _, y, _, c in reversed(segs) if y <= t and c[0]), ("", ""))


def collect(since, dirs):
    runs, acts, waits, spent, count = [], collections.defaultdict(list), collections.defaultdict(list), collections.Counter(), collections.Counter()
    busy, seen, mains = collections.defaultdict(list), collections.defaultdict(set), {}
    for d in dirs:
        for f in glob.glob(str(d) + "/*.jsonl"):
            if os.path.getmtime(f) >= since:
                with open(f, encoding="utf-8", errors="replace") as fh:
                    mains[os.path.basename(f)[:-6]] = scan(fh, False)[:2]
    # oldest first: a line is read again only if an agent that started earlier already had it
    for a in sorted((a for d in dirs for a in agent_files(d) if os.path.getmtime(a.path) >= since), key=lambda a: began(a.path)):
        with open(a.path, encoding="utf-8", errors="replace") as fh:
            segs, _, (task, folder), reads, first = scan(fh, True)
        if segs and not task:  # a blind judge or a web lookup is told nothing about the task: only its parent knows
            task, folder = working_on(mains.get(a.session, ([], []))[0], segs[0][0])
        if not segs or not task:
            continue
        role = a.meta.get("agentType") or "?"
        st, by = stage(folder, role), collections.Counter()
        for x, y, k, _ in segs:
            by[k] += y - x
            acts[task].append((x, y, st, k, True))
        busy[a.session or ""].append((segs[0][0], segs[-1][1]))
        usd = sum(cost_of(m, {}) for m in read_messages(a.path, quality={}))
        spent[task] += usd
        count[task] += 1
        again = sum(n for key, n in reads.items() if key in seen[task])
        seen[task].update(reads)
        runs.append({"run": a.agent_id, "start": stamp(segs[0][0]), "task": task, "stage": st, "role": role, "minutes": round(length(merge([(x, y) for x, y, _, _ in segs])) / 60, 1),
                     "usd": round(usd, 2), "first_edit_min": round((first - segs[0][0]) / 60, 1) if first else "", "read_kchars": round(sum(reads.values()) / 1e3),
                     "reread_kchars": round(again / 1e3), **{k: round(by[k] / 60, 1) for k in METHODS}})
    for sid, (segs, owner) in mains.items():
        by = collections.defaultdict(collections.Counter)
        for x, y, k, (task, folder) in segs:
            if not task:
                continue
            if k == ASK:
                waits[task].append((x, y))
                continue
            st = stage(folder, "main")
            by[task, st][k] += y - x
            acts[task].append((x, y, st, k, False))
        # a turn ended, nothing of this session was running, and the next thing is the owner speaking: that was a wait for the owner
        ends = sorted(y for _, y, _, _ in segs)
        for o in owner:
            i = bisect.bisect_left(ends, o) - 1
            if i < 0:
                continue
            a0 = max([ends[i]] + [min(e, o) for s0, e in busy.get(sid, []) if s0 < o and e > ends[i]])
            task = next((c[0] for _, y, _, c in reversed(segs) if y <= ends[i] and c[0]), "")
            if task and o - a0 > 5:
                waits[task].append((a0, o))
        for (task, st), c in by.items():
            runs.append({"run": f"{sid}:{task}:{st[:3]}", "start": stamp(segs[0][0]), "task": task, "stage": st, "role": "main", "minutes": round(sum(c.values()) / 60, 1), "usd": "",
                         "first_edit_min": "", "read_kchars": "", "reread_kchars": "", **{k: round(c[k] / 60, 1) for k in METHODS}})
    tasks = []
    for task, segs in acts.items():
        c, act = clock(segs), merge([(a, b) for a, b, _, _, _ in segs])
        w = [x for x in minus(waits.get(task, []), act) if length([x]) < AWAY]
        row = {"task": task, "start": stamp(act[0][0])[:10], "machine_h": length(act) / 3600, "wait_owner_h": length(w) / 3600, "waits": sum(b - a > 60 for a, b in w),
               "agents": count[task], "agents_usd": spent[task], "檢查員": sum(v for (s, _), v in c.items() if s == "6 審查") / 3600}
        row.update({k: sum(v for (s, m), v in c.items() if m == k and s != "6 審查") / 3600 for k in METHODS})
        row.update({f"階段 {s}": sum(v for (x, _), v in c.items() if x == s) / 3600 for s in STAGES})
        tasks.append({k: round(v, 2) if isinstance(v, float) else v for k, v in row.items()})
    return runs, tasks


def stamp(t):
    return datetime.datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M")


def keep(path, rows, key, size):
    """Merge into a csv by key; the row that measured more survives, because the records behind an old row may be deleted by now."""
    old = {}
    if path.exists():
        with path.open(newline="", encoding="utf-8") as fh:
            # WHY: rows written before a folder was ruled out would win for ever, because the larger measurement survives
            old = {r[key]: r for r in csv.DictReader(fh) if not re.fullmatch(NOT_A_TASK, r["task"])}
    for r in rows:
        if r[key] not in old or float(r[size] or 0) >= float(old[r[key]].get(size) or 0):
            old[r[key]] = {k: str(v) for k, v in r.items()}
    out = sorted(old.values(), key=lambda r: (r["start"], r[key]))
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(dict.fromkeys(k for r in out for k in r)))
        w.writeheader()
        w.writerows(out)
    os.replace(tmp, path)
    return out


def full(tasks):
    """Tasks that were really built here: at least 20 minutes of coding and 10 minutes of review on the clock."""
    return [t for t in tasks if float(t["階段 5 寫程式"]) >= 1 / 3 and float(t["檢查員"]) >= 1 / 6]


def mean(tasks, k):
    return sum(float(t.get(k) or 0) for t in tasks) / max(len(tasks), 1)


def one_line(t):
    top = sorted(((float(t[k]), k) for k in METHODS + ["檢查員"]), reverse=True)[:3]
    return (f"{t['task']}：機器 {float(t['machine_h']):.1f} 小時、等 owner {float(t['wait_owner_h']):.1f} 小時、{t['agents']} 個 AI；"
            f"最花時間的是{'、'.join(f'{k} {v:.1f} 小時' for v, k in top)}")


def cards(runs):
    out = []
    for role in ROLES:
        rs = [r for r in runs if r["role"] == role and float(r["minutes"]) >= 2]
        if not rs:
            continue
        tot = sum(float(r[k]) for r in rs for k in METHODS) or 1  # parallel calls overlap, so shares are of method time, not of wall time
        share = sorted(((sum(float(r[k]) for r in rs) / tot, k) for k in METHODS), reverse=True)[:4]
        read, again = (sum(float(r[k] or 0) for r in rs) for k in ("read_kchars", "reread_kchars"))
        edit = [float(r["first_edit_min"]) for r in rs if r["first_edit_min"] != ""]
        out.append((role, len(rs), statistics.median(float(r["minutes"]) for r in rs), share, again / read if read else None, statistics.median(edit) if edit else None))
    return out


PAGE = """<!DOCTYPE html><html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>時間與手法</title><style>
:root{--bg:#f6f7f9;--card:#fff;--fg:#1c2024;--mute:#60646c;--line:#e3e5e9;--bar:#0b68cb}
@media(prefers-color-scheme:dark){:root{--bg:#111315;--card:#1b1e21;--fg:#eceef0;--mute:#a0a6ad;--line:#2e3338;--bar:#70b8ff}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.55 -apple-system,"PingFang TC",sans-serif}main{max-width:980px;margin:0 auto;padding:24px 20px 48px}
h1{font-size:22px;margin:0}h2{font-size:17px;margin:28px 0 8px}p{margin:4px 0;color:var(--mute)}section{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 18px}
.b{display:grid;grid-template-columns:9em 1fr 5.5em;gap:10px;align-items:center;margin:7px 0}.b i{display:block;height:16px;border-radius:3px;background:var(--bar);min-width:2px}.b span{text-align:right;font-variant-numeric:tabular-nums}
.t{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:14px;font-variant-numeric:tabular-nums}th,td{padding:5px 8px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}
th:first-child,td:first-child{text-align:left}th{color:var(--mute);font-weight:600}</style></head><body><main>"""


def bars(tasks):
    rows = sorted(((mean(tasks, k), k) for k in METHODS + ["檢查員"]), reverse=True)
    top = rows[0][0] or 1
    return "".join(f'<div class="b"><div>{html.escape(k)}</div><i style="width:{v / top * 100:.0f}%"></i><span>{v:.1f} 小時</span></div>' for v, k in rows)


def page(tasks, runs, split):
    e, cols = html.escape, ["machine_h", "wait_owner_h", "agents", "讀程式", "寫文件", "跑測試", "寫程式", "寫測試", "檢查員"]
    names = ["機器做", "等你", "AI 數", "讀程式", "寫文件", "跑測試", "寫程式", "寫測試", "檢查員"]
    out = [PAGE, f"<h1>時間與手法</h1><p>{len(tasks)} 個做過寫程式和檢查的任務，更新於 {stamp(datetime.datetime.now().timestamp())}。同時在跑的工作疊在一起只算一次。</p>"]
    groups = [("平均一個任務花在哪", tasks)]
    if split:
        groups = [(f"{split} 以前開始的", [t for t in tasks if t["start"] < split]), (f"{split} 以後開始的", [t for t in tasks if t["start"] >= split])]
    for name, ts in groups:
        out.append(f"<h2>{e(name)}（{len(ts)} 個）</h2><section><p>機器做 {mean(ts, 'machine_h'):.1f} 小時，等你 {mean(ts, 'wait_owner_h'):.1f} 小時，派了 {mean(ts, 'agents'):.0f} 個 AI</p>{bars(ts)}</section>" if ts
                   else f"<h2>{e(name)}</h2><section><p>還沒有任務</p></section>")
    out.append("<h2>每種 AI 的手法</h2><section class=t><table><tr><th>誰</th><th>次數</th><th>一次幾分鐘</th><th>時間最多的四種手法</th><th>讀到別人讀過的同一行</th><th>開工到第一次改檔</th></tr>")
    for role, n, m, share, again, edit in cards(runs):
        out.append(f"<tr><td>{ROLES[role]}</td><td>{n}</td><td>{m:.0f}</td><td>{'、'.join(f'{k} {v:.0%}' for v, k in share)}</td><td>{f'{again:.0%}' if again is not None else '—'}</td><td>{f'{edit:.0f} 分' if edit is not None else '—'}</td></tr>")
    out.append("</table></section><h2>每個任務（小時）</h2><section class=t><table><tr><th>任務</th><th>開始</th>" + "".join(f"<th>{x}</th>" for x in names) + "</tr>")
    for t in sorted(tasks, key=lambda t: t["start"], reverse=True):
        out.append(f"<tr><td>{e(t['task'])}</td><td>{t['start'][5:]}</td>" + "".join(f"<td>{float(t[c]):.0f}</td>" if c == "agents" else f"<td>{float(t[c]):.1f}</td>" for c in cols) + "</tr>")
    return "".join(out) + "</table></section></main></body></html>"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--task")
    ap.add_argument("--split", help="YYYY-MM-DD")
    ap.add_argument("--out", help="folder for the ledger and the page (default: <main checkout>/tmp/progress)")
    a = ap.parse_args()
    out = pathlib.Path(a.out) if a.out else pathlib.Path(main_checkout()) / "tmp" / "progress"
    runs, tasks = collect(datetime.datetime.now().timestamp() - a.days * 86400, project_dirs(all_worktrees=True))
    if not runs:
        sys.exit("no session records found: run this inside the project")
    runs, tasks = keep(out / "timebook" / "runs.csv", runs, "run", "minutes"), keep(out / "timebook" / "tasks.csv", tasks, "task", "machine_h")
    built = full(tasks)
    (out / "time.html").write_text(page(built, runs, a.split), encoding="utf-8")
    print(f"{len(runs)} runs, {len(tasks)} tasks in the ledger, {len(built)} with coding and review → {out / 'time.html'}")
    for name, ts in ([("before " + a.split, [t for t in built if t["start"] < a.split]), ("from " + a.split, [t for t in built if t["start"] >= a.split])] if a.split else [("average per task", built)]):
        print(f"{name} (n={len(ts)}): machine {mean(ts, 'machine_h'):.1f} h, waiting for owner {mean(ts, 'wait_owner_h'):.1f} h, agents {mean(ts, 'agents'):.0f}; "
              + "、".join(f"{k} {v:.1f}" for v, k in sorted(((mean(ts, k), k) for k in METHODS + ["檢查員"]), reverse=True)))
    if a.task:
        hit = [t for t in tasks if t["task"] == a.task]
        print(one_line(hit[0]) if hit else f"{a.task}: no records")


if __name__ == "__main__":
    main()
