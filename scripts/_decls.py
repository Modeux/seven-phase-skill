# -*- coding: utf-8 -*-
"""Top-level declarations of a slice's target files and the tests beside them, with line numbers — the
"宣告位置" table `mkbrief.py` appends so an agent reads a named symbol at its line instead of searching.

Usage (library):
  from _decls import scan_paths
  rows = scan_paths(root, ["backend-golang/internal/x/a.go", "angular-workspace/.../b.ts"])
  # [(rel_path, is_test, [(label, line), ...]), ...]

Regex, not a parser: Go top-level func／method／type, TS exports and 2-space class members, Python top-level
def／class and their methods. Test files list helpers only (stubs, fakes, fixtures, builders), not the test
cases. A file that does not exist yet is skipped.
"""
import pathlib
import re

# WHY: 12-02 retro — 18.6% of sampled agent steps were searches, a third of them for symbols the brief
# named without a location; the cap keeps a 3,000-line file from turning the table into required reading.
MAX_PER_FILE = 60
MAX_TEST_FILES = 12

_GO_FUNC = re.compile(r"^func (?:\(\s*(?:\w+\s+)?\*?\s*(\w+)(?:\[[^\]]*\])?\s*\)\s*)?(\w+)")
_GO_TYPE = re.compile(r"^type (\w+)")
_GO_VAR = re.compile(r"^(?:var|const) (\w+)")
_GO_TEST_CASE = re.compile(r"^(Test|Benchmark|Fuzz|Example)[A-Z_]|^(Test|Benchmark|Fuzz|Example)$")

_TS_EXPORT = re.compile(r"^export (?:default )?(?:declare )?(?:abstract )?(?:async )?"
                        r"(function\*?|class|interface|type|enum|const|let) +(\w+)")
_TS_TOP = re.compile(r"^(?:export )?(?:async )?(function\*?|class|const|let) +(\w+)")
_TS_MEMBER = re.compile(r"^  (?:(?:public|private|protected|static|async|override|readonly|get|set) +)*"
                        r"(#?\w+)\s*(?:<[^>]*>)?\s*(\(|=\s*(?:signal|computed|input|output|model|linkedSignal|"
                        r"resource|viewChild|viewChildren|contentChild|inject)\b)")
_TS_KEYWORDS = {"if", "for", "while", "switch", "return", "catch", "constructor", "super", "await", "new", "typeof"}

_PY_TOP = re.compile(r"^(def|class|async def) (\w+)")
_PY_METHOD = re.compile(r"^    (?:async )?def (\w+)")

# INVARIANT: a test file contributes only declarations whose names look like helpers; the slice needs to
# find the fake／stub it should reuse, not every case name (those it greps for on purpose).
_HELPER = re.compile(r"^(?:stub|fake|fixture|mock|make|build|create|new|setup|seed|with|given|render|mount|"
                     r"spy|dummy|test(?:ing)?[A-Z]|helper)", re.IGNORECASE)


def is_test(path):
    n = path.name
    return (n.endswith("_test.go") or n.endswith(".spec.ts") or n.startswith("test_") and n.endswith(".py")
            or n.endswith("_test.py") or n == "conftest.py")


def sibling_tests(path):
    """Test files in the same directory as a non-test target, by language."""
    d = path.parent
    if path.suffix == ".go":
        pats = ["*_test.go"]
    elif path.suffix == ".ts":
        pats = ["*.spec.ts"]
    elif path.suffix == ".py":
        pats = ["test_*.py", "*_test.py", "conftest.py"]
    else:
        return []
    found = sorted({p for pat in pats for p in d.glob(pat) if p.is_file()})
    stem = path.name[: -len(path.suffix)]
    if path.suffix == ".ts":
        # WHY: Go test files share one package's helpers, but an Angular feature folder holds dozens of specs
        # for other components; only the ones importing the target carry fakes the slice would reuse.
        found = [p for p in found if _imports(p, stem)]
    # WHY: the paired test (x.go → x_test.go, x.ts → x.spec.ts) first, so the cap never drops it.
    return sorted(found, key=lambda p: (not p.name.startswith(stem + "_test") and not p.name.startswith(stem + ".spec")
                                        and p.name != "test_" + path.name, p.name))


def _imports(spec, stem):
    try:
        text = spec.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    return re.search(r"""from\s+['"](?:[\w.@-]*/)*""" + re.escape(stem) + r"""['"]""", text) is not None


def _go(lines, test):
    out = []
    for n, line in enumerate(lines, 1):
        m = _GO_FUNC.match(line)
        if m:
            recv, name = m.group(1), m.group(2)
            if test and (recv or _GO_TEST_CASE.match(name) or name == "TestMain"):
                continue
            out.append(("{}.{}".format(recv, name) if recv else name, n))
            continue
        m = _GO_TYPE.match(line)
        if m:
            out.append(("type " + m.group(1), n))
            continue
        m = _GO_VAR.match(line)
        if m and test and _HELPER.match(m.group(1)):
            out.append((m.group(1), n))
    return out


def _ts(lines, test):
    out = []
    for n, line in enumerate(lines, 1):
        if test:
            m = _TS_TOP.match(line) or re.match(r"^\s+(?:async )?(function|const|let) +(\w+)", line)
            if m and (line[:1].strip() and m.group(1) in ("function", "function*", "class") or _HELPER.match(m.group(2))):
                out.append((m.group(2), n))
            continue
        m = _TS_EXPORT.match(line)
        if m:
            kind = m.group(1).rstrip("*")
            out.append((m.group(2) if kind in ("function", "const", "let") else "{} {}".format(kind, m.group(2)), n))
            continue
        m = _TS_MEMBER.match(line)
        if m and m.group(1) not in _TS_KEYWORDS:
            out.append(("." + m.group(1), n))
    return out


def _py(lines, test):
    out, cls = [], None
    for n, line in enumerate(lines, 1):
        m = _PY_TOP.match(line)
        if m:
            kind, name = m.group(1), m.group(2)
            cls = name if kind == "class" else None
            if test and (name.startswith("test") or kind == "class" and name.startswith("Test")):
                continue
            out.append(("class " + name if kind == "class" else name, n))
            continue
        m = _PY_METHOD.match(line)
        if m and cls and not test and not m.group(1).startswith("__"):
            out.append(("{}.{}".format(cls, m.group(1)), n))
        elif line[:1].strip() and not line.startswith(("@", "#")):
            cls = None
    return out


_BY_SUFFIX = {".go": _go, ".ts": _ts, ".py": _py}


def scan_file(path, test):
    """[(label, line)] for one file, or None when the language is not scanned or the file is unreadable."""
    fn = _BY_SUFFIX.get(path.suffix)
    if fn is None:
        return None
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return None
    return fn(lines, test)


def scan_paths(root, rel_paths):
    """[(rel path, is test, [(label, line)])] for the targets that exist plus their sibling tests, each file
    once, targets first in the given order."""
    root = pathlib.Path(root)
    targets, tests, seen = [], [], set()
    for rel in rel_paths:
        p = root / rel
        if not p.is_file() or p in seen:
            continue
        seen.add(p)
        (tests if is_test(p) else targets).append(p)
    extra = []
    for p in targets:
        for t in sibling_tests(p):
            if t not in seen:
                seen.add(t)
                extra.append(t)
    rows = []
    for p in targets + tests + extra[:MAX_TEST_FILES]:
        decls = scan_file(p, is_test(p))
        if decls:
            rows.append((p.relative_to(root).as_posix(), is_test(p), decls))
    return rows, max(len(extra) - MAX_TEST_FILES, 0)


def render(rows, dropped_tests=0):
    """Markdown lines, one per file; None when nothing was found."""
    if not rows:
        return None
    out = []
    for rel, test, decls in rows:
        shown = decls[:MAX_PER_FILE]
        more = "、…另 {} 個".format(len(decls) - MAX_PER_FILE) if len(decls) > MAX_PER_FILE else ""
        out.append("- `{}`{}：{}{}".format(rel, "（測試）" if test else "",
                                           "、".join("`{}` L{}".format(label, n) for label, n in shown), more))
    if dropped_tests:
        out.append("- 同目錄另有 {} 份測試檔沒列（上限 {} 份）".format(dropped_tests, MAX_TEST_FILES))
    return out
