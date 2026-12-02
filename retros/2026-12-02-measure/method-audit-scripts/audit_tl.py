#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Method audit (genchi genbutsu) over Claude Code transcripts.

  python3 audit_tl.py index --days 21 [--types tdd-guide,ui-lane-reviewer]   # every agent run: id, wall, msgs, $
  python3 audit_tl.py mains --days 21                                        # main sessions + dispatch counts
  python3 audit_tl.py tl <agent_id> --out DIR [--labels labels.json]         # timeline + auto labels + summary
  python3 audit_tl.py tl <session_id> --main --out DIR [--from-seq N]        # main session (dispatch/gate view)

Timeline row = one API message (assistant lines merged by message.id): seq, dt_prev (s since previous
message), span (s to next message; category time sums use span = this step's streaming + tool run +
next message's thinking), ctx (input+cache_read+cache_creation, k tokens), tools with input summary,
result chars, auto label. First user message (the brief) is written to <out>/<id>.brief.txt.
Labels: V:* value, N:* necessary non-value, W:* waste. --labels JSON {"<id>": {"<seq>": "W:search"}}
overrides auto labels after manual review.
"""
import argparse
import collections
import datetime
import glob
import json
import os
import pathlib
import re
import statistics
import sys
import time

sys.path.insert(0, os.path.expanduser("~/.claude/skills/seven-phase/scripts"))
from _usage import agent_files, away_spans, cost_of, project_dirs, read_messages  # noqa: E402

EXCLUDE = "78bd4b4e-911e-46ef-896a-4ae29806d757"
ROOT = "/Users/huntwu/Desktop/deepweave/deepweave"


def ep(s):
    return datetime.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def dirs():
    return project_dirs(all_worktrees=True, checkout=ROOT)


def find_agent(aid):
    for d in dirs():
        for p in glob.glob(f"{d}/*/subagents/**/agent-{aid}*.jsonl", recursive=True):
            return pathlib.Path(p)
    return None


def find_main(sid):
    for d in dirs():
        p = d / f"{sid}.jsonl"
        if p.exists():
            return p
    return None


def load(path):
    ev = []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(e, dict) and "timestamp" in e:
                ev.append(e)
    return ev


# ---------------------------------------------------------------- index
def cmd_index(a):
    since = time.time() - a.days * 86400
    types = set(a.types.split(",")) if a.types else None
    rows = []
    for d in dirs():
        for f in agent_files(d):
            if f.session == EXCLUDE or f.path.stat().st_mtime < since:
                continue
            typ = f.meta.get("agentType") or "?"
            if types and typ not in types:
                continue
            ev = load(f.path)
            if len(ev) < 2:
                continue
            t0, t1 = ep(ev[0]["timestamp"]), ep(ev[-1]["timestamp"])
            if t0 < since:
                continue
            away = sum(b - x for x, b, _k in away_spans(ev))
            q = {}
            msgs = read_messages(f.path, quality=q)
            cost = sum(cost_of(m, q) for m in msgs)
            peak = max((sum(m.tokens[:4]) for m in msgs), default=0)
            rows.append((typ + ("(wf)" if f.is_workflow else ""), (t1 - t0 - away) / 60, away / 60, len(msgs), cost,
                         peak, f.agent_id, f.session[:8], d.name.replace("-Users-huntwu-Desktop-deepweave-deepweave", "")[:30],
                         time.strftime("%m-%d", time.localtime(t0)), f.label[:60]))
    rows.sort(key=lambda r: (r[0], r[1]))
    print("type\twall_min\taway\tmsgs\tcost\tpeak_k\tid\tsess\tproj\tday\tdesc")
    for r in rows:
        print(f"{r[0]}\t{r[1]:.1f}\t{r[2]:.0f}\t{r[3]}\t{r[4]:.2f}\t{r[5]//1000}\t{r[6]}\t{r[7]}\t{r[8]}\t{r[9]}\t{r[10]}")


# ---------------------------------------------------------------- mains
def cmd_mains(a):
    since = time.time() - a.days * 86400
    print("sid\tproj\tday\twall_h\tmsgs\tagents_by_type")
    for d in dirs():
        for p in sorted(d.glob("*.jsonl")):
            sid = p.stem
            if sid == EXCLUDE or p.stat().st_mtime < since:
                continue
            cnt = collections.Counter()
            n = 0
            t0 = t1 = None
            with open(p, encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    if '"tool_use"' not in line and '"timestamp"' not in line:
                        continue
                    try:
                        e = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(e, dict):
                        continue
                    if "timestamp" in e:
                        t = ep(e["timestamp"])
                        t0 = t if t0 is None else t0
                        t1 = t
                    if e.get("type") != "assistant":
                        continue
                    n += 1
                    for b in (e.get("message") or {}).get("content") or []:
                        if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") in ("Agent", "Task"):
                            cnt[(b.get("input") or {}).get("subagent_type", "?")] += 1
                        elif isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") == "Workflow":
                            cnt["Workflow"] += 1
            if not cnt or t0 is None:
                continue
            print(f"{sid}\t{d.name.replace('-Users-huntwu-Desktop-deepweave-deepweave', '')[:28]}\t"
                  f"{time.strftime('%m-%d', time.localtime(t0))}\t{(t1 - t0) / 3600:.1f}\t{n}\t"
                  + ",".join(f"{k}:{v}" for k, v in cnt.most_common()))


# ---------------------------------------------------------------- timeline
def short(s, n):
    s = re.sub(r"\s+", " ", s or "").strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def rel(p):
    p = p or ""
    p = re.sub(r"^/Users/huntwu/Desktop/deepweave/deepweave/\.claude/worktrees/[^/]+/", "WT/", p)
    p = re.sub(r"^/Users/huntwu/Desktop/deepweave/deepweave/", "", p)
    p = re.sub(r"^/private/tmp/claude-501/[^/]+/[^/]+/scratchpad/", "SCR/", p)
    p = p.replace("/Users/huntwu/.claude/skills/seven-phase/", "SKILL/")
    return p


def summarize(name, inp):
    inp = inp or {}
    if name == "Bash":
        s = short(inp.get("command", ""), 160)
        return ("[bg] " if inp.get("run_in_background") else "") + s
    if name == "Read":
        r = rel(inp.get("file_path"))
        if inp.get("offset") or inp.get("limit"):
            r += f" @{inp.get('offset', 0)}+{inp.get('limit', '')}"
        return r
    if name in ("Edit", "Write", "NotebookEdit", "MultiEdit"):
        extra = f" ({len(inp.get('content', ''))}c)" if name == "Write" else ""
        return rel(inp.get("file_path")) + extra
    if name == "Grep":
        return f"/{short(inp.get('pattern'), 70)}/ {rel(inp.get('path', ''))} {inp.get('glob', '') or ''} {inp.get('output_mode', '') or ''}"
    if name == "Glob":
        return f"{inp.get('pattern')} {rel(inp.get('path', ''))}"
    if name in ("Agent", "Task"):
        return f"{inp.get('subagent_type')}: {short(inp.get('description'), 60)} (prompt {len(inp.get('prompt', ''))}c)"
    if name == "SubagentHandback":
        return f"({len(inp.get('message', ''))}c)"
    return short(json.dumps(inp, ensure_ascii=False), 120)


def result_text(b):
    c = b.get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "".join(x.get("text", "") for x in c if isinstance(x, dict))
    return ""


GATE = re.compile(r"gate\.py|go test|ng test|just test|pytest|vitest|mutate\.py|run_kit\.mjs|node .*walk|playwright test|"
                  r"npx ng build|ng build|recv\.py|go vet|go build|tsc --noEmit|golangci|just lint|reviewcov\.py|laneyield\.py --no-cost|"
                  r"planview\.py --check|rulesfor\.py --check|checktree\.py|accept\.py --run")
WAITRE = re.compile(r"\bsleep\b|until .*do|while .*do|wait_for|timeout \d+ +bash")
SEARCH = re.compile(r"^(cd [^;&]+(&&|;) *)?(grep|rg|find|ls|git grep|git ls-files|fd|tree|graphify (query|affected|path|explain))\b")
READLIKE = re.compile(r"^(cd [^;&]+(&&|;) *)?(cat|sed -n|head|tail|nl|awk|wc)\b")
GITRE = re.compile(r"^(cd [^;&]+(&&|;) *)?git\b|\bgit -C\b")
ENVERR = re.compile(r"command not found|could not determine executable|No such file or directory|toolchain|GOROOT|"
                    r"address already in use|EADDRINUSE|Connection refused|ECONNREFUSED|permission denied|Permission denied|"
                    r"blocked|not allowed|hook|ENOENT|Cannot find module|ModuleNotFoundError|SyntaxError|syntax error|"
                    r"unknown flag|unrecognized arguments|invalid option|Traceback", re.I)
SCRIPT_EXT = (".py", ".sh", ".mjs", ".js", ".ts")


def build(path):
    ev = load(path)
    msgs = collections.OrderedDict()
    results = {}
    brief = None
    user_texts = []
    for e in ev:
        m = e.get("message") or {}
        if e.get("type") == "assistant":
            mid = m.get("id") or e.get("uuid")
            cur = msgs.get(mid)
            if cur is None:
                cur = msgs[mid] = {"ts": ep(e["timestamp"]), "tools": [], "usage": {}, "text": 0, "model": m.get("model")}
            u = m.get("usage") or {}
            for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "output_tokens"):
                cur["usage"][k] = max(cur["usage"].get(k, 0), u.get(k) or 0)
            for b in m.get("content") or []:
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "tool_use":
                    cur["tools"].append({"id": b.get("id"), "name": b.get("name"), "input": b.get("input") or {},
                                         "ts": ep(e["timestamp"])})
                elif b.get("type") == "text":
                    cur["text"] += len(b.get("text", ""))
        elif e.get("type") == "user":
            c = m.get("content")
            if isinstance(c, list) and any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c):
                for b in c:
                    if isinstance(b, dict) and b.get("type") == "tool_result":
                        t = result_text(b)
                        results[b.get("tool_use_id")] = {"chars": len(t), "err": bool(b.get("is_error")), "head": t[:600],
                                                         "ts": ep(e["timestamp"]), "tail": t[-300:]}
            else:
                txt = c if isinstance(c, str) else " ".join(b.get("text", "") for b in (c or []) if isinstance(b, dict))
                if brief is None:
                    brief = txt
                else:
                    user_texts.append((ep(e["timestamp"]), txt))
    rows = list(msgs.values())
    for i, r in enumerate(rows):
        r["seq"] = i + 1
        r["dt"] = r["ts"] - rows[i - 1]["ts"] if i else 0
        r["span"] = rows[i + 1]["ts"] - r["ts"] if i + 1 < len(rows) else 0
        u = r["usage"]
        r["ctx"] = u.get("input_tokens", 0) + u.get("cache_read_input_tokens", 0) + u.get("cache_creation_input_tokens", 0)
        for t in r["tools"]:
            res = results.get(t["id"]) or {}
            t["res"] = res
            t["run"] = (res.get("ts", t["ts"]) - t["ts"]) if res else None
    # subtract away spans from span (owner/parent idle)
    spans = away_spans(ev)
    for r in rows:
        if r["span"]:
            ov = sum(max(min(r["ts"] + r["span"], b) - max(r["ts"], x), 0) for x, b, _k in spans)
            r["away"] = ov
            r["span"] -= ov
    return rows, brief or "", user_texts


CODE_DIRS = ("/backend-golang/", "/angular-workspace/", "/ai-service/", "/db/", "/.claude/rules/", "/docs/",
             "/.claude/PRPs/", "CLAUDE.md", "/scripts/")
_OUT = re.compile(r"\.(out|log|output)\b|/tasks/|/gate/|\.out\.d|summary\.json|report\.md|/run/|/runs/")
class _OH:
    @staticmethod
    def search(p):
        return bool(_OUT.search(p or "")) and "/wt-" not in (p or "") and not any(d in (p or "") for d in CODE_DIRS[:6])
OUTPUT_HINT = _OH()


def cd_dir(cmd):
    m = re.match(r"\s*cd\s+(\S+)\s*(&&|;)", cmd)
    return m.group(1) if m else None


def bash_reads(cmd):
    """[(path, start, end)] for cat/sed -n/head/tail/nl reads in a Bash command (relative paths resolved
    against a leading cd)."""
    base = cd_dir(cmd)
    out = []
    for seg in re.split(r"&&|;|\|\|", cmd):
        seg = seg.strip()
        m = re.match(r"(cat|nl|head|tail|wc|sed -n)\b(.*)", seg)
        if not m:
            continue
        rng = (1, 10 ** 9)
        r2 = re.search(r"'?(\d+),(\d+)p'?", m.group(2))
        if r2:
            rng = (int(r2.group(1)), int(r2.group(2)))
        for tok in m.group(2).split():
            if tok.startswith("-") or "p'" in tok or re.fullmatch(r"'?\d+,\d+p'?", tok) or tok in ("|",):
                continue
            if not re.search(r"\.\w+$", tok):
                continue
            p = tok if tok.startswith("/") or not base else base.rstrip("/") + "/" + tok
            out.append((p, rng[0], rng[1]))
    return out


def search_target(cmd):
    """Files／dirs a grep／find targets (resolved against cd)."""
    base = cd_dir(cmd)
    toks = [t for t in re.findall(r"(?<![\w'\"])(/[\w./@+*-]+|[\w-]+(?:/[\w.*-]+)+|[\w-]+\.\w+)", cmd)]
    return [t if t.startswith("/") or not base else base.rstrip("/") + "/" + t for t in toks]


def overlap_frac(a, b):
    lo, hi = max(a[0], b[0]), min(a[1], b[1])
    if hi < lo:
        return 0.0
    return (hi - lo + 1) / max(a[1] - a[0] + 1, 1)


def label_rows(rows, brief):
    reads = collections.defaultdict(list)       # path -> [(seq, start, end)]
    last_edit = collections.defaultdict(int)    # path -> seq
    edited = set()
    last_gate = {}
    last_any_edit = 0
    handed = False

    def reread(p, rng, seq):
        prior = [x for x in reads[p] if x[0] > last_edit.get(p, 0)]
        hit = any(overlap_frac(rng, (s, e)) >= 0.5 for _q, s, e in prior)
        reads[p].append((seq, rng[0], rng[1]))
        return hit

    for r in rows:
        labs = []
        for t in r["tools"]:
            n, inp, res = t["name"], t["input"], t["res"]
            chars = res.get("chars", 0)
            head = res.get("head", "") + res.get("tail", "")
            lab = None
            if handed:
                lab = "N:after-handback"
            elif n == "SubagentHandback" or n == "StructuredOutput":
                lab = "V:handback"
            elif n in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
                p = inp.get("file_path", "")
                if res.get("err"):
                    lab = "W:env-retry"
                elif p.endswith(SCRIPT_EXT) and not any(d in p for d in CODE_DIRS[:6]):
                    lab = "S:own-script"
                else:
                    lab = "V:edit"
                last_any_edit = r["seq"]
                last_edit[p] = r["seq"]
                edited.add(p)
            elif n == "Read":
                p = inp.get("file_path", "")
                off, lim = inp.get("offset") or 0, inp.get("limit")
                rng = (off or 1, (off or 1) + lim - 1) if lim else ((off or 1), 10 ** 9)
                nums = re.findall(r"(?m)^\s*(\d+)\t", res.get("tail", ""))
                if not lim and nums:
                    rng = (rng[0], int(nums[-1]))
                if res.get("err"):
                    lab = "W:env-retry"
                elif reread(p, rng, r["seq"]):
                    lab = "W:reread"
                elif not off and not lim and chars > 30000:
                    lab = "W:fullread"
                else:
                    lab = "N:read"
            elif n in ("Grep", "Glob"):
                tgt = inp.get("path", "") or ""
                lab = "N:inspect-output" if OUTPUT_HINT.search(tgt) else ("N:verify" if tgt in edited else "W:search")
            elif n == "Bash":
                c = inp.get("command", "")
                c1 = re.sub(r"^(\s*[A-Za-z_][A-Za-z0-9_]*=\S+\s*(;|&&)\s*)+", "", c.strip())
                if inp.get("run_in_background") and WAITRE.search(c):
                    lab = "W:wait"
                elif (WAITRE.search(c) and not GATE.search(c)) or re.match(r"\s*(sleep \d|while |until )", c1) \
                        or (re.search(r"\bpgrep\b", c1) and re.search(r"\bsleep\b", c1)):
                    lab = "W:wait"
                elif re.search(r"(gate|mutate|recv)\.py \w* *--help|\buptime\b", c1):
                    lab = "N:tool"
                elif GATE.search(c):
                    norm = re.sub(r"\s+", " ", c1)[:200]
                    lab = "W:rerun-gate" if norm in last_gate and last_gate[norm] > last_any_edit else "V:gate"
                    last_gate[norm] = r["seq"]
                elif SEARCH.search(c1):
                    tg = search_target(c1)
                    if any(OUTPUT_HINT.search(x) for x in tg) and not any(d in " ".join(tg) for d in CODE_DIRS[:3]):
                        lab = "N:inspect-output"
                    elif tg and all(x in edited for x in tg if re.search(r"\.\w+$", x)) and any(re.search(r"\.\w+$", x) for x in tg):
                        lab = "N:verify"
                    else:
                        lab = "W:search"
                elif READLIKE.search(c1):
                    rs = bash_reads(c1)
                    if rs and all(OUTPUT_HINT.search(p) for p, _s, _e in rs):
                        lab = "N:inspect-output"
                    else:
                        hits = [reread(p, (s, e), r["seq"]) for p, s, e in rs]
                        lab = "W:reread" if hits and all(hits) else "N:read"
                elif GITRE.search(c1):
                    lab = "N:git"
                elif re.search(r"python3? +(-c|-I -c|- <<|<<)|node +-e|python3? - ", c1):
                    lab = "S:inline-script"
                elif "seven-phase/scripts" in c1:
                    lab = "N:tool"
                elif inp.get("run_in_background"):
                    lab = "N:env"
                elif re.search(r"\bnode\b|\bnpx\b|\bpython3?\b", c1) and re.search(r"\.(mjs|js|py)\b", c1):
                    lab = "S:run-own-script"
                else:
                    lab = "N:bash"
                if res.get("err") and not lab.startswith("V:gate") and ENVERR.search(head):
                    lab = "W:env-retry"
            elif n in ("Agent", "Task", "Workflow", "SendMessage"):
                lab = "V:dispatch"
            elif n.startswith("mcp__"):
                lab = "N:browser"
            else:
                lab = "N:" + n
            if chars > 25000 and lab[0] in "NS" and lab != "N:after-handback":
                lab = "W:oversize"
            t["lab"] = lab
            labs.append(lab)
            if n in ("SubagentHandback", "StructuredOutput"):
                handed = True
        if not labs:
            r["lab"] = "N:after-handback" if handed else ("N:text" if r["text"] else "N:think")
        else:
            cnt = collections.Counter(labs)
            r["lab"] = max(cnt, key=lambda l: (cnt[l], {"V": 3, "W": 2, "S": 2, "N": 1}[l[0]]))
        if r["lab"] in ("N:after-handback", "V:handback"):
            r["span"] = 0
    return rows


def cmd_tl(a):
    path = find_main(a.id) if a.main else find_agent(a.id)
    if not path:
        sys.exit(f"not found: {a.id}")
    rows, brief, utexts = build(path)
    rows = label_rows(rows, brief)
    if a.labels and os.path.exists(a.labels):
        ov = json.load(open(a.labels)).get(a.id, {})
        for r in rows:
            if str(r["seq"]) in ov:
                r["lab"] = ov[str(r["seq"])]
                r["manual"] = True
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{a.id}.brief.txt").write_text(brief, encoding="utf-8")
    lines = []
    for r in rows:
        if a.main and r["seq"] < a.from_seq:
            continue
        if a.main and not any(t["name"] in ("Agent", "Task", "Workflow", "SendMessage", "Bash", "Read", "Write", "Edit") for t in r["tools"]):
            continue
        tools = " | ".join(f"{t['name']}:{summarize(t['name'], t['input'])} →{t['res'].get('chars', '?')}c"
                           f"{'!' if t['res'].get('err') else ''}{'' if t['run'] is None or t['run'] < 5 else f' run{t[chr(114)+chr(117)+chr(110)]:.0f}s'}"
                           f" [{t['lab']}]" for t in r["tools"]) or f"(text {r['text']}c)"
        lines.append(f"{r['seq']:4d} +{r['dt']:5.0f}s sp{r['span']:5.0f} ctx{r['ctx']//1000:4d}k {r['lab']:<14}{'*' if r.get('manual') else ' '} {tools}")
    (out / f"{a.id}.tl.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    if utexts:
        (out / f"{a.id}.usertexts.txt").write_text("\n\n".join(f"[{time.strftime('%H:%M:%S', time.localtime(t))}] {x[:3000]}" for t, x in utexts), encoding="utf-8")
    # summary
    sel = [r for r in rows if not a.main or r["seq"] >= a.from_seq]
    tot_t = sum(r["span"] for r in sel) or 1
    by = collections.defaultdict(lambda: [0, 0.0, []])
    for r in sel:
        k = r["lab"]
        by[k][0] += 1
        by[k][1] += r["span"]
        by[k][2].append(r["seq"])
    ctx = [r["ctx"] for r in sel if r["ctx"]]
    q = {}
    cost = sum(cost_of(m, q) for m in read_messages(path, quality=q))
    wall = (rows[-1]["ts"] - rows[0]["ts"]) / 60 if rows else 0
    away = sum(r.get("away", 0) for r in rows) / 60
    hdr = (f"id {a.id}  path {path}\nsteps {len(sel)}  wall {wall:.1f} min (away {away:.1f})  cost ${cost:.2f}  "
           f"ctx first {ctx[0]//1000 if ctx else 0}k median {int(statistics.median(ctx))//1000 if ctx else 0}k peak {max(ctx)//1000 if ctx else 0}k last {ctx[-1]//1000 if ctx else 0}k  "
           f"tools {sum(len(r['tools']) for r in sel)}  brief {len(brief)}c  user msgs after brief {len(utexts)}")
    summ = [hdr, "label\tsteps\tstep%\tsec\ttime%\tseqs"]
    for k, (n, s, seqs) in sorted(by.items(), key=lambda kv: kv[0]):
        summ.append(f"{k}\t{n}\t{n/len(sel)*100:.0f}%\t{s:.0f}\t{s/tot_t*100:.0f}%\t{','.join(map(str, seqs[:60]))}{'…' if len(seqs) > 60 else ''}")
    for grp in ("V", "N", "W", "S"):
        n = sum(v[0] for k, v in by.items() if k[0] == grp)
        s = sum(v[1] for k, v in by.items() if k[0] == grp)
        summ.append(f"[{grp}]\t{n}\t{n/len(sel)*100:.0f}%\t{s:.0f}\t{s/tot_t*100:.0f}%")
    (out / f"{a.id}.summary.txt").write_text("\n".join(summ) + "\n", encoding="utf-8")
    print("\n".join(summ))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("index")
    p.add_argument("--days", type=float, default=21)
    p.add_argument("--types")
    p = sp.add_parser("mains")
    p.add_argument("--days", type=float, default=21)
    p = sp.add_parser("tl")
    p.add_argument("id")
    p.add_argument("--main", action="store_true")
    p.add_argument("--out", required=True)
    p.add_argument("--labels")
    p.add_argument("--from-seq", type=int, default=0)
    a = ap.parse_args()
    {"index": cmd_index, "mains": cmd_mains, "tl": cmd_tl}[a.cmd](a)


if __name__ == "__main__":
    main()
