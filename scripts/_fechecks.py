# -*- coding: utf-8 -*-
"""Run gate.py's fe-checks items a few at a time and print each one's output as one framed block, in the order given.

Usage: python3 _fechecks.py JOBS '[["name", ["node", "scripts/name"]], ...]'

Block: `=== fe-check <name>`, the item's stdout and stderr, `=== fe-check-exit <name> <rc>`. A block is printed only
once its item has ended, so two items never interleave; an item killed by a signal reports a negative rc.
"""
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor


def run(item):
    name, argv = item
    try:
        p = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        return name, p.stdout, p.returncode
    except OSError as e:
        return name, f"cannot start {argv[0]}: {e}\n".encode("utf-8"), 127


def main():
    jobs, items = int(sys.argv[1]), json.loads(sys.argv[2])
    out = sys.stdout.buffer
    with ThreadPoolExecutor(max(1, jobs)) as pool:
        for name, text, rc in pool.map(run, items):
            out.write(f"=== fe-check {name}\n".encode("utf-8") + text)
            if text and not text.endswith(b"\n"):
                out.write(b"\n")
            out.write(f"=== fe-check-exit {name} {rc}\n".encode("utf-8"))
            out.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
