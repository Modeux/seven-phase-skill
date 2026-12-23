# -*- coding: utf-8 -*-
"""Compare gate.py Go runs of one tree test by test: did a faster run also run less?

Usage:
  python3 gocmp.py BASE.out OTHER.out [OTHER.out ...]

Each .out is a gate.py --out file with its .summary.json beside it. Two runs are the same when every package has the
same tests, each full subtest name ended the same way the same number of times, and verdict, counts, failures and
known reds agree. Seconds and order are not compared, nor what a failed test printed. It is for one thing: a sliced
run against an unsliced one (--no-shard) of one tree nobody edits, in either order; a difference counts whichever way
it goes. The same result from any other pair is `NOTHING PROVED`.

Exit: 0 all the same, 1 a difference, 2 nothing proved: a file is missing or not a Go run, the runs are of different
trees, contents or commands (a --shuffle seed may differ), were cut short, or are not one sliced and one unsliced.
"""
import argparse
import collections
import json
import re
import sys

END_RE = re.compile(r"--- (PASS|FAIL|SKIP): (.+?) \([\d.]+s\)$")
PACKAGE_RE = re.compile(r"^=== package (\S+) ===$")
SEED_RE = re.compile(r" -shuffle \S+")
FINISHED = ("GREEN", "RED", "RED-KNOWN")
MAX_LINES = 25


class Unusable(Exception):
    """A file that cannot be compared."""


def load(out):
    """(summary, Counter of (package, test, how it ended), what the summary says that has to agree)."""
    try:
        with open(out + ".summary.json", encoding="utf-8") as f:
            s = json.load(f)
        with open(out, encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except (OSError, ValueError) as e:
        raise Unusable(f"{out}: {e}")
    if s.get("mode") != "go":
        raise Unusable(f"{out}: not a Go test run (mode {s.get('mode')})")
    package, ends = None, collections.Counter()
    for line in lines:
        m = PACKAGE_RE.match(line)
        if m:
            package = m[1]
            continue
        # WHY search, not match: a test that prints without a newline puts its own text in front of the result.
        m = END_RE.search(line)
        if m:
            ends[(package, m[2], m[1])] += 1
    known = s.get("known_red") or {}
    says = {k: s[k] for k in ("verdict", "pass", "fail", "skip", "packages")}
    says.update({k: sorted(s[k]) for k in ("failed", "incomplete", "no_tests", "build")})
    says.update({f"known_red.{k}": sorted(known.get(k, [])) for k in ("existing", "new")})
    return s, ends, says


def compare(base, other):
    """Lines that name every difference; [] when the two runs are the same."""
    (_, was, said), (_, now, says) = base, other
    out = [f"summary {k}: {str(said[k])[:160]} -> {str(says[k])[:160]}" for k in said if said[k] != says[k]]
    out += [f"{p} {name} {how}: {was[(p, name, how)]} -> {now[(p, name, how)]}"
            for p, name, how in sorted(set(was) | set(now), key=str) if was[(p, name, how)] != now[(p, name, how)]]
    return out


def slices(run):
    """{./pkg: how many slices}; {} for an unsliced run."""
    return {x["pkg"]: len(x["slices"]) for x in (run[0].get("shards") or {}).get("sliced", [])}


def proves_nothing(base, other):
    """Why two runs that came out the same say nothing about slicing, or None."""
    if base[0]["verdict"] not in FINISHED:
        return f"both were cut short ({base[0]['verdict']})"
    if bool(base[0].get("shards")) == bool(other[0].get("shards")):
        return "one run has to be sliced and the other not (--no-shard)"
    # WHY: a package in one slice ran exactly as it does without slicing.
    split = {**slices(base), **slices(other)}
    whole = [p for p, n in split.items() if n < 2]
    return f"not split: {', '.join(whole)}" if whole else None if split else "no package was split"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("base")
    ap.add_argument("others", nargs="+", metavar="other")
    a = ap.parse_args(argv)
    try:
        base, others = load(a.base), [(o, load(o)) for o in a.others]
        trees = {r[0]["tree"] for r in [base] + [r for _, r in others]}
        if len(trees) > 1:
            raise Unusable(f"runs of different trees: {', '.join(sorted(trees))}")
        for out, run in [(a.base, base)] + others:
            # WHY not only the path: the same worktree an hour later is another tree.
            if not run[0].get("tree_state") or run[0]["tree_state"] != base[0].get("tree_state"):
                raise Unusable(f"{out}: its tree was edited, or its summary does not say what was in it")
            if SEED_RE.sub("", run[0]["cmd"]) != SEED_RE.sub("", base[0]["cmd"]):
                raise Unusable(f"different commands: {base[0]['cmd']} / {run[0]['cmd']}")
        if not base[1]:
            raise Unusable(f"{a.base}: no test ended in it")
    except Unusable as e:
        print(f"gocmp: {e}", file=sys.stderr)
        return 2
    print(f"base  {base[0]['verdict']} {base[0]['seconds']:g}s  {sum(base[1].values())} test ends in "
          f"{len({p for p, _, _ in base[1]})} packages  {a.base}")
    differ, idle = 0, []
    for out, run in others:
        lines = compare(base, run)
        differ += bool(lines)
        idle += [why for why in [None if lines else proves_nothing(base, run)] if why]
        how = " ".join(f"{p} x{n}" for p, n in {**slices(base), **slices(run)}.items()) or "unsliced"
        print(f"{'DIFF' if lines else 'SAME'}  {run[0]['verdict']} {run[0]['seconds']:g}s  {sum(run[1].values())} test ends  "
              f"{how}  {out}")
        for x in lines[:MAX_LINES]:
            print(f"   {x}")
        if len(lines) > MAX_LINES:
            print(f"   ... {len(lines)} differences")
    print("VERDICT " + (f"{differ} OF {len(others)} DIFFER" if differ else f"NOTHING PROVED: {idle[0]}" if idle else "ALL SAME"))
    return 1 if differ else 2 if idle else 0


if __name__ == "__main__":
    sys.exit(main())
