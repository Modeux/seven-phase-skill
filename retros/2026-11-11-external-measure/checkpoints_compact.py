# -*- coding: utf-8 -*-
"""Re-run 2026-11-10-fp-measure/checkpoints.py with one change: an owner reply that is a pasted `/compact …`
is its own bucket instead of `steer`. Usage (from the repo root): python3 checkpoints_compact.py [--days 35]

WHY: both external reviewers (2026-11-11) said `steer %` cannot be read as "the owner changed direction":
the original counts any reply over 24 chars as steer (a pasted /compact is one) and leaves the
new-session handoffs (`clear-go`) out of the denominator.
"""
import pathlib
import sys

SRC = pathlib.Path(__file__).resolve().parents[1] / "2026-11-10-fp-measure" / "checkpoints.py"
code = SRC.read_text()
old_kind = 'kind = "go" if len(t) <= 24 or GO.match(t) else "steer"'
old_head = "    print(f\"{'phase':>5}{'ckpt':>6}"
assert code.count(old_kind) == 1 and code.count(old_head) == 1
code = code.replace(old_kind, 'kind = "compact" if t.lstrip().startswith("/compact") else '
                              '("go" if len(t) <= 24 or GO.match(t) else "steer")')
extra = '''    print("phase  ckpt   go  steer  compact  clear-go   steer / all replies")
    for n in sorted(stat):
        s = stat[n]
        den = s["go"] + s["steer"] + s["compact"] + s["cleared_go"]
        print(f"{n:>5}{s['checkpoints']:>6}{s['go']:>5}{s['steer']:>7}{s['compact']:>9}{s['cleared_go']:>10}"
              f"{(str(round(100 * s['steer'] / den)) + '%' if den else '-'):>12}  ({s['steer']}/{den})")
    print()
'''
code = code.replace(old_head, extra + old_head)
sys.argv[0] = str(SRC)
exec(compile(code, str(SRC), "exec"), {"__name__": "__main__", "__file__": str(SRC)})
