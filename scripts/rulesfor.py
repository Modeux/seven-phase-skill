# -*- coding: utf-8 -*-
"""Which rule files load for a set of paths — `mkbrief.py` lists them in every brief under 會自動載入的規則.

Usage:
  python3 rulesfor.py <path>...           # one line per hit rule file, with the paths that hit it
  python3 rulesfor.py --root <repo> ...   # default: git toplevel of cwd

Hits, for each path (existing or not yet created):
  1. `.claude/rules/**/*.md` whose frontmatter `paths:` glob matches it (`**` crosses directories,
     `*` does not); rule files without `paths:` are always loaded and are skipped.
  2. every subdirectory `CLAUDE.md` between the repo root and the path's directory (the root one is
     always loaded).
WHY: no following of `.claude/rules/...` mentions — the parent CLAUDE.md files carry topic indexes
naming every rule file, so one level of links pulled in a third of the rule tree as noise.
WHY no PLAN table any more: the hand-filled `## 規則對照` table and its `--check` gate were removed on 12-02 —
the retro's acceptance check found "the rule existed, the PLAN did not apply it" unchanged (about 11 rows against a
limit of 2); rules that keep being missed become mechanical gates instead.
"""
import argparse
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import _common  # noqa: E402

_H2 = re.compile(r"^##\s+(.*)$")


def glob_re(pattern):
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
    return re.compile("".join(out) + r"\Z")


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


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--root")
    a = ap.parse_args()
    root = pathlib.Path(a.root) if a.root else _common.toplevel(".")
    # WHY: hits() reads a missing rules directory as "no rule applies", so a wrong --root would print nothing and look clean.
    if not (root / ".claude/rules").is_dir():
        print("rulesfor: {} 底下沒有 .claude/rules（--root 錯了？）".format(root), file=sys.stderr)
        return 2
    for f, why in hits(root, [p.strip("/") for p in a.paths]).items():
        secs = "／".join(sections((root / f).read_text(encoding="utf-8")))
        print("{}  ← {}{}".format(f, "、".join(why), "  ({})".format(secs) if secs else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
