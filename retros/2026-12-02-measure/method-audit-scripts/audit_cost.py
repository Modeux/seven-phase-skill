#!/usr/bin/env python3
"""Dollars per label group (V/N/W and W subtypes) for the audit samples, from per-message usage (5m cache rate).
  python3 audit_cost.py"""
import collections, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from audit_agg import SAMPLES, MANUAL, remap
from audit_tl import build, find_agent, label_rows
from _usage import PRICES
tot = collections.Counter()
for sid, typ, why in SAMPLES:
    rows, brief, _ = build(find_agent(sid))
    rows = remap(label_rows(rows, brief), typ, MANUAL.get(sid, {}))
    c = collections.Counter()
    for r in rows:
        u = r["usage"]; p = PRICES.get(r.get("model") or "claude-opus-5-5", PRICES["claude-opus-5-5"])
        d = (u.get("input_tokens", 0) * p[0] + u.get("cache_creation_input_tokens", 0) * p[1]
             + u.get("cache_read_input_tokens", 0) * p[2] + u.get("output_tokens", 0) * p[3]) / 1e6
        c[r["lab2"][0]] += d; c[r["lab2"]] += d; c["all"] += d
    tot.update(c)
    print(f"{sid} {typ:18} all ${c['all']:.2f}  V {c['V']/c['all']*100:3.0f}%  N {c['N']/c['all']*100:3.0f}%  W {c['W']/c['all']*100:3.0f}% (${c['W']:.2f})  "
          + " ".join(f"{k}=${v:.2f}" for k, v in sorted(c.items()) if k.startswith("W:")))
print(f"TOTAL ${tot['all']:.2f}  W ${tot['W']:.2f} ({tot['W']/tot['all']*100:.0f}%)  " + " ".join(f"{k}=${v:.2f}({v/tot['all']*100:.1f}%)" for k, v in sorted(tot.items(), key=lambda kv: -kv[1]) if k.startswith("W:")))
