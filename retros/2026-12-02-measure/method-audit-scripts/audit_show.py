#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Drill-down companion to audit_tl.py.

  python3 audit_show.py show <id> 5,36-38 [--main] [--cut 400] [--rcut 200]   # inputs + result heads of chosen steps
  python3 audit_show.py searchcheck <id> [--first 4]                           # search steps vs brief corpus
  python3 audit_show.py brief <id> [--first 4]                                 # print the brief corpus size and file list
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from audit_tl import build, find_agent, find_main, label_rows, short  # noqa: E402


def rows_for(a):
    path = find_main(a.id) if a.main else find_agent(a.id)
    rows, brief, _ut = build(path)
    return label_rows(rows, brief), brief, path


def parse_seqs(s):
    want = set()
    for part in s.split(","):
        if "-" in part:
            x, y = part.split("-")
            want.update(range(int(x), int(y) + 1))
        elif part:
            want.add(int(part))
    return want


def cmd_show(a):
    rows, _b, _p = rows_for(a)
    want = parse_seqs(a.seqs)
    for r in rows:
        if r["seq"] not in want:
            continue
        print(f"=== seq {r['seq']} dt {r['dt']:.0f}s ctx {r['ctx']//1000}k out {r['usage'].get('output_tokens', 0)} text {r['text']}c")
        for t in r["tools"]:
            inp = t["input"]
            body = inp.get("command") or inp.get("pattern") or inp.get("file_path") or json.dumps(inp, ensure_ascii=False)
            if t["name"] == "Edit":
                body = f"{inp.get('file_path')} old={short(inp.get('old_string'), 150)} new={short(inp.get('new_string'), 150)}"
            if t["name"] in ("Agent", "Task"):
                body = f"{inp.get('subagent_type')} {inp.get('description')} :: {inp.get('prompt', '')}"
            print(f"  > {t['name']} [{t.get('lab')}] {short(str(body), a.cut)}")
            res = t["res"]
            print(f"    < {res.get('chars')}c err={res.get('err')} run={t['run']}: {short(res.get('head', ''), a.rcut)}")
            if a.rcut > 300:
                print(f"    <tail: {short(res.get('tail', ''), 300)}")


def corpus(rows, brief, first):
    text, files = brief, []
    for r in rows[:first]:
        for t in r["tools"]:
            fp = t["input"].get("file_path") or ""
            if any(k in fp for k in ("brief", "PLAN", "SPEC", "task", "packet")):
                files.append(fp)
                if os.path.exists(fp):
                    text += open(fp, encoding="utf-8", errors="replace").read()
                else:
                    text += t["res"].get("head", "")
    return text, files


def cmd_searchcheck(a):
    rows, brief, _p = rows_for(a)
    text, files = corpus(rows, brief, a.first)
    print(f"brief corpus {len(text)}c files={files}")
    for r in rows:
        for t in r["tools"]:
            if t.get("lab") != "W:search":
                continue
            inp = t["input"]
            pat = inp.get("pattern") or inp.get("command") or ""
            m = re.search(r"(?:grep|rg)[^'\"]*['\"]([^'\"]+)['\"]", pat)
            core = m.group(1) if m else (inp.get("pattern") or pat)
            toks = [x for x in re.findall(r"[A-Za-z_][A-Za-z0-9_.]{4,}", core.replace("\\|", " "))
                    if x not in ("func", "include", "grep", "Users", "huntwu", "Desktop", "deepweave")]
            hits = [x for x in toks if x in text]
            print(f"{r['seq']:4d} {t['name']:5} toks={len(toks)} inbrief={len(hits)} res={t['res'].get('chars')}c :: "
                  f"{short(core, 120)} :: hit={','.join(hits[:5])}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("show")
    p.add_argument("id")
    p.add_argument("seqs")
    p.add_argument("--main", action="store_true")
    p.add_argument("--cut", type=int, default=400)
    p.add_argument("--rcut", type=int, default=200)
    p = sp.add_parser("searchcheck")
    p.add_argument("id")
    p.add_argument("--main", action="store_true")
    p.add_argument("--first", type=int, default=4)
    a = ap.parse_args()
    {"show": cmd_show, "searchcheck": cmd_searchcheck}[a.cmd](a)


if __name__ == "__main__":
    main()
