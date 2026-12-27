# -*- coding: utf-8 -*-
"""Tests for reviewcov.py — lane classification and dedup-map coverage over temp review dirs.

Usage:
  python3 -m unittest discover -s scripts/tests -p 'test_reviewcov.py' -v
"""
import datetime
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "reviewcov.py"
MAP = "| # | 條目 | 來源 |\n|---|---|---|\n"


def report(*sevs):
    body = "# lane report\n\n"
    for i, s in enumerate(sevs, 1):
        body += f"### [{s}] finding {i}\ndetail\n\n"
    return body + "## 已查證無問題\n- the rest\n"


class _Base(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self._td.name) / "review"
        (self.dir / "tasks").mkdir(parents=True)
        self.md = pathlib.Path(self._td.name) / "REVIEW.md"

    def tearDown(self):
        self._td.cleanup()

    def task(self, *names):
        for n in names:
            (self.dir / "tasks" / f"{n}.md").write_text("dispatch\n")

    def lane(self, name, text):
        p = self.dir / f"lane-{name}.md"
        p.write_text(text, encoding="utf-8")
        return p

    def review(self, text):
        self.md.write_text(text, encoding="utf-8")

    def run_cov(self, *extra, with_md=True):
        args = [sys.executable, str(SCRIPT), str(self.dir)]
        if with_md:
            args.append(str(self.md))
        r = subprocess.run(args + list(extra), capture_output=True, text=True, timeout=60)
        return r, r.stdout + r.stderr


class ReviewCovTest(_Base):
    def test_all_ok_lanes_with_ids_in_table_pass(self):
        self.task("go", "ts")
        self.lane("go", report("HIGH", "LOW"))
        self.lane("ts", report("MEDIUM"))
        self.review("| 編號 | 宣稱嚴重度 | 一句話 | 位置 | 與已知限制的關係 | 來源 |\n|---|---|---|---|---|---|\n"
                    "| 1 | HIGH | a | f.go | - | go#1, ts#1 |\n| 2 | LOW | b | f.go | - | go#2 |\n")
        r, out = self.run_cov()
        self.assertEqual(r.returncode, 0, out)
        self.assertIn("3/3", out)

    def test_ok_zero_lane_passes(self):
        self.task("go")
        self.lane("go", "# lane go\n\n## 已查證無問題\n- nothing wrong\n")
        self.review("no findings\n")
        r, out = self.run_cov()
        self.assertEqual(r.returncode, 0, out)
        self.assertIn("ok-zero", out)

    def test_expected_lane_without_report_is_missing(self):
        self.task("go", "ts")
        self.lane("go", report("LOW"))
        self.review(MAP + "| 1 | x | go#1 |\n")
        r, out = self.run_cov()
        self.assertEqual(r.returncode, 1, out)
        self.assertRegex(out, r"ts\s.*missing")
        self.assertIn("FAIL:", out)

    def test_empty_lane_file_fails(self):
        self.task("go")
        self.lane("go", "")
        self.review("x\n")
        r, out = self.run_cov()
        self.assertEqual(r.returncode, 1, out)
        self.assertRegex(out, r"go\s.*empty")

    def test_blank_lane_file_fails(self):
        self.task("go")
        self.lane("go", "  \n\n")
        self.review("x\n")
        r, out = self.run_cov()
        self.assertEqual(r.returncode, 1, out)
        self.assertRegex(out, r"go\s.*empty")

    def test_unformatted_fails_without_ack_and_passes_with_ack(self):
        (self.dir / "ext-codex.log").write_text("")
        self.lane("codex", "Here are my thoughts: the code is mostly fine.\n")
        self.review("x\n")
        r, out = self.run_cov()
        self.assertEqual(r.returncode, 1, out)
        self.assertRegex(out, r"codex\s.*unformatted")
        r, out = self.run_cov("--ack-manual", "codex")
        self.assertEqual(r.returncode, 0, out)
        self.assertRegex(out, r"codex\s.*acked")
        r, out = self.run_cov("--ack-manual", "lane-codex")
        self.assertEqual(r.returncode, 0, out)

    def test_report_older_than_baseline_is_stale(self):
        self.task("go")
        p = self.lane("go", report("LOW"))
        (self.dir / "baseline.sha256").write_text("abc  file\n")
        old = time.time() - 3600
        os.utime(p, (old, old))
        self.review(MAP + "| 1 | x | go#1 |\n")
        r, out = self.run_cov()
        self.assertEqual(r.returncode, 1, out)
        self.assertRegex(out, r"go\s.*stale")

    def test_report_newer_than_baseline_is_ok(self):
        self.task("go")
        base = self.dir / "baseline.sha256"
        base.write_text("abc  file\n")
        old = time.time() - 3600
        os.utime(base, (old, old))
        self.lane("go", report("LOW"))
        self.review(MAP + "| 1 | x | go#1 |\n")
        r, out = self.run_cov()
        self.assertEqual(r.returncode, 0, out)

    def test_failed_status_beats_present_report(self):
        self.lane("codex", report("HIGH"))
        (self.dir / "lane-codex.status.json").write_text(json.dumps({"lane": "codex", "rc": 1, "ok": False}))
        self.review(MAP + "| 1 | x | codex#1 |\n")
        r, out = self.run_cov()
        self.assertEqual(r.returncode, 1, out)
        self.assertRegex(out, r"codex\s.*failed")

    def test_ok_status_with_report_passes(self):
        self.lane("codex", report("HIGH"))
        (self.dir / "lane-codex.status.json").write_text(json.dumps({"lane": "codex", "rc": 0, "ok": True}))
        self.review(MAP + "| 1 | x | codex#1 |\n")
        r, out = self.run_cov()
        self.assertEqual(r.returncode, 0, out)

    def test_id_only_in_narrative_is_missing(self):
        self.task("go")
        self.lane("go", report("HIGH"))
        self.review("## 合併\nWe looked at go#1 and decided it was a dup.\n")
        r, out = self.run_cov()
        self.assertEqual(r.returncode, 1, out)
        self.assertRegex(out, r"missing\s+HIGH\s+go#1")

    def test_id_in_table_row_is_covered(self):
        self.task("go")
        self.lane("go", report("HIGH"))
        self.review("prose\n\n  | 條目 | 來源 | 嚴重度 | 裁決 | 處置 |\n  |---|---|---|---|---|\n"
                    "  | dup | go#1 | HIGH | confirmed | fixed |\n")
        r, out = self.run_cov()
        self.assertEqual(r.returncode, 0, out)

    def test_id_in_excluded_section_is_covered_until_next_peer_heading(self):
        self.task("go")
        self.lane("go", report("HIGH", "LOW"))
        self.review("## 未收錄（intake gate）\n- go#1 not a bug\n### detail\n- still inside\n\n"
                    "## 其他\n- go#2 mentioned in prose only\n")
        r, out = self.run_cov()
        self.assertEqual(r.returncode, 1, out)
        self.assertNotRegex(out, r"missing\s+HIGH\s+go#1")
        self.assertRegex(out, r"missing\s+LOW\s+go#2")

    def test_waived_lane_passes_and_prints_reason(self):
        self.task("go", "ts")
        self.lane("go", report("LOW"))
        self.review(MAP + "| 1 | x | go#1 |\n")
        r, out = self.run_cov("--waive", "ts=no TS changes in this diff")
        self.assertEqual(r.returncode, 0, out)
        self.assertIn("no TS changes in this diff", out)

    def test_no_expected_list_fails_as_unknown(self):
        (self.dir / "tasks").rmdir()
        self.lane("go", report("LOW"))
        self.review(MAP + "| 1 | x | go#1 |\n")
        r, out = self.run_cov()
        self.assertEqual(r.returncode, 1, out)
        self.assertIn("unknown", out)

    def test_expect_flag_supplies_expected_list(self):
        (self.dir / "tasks").rmdir()
        self.lane("go", report("LOW"))
        self.review(MAP + "| 1 | x | go#1 |\n")
        r, out = self.run_cov("--expect", "go", "--expect", "lane-ts")
        self.assertEqual(r.returncode, 1, out)
        self.assertRegex(out, r"ts\s.*missing")
        r, out = self.run_cov("--expect", "go")
        self.assertEqual(r.returncode, 0, out)

    def test_list_is_informational_without_expected_list(self):
        (self.dir / "tasks").rmdir()
        self.lane("go", report("LOW", "HIGH"))
        r, out = self.run_cov("--list", with_md=False)
        self.assertEqual(r.returncode, 0, out)
        self.assertIn("go#2", out)

    def test_id_boundary_go1_not_matched_by_go12_or_algo1(self):
        self.task("go")
        self.lane("go", report("HIGH"))
        self.review(MAP + "| 1 | x | go#12 |\n| 2 | y | algo#1 |\n| 3 | z | lane-go#1 |\n")
        r, out = self.run_cov()
        self.assertEqual(r.returncode, 1, out)
        self.assertRegex(out, r"missing\s+HIGH\s+go#1")

    def test_ext_log_makes_lane_expected(self):
        self.task("go")
        self.lane("go", report("LOW"))
        (self.dir / "ext-grok.log").write_text("")
        self.review(MAP + "| 1 | x | go#1 |\n")
        r, out = self.run_cov()
        self.assertEqual(r.returncode, 1, out)
        self.assertRegex(out, r"grok\s.*missing")

    def test_misformatted_severity_headings_are_unformatted_not_ok_zero(self):
        shapes = {
            "h2": "## [HIGH] x\nbody\n",
            "h4": "#### [MEDIUM] y\nbody\n",
            "numbered": "### 1. [HIGH] z\nbody\n",
            "bold": "**[HIGH]** w\nbody\n",
        }
        for label, finding in shapes.items():
            with self.subTest(shape=label):
                self.lane("codex", "# report\n\n" + finding + "\n## 已查證無問題\n- rest\n")
                (self.dir / "ext-codex.log").write_text("")
                self.review("x\n")
                r, out = self.run_cov()
                self.assertEqual(r.returncode, 1, out)
                self.assertRegex(out, r"codex\s.*unformatted")
                self.assertNotIn("ok-zero", out)
                r, out = self.run_cov("--ack-manual", "codex")
                self.assertEqual(r.returncode, 0, out)

    def test_no_review_md_gates_lanes(self):
        self.task("go", "ts")
        self.lane("go", report("LOW"))
        r, out = self.run_cov(with_md=False)
        self.assertEqual(r.returncode, 1, out)
        self.assertIn("FAIL:", out)
        self.lane("ts", report())
        r, out = self.run_cov(with_md=False)
        self.assertEqual(r.returncode, 0, out)

    def test_no_review_md_and_unknown_coverage_fails(self):
        (self.dir / "tasks").rmdir()
        self.lane("go", report("LOW"))
        r, out = self.run_cov(with_md=False)
        self.assertEqual(r.returncode, 1, out)
        self.assertIn("unknown", out)

    def test_list_stays_informational_with_failed_lanes(self):
        self.task("go", "ts")
        self.lane("go", report("LOW"))
        r, out = self.run_cov("--list", with_md=False)
        self.assertEqual(r.returncode, 0, out)
        self.assertRegex(out, r"ts\s.*missing")

    def test_id_only_in_basis_cell_of_verdict_table_is_missing(self):
        self.task("go")
        self.lane("go", report("HIGH"))
        self.review("| 編號 | 裁決 | 依據 |\n|---|---|---|\n| R5 | confirmed | 見 go#1 的分析 |\n\n"
                    "| 測試 | 結果 |\n|---|---|\n| go#1 repro | pass |\n")
        r, out = self.run_cov()
        self.assertEqual(r.returncode, 1, out)
        self.assertRegex(out, r"missing\s+HIGH\s+go#1")

    def test_id_in_other_column_of_map_table_is_missing(self):
        self.task("go")
        self.lane("go", report("HIGH"))
        self.review("| # | 條目 | 來源 | 處置 |\n|---|---|---|---|\n| 1 | dup of go#1 | ts#3 | 見 go#1 |\n")
        r, out = self.run_cov()
        self.assertEqual(r.returncode, 1, out)
        self.assertRegex(out, r"missing\s+HIGH\s+go#1")

    def test_id_in_source_cell_is_covered(self):
        self.task("go")
        self.lane("go", report("HIGH", "LOW"))
        self.review("| # | 條目 | 來源 | 嚴重度 | 裁決 | 處置 |\n|---|---|---|---|---|---|\n"
                    "| 1 | a | go#1 | HIGH | ok | fix |\n\nprose\n\n"
                    "| 條目 | 來源 | 嚴重度 | 裁決 | 處置 |\n|---|---|---|---|---|\n| b | go#2 | LOW | ok | fix |\n")
        r, out = self.run_cov()
        self.assertEqual(r.returncode, 0, out)

    def test_id_in_excluded_section_table_is_covered(self):
        self.task("go")
        self.lane("go", report("HIGH"))
        self.review("## 未收錄\n\n| 條目 | 理由 |\n|---|---|\n| go#1 | not a bug |\n")
        r, out = self.run_cov()
        self.assertEqual(r.returncode, 0, out)

    def test_severity_with_qualifier_inside_bracket_is_numbered(self):
        # chat-image-decider-gender shape: `### [LOW｜需要 owner 拍板]` used to fall out of the numbering,
        # so the map's spec#6 looked dangling while reviewcov's spec#2 silently meant the lane's 5th finding.
        self.task("spec")
        self.lane("spec", "### [LOW] a\n\n### [LOW｜需要 owner 拍板] b\n\n### [MEDIUM / 信心低] c\n\n## 已查證無問題\n")
        self.review(MAP + "| R1 | a | spec#1 |\n| L1 | b | spec#2 |\n| L2 | c | spec#3 |\n")
        r, out = self.run_cov()
        self.assertEqual(r.returncode, 0, out)
        self.assertRegex(out, r"spec\s+ok\s.*3 findings")

    def test_one_stray_heading_among_proper_ones_is_mixed_not_ok(self):
        self.task("go")
        self.lane("go", "### [HIGH] a\n\n## [MEDIUM] b\n\n## 已查證無問題\n")
        self.review(MAP + "| R1 | a | go#1 |\n")
        r, out = self.run_cov()
        self.assertEqual(r.returncode, 1, out)
        self.assertRegex(out, r"go\s+mixed")
        r, out = self.run_cov("--ack-manual", "go")
        self.assertEqual(r.returncode, 0, out)

    def test_schema_counts_disagreeing_with_headings_fail(self):
        self.task("go")
        self.lane("go", report("HIGH"))
        (self.dir / "lane-go.status.json").write_text(json.dumps(
            {"rc": 0, "ok": True, "counts": {"critical": 0, "high": 1, "medium": 1, "low": 0}}))
        self.review(MAP + "| R1 | a | go#1 |\n")
        r, out = self.run_cov()
        self.assertEqual(r.returncode, 1, out)
        self.assertIn("MEDIUM counts 1 vs headings 0", out)

    def test_source_ids_pointing_at_no_finding_are_dangling(self):
        self.task("go", "comments")
        self.lane("go", report("HIGH"))
        self.lane("comments", report("LOW"))
        self.review(MAP + "| R1 | a | go#1、go#2 |\n| L1 | b | comments#1、comment#1 |\n")
        r, out = self.run_cov()
        self.assertEqual(r.returncode, 1, out)
        self.assertIn("go#2 (go has 1)", out)
        self.assertIn("comment#1 (no such lane)", out)

    def test_repeated_map_ids_fail_and_section_scopes_one_round(self):
        # journey-entry-and-home shape: two packages' maps in one doc, both numbered from R1.
        self.task("go")
        self.lane("go", report("HIGH"))
        self.review("## 包 1\n### 去重地圖\n" + MAP + "| R1 | old | go#1 |\n"
                    "## 包 2a\n### 去重地圖\n" + MAP + "| R1 | new | spec#1 |\n")
        r, out = self.run_cov()
        self.assertEqual(r.returncode, 1, out)
        self.assertIn("duplicate map id R1", out)
        r, out = self.run_cov("--section", "包 2a")
        self.assertEqual(r.returncode, 1, out)
        # WHY: inside 包 2a only, 包 1's go#1 no longer hides that this round never merged go#1.
        self.assertRegex(out, r"missing\s+HIGH\s+go#1")
        self.assertNotIn("duplicate", out)

    def test_index_writes_counts_table_and_rows_as_md_and_json(self):
        self.task("go", "ts")
        self.lane("go", "### [HIGH] a | pipe\n- 位置：`a.go:1`\n\n### [LOW] b\n\n## 已查證無問題\n- 位置：not a finding\n")
        self.lane("ts", "# ts\n\n## 已查證無問題\n- fine\n")
        idx = self.dir / "findings-index.md"
        r, out = self.run_cov("--index", str(idx), with_md=False)
        self.assertEqual(r.returncode, 0, out)
        md = idx.read_text(encoding="utf-8")
        self.assertIn("| go | ok | 0 | 1 | 0 | 1 | 2 | 0 |", md)
        self.assertIn("| ts | ok-zero | 0 | 0 | 0 | 0 | 0 | 0 |", md)
        self.assertIn("| go#1 | HIGH | a \\| pipe | `a.go:1` |", md)
        self.assertIn("| go#2 | LOW | b | （缺） |", md)
        rows = json.loads(idx.with_suffix(".json").read_text(encoding="utf-8"))
        self.assertEqual([(x["id"], x["severity"], x["location"]) for x in rows],
                         [("go#1", "HIGH", "`a.go:1`"), ("go#2", "LOW", "")])

    # Independent-review cases (10-15): each was a silent pass before.

    def test_qualified_or_fullwidth_tags_without_numbered_headings_are_not_ok_zero(self):
        for body in ("## [HIGH｜需要 owner 拍板] x\n", "### 【HIGH】 x\n", "**[MEDIUM｜需拍板]** x\n"):
            with self.subTest(body=body):
                self.task("go")
                self.lane("go", "# r\n\n" + body + "\n## 已查證無問題\n- ok\n")
                r, out = self.run_cov(with_md=False)
                self.assertEqual(r.returncode, 1, out)
                self.assertNotIn("ok-zero", out)

    def test_counts_above_zero_without_headings_and_non_integer_counts_fail(self):
        self.task("go")
        self.lane("go", "# r\n\n### H1 退款重複\n\n## 已查證無問題\n- ok\n")
        status = self.dir / "lane-go.status.json"
        for counts in ({"critical": 0, "high": 2, "medium": 0, "low": 0}, {"high": "0", "low": 0.0}):
            with self.subTest(counts=counts):
                status.write_text(json.dumps({"rc": 0, "ok": True, "counts": counts}))
                r, out = self.run_cov(with_md=False)
                self.assertEqual(r.returncode, 1, out)
                self.assertRegex(out, r"go\s+count-mismatch")

    def test_glued_heading_after_prose_is_mixed(self):
        # chat-menu-trim lane-grok shape: `…對不上。### [HIGH] title` on the report's first line.
        self.task("grok")
        self.lane("grok", "我從接縫著手，看有沒有對不上。### [HIGH] 回滾\n\n### [MEDIUM] b\n\n## 已查證無問題\n")
        self.review(MAP + "| R1 | b | grok#1 |\n")
        r, out = self.run_cov()
        self.assertEqual(r.returncode, 1, out)
        self.assertRegex(out, r"grok\s+mixed")

    def test_dangling_covers_ok_zero_lanes_and_zero(self):
        self.task("go", "spec")
        self.lane("go", report("HIGH"))
        self.lane("spec", "# spec\n\n## 已查證無問題\n- ok\n")
        self.review(MAP + "| R1 | a | go#1、go#0、spec#3 |\n")
        r, out = self.run_cov()
        self.assertEqual(r.returncode, 1, out)
        self.assertIn("go#0 (go has 1)", out)
        self.assertIn("spec#3 (spec has 0)", out)

    def test_verdict_basis_cells_and_headings_merely_mentioning_exclusion_do_not_account(self):
        self.task("go")
        self.lane("go", report("HIGH", "LOW"))
        self.review("## 地圖（0 未收錄）\n" + MAP + "| R1 | a | go#1 |\n\ngo#2 待補列\n"
                    "## 收斂裁決\n| 編號 | 裁決 | 依據（來源報告） |\n|---|---|---|\n| R1 | confirmed | 與 go#2 不同根因 |\n")
        r, out = self.run_cov()
        self.assertEqual(r.returncode, 1, out)
        self.assertRegex(out, r"missing\s+LOW\s+go#2")

    def test_index_keeps_tags_stray_lines_and_json_path(self):
        self.task("go")
        self.lane("go", "### [LOW｜需要 owner 拍板] a\n- 位置：\n  - `a.go:1`\n\n## [CRITICAL] b\n\n### [HIGH] c\n"
                        "- **File**: `c.go:3`\n\n## 已查證無問題\n")
        idx = self.dir / "idx.json"
        r, out = self.run_cov("--index", str(idx), "--ack-manual", "go", with_md=False)
        self.assertEqual(r.returncode, 0, out)
        md = (self.dir / "idx.md").read_text(encoding="utf-8")
        self.assertIn("| go#1 | LOW｜需要 owner 拍板 | a | `a.go:1` |", md)
        self.assertIn("| go#2 | HIGH | c | `c.go:3` |", md)
        self.assertIn("| go | 5 | ## [CRITICAL] b |", md)
        rows = json.loads(idx.read_text(encoding="utf-8"))
        self.assertEqual([x["id"] for x in rows], ["go#1", "go#2", None])

    def test_required_field_gaps_warn_without_failing(self):
        self.task("go")
        self.lane("go", "### [HIGH] a\nno location\n\n## 已查證無問題\n")
        self.review("## 去重地圖\n| 編號 | 一句話 | 來源 |\n|---|---|---|\n| L1 | a | go#1 |\n")
        r, out = self.run_cov()
        self.assertEqual(r.returncode, 0, out)
        self.assertIn("WARN map table at line 4 has no 宣稱嚴重度／位置 column", out)
        self.assertIn("WARN go: 1 finding(s) without", out)
        self.review("## 去重地圖\n| 編號 | 宣稱嚴重度 | 位置 | 來源 |\n|---|---|---|---|\n| L1 | HIGH | x | go#1 |\n")
        r, out = self.run_cov()
        self.assertIn("WARN L1 is in the L series but claims HIGH", out)


PLAN_MAP = ("## PLAN 審查地圖\n| 編號 | 宣稱嚴重度 | 一句話 | 位置 | 來源 | 處置 |\n|---|---|---|---|---|---|\n")


def _status(path, packet, finished, rc, ok):
    """Same fields run_external.py writes."""
    path.write_text(json.dumps({"lane": "codex", "packet": f"/r/{packet}", "rc": rc, "ok": ok,
                                "report": None, "finished": finished}), encoding="utf-8")


def _renamed_codex_r2(d):
    """codex round 1 ok, round 2 failed and its status renamed (explore-revamp plan-review shape)."""
    _status(d / "lane-codex.status.json", "packet-codex.md", "2026-10-30T07:23:34+00:00", 0, True)
    (d / "lane-codex.md").write_text(report("LOW"), encoding="utf-8")
    _status(d / "codex-r2-failed-usage-limit.status.json.txt", "packet-codex-r2.md",
            "2026-10-30T07:50:44+00:00", 1, False)


class RenamedStatusTest(_Base):
    """A failed lane whose status file was renamed (any name containing `status`) still fails the lane gate."""

    def setUp(self):
        super().setUp()
        self.task("go")
        self.lane("go", report("HIGH"))
        self.review(MAP + "| R1 | a | go#1、codex#1 |\n")

    def test_fails_review_mode_and_lane_only_mode_naming_the_lane(self):
        _renamed_codex_r2(self.dir)
        for with_md in (True, False):
            r, out = self.run_cov(with_md=with_md)
            self.assertEqual(r.returncode, 1, out)
            self.assertRegex(out, r"codex-r2-failed-usage-limit\s+failed")
            self.assertIn("codex-r2-failed-usage-limit.status.json.txt", out)

    def test_later_success_of_the_same_packet_supersedes_it(self):
        _renamed_codex_r2(self.dir)
        _status(self.dir / "lane-codex-r2.status.json", "packet-codex-r2.md", "2026-10-30T08:10:00+00:00", 0, True)
        (self.dir / "lane-codex-r2.md").write_text(report("LOW"), encoding="utf-8")
        self.review(MAP + "| R1 | a | go#1、codex#1、codex-r2#1 |\n")
        r, out = self.run_cov()
        self.assertEqual(r.returncode, 0, out)

    def test_earlier_success_of_another_round_does_not_supersede_it(self):
        _renamed_codex_r2(self.dir)
        # Same packet, but finished before the failure: that success is not a rerun of the failed round.
        _status(self.dir / "lane-codex-r2.status.json", "packet-codex-r2.md", "2026-10-30T07:40:00+00:00", 0, True)
        (self.dir / "lane-codex-r2.md").write_text(report("LOW"), encoding="utf-8")
        self.review(MAP + "| R1 | a | go#1、codex#1、codex-r2#1 |\n")
        r, out = self.run_cov()
        self.assertEqual(r.returncode, 1, out)
        self.assertRegex(out, r"codex-r2-failed-usage-limit\s+failed")

    def test_waive_names_the_renamed_lane(self):
        _renamed_codex_r2(self.dir)
        r, out = self.run_cov("--waive", "codex-r2-failed-usage-limit=quota; covered by grok-r2")
        self.assertEqual(r.returncode, 0, out)
        self.assertIn("covered by grok-r2", out)

    def test_renamed_status_of_a_present_lane_keeps_that_lanes_findings(self):
        # `lane-go.status.json.bak` (an older failed go run) must fail the gate without erasing go's findings.
        _status(self.dir / "lane-go.status.json.bak", "packet-go.md", "2026-10-30T07:00:00+00:00", 1, False)
        self.review(MAP + "| R1 | a | go#1 |\n")
        idx = self.dir / "idx.md"
        r, out = self.run_cov("--index", str(idx))
        self.assertEqual(r.returncode, 1, out)
        self.assertRegex(out, r"lane-go\.status\.json\.bak\s+failed")
        self.assertIn("go#1", [i["id"] for i in json.loads(idx.with_suffix(".json").read_text(encoding="utf-8"))])

    def test_status_named_files_that_are_not_failed_status_json_are_ignored(self):
        (self.dir / "status-notes.md").write_text("# status\nall fine\n", encoding="utf-8")
        _status(self.dir / "old.status.json.bak", "packet-go.md", "2026-10-30T07:00:00+00:00", 0, True)
        (self.dir / "run.status.json.txt").write_text(json.dumps({"lane": "go", "note": "x"}), encoding="utf-8")
        self.review(MAP + "| R1 | a | go#1 |\n")
        r, out = self.run_cov()
        self.assertEqual(r.returncode, 0, out)


class CapitalizedLaneTest(_Base):
    def test_dangling_source_on_a_capitalized_lane_is_caught(self):
        # explore-revamp: lanes agy-A／agy-B; `agy-B#9` when agy-B has 1 finding used to be invisible.
        self.task("agy-B")
        self.lane("agy-B", report("HIGH"))
        self.review(MAP + "| R1 | a | agy-B#1 |\n| R2 | b | agy-B#9 |\n")
        r, out = self.run_cov()
        self.assertEqual(r.returncode, 1, out)
        self.assertIn("agy-B#9 (agy-B has 1)", out)


class PlanTestsTest(_Base):
    """--plan-tests: a PLAN review map's 改 PLAN disposition must name a test the PLAN actually has."""

    def plan(self, *dispositions, tests="| T7 | x |\n"):
        self.task("inner")
        self.lane("inner", report(*["HIGH"] * len(dispositions)))
        rows = "".join(f"| R{i} | HIGH | a | f.go:1 | inner#{i} | {d} |\n" for i, d in enumerate(dispositions, 1))
        self.review("# PLAN\n\n## §4 測試\n| # | 測什麼 |\n|---|---|\n" + tests + "\n" + PLAN_MAP + rows)

    def run_plan(self):
        return self.run_cov("--section", "PLAN 審查地圖", "--plan-tests")

    def test_named_existing_test_passes(self):
        self.plan("改 PLAN（P3；測試 T7）", "不採：`a.go:3` 已處理")
        r, out = self.run_plan()
        self.assertEqual(r.returncode, 0, out)

    def test_change_without_test_fails_naming_the_row(self):
        self.plan("改 PLAN（§4）")
        r, out = self.run_plan()
        self.assertEqual(r.returncode, 1, out)
        self.assertIn("R1", out)
        self.assertIn("測試 <ID>", out)

    def test_unknown_test_id_fails(self):
        self.plan("改 PLAN（測試 T7、T99）")
        r, out = self.run_plan()
        self.assertEqual(r.returncode, 1, out)
        self.assertIn("T99", out)
        self.assertNotIn("unknown test T7", out)

    def test_renamed_failed_status_fails_plan_mode(self):
        # explore-revamp PLAN review: codex-r2 hit its usage limit, its status file was renamed and the gate passed.
        self.plan("改 PLAN（P3；測試 T7）")
        _renamed_codex_r2(self.dir)
        renamed = self.dir / "codex-r2-failed-usage-limit.status.json.txt"
        renamed_text = renamed.read_text(encoding="utf-8")
        renamed.unlink()
        with self.md.open("a", encoding="utf-8") as f:
            f.write("| R2 | LOW | b | f.go:1 | codex#1 | 不採：`a.go:3` 已處理 |\n")
        r, out = self.run_plan()
        self.assertEqual(r.returncode, 0, out)
        renamed.write_text(renamed_text, encoding="utf-8")
        r, out = self.run_plan()
        self.assertEqual(r.returncode, 1, out)
        self.assertRegex(out, r"codex-r2-failed-usage-limit\s+failed")

    def test_test_listed_only_in_plan_appendix_passes(self):
        self.plan("改 PLAN（測試 H1-14）")
        (self.md.parent / "plan-appendix").mkdir()
        (self.md.parent / "plan-appendix" / "FE.md").write_text(
            "## 4. 測試\n| # | 測什麼 |\n|---|---|\n| **H1-14** | y |\n", encoding="utf-8")
        r, out = self.run_plan()
        self.assertEqual(r.returncode, 0, out)

    def test_map_row_id_does_not_count_as_a_test(self):
        self.plan("改 PLAN（測試 R1）")
        r, out = self.run_plan()
        self.assertEqual(r.returncode, 1, out)

    def test_explicit_no_test_reason_passes_and_is_counted(self):
        self.plan("改 PLAN（§7；無測試：只改不做清單）")
        r, out = self.run_plan()
        self.assertEqual(r.returncode, 0, out)
        self.assertIn("1 改 PLAN without a test (無測試：…)", out)

    def test_without_flag_dispositions_are_not_checked(self):
        self.plan("改 PLAN（§4）")
        r, out = self.run_cov("--section", "PLAN 審查地圖")
        self.assertEqual(r.returncode, 0, out)


class EarlyLaneTest(_Base):
    """The test lane that ran before the freeze counts for the files that did not change since."""

    def setUp(self):
        super().setUp()
        self.task("test")
        self.lane("test", report("LOW"))
        old = time.time() - 3600
        os.utime(self.dir / "lane-test.md", (old, old))
        self.status("test", baseline="lane-test.baseline.sha256")
        self.digests("lane-test.baseline.sha256", **{"a.go": "1", "a_test.go": "1", "docs/x.md": "1"})

    def status(self, name, **extra):
        (self.dir / f"lane-{name}.status.json").write_text(json.dumps({"rc": 0, "ok": True, **extra}))

    def digests(self, name, **files):
        (self.dir / name).write_text("".join(f"{d}  {p}\n" for p, d in files.items()))

    def frozen(self, **files):
        self.digests("baseline.sha256", **files)
        r, out = self.run_cov(with_md=False)
        return r.returncode, out

    def test_nothing_changed_since_is_ok(self):
        rc, out = self.frozen(**{"a.go": "1", "a_test.go": "1", "docs/x.md": "1"})
        self.assertEqual(rc, 0, out)

    def test_a_changed_doc_does_not_matter(self):
        rc, out = self.frozen(**{"a.go": "1", "a_test.go": "1", "docs/x.md": "2", "CLAUDE.md": "1"})
        self.assertEqual(rc, 0, out)

    def test_code_or_tests_changed_since_are_stale_and_named_in_full(self):
        long = "backend-golang/internal/" + "x" * 90 + ".go"
        for label, files, named in (("edited", {"a.go": "2", "a_test.go": "1"}, "a.go"), ("test edited", {"a.go": "1", "a_test.go": "2"}, "a_test.go"),
                                    ("added", {"a.go": "1", "a_test.go": "1", long: "1"}, long), ("reverted", {"a.go": "1"}, "a_test.go")):
            with self.subTest(label):
                rc, out = self.frozen(**files)
                self.assertEqual(rc, 1, out)
                self.assertRegex(out, r"(?m)^test\s+stale\s.*test-delta.*" + named)

    def test_a_passing_delta_lane_covers_the_change(self):
        self.lane("test-delta", report("MEDIUM"))
        self.status("test-delta")
        old = time.time() - 60
        self.digests("baseline.sha256", **{"a.go": "2", "a_test.go": "1"})
        os.utime(self.dir / "baseline.sha256", (old, old))
        r, out = self.run_cov(with_md=False)
        self.assertEqual(r.returncode, 0, out)

    def test_a_delta_lane_that_failed_or_belongs_to_an_older_freeze_covers_nothing(self):
        self.lane("test-delta", report("MEDIUM"))
        self.status("test-delta", ok=False)
        rc, out = self.frozen(**{"a.go": "2", "a_test.go": "1"})
        self.assertRegex(out, r"(?m)^test\s+stale")
        self.status("test-delta")
        old = time.time() - 60
        os.utime(self.dir / "lane-test-delta.md", (old, old))
        rc, out = self.frozen(**{"a.go": "2", "a_test.go": "1"})
        self.assertEqual(rc, 1, out)
        self.assertRegex(out, r"(?m)^test\s+stale")

    def test_nothing_to_compare_with_is_stale(self):
        r, out = self.run_cov(with_md=False)
        self.assertRegex(out, r"(?m)^test\s+stale")
        (self.dir / "lane-test.baseline.sha256").unlink()
        rc, out = self.frozen(**{"a.go": "1"})
        self.assertEqual(rc, 1, out)
        self.assertRegex(out, r"(?m)^test\s+stale")


class RuleChecksTest(_Base):
    """A rule file handed to a lane (rulesfor.py --assign) is answered for in some report's 規則核對 section."""
    A, B = ".claude/rules/gateway/journey-clip.md", "backend-golang/internal/credit/CLAUDE.md"
    BEFORE, AFTER = (datetime.datetime(2026, 12, d, 12).timestamp() for d in (27, 28))

    def setUp(self):
        super().setUp()
        self.task("go", "ts")
        self.lane("ts", report("LOW"))

    def give(self, **lanes):
        (self.dir / "rules.json").write_text(json.dumps({r: lane for lane, rules in lanes.items() for r in rules}))

    @staticmethod
    def answered(*rules, root="", sevs=()):
        return report(*sevs) + "\n## 規則核對\n" + "".join(f"- `{root}{r}`：逐條 → 沒問題\n" for r in rules)

    def gate(self, *extra):
        r, out = self.run_cov(*extra, with_md=False)
        return r.returncode, out

    def frozen(self, when, text="backend-golang/internal/x/a.go\n"):
        (self.dir / "files.txt").write_text(text)
        os.utime(self.dir / "files.txt", (when, when))

    def test_a_rule_nobody_answered_for_fails_the_lane_it_was_given_to(self):
        self.give(go=[self.A, self.B])
        self.lane("go", self.answered(self.B))
        rc, out = self.gate()
        self.assertEqual(rc, 1, out)
        line = next(x for x in out.splitlines() if x.startswith("go "))
        self.assertRegex(line, r"^go\s+rules-missing\s")
        self.assertIn(self.A, line)
        self.assertNotIn(self.B, line)

    def test_a_long_list_of_them_is_shown_whole(self):
        rules = [f".claude/rules/gateway/quite-a-long-rule-name-{i}.md" for i in range(9)]
        self.give(go=rules)
        self.lane("go", report("LOW"))
        out = self.gate()[1]
        self.assertEqual([r for r in rules if r not in out], [])

    def test_every_rule_answered_for_passes_with_and_without_findings(self):
        self.give(go=[self.A, self.B])
        for label, text, state in (("none", self.answered(self.A, self.B), "ok-zero"), ("some", self.answered(self.A, self.B, sevs=("HIGH",)), "ok"),
                                   ("absolute", self.answered(self.A, self.B, root="/x/review/wt-snap/"), "ok-zero")):
            with self.subTest(label):
                self.lane("go", text)
                rc, out = self.gate()
                self.assertEqual(rc, 0, out)
                self.assertRegex(out, rf"(?m)^go\s+{state}\s")

    def test_naming_a_rule_elsewhere_in_the_report_does_not_count(self):
        self.give(go=[self.A])
        self.lane("go", f"### [LOW] x\n- 證據：`{self.A}`\n\n## 規則核對\n沒做\n\n## 已查證無問題\n- `{self.A}`\n")
        rc, out = self.gate()
        self.assertEqual(rc, 1, out)
        self.assertRegex(out, r"(?m)^go\s+rules-missing\s")

    def test_another_lane_can_answer_for_it_later(self):
        self.give(go=[self.A, self.B])
        self.lane("go", self.answered(self.B))
        self.lane("rules", self.answered(self.A))
        rc, out = self.gate()
        self.assertEqual(rc, 0, out)

    def test_an_acked_report_still_answers_for_its_rules(self):
        self.give(go=[self.A])
        self.lane("go", "free text\n")
        rc, out = self.gate("--ack-manual", "go")
        self.assertEqual(rc, 1, out)
        self.assertRegex(out, r"(?m)^go\s+rules-missing\s")

    def test_a_waived_lane_leaves_rules_nobody_read_and_they_are_named(self):
        self.give(go=[self.A, self.B])
        self.lane("go", self.answered(self.A))
        self.lane("ts", self.answered(self.B, sevs=("LOW",)))
        rc, out = self.gate("--waive", "go=中斷，換 silent")
        self.assertEqual(rc, 0, out)
        warn = [x for x in out.splitlines() if "WARN" in x]
        self.assertEqual(len(warn), 1, out)
        self.assertIn(self.A, warn[0])
        self.assertNotIn(self.B, warn[0])

    def test_rules_held_by_a_lane_that_is_gone_fail(self):
        self.give(gone=[self.A])
        self.lane("go", report("LOW"))
        rc, out = self.gate()
        self.assertEqual(rc, 1, out)
        self.assertRegex(out, r"FAIL.*gone")

    def test_a_frozen_review_whose_rules_were_never_handed_out_fails_and_says_how(self):
        self.lane("go", report("LOW"))
        self.frozen(self.AFTER)
        rc, out = self.gate()
        self.assertEqual(rc, 1, out)
        self.assertRegex(out, r"FAIL.*rulesfor\.py --assign")
        rc, out = self.gate("--waive", "rules.json=專案沒有規則檔")
        self.assertEqual(rc, 0, out)
        self.assertNotIn("--assign", out)

    def test_it_already_shows_in_the_list_taken_before_the_lanes_start(self):
        self.frozen(self.AFTER)
        rc, out = self.gate("--list")
        self.assertEqual(rc, 0, out)
        self.assertIn("rulesfor.py --assign", out)

    def test_a_review_frozen_before_there_was_a_way_to_only_warns(self):
        self.lane("go", report("LOW"))
        self.frozen(self.BEFORE)
        rc, out = self.gate()
        self.assertEqual(rc, 0, out)
        self.assertRegex(out, r"WARN.*rulesfor\.py --assign")

    def test_nothing_is_asked_of_a_plan_review_or_an_empty_change(self):
        self.lane("go", report("LOW"))
        self.frozen(self.AFTER, "\n")
        self.assertNotIn("--assign", self.gate()[1])
        self.frozen(self.AFTER)
        self.dir = self.dir.rename(self.dir.with_name("plan-review-b"))
        rc, out = self.gate()
        self.assertEqual(rc, 0, out)
        self.assertNotIn("--assign", out)


if __name__ == "__main__":
    unittest.main()
