#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Aggregate the method audit: auto labels from audit_tl.py + agent-type remaps + manual overrides.

  python3 audit_agg.py [--out agg.md]

Remaps (applied in order):
  1. text-only step whose span > 60 s (agent ended its turn waiting for a background notice) -> W:wait
  2. ui-lane-reviewer: Write/Edit of kit/*.js|*.mjs, probes/*, plan-*.json -> V:probe (authoring the walk is the work)
  3. converge-verifier / pr-test-analyzer: W:search -> N:probe (reading code to try to refute a claim is the job);
     dbq.py queries -> V:probe
  4. any `python3 -c` that globs *.summary.json / polls a result file again within 3 steps -> W:wait (poll)
  5. auto W:rerun-gate is discarded (prefix match was unreliable) -> V:gate; reruns are set by MANUAL only
  6. remaining S:* -> N:own-script unless MANUAL says W:own-script
  7. MANUAL overrides (step-level), each with a reason, below.
"""
import argparse
import collections
import os
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from audit_tl import build, find_agent, find_main, label_rows  # noqa: E402
from _usage import cost_of, read_messages  # noqa: E402

SAMPLES = [
    # id, type, why
    ("a8cf83cb8170f394e", "tdd-guide", "牆鐘 18.4 分≈中位 18.7（修復片 F1，life-thread）"),
    ("ad52657afa3d96a36", "tdd-guide", "牆鐘 18.9 分≈中位（實作片 S1，life-thread）"),
    ("ab0ed52910dbc04a2", "tdd-guide", "牆鐘 120.4 分＝最長、>p90 35.9（修復片 FA，soul-forge-form-ux）"),
    ("a3813f7394175c72b", "tdd-guide", "花費最高 $23.36（實作片 S6，journey-intimate）"),
    ("a9a7d513ac51ee164", "ui-lane-reviewer", "牆鐘 27.1 分≈中位 26.7、away 0（修後走一趟 W2）"),
    ("a7748aae75442e5a7", "ui-lane-reviewer", "長：101.6 分（第二長、排除 751 分那顆）"),
    ("a71c2f184b50204be", "ui-lane-reviewer", "長：80.7 分、花費最高 $32.91"),
    ("a759a8203a45c61f3", "converge-verifier", "牆鐘 16.0 分≈中位 16.9（life-thread 九條）"),
    ("a7420b66b022b471b", "pr-test-analyzer", "Workflow 版（58 顆中的多數形態）牆鐘 18.6 分≈中位 20.2"),
    ("a115bdf623816fb3b", "doc-slice", "牆鐘 6.7 分＝中位 6.7（文件修復片 D1）"),
]

MANUAL = {
    "a3813f7394175c72b": {
        "2": ("N:read", "任務包第二段（offset 續讀），非重讀"),
        "73": ("W:env-retry", "gate.py TOOL-ERROR：--run 用了 | 串接，下一步改寫重跑"),
    },
    "ad52657afa3d96a36": {
        "17": ("N:tool", "讀 gate.py --help"),
        "46": ("W:own-script", "自寫 make_mutant.py 做突變；mutate.py 已支援 overlay，且任務書寫突變歸主 session"),
        "47": ("W:env-retry", "make_mutant.py 被 py-edit-guard 擋"),
        "48": ("W:own-script", "改用 awk＋手寫 overlay.json 做同一個突變"),
        "49": ("W:off-brief", "跑自製突變；任務書 L229：T2/T6/T10/T11 的突變由主 session 收件時做"),
    },
    "ab0ed52910dbc04a2": {
        "69": ("W:wait", "sleep 170 輪詢 mutate 結果（被擋）"),
    },
    "a759a8203a45c61f3": {
        "9": ("W:env-retry", "dbq --clone 失敗（goose 不在 PATH），翻 log"),
        "10": ("W:env-retry", "讀 dbq.py 原始碼找 PATH 規則"),
        "11": ("W:env-retry", "查 mise／goose 安裝位置"),
        "12": ("W:env-retry", "補 PATH 後重跑 clone"),
        "57": ("W:env-retry", "自寫產生器被 py-edit-guard 擋"),
    },
    "a7420b66b022b471b": {
        "74": ("N:tool", "讀 gate.py 原始碼（lint 模式行為），非跑閘"),
        "35": ("N:bash", "查 golangci 設定，非跑閘"),
        "36": ("N:bash", "查 golangci 設定，非跑閘"),
        "54": ("N:bash", "which golangci-lint，非跑閘"),
    },
    "a9a7d513ac51ee164": {
        "48": ("N:tool", "grep run_kit.mjs 原始碼找 CFG／fingerprint，非跑閘"),
    },
}

MAIN = ("acdcc62b-37d7-4cab-8cdc-e2d9c571123d", "voice-tts3：第 6 階段（外審＋Workflow 內審＋合成）→第 7 階段（收斂驗證 Workflow、4 片修復、recv、走一趟）")
MAIN_MANUAL = {
    "144": ("W:rerun-gate", "recv --apply 重跑 dry-run 剛跑過的同一組閘（X1 75s→67s）"),
    "211": ("W:rerun-gate", "recv --apply 重跑同一組閘（Fa）"),
    "216": ("W:rerun-gate", "recv --apply 重跑同一組閘（Fd 100s→64s）"),
    "223": ("W:rerun-gate", "recv Fw 第二次"),
    "232": ("W:rerun-gate", "recv Fw 第三次（中間讀 recv.py 原始碼查 sqlc／NO-TESTS 行為）"),
    "239": ("W:rerun-gate", "recv --apply 重跑同一組閘（Fc）"),
    "88": ("W:own-script", "現寫 python 從 Workflow journal 落檔驗證報告；wf_reports.py 就是做這件事"),
    "229": ("W:tool-doc", "grep recv.py／scripts.md 查 sqlc 產生檔的處理"),
    "230": ("W:tool-doc", "grep recv.py 查 NO-TESTS 判定"),
    "231": ("W:tool-doc", "讀 recv.py 原始碼 L85-110"),
    "184": ("W:env-retry", "R=…; G=… 變數形 gate 指令被 worktree 守衛擋"),
}

VERIFIER = ("converge-verifier", "pr-test-analyzer")


def remap(rows, typ, manual):
    last_poll = -10
    for r in rows:
        lab = r["lab"]
        tools = r["tools"]
        if not tools and r["span"] > 60 and lab != "N:after-handback":
            lab = "W:wait"
        if lab == "W:rerun-gate":
            lab = "V:gate"
        if typ == "ui-lane-reviewer":
            paths = [t["input"].get("file_path", "") for t in tools if t["name"] in ("Write", "Edit")]
            if paths and all(re.search(r"/kit/.*\.(m?js)$|/probes/|plan-[^/]*\.json$", p) for p in paths):
                lab = "V:probe"
        if typ in VERIFIER:
            if lab == "W:search":
                lab = "N:probe"
            if any("dbq.py" in (t["input"].get("command") or "") and "--help" not in (t["input"].get("command") or "")
                   and "--clone" not in (t["input"].get("command") or "") and "--drop" not in (t["input"].get("command") or "")
                   for t in tools):
                lab = "V:probe"
        cmds = " ".join(t["input"].get("command") or "" for t in tools)
        if re.search(r"python3? +-c", cmds) and re.search(r"summary\.json|glob\.glob", cmds) and "mutat" in cmds:
            if r["seq"] - last_poll <= 3:
                lab = "W:wait"
            last_poll = r["seq"]
        if lab.startswith("S:"):
            lab = "N:own-script"
        if str(r["seq"]) in manual:
            lab = manual[str(r["seq"])][0]
        r["lab2"] = lab
    return rows


def stats(rows):
    n = len(rows)
    tot = sum(r["span"] for r in rows) or 1
    by = collections.defaultdict(lambda: [0, 0.0, []])
    for r in rows:
        k = r["lab2"]
        by[k][0] += 1
        by[k][1] += r["span"]
        by[k][2].append(r["seq"])
    ctx = [r["ctx"] for r in rows if r["ctx"]]
    return n, tot, by, ctx


def tool_counts(rows):
    c = collections.Counter()
    for r in rows:
        for t in r["tools"]:
            c[t.get("lab", "?")] += 1
    return c


def fmt_sample(sid, typ, why, path, rows, manual):
    n, tot, by, ctx = stats(rows)
    q = {}
    cost = sum(cost_of(m, q) for m in read_messages(path, quality=q))
    real = [r for r in rows if r["lab2"] != "N:after-handback"]
    wall_real = (real[-1]["ts"] - rows[0]["ts"]) / 60 if real else 0
    wall_all = (rows[-1]["ts"] - rows[0]["ts"]) / 60
    out = [f"### {typ} `{sid}`", f"挑選理由：{why}", "",
           f"- 步數 {n}（工具呼叫 {sum(len(r['tools']) for r in rows)}）；牆鐘（transcript 首尾）{wall_all:.1f} 分，到 hand-back 為止 {wall_real:.1f} 分；花費 ${cost:.2f}",
           f"- context：起點 {ctx[0]//1000}k → 中位 {int(statistics.median(ctx))//1000}k → 峰值 {max(ctx)//1000}k（第一次編輯／探針前已到 "
           f"{next((r['ctx'] for r in rows if r['lab2'] in ('V:edit', 'V:probe', 'V:gate')), 0)//1000}k）", ""]
    out.append("| 類別 | 步數 | 步數% | 秒 | 時間% | 步驟序號 |")
    out.append("|---|---:|---:|---:|---:|---|")
    for grp, name in (("V", "增值"), ("N", "必要不增值"), ("W", "浪費")):
        gn = sum(v[0] for k, v in by.items() if k[0] == grp)
        gs = sum(v[1] for k, v in by.items() if k[0] == grp)
        out.append(f"| **{name}** | **{gn}** | **{gn/n*100:.0f}%** | **{gs:.0f}** | **{gs/tot*100:.0f}%** | |")
        for k, (kn, ks, seqs) in sorted(by.items(), key=lambda kv: -kv[1][0]):
            if k[0] != grp or k == "N:after-handback":
                continue
            sq = ",".join(map(str, seqs[:40])) + ("…" if len(seqs) > 40 else "")
            out.append(f"| {k} | {kn} | {kn/n*100:.0f}% | {ks:.0f} | {ks/tot*100:.0f}% | {sq} |")
    if "N:after-handback" in by:
        out.append(f"| (hand-back 後被背景通知喚醒) | {by['N:after-handback'][0]} | | 不計 | | {','.join(map(str, by['N:after-handback'][2]))} |")
    tc = tool_counts(rows)
    out.append("")
    out.append(f"- 工具呼叫層級（批次訊息裡被多數票蓋掉的也算）：搜尋 {tc['W:search']}、重讀 {tc['W:reread']}、"
               f"等待 {tc['W:wait']}、環境錯誤 {tc['W:env-retry']}、自寫腳本 {tc['S:own-script'] + tc['S:inline-script'] + tc['S:run-own-script']}、"
               f"輸出 >25k 字元 {tc['W:oversize']}")
    if manual:
        out.append("- 手動改判：" + "；".join(f"#{k} → {v[0]}（{v[1]}）" for k, v in sorted(manual.items(), key=lambda kv: int(kv[0]))))
    return "\n".join(out), {"n": n, "tot": tot, "by": by, "cost": cost, "wall": wall_all, "wall_real": wall_real,
                            "ctx": ctx, "tc": tc, "typ": typ}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "agg.md"))
    a = ap.parse_args()
    parts, res = [], {}
    for sid, typ, why in SAMPLES:
        path = find_agent(sid)
        rows, brief, _u = build(path)
        rows = label_rows(rows, brief)
        rows = remap(rows, typ, MANUAL.get(sid, {}))
        txt, st = fmt_sample(sid, typ, why, path, rows, MANUAL.get(sid, {}))
        parts.append(txt)
        res[sid] = st
    # main session
    sid, why = MAIN
    path = find_main(sid)
    rows, brief, _u = build(path)
    rows = label_rows(rows, brief)
    rows = remap(rows, "main", MAIN_MANUAL)
    cnt = collections.Counter()
    gate_run = 0.0
    for r in rows:
        for t in r["tools"]:
            c = t["input"].get("command") or ""
            if t["name"] in ("Agent", "Workflow"):
                cnt["dispatch"] += 1
            elif "recv.py" in c and "--help" not in c:
                cnt["recv"] += 1
                gate_run += t["run"] or 0
            elif "gate.py" in c and "--help" not in c:
                cnt["gate"] += 1
                gate_run += t["run"] or 0
            elif re.search(r"--help", c):
                cnt["--help"] += 1
            elif re.search(r"mkbrief|mkpatch|mkworktree|planview|board\.py|synth|reviewcov|wf_reports|run_external|extract\.py", c):
                cnt["tool"] += 1
    n, tot, by, ctx = stats(rows)
    m = [f"### 主 session `{sid}`", f"挑選理由：{why}", "",
         f"- 主 session 全段 {n} 則 assistant 訊息、ctx 起點 {ctx[0]//1000}k 中位 {int(statistics.median(ctx))//1000}k 峰值 {max(ctx)//1000}k",
         f"- 派工 {cnt['dispatch']}（Agent＋Workflow）、recv 呼叫 {cnt['recv']}、親跑 gate {cnt['gate']}、讀 --help {cnt['--help']}、其他 skill 腳本 {cnt['tool']}；recv＋gate 工具執行合計 {gate_run/60:.1f} 分",
         "", "| 類別 | 步數 | 步驟序號 |", "|---|---:|---|"]
    for k, (kn, ks, seqs) in sorted(by.items(), key=lambda kv: kv[0]):
        if k[0] == "W" or k in ("V:dispatch", "V:gate"):
            m.append(f"| {k} | {kn} | {','.join(map(str, seqs[:30]))} |")
    m.append("- 手動改判：" + "；".join(f"#{k} → {v[0]}（{v[1]}）" for k, v in sorted(MAIN_MANUAL.items(), key=lambda kv: int(kv[0]))))
    parts.append("\n".join(m))
    # cross table
    xt = ["| id | 類型 | 牆鐘（首尾）| 到 hand-back | 步數 | $ | 增值步% | 浪費步% | 浪費時間% | ctx 峰值 |",
          "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    agg = collections.defaultdict(lambda: [0, 0.0, 0])
    for sid, typ, why in SAMPLES:
        st = res[sid]
        by = st["by"]
        v = sum(x[0] for k, x in by.items() if k[0] == "V")
        w = sum(x[0] for k, x in by.items() if k[0] == "W")
        ws = sum(x[1] for k, x in by.items() if k[0] == "W")
        xt.append(f"| `{sid}` | {typ} | {st['wall']:.1f} | {st['wall_real']:.1f} | {st['n']} | {st['cost']:.2f} | "
                  f"{v/st['n']*100:.0f}% | {w/st['n']*100:.0f}% | {ws/st['tot']*100:.0f}% | {max(st['ctx'])//1000}k |")
        for k, x in by.items():
            if k[0] == "W":
                agg[k][0] += x[0]
                agg[k][1] += x[1]
                agg[k][2] += 1
    tot_steps = sum(res[s]["n"] for s, _t, _w in SAMPLES)
    tot_time = sum(res[s]["tot"] for s, _t, _w in SAMPLES)
    wt = ["| 浪費子類 | 出現樣本數 | 合計步數 | 占全部步數 | 合計秒 | 占全部時間 |", "|---|---:|---:|---:|---:|---:|"]
    for k, (kn, ks, ns) in sorted(agg.items(), key=lambda kv: -kv[1][1]):
        wt.append(f"| {k} | {ns} | {kn} | {kn/tot_steps*100:.1f}% | {ks:.0f} | {ks/tot_time*100:.1f}% |")
    wt.append(f"| （10 顆 subagent 合計） | | {tot_steps} | | {tot_time:.0f} | |")
    with open(a.out, "w", encoding="utf-8") as fh:
        fh.write("## XT\n" + "\n".join(xt) + "\n\n## WT\n" + "\n".join(wt) + "\n\n## SAMPLES\n" + "\n\n".join(parts) + "\n")
    print(open(a.out, encoding="utf-8").read()[:6000])


if __name__ == "__main__":
    main()
