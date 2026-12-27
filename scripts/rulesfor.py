# -*- coding: utf-8 -*-
"""Which rule files apply to a set of paths — `mkbrief.py` lists them in every brief under 適用的規則 — and, for a
review, which lane reads each of them.

Usage:
  python3 rulesfor.py <path>...           # one line per hit rule file, with the paths that hit it
  python3 rulesfor.py --root <repo> ...   # default: git toplevel of cwd
  python3 rulesfor.py --assign tmp/<slug>/review --root <snapshot>    # phase 6, sheets written, lanes not started

Hits, for each path (existing or not yet created):
  1. `.claude/rules/**/*.md` whose frontmatter `paths:` glob matches it (`**` crosses directories,
     `*` does not, `{a,b}` is either); rule files without `paths:` are always loaded and are skipped.
  2. every subdirectory `CLAUDE.md` between the repo root and the path's directory (the root one is
     always loaded).

--assign gives every rule file that <review dir>/files.txt hits to exactly one lane: it writes rules.json ({rule: lane})
and a `## 歸你核對的規則` section into that lane's tasks/<lane>.md. The lane answers in its report's `## 規則核對`, and
reviewcov.py refuses the review while a rule is answered for in no report. A rule goes to a lane that reads that kind of
code, and past 90KB of rules on one lane to whoever has room. Never given any: ui*, test*, pr-test*, *-delta, external
lanes, and a lane that has reported. Run again, it replaces the sections and leaves alone what a report already answers
for, so a sheet added later (tasks/rules.md) gets exactly the rest. Exit 2: nothing to read from or nobody to give to.
WHY handed out and not left to load by path: a Bash call that reads several files loads no rule, and since the 12-22
model that is how 96% of files are read; a reviewer went from 7-12 rule files to 1-5 without anything saying so.
WHY: no following of `.claude/rules/...` mentions — the parent CLAUDE.md files carry topic indexes
naming every rule file, so one level of links pulled in a third of the rule tree as noise.
WHY no PLAN table any more: the hand-filled `## 規則對照` table and its `--check` gate were removed on 12-02 —
the retro's acceptance check found "the rule existed, the PLAN did not apply it" unchanged (about 11 rows against a
limit of 2); rules that keep being missed become mechanical gates instead.
"""
import argparse
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import _common  # noqa: E402
from _lanes import read_status  # noqa: E402
from reviewcov import RULES_FILE, RULES_SECTION, rule_gaps  # noqa: E402

_H2 = re.compile(r"^##\s+(.*)$")
_BRACES = re.compile(r"\{([^{}]*)\}")

ROOM = 90 * 1024
# WHY: ui* measures in a browser and *-delta looks only at what changed since another lane ran. The test lane is the
# slowest of the wave as it is, and often starts in phase 5, before there is anything to hand out.
_TAKES_NO_RULES = re.compile(r"^(?:ui|test|pr-?test)|-delta$")
# Who reads a kind of rule best, by the start of the lane's name. A rule tries every line its path matches, top down.
_READERS = tuple((re.compile(rx), names) for rx, names in (
    (r"^ai-service/|/python/", ("py",)),
    (r"^db/|sqlc|messages-readers|river-schema", ("db", "database")),
    (r"a11y", ("a11y",)),
    (r"credit|payment|kill-switch|user-identity|[/-](?:auth|age)-", ("sec", "money")),
    (r"^angular-workspace/|/frontend/", ("ts", "typescript", "a11y", "spec")),
    (r"^backend-golang/|/(?:gateway|worker|golang)/", ("go", "silent", "impact", "reach", "timing", "spec")),
    (r"", ("",)),
))
_SHEET_SECTION = re.compile(r"\n*<!-- rulesfor\.py --assign .*?<!-- /rulesfor\.py --assign -->\n*", re.S)


def _alternatives(pattern):
    """`a/{b,c}.go` -> [`a/b.go`, `a/c.go`]; a brace without its pair stays an ordinary character."""
    m = _BRACES.search(pattern)
    if not m:
        return [pattern]
    return [x for part in m.group(1).split(",") for x in _alternatives(pattern[:m.start()] + part + pattern[m.end():])]


def glob_re(pattern):
    return re.compile("(?:" + "|".join(map(_one_glob, _alternatives(pattern))) + r")\Z")


def _one_glob(pattern):
    out, i = [], 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return "".join(out)


def rule_globs(text):
    """`paths:` list from YAML frontmatter, or [] when the file has none."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return []
    globs, inside = [], False
    for line in lines[1:]:
        if line.strip() == "---":
            break
        if re.match(r"^paths:\s*$", line):
            inside = True
        elif inside and re.match(r"^\s*-\s*", line):
            globs.append(re.sub(r"^\s*-\s*", "", line).strip().strip("'\""))
        elif inside and line.strip():
            inside = False
    return globs


def sections(text):
    return [m.group(1).strip() for m in map(_H2.match, text.splitlines()) if m]


def hits(root, paths):
    """{rule file: sorted matrix paths that hit it}."""
    found = {}
    for rule in sorted((root / ".claude/rules").rglob("*.md")):
        res = [glob_re(g) for g in rule_globs(rule.read_text(encoding="utf-8"))]
        for p in paths:
            if any(r.match(p) for r in res):
                found.setdefault(rule.relative_to(root).as_posix(), set()).add(p)
    for p in paths:
        parts = pathlib.PurePosixPath(p).parent.parts
        for n in range(1, len(parts) + 1):
            md = pathlib.PurePosixPath(*parts[:n], "CLAUDE.md").as_posix()
            if (root / md).is_file():
                found.setdefault(md, set()).add(p)
    return {k: sorted(v) for k, v in sorted(found.items())}


def open_lanes(review_dir):
    """Lanes with a task sheet and no report yet, a failed run's report being none; those that take no rules left out."""
    out = []
    for name in sorted(p.stem for p in (review_dir / "tasks").glob("*.md") if not _TAKES_NO_RULES.search(p.stem)):
        st = read_status(review_dir, name)
        failed = st is not None and (st.get("rc") != 0 or st.get("ok") is False)
        if failed or not (review_dir / f"lane-{name}.md").exists():
            out.append(name)
    return out


def share_out(sizes, lanes):
    """{rule: lane}: biggest rule first, to the least loaded of the lanes that read its kind best and still have room."""
    load, given = dict.fromkeys(lanes, 0), {}
    for rule, size in sorted(sizes.items(), key=lambda x: (-x[1], x[0])):
        kinds = (names for rx, names in _READERS if rx.search(rule))
        fit = next((f for names in kinds if (f := [x for x in lanes if x.startswith(names) and load[x] + size <= ROOM])), lanes)
        lane = min(fit, key=lambda x: (load[x], x))
        given[rule] = lane
        load[lane] += size
    return given


def _kb(size):
    return f"{size / 1024:.0f}KB"


def _sheet_section(root, sizes, found):
    def why(paths):
        return "、".join(paths[:3]) + (f" 等 {len(paths)} 檔" if len(paths) > 3 else "")
    return "\n".join([
        "<!-- rulesfor.py --assign 產生：重跑會整段換掉，手寫的放在這段外面 -->",
        f"## 歸你核對的規則（{len(sizes)} 份，{_kb(sum(sizes.values()))}）",
        "別路不看這幾份，你漏掉就沒有人看。先用 Read 一份一份讀完（Bash 一次 cat 好幾份，輸出會被截掉），"
        "再拿裡面每一條 INVARIANT、禁令、「改這裡要一起改那裡」去對這次的 diff。違反的寫成發現；規則自己寫錯或過時，也寫成發現。",
        f"路徑接在快照 `{root}/` 後面；← 是命中它的改動檔。",
        *(f"- `{rule}`（{_kb(size)}）← {why(found[rule])}" for rule, size in sorted(sizes.items())),
        "",
        f"報告另加一節 `## {RULES_SECTION}`，上面每份一行、路徑照抄，少一份收件閘就退件：",
        "``- `<路徑>`：<核對了哪幾條> → <沒問題／發現 #n／不適用（理由）>``",
        "<!-- /rulesfor.py --assign -->"])


def _put_section(sheet, section):
    old = sheet.read_text(encoding="utf-8")
    rest = _SHEET_SECTION.sub("\n", old)
    if section or rest != old:
        sheet.write_text(rest.rstrip("\n") + "\n" + (f"\n{section}\n" if section else ""), encoding="utf-8")


def assign(review_dir, root):
    """Hand every rule file the frozen change hits to one lane; -> exit code."""
    listed, record = review_dir / "files.txt", review_dir / RULES_FILE
    if not listed.is_file():
        print(f"rulesfor: 沒有 {listed}，先用 mkpatch.py 凍結這次的改動", file=sys.stderr)
        return 2
    found = hits(root, [x.strip() for x in listed.read_text(encoding="utf-8").splitlines() if x.strip()])
    lanes = open_lanes(review_dir)
    before = json.loads(record.read_text(encoding="utf-8")) if record.is_file() else {}
    # WHY the open lanes are left out: a failed run's report is about to be written again and answers for nothing.
    unread = {rule for rules in rule_gaps(review_dir, lanes).values() for rule in rules}
    kept = {rule: lane for rule, lane in before.items() if rule in found and rule not in unread}
    sizes = {rule: (root / rule).stat().st_size for rule in found if rule not in kept}
    if sizes and not lanes:
        print(f"rulesfor: {len(sizes)} 份規則沒有一路可以分（都交件了，或只有不收規則的 ui／test／-delta）。"
              f"加寫一張 {review_dir}/tasks/rules.md（lane-reviewer，只核對規則）再跑一次：\n  " + "\n  ".join(sizes), file=sys.stderr)
        return 2
    given = share_out(sizes, lanes)
    print(f"rulesfor: {len(sizes)} 份規則、{_kb(sum(sizes.values()))} 分給 {len(set(given.values()))} 路 -> {record}"
          + (f"（另 {len(kept)} 份已有報告核對過，不重分）" if kept else ""))
    for lane in lanes:
        own = {rule: sizes[rule] for rule, x in given.items() if x == lane}
        _put_section(review_dir / "tasks" / f"{lane}.md", _sheet_section(root, own, found) if own else "")
        print(f"  {lane:14} {len(own):3} 份 {_kb(sum(own.values())):>6}")
    record.write_text(json.dumps({**kept, **given}, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="*")
    ap.add_argument("--root")
    ap.add_argument("--assign", metavar="REVIEW_DIR", help="hand the rule files to the review's lanes")
    a = ap.parse_args()
    if bool(a.assign) == bool(a.paths):
        ap.error("give paths, or --assign REVIEW_DIR")
    if a.assign and not a.root:
        ap.error("--assign needs --root <snapshot>, the tree the lanes read")
    root = pathlib.Path(a.root).absolute() if a.root else _common.toplevel(".")
    # WHY: hits() reads a missing rules directory as "no rule applies", so a wrong --root would print nothing and look clean.
    if not (root / ".claude/rules").is_dir():
        print("rulesfor: {} 底下沒有 .claude/rules（--root 錯了？）".format(root), file=sys.stderr)
        return 2
    if a.assign:
        return assign(pathlib.Path(a.assign).absolute(), root)
    for f, why in hits(root, [p.strip("/") for p in a.paths]).items():
        secs = "／".join(sections((root / f).read_text(encoding="utf-8")))
        print("{}  ← {}{}".format(f, "、".join(why), "  ({})".format(secs) if secs else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
