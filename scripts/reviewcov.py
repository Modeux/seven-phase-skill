# -*- coding: utf-8 -*-
"""Check that every expected review lane reported, and that the merged dedup map accounts for every finding.

Usage:
  python3 reviewcov.py <review dir> <REVIEW.md>       # e.g. tmp/<slug>/review .claude/PRPs/plans/<slug>/REVIEW.md
  python3 reviewcov.py <review dir>                   # lane gate only (no map check yet)
  python3 reviewcov.py <review dir> --list            # informational, always exit 0: lane table + finding ids
  python3 reviewcov.py <review dir> <REVIEW.md> --expect codex --waive agy="packet too big, covered by grok" \
      --ack-manual grok
  python3 reviewcov.py <review dir> --index <review dir>/findings-index.md   # + .json next to it
  python3 reviewcov.py <review dir> <REVIEW.md> --section 包 2a     # doc holding several review rounds

Expected lanes: tasks/<name>.md stems, ext-<name>.log, lane-<name>.status.json, plus --expect NAME.
With none of these the lane set is unknown and the check fails. Names work with or without `lane-`.

Each lane is classified, first match wins:
  waived      --waive NAME=REASON
  failed      status file says rc != 0 or ok false (even when a lane-<name>.md exists: it is an older run's);
              also a renamed status (any top-level file named *status* with rc／ok JSON, e.g.
              `codex-r2-failed-usage-limit.status.json.txt`), named after the file, unless a lane-*.status.json
              with the same packet finished ok later (a rerun); excuse it with --waive <that name>=REASON
  missing     no lane-<name>.md
  empty       blank report
  stale       report older than baseline.sha256 (written when the review snapshot was frozen). A lane that ran before the
              freeze (`wf_reports.py --early-tree`) is judged by content instead: stale when a file other than docs differs
              between the tree it read and the snapshot and no passing lane <name>-delta covers it; the files are listed
  mixed       `### [SEVERITY]` headings plus other severity-tagged title lines (`## [HIGH]`, `**[HIGH]**`,
              `- 【HIGH】`, `### F7 [HIGH]`, a heading glued after prose): those findings get no id
              (--ack-manual after merging them by hand; --index lists the unnumbered lines)
  count-mismatch  the Workflow schema's `counts` (kept in the status file) differ from the headings, are not
              integers, or are above 0 for a report with no headings
  ok          has `### [SEVERITY…] title` headings (review-brief format; `[LOW｜需要 owner 拍板]` counts)
  ok-zero     no severity tag anywhere ([HIGH], [HIGH｜…], 【HIGH】, [MED]), and a heading containing 已查證無問題
  acked       --ack-manual NAME (an unformatted or mixed report the main session merged by hand)
  unformatted anything else (incl. findings as `## [HIGH]`, `### 1. [HIGH]`, `**[HIGH]**`)
  rules-missing  would be ok, ok-zero or acked, but rules.json (`rulesfor.py --assign`) gives it rule files whose path is
              in no report's `## 規則核對` section; all of them are listed. A later lane's report can answer for them
Rule files of a waived lane print WARN when nobody else answered for them. A review frozen (files.txt) with task sheets
but no rules.json fails, or prints WARN when files.txt is older than 2026-12-28; `--waive rules.json=REASON` excuses it,
and a PLAN review (a directory named plan-*) or an empty change is not asked for one.
Pass (exit 0), except under --list: every lane is ok / ok-zero / acked / waived, the expected
lane set is known, and (when REVIEW.md is given) no finding id is missing, no map id repeats, and no 來源
id points at a finding that does not exist (`go#9` when go has 8, `go#0`, `spec#1` when spec has none,
`comment#1` when the lane is `comments`). Map tables without 宣稱嚴重度／位置 columns, R／L ids whose claimed
severity contradicts the series, and findings without a 位置 line print WARN and do not fail.

Finding ids: every `### [SEVERITY…] title` heading becomes `<name>#<n>`, numbered in file order. An id is
accounted for only in a table cell under a header cell containing 來源 (the map's source column; tables
without one, and tables under a 收斂裁決 heading, count for nothing), or anywhere inside a section whose
heading title starts with 未收錄 (intake-gate exclusions), up to the next heading of the same or higher
level. Mentions in prose, 依據 cells or result tables do not count. Fenced code blocks are ignored.
--section TEXT reads only the section under the first heading containing TEXT.
--index writes the lane × severity count table and one row per finding (id, severity＋bracket tag, title,
位置) as Markdown, and the same rows as JSON: the map's checklist, generated instead of retyped.
--plan-tests (PLAN review map, phase 4): every map row whose 處置 starts with 改 PLAN must say `測試 <ID>[、<ID>]`,
each ID the first cell of a table row in the PLAN file or `plan-appendix/*.md` beside it (the map's own ids do
not count), or `無測試：<理由>` (passes, counted).
"""
import argparse
import collections
import datetime
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from _common import classify as file_kind, read_baseline  # noqa: E402
from _lanes import (LANE_ID, SEV_TAG, expected_lanes, lane_name, read_status, renamed_failed_statuses,  # noqa: E402
                    report_findings, stray_findings)
from _mdtable import cells, map_tables, pick_col, row_ids, tables, unfenced  # noqa: E402

_PAREN = re.compile(r"[（(][^（）()]*[）)]")
_SEV_WORD = re.compile(r"CRITICAL|HIGH|MEDIUM|LOW", re.I)

_MD_HEAD = re.compile(r"^(#{1,6})\s+(.*)$")
# INVARIANT: same tag shapes as _lanes.SEV_TAG, so a qualifier or 【】 can never make a report look finding-free.
_SEV_TOKEN = re.compile(SEV_TAG, re.I)
_SEP_CELL = re.compile(r":?-+:?")
# WHY: ASCII lookbehind — `\w` matches CJK, so `go#2和ts#1` hid ts#1 (laneyield uses the same boundary).
_SRC_TOKEN = re.compile(rf"(?<![A-Za-z0-9_-])({LANE_ID})#(\d+)(?!\d)")
_SEVERITIES = ("CRITICAL", "HIGH", "MEDIUM", "LOW")
_PASS = ("ok", "ok-zero", "acked", "waived")
_ENUMERATED = ("ok", "ok-zero", "mixed", "count-mismatch")
# INVARIANT: rulesfor.py --assign writes this file and asks for this section in the task sheets; both names come from here.
RULES_FILE, RULES_SECTION = "rules.json", "規則核對"
# WHY a date: reviews frozen before --assign existed are still being received, and their lanes are long done.
RULES_SINCE = datetime.datetime(2026, 12, 28).timestamp()


def _count_mismatch(st, heads):
    counts = (st or {}).get("counts")
    if counts is None:
        return None
    if not isinstance(counts, dict):
        return f"counts is not an object: {counts!r}"[:90]
    got = collections.Counter(h["severity"] for h in heads)
    diff = []
    for sev in _SEVERITIES:
        claimed = counts.get(sev.lower(), counts.get(sev, 0))
        if not isinstance(claimed, int) or isinstance(claimed, bool):
            diff.append(f"{sev} counts {claimed!r} is not an integer")
        elif claimed != got[sev]:
            diff.append(f"{sev} counts {claimed} vs headings {got[sev]}")
    return "; ".join(diff) or None


def early_changes(review_dir, name):
    """Files other than docs that differ between the tree an early lane read and the snapshot; [] for any other lane."""
    own = (read_status(review_dir, name) or {}).get("baseline")
    if not own:
        return []
    d = pathlib.Path(review_dir)
    read, snap = ({path: digest for digest, path in read_baseline(d / f)} for f in (own, "baseline.sha256"))
    return sorted(p for p in read.keys() | snap.keys() if read.get(p) != snap.get(p) and file_kind(p) != "doc")


def rule_gaps(review_dir, waived=()):
    """{lane: [rule files rules.json gives it that no report's 規則核對 section names]}; {} without a rules.json."""
    d = pathlib.Path(review_dir)
    if not (d / RULES_FILE).is_file():
        return {}
    # WHY any report and not only that lane's: what matters is that somebody checked the rule, so a lane sent
    # afterwards can make up for one that did not.
    said = "\n".join(section_text(p.read_text(encoding="utf-8", errors="replace"), RULES_SECTION) or ""
                     for p in sorted(d.glob("lane-*.md")) if lane_name(p.stem) not in waived)
    gaps = collections.defaultdict(list)
    for rule, lane in sorted(json.loads((d / RULES_FILE).read_text(encoding="utf-8")).items()):
        if rule not in said:
            gaps[lane].append(rule)
    return dict(gaps)


def unread_rules(review_dir, waived, lanes):
    """(fails, warns): rule files no lane's own state shows as unread: a waived or vanished lane's, or never handed out."""
    d = pathlib.Path(review_dir)
    fails, warns = [], []
    for lane, rules in rule_gaps(d, waived).items():
        if lane in waived:
            warns.append(f"{lane} 免交，它名下的規則沒有人核對：{'、'.join(rules)}")
        elif lane not in lanes:
            fails.append(f"rules.json 把 {len(rules)} 份規則分給 {lane}，這裡沒有這一路，重跑 rulesfor.py --assign")
    files = d / "files.txt"
    # WHY not plan-*: a PLAN review freezes the tree it plans on, so its files.txt is not the change under review.
    if ((d / RULES_FILE).exists() or RULES_FILE in waived or d.resolve().name.startswith("plan")
            or not any((d / "tasks").glob("*.md")) or not files.is_file() or not files.read_text(encoding="utf-8").strip()):
        return fails, warns
    how = (f"規則檔沒有分給各路（沒有 {RULES_FILE}）。派工單寫完、扇出之前跑 python3 {pathlib.Path(__file__).with_name('rulesfor.py')} "
           f"--assign {d} --root <快照>；各路都審完了才發現，就加寫一張 tasks/rules.md 再跑，補派這一路；"
           f"用不到規則檔才 --waive {RULES_FILE}=<理由>")
    (fails if files.stat().st_mtime >= RULES_SINCE else warns).append(how)
    return fails, warns


def classify(review_dir, name, waived, acked, baseline_mtime):
    """-> (state, detail, [{n, severity, title, location}, ...])."""
    state, detail, heads = _report_state(review_dir, name, waived, acked, baseline_mtime)
    left = rule_gaps(review_dir, waived).get(name) if state in _PASS and state != "waived" else None
    if left:
        return "rules-missing", f"{len(left)} 份規則沒有核對（寫進任何一路報告的「## {RULES_SECTION}」都算）：{'、'.join(left)}", heads
    return state, detail, heads


def _report_state(review_dir, name, waived, acked, baseline_mtime):
    """classify, from the lane's own report and status alone."""
    if name in waived:
        return "waived", waived[name], []
    st = read_status(review_dir, name)
    if st is not None and (st.get("rc") != 0 or st.get("ok") is False):
        return "failed", f"status rc={st.get('rc')} {st.get('error') or ''}".strip(), []
    f = pathlib.Path(review_dir) / f"lane-{name}.md"
    if not f.exists():
        return "missing", "no report", []
    text = f.read_text(encoding="utf-8", errors="replace")
    if not text.strip():
        return "empty", f"{f.stat().st_size} bytes", []
    if st is not None and st.get("baseline"):
        try:
            changed = early_changes(review_dir, name)
        except OSError as e:
            return "stale", f"ran before the freeze, nothing to compare with: {e}", []
        if changed and classify(review_dir, f"{name}-delta", waived, acked, baseline_mtime)[0] not in _PASS:
            return "stale", f"needs lane {name}-delta, changed since it ran: {', '.join(changed)}", []
    elif baseline_mtime is not None and f.stat().st_mtime < baseline_mtime:
        return "stale", "older than baseline.sha256", []
    lines = text.splitlines()
    heads = report_findings(text)
    if name in acked:
        return "acked", f"{len(heads)} findings + merged by hand", heads
    mismatch = _count_mismatch(st, heads)
    if heads:
        stray = stray_findings(text)
        if stray:
            # WHY: one `## [HIGH]` among proper headings used to pass as ok with that finding silently unnumbered.
            return "mixed", f"{len(heads)} findings + {len(stray)} other-shaped [SEVERITY] lines (line {stray[0]})", heads
        if mismatch:
            return "count-mismatch", mismatch, heads
        return "ok", f"{len(heads)} findings", heads
    # WHY: every report ends with 已查證無問題, so a report whose findings use another heading shape
    # (`## [HIGH]`, `### 1. [HIGH]`, `**[HIGH]**`, `【HIGH】`) would otherwise pass as ok-zero with its ids dropped.
    if not _SEV_TOKEN.search(text) and any((m := _MD_HEAD.match(x)) and "已查證無問題" in m.group(2) for x in lines):
        if mismatch:
            # WHY: the schema says this lane found something the headings do not show (e.g. `### H1 …`).
            return "count-mismatch", mismatch, []
        return "ok-zero", "0 findings", []
    return "unformatted", "no [SEVERITY] / 已查證無問題 heading", []


def section_text(text, needle):
    """Lines under the first heading containing `needle`, up to the next heading of the same or higher level."""
    out, level = [], None
    for line in unfenced(text).splitlines():
        m = _MD_HEAD.match(line)
        if m and level is not None and len(m.group(1)) <= level:
            break
        if m and level is None and needle in m.group(2):
            level = len(m.group(1))
            continue
        if level is not None:
            out.append(line)
    return "\n".join(out) if level is not None else None


_NUMBERING = re.compile(r"^(?:§?\d+(?:\.\d+)*[.)、]?\s*)")


def accounting_text(text):
    """Text of 來源 cells and 未收錄 sections: where a finding id counts as merged.

    INVARIANT: same exclusions as _mdtable.map_tables — tables under a 收斂裁決 heading never account for an
    id (their 依據（來源報告） cells only mention it), and a section counts as 未收錄 only when its title starts
    with 未收錄 after the numbering (`## 地圖（0 未收錄）` is not one)."""
    keep, excl_level, verdict_level, src_cols = [], None, None, None
    for line in unfenced(text).splitlines():
        is_row = line.strip().startswith("|")
        m = _MD_HEAD.match(line)
        if m:
            level, title = len(m.group(1)), _NUMBERING.sub("", m.group(2).strip())
            if excl_level is not None and level <= excl_level:
                excl_level = None
            if verdict_level is not None and level <= verdict_level:
                verdict_level = None
            if verdict_level is None and "收斂裁決" in title:
                verdict_level = level
            if excl_level is None and verdict_level is None and title.startswith("未收錄"):
                excl_level = level
                continue
        if excl_level is not None:
            keep.append(line)
            src_cols = None
            continue
        if not is_row or verdict_level is not None:
            src_cols = None
            continue
        row = cells(line)
        if src_cols is None:
            # WHY: only the map's 來源 column says "this finding was merged here"; a verdict table's
            # 依據 cell or a results table that merely mentions an id does not account for it.
            src_cols = [i for i, c in enumerate(row) if "來源" in c]
            continue
        if all(_SEP_CELL.fullmatch(c) for c in row):
            continue
        keep.extend(row[i] for i in src_cols if i < len(row))
    return "\n".join(keep)


_TEST_REF = re.compile(r"測試\s*[:：]?\s*([^；;）)]+)")
_ID_SPLIT = re.compile(r"[、,，/／\s]+")


def plan_test_fails(doc, plan_path):
    """(fail messages, no-test count) for 改 PLAN dispositions that name no test the PLAN has.

    WHY: a PLAN-review finding marked 改 PLAN once shrank into a weaker test case (chat-image-publish R1:
    reviewed, adopted, then the test exercised the wrong state) — naming the test makes the adoption checkable."""
    texts = [plan_path.read_text(encoding="utf-8")]
    texts += [p.read_text(encoding="utf-8") for p in sorted((plan_path.parent / "plan-appendix").glob("*.md"))]
    known = {_norm_id(row[0]) for t in texts for tb in tables(t) for _, row in tb.rows if row}
    fails, no_test = [], 0
    for t, _, rows_ in map_tables(doc):
        col = pick_col(t.header, "處置")
        if col is None:
            continue
        map_ids = {_norm_id(row[0]) for _, row in rows_}
        for lineno, row in rows_:
            cell = row[col] if col < len(row) else ""
            if not cell.startswith("改 PLAN"):
                continue
            if "無測試：" in cell:
                no_test += 1
                continue
            m = _TEST_REF.search(cell)
            if not m:
                fails.append(f"{row[0]} (line {lineno}): 改 PLAN without 測試 <ID> or 無測試：<理由>")
                continue
            for tid in filter(None, _ID_SPLIT.split(m.group(1).strip())):
                if tid not in known or tid in map_ids:
                    fails.append(f"{row[0]} (line {lineno}): unknown test {tid} (not a table-row id in the PLAN files)")
    return fails, no_test


def _norm_id(cell):
    return cell.strip().strip("*`").strip()


def write_index(path, rows, heads_by_lane, strays_by_lane=None):
    """Markdown checklist (lane × severity counts, one row per finding) plus the same rows as JSON.
    Severity lines in other shapes (acked／mixed lanes) are listed unnumbered so they still reach the map."""
    def esc(s):
        return s.replace("|", "\\|").replace("\n", " ")
    strays_by_lane = strays_by_lane or {}
    md = ["# 審查發現索引（reviewcov.py --index 產生，勿手改）", "",
          "| lane | 狀態 | CRITICAL | HIGH | MEDIUM | LOW | 合計 | 未編號 |", "|---|---|---|---|---|---|---|---|"]
    items = []
    for name, state, _, _ in rows:
        heads = heads_by_lane.get(name, [])
        c = collections.Counter(h["severity"] for h in heads)
        md.append(f"| {name} | {state} | " + " | ".join(str(c[s]) for s in _SEVERITIES)
                  + f" | {len(heads)} | {len(strays_by_lane.get(name, []))} |")
        items.extend({"id": f"{name}#{h['n']}", "lane": name, **h} for h in heads)
    md += ["", "| id | 嚴重度 | 標題 | 位置 |", "|---|---|---|---|"]
    md += [f"| {i['id']} | {i['severity']}{('｜' + esc(i['tag'])) if i.get('tag') else ''} | {esc(i['title'])} | "
           f"{esc(i['location']) or '（缺）'} |" for i in items]
    loose = [(name, n, text_) for name, lst in strays_by_lane.items() for n, text_ in lst]
    if loose:
        md += ["", "## 未編號的 [SEVERITY] 行（主 session 人工併入地圖）", "", "| lane | 行 | 原文 |", "|---|---|---|"]
        md += [f"| {name} | {n} | {esc(text_[:160])} |" for name, n, text_ in loose]
    # WHY: `--index x.json` used to write the md and then overwrite it with the json.
    p = pathlib.Path(path).with_suffix(".md")
    j = p.with_suffix(".json")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(md) + "\n", encoding="utf-8")
    j.write_text(json.dumps(
        items + [{"id": None, "lane": name, "line": n, "text": text_} for name, n, text_ in loose],
        ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    no_loc = sum(1 for i in items if not i["location"])
    print(f"index: {len(items)} findings ({no_loc} without 位置), {len(loose)} unnumbered lines -> {p} (+ {j.name})")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("review_dir")
    ap.add_argument("review_md", nargs="?")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--index", metavar="PATH.md", help="write the findings checklist (+ PATH.json)")
    ap.add_argument("--section", metavar="TEXT", help="check only the section under the heading containing TEXT")
    ap.add_argument("--expect", action="append", default=[], metavar="NAME", help="lane that must have reported")
    ap.add_argument("--waive", action="append", default=[], metavar="NAME=REASON", help="lane excused, with reason")
    ap.add_argument("--ack-manual", action="append", default=[], metavar="NAME",
                    help="unformatted or mixed lane report the main session merged by hand")
    ap.add_argument("--plan-tests", action="store_true",
                    help="PLAN review map: each 改 PLAN disposition names 測試 <ID> that the PLAN files have")
    a = ap.parse_args()
    d = pathlib.Path(a.review_dir)

    waived = {}
    for w in a.waive:
        name, sep, reason = w.partition("=")
        if not sep or not reason.strip():
            ap.error(f"--waive needs NAME=REASON, got {w!r}")
        waived[lane_name(name.strip())] = reason.strip()
    acked = {lane_name(x) for x in a.ack_manual}
    expected = expected_lanes(d)
    for x in a.expect:
        expected.setdefault(lane_name(x), "--expect")
    present = {lane_name(f.stem) for f in d.glob("lane-*.md")}
    base = d / "baseline.sha256"
    baseline_mtime = base.stat().st_mtime if base.exists() else None

    rows, findings, heads_by_lane, state_of, strays_by_lane = [], {}, {}, {}, {}
    for name in sorted(set(expected) | present | set(waived)):
        state, detail, heads = classify(d, name, waived, acked, baseline_mtime)
        rows.append((name, state, expected.get(name, "report only"), detail))
        heads_by_lane[name], state_of[name] = heads, state
        for h in heads:
            findings[f"{name}#{h['n']}"] = (h["severity"], h["title"])
        report_path = d / f"lane-{name}.md"
        if state in ("acked", "mixed", "unformatted") and report_path.exists():
            lines = report_path.read_text(encoding="utf-8", errors="replace").splitlines()
            strays_by_lane[name] = [(n, lines[n - 1].strip()) for n in stray_findings("\n".join(lines))]
    for name, p, st in renamed_failed_statuses(d):
        if name in waived:
            continue  # already a waived row from the loop above
        if name in state_of:
            name = p.name  # WHY: `lane-go.status.json.bak` must not hide behind lane go's own row.
        detail = (f"renamed status {p.name}: {st.get('lane') or '?'} {pathlib.Path(str(st.get('packet') or '?')).name} "
                  f"rc={st.get('rc')} {st.get('error') or ''}").strip()
        rows.append((name, "failed", "renamed", detail))
        heads_by_lane[name], state_of[name] = [], "failed"

    print(f"{'lane':16} {'state':14} {'expected via':12} detail")
    for name, state, via, detail in rows:
        # WHY these in full: the files they name are what the <name>-delta or the make-up lane is told to look at.
        print(f"{name:16} {state:14} {via:12} {detail if state in ('stale', 'rules-missing') else detail[:90]}")
    fails = [f"{name} {state}" for name, state, _, _ in rows if state not in _PASS]
    # WHY printed here and not with the other fails: --list is run between the freeze and the fan-out, in time to act on it.
    rule_fails, rule_warns = unread_rules(d, waived, state_of)
    for label, messages in (("FAIL", rule_fails), ("WARN", rule_warns)):
        for x in messages:
            print(f"  {label} {x}")
    if rule_fails:
        fails.append("rule files without a reader")
    if not expected:
        fails.insert(0, "lane coverage unknown (no tasks/, ext-*.log, *.status.json or --expect)")
        print("lane coverage unknown: no tasks/, ext-*.log, lane-*.status.json or --expect - "
              "a lane that never reported would be invisible")
    if a.index:
        write_index(a.index, rows, heads_by_lane, strays_by_lane)

    if a.list:
        for fid, (sev, title) in findings.items():
            print(f"{fid:24} {sev:8} {title[:100]}")
        return
    if not a.review_md:
        if fails:
            print("FAIL: " + "; ".join(fails))
        sys.exit(1 if fails else 0)

    doc = pathlib.Path(a.review_md).read_text(encoding="utf-8")
    if a.section:
        doc = section_text(doc, a.section)
        if doc is None:
            print(f"FAIL: no heading containing {a.section!r} in {a.review_md}")
            sys.exit(1)
    text = accounting_text(doc)
    # WHY: `go#1` must not be satisfied by `go#12`, nor by `algo#1`.
    missing = [fid for fid in findings if not re.search(rf"(?<![A-Za-z0-9_-]){re.escape(fid)}(?!\d)", text)]
    print(f"{len(findings) - len(missing)}/{len(findings)} lane findings accounted for in {a.review_md}"
          " (來源 cells and 未收錄 sections only)")
    for sev in _SEVERITIES:
        for fid in missing:
            if findings[fid][0] == sev:
                print(f"  missing {sev:8} {fid:24} {findings[fid][1][:90]}")
    if missing:
        fails.append(f"{len(missing)} finding ids missing from the map")

    seen = collections.defaultdict(list)
    warns = []
    for t, _, rows_ in map_tables(doc):
        missing_cols = [c for c in ("宣稱嚴重度", "位置") if pick_col(t.header, c) is None]
        if missing_cols:
            warns.append(f"map table at line {rows_[0][0]} has no {'／'.join(missing_cols)} column")
        sevcol = pick_col(t.header, "宣稱嚴重度")
        for lineno, row in rows_:
            for rid in row_ids(row[0], any_prefix=True):
                seen[rid].append(lineno)
                claimed = _SEV_WORD.findall(_PAREN.sub("", row[sevcol])) if sevcol is not None and sevcol < len(row) else []
                if claimed and rid[0] in "RL" and rid[1:2].isdigit() and (claimed[0].upper() == "LOW") != (rid[0] == "L"):
                    warns.append(f"{rid} is in the {'L' if rid[0] == 'L' else 'R'} series but claims {claimed[0].upper()} "
                                 f"(line {lineno})")
    dups = {rid: lines for rid, lines in seen.items() if len(lines) > 1}
    for rid, lines in dups.items():
        print(f"  duplicate map id {rid} at lines {', '.join(map(str, lines))}")
    if dups:
        fails.append(f"{len(dups)} map ids repeat (several review rounds in one doc → --section)")

    # INVARIANT: acked／waived／unformatted lanes have no trustworthy numbering, so their ids are not checked.
    dangling = []
    for lane, n in dict.fromkeys(_SRC_TOKEN.findall(text)):
        if lane not in state_of:
            dangling.append(f"{lane}#{n} (no such lane)")
        elif state_of[lane] in _ENUMERATED and not 1 <= int(n) <= len(heads_by_lane[lane]):
            dangling.append(f"{lane}#{n} ({lane} has {len(heads_by_lane[lane])})")
    for x in dangling:
        print(f"  dangling source {x}")
    if dangling:
        fails.append(f"{len(dangling)} 來源 ids point at no finding")
    if a.plan_tests:
        pfails, no_test = plan_test_fails(doc, pathlib.Path(a.review_md))
        for x in pfails:
            print(f"  {x}")
        print(f"{no_test} 改 PLAN without a test (無測試：…)")
        if pfails:
            fails.append(f"{len(pfails)} 改 PLAN dispositions name no PLAN test")
    no_loc = {name: sum(1 for h in hs if not h["location"]) for name, hs in heads_by_lane.items()}
    warns += [f"{name}: {n} finding(s) without a `- 位置：` line" for name, n in no_loc.items() if n]
    for w in warns:
        # WHY: required-field gaps are flagged, not failed — the map is still usable and the main session decides.
        print(f"  WARN {w}")
    if fails:
        print("FAIL: " + "; ".join(fails))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
