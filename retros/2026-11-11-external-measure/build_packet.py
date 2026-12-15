# -*- coding: utf-8 -*-
"""Assemble the facts-only packet for the 2026-11-11 external frame review of the seven-phase skill.

Usage: python3 build_packet.py <snapshot-dir>
Writes <snapshot-dir>/material/** (sanitized copies) and, next to this script, packet-full.md
(codex / grok: brief + facts + file index) and packet-agy.md (self-contained, <= 90KB).
"""
import pathlib
import re
import sys
from collections import defaultdict

HERE = pathlib.Path(__file__).resolve().parent
SKILL = HERE.parent.parent
FP = SKILL / "retros/2026-11-10-fp-measure"
SIMP = SKILL / "retros/2026-11-10-simplicity-measure"
AGY_MAX = 88_000

# WHY: the reviewers must see the rules as they are but not the reasons-ledger or earlier retro
# conclusions; scrubbing the skill path keeps an agentic reviewer from wandering into them, and
# scrubbing the account name keeps it out of a third-party request.
# INVARIANT: home first, so an absolute skill path becomes `~/…` before the skill rule runs.
SCRUB = [("/Users/huntwu", "~"), ("~/.claude/skills/seven-phase", "<skill>"),
         ("-Users-huntwu-", "-Users-owner-"), ("huntwu", "owner")]


def scrub(text):
    for a, b in SCRUB:
        text = text.replace(a, b)
    return text


def read(p):
    return scrub(pathlib.Path(p).read_text(errors="replace"))


MATERIAL = (
    [("SKILL.md", SKILL / "SKILL.md")]
    + [(f"phases/{p.name}", p) for p in sorted((SKILL / "phases").glob("*.md"))]
    + [(f"references/{n}", SKILL / "references" / n) for n in ("lanes.md", "external-review.md", "scripts.md")]
    + [(f"assets/{p.name}", p) for p in sorted((SKILL / "assets").glob("*.md"))]
    + [(f"data/{n}", FP / n) for n in ("verdicts.out", "demand.out", "checkpoints.out", "checkpoints2.out",
                                         "agentcost35.out", "laneyield18.out", "leadtime.out", "taskcost35.out",
                                         "B1-escapes.md", "B2-escapes.md", "A-pm-returns.md")]
    + [("data/lows.out", SIMP / "lows.out")]
)

LANE_GROUP = [(r"^(tests?|tests-.*|pr-?test)$", "tests"), (r"^comments?(-.*)?$", "comments"),
              (r"^spec(-.*)?$", "spec"), (r"^(ts|typescript)(-.*)?$", "ts"), (r"^agy(-.*)?$", "agy"),
              (r"^(db|database)$", "db")]


def lane_group(name):
    for pat, g in LANE_GROUP:
        if re.match(pat, name):
            return g
    return name


def lane_aggregate():
    cols = ("R", "R ok", "uniqR", "uniqR ok", "unver", "L", "uniqL")
    agg = defaultdict(lambda: {c: 0 for c in cols})
    tasks = defaultdict(set)
    task = None
    for line in (FP / "laneyield18.out").read_text().splitlines():
        if line.startswith("== "):
            task = line.split()[1]
            continue
        parts = line.split()
        if len(parts) < 8 or parts[0] == "lane" or not parts[1].isdigit():
            continue
        g = agg[lane_group(parts[0])]
        tasks[lane_group(parts[0])].add(task)
        for c, v in zip(cols, parts[1:8]):
            g[c] += int(v)
    rows = sorted(agg.items(), key=lambda kv: (-kv[1]["uniqR ok"], -kv[1]["R ok"]))
    tot = sum(v["uniqR ok"] for _, v in rows)
    out = ["| 審查路（同類合併） | 出現在幾包 | R | R 確認 | 獨家 R | 獨家 R 確認 | 佔獨家確認 | L | 獨家 L |",
           "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for name, v in rows:
        out.append(f"| {name} | {len(tasks[name])} | {v['R']} | {v['R ok']} | {v['uniqR']} | {v['uniqR ok']} | "
                   f"{v['uniqR ok'] * 100 / tot:.0f}% | {v['L']} | {v['uniqL']} |")
    out.append(f"| 合計 | 18 | {sum(v['R'] for _, v in rows)} | {sum(v['R ok'] for _, v in rows)} | "
               f"{sum(v['uniqR'] for _, v in rows)} | {tot} | 100% | {sum(v['L'] for _, v in rows)} | "
               f"{sum(v['uniqL'] for _, v in rows)} |")
    return "\n".join(out)


def lines(path, a, b):
    return "\n".join(read(path).splitlines()[a - 1:b])


def drop_last_col(table_text):
    """Escape tables: drop the trailing 證據 column (long git commands) to fit the inline packet."""
    out = []
    for row in table_text.splitlines():
        if row.startswith("|"):
            # INVARIANT: cells hold escaped pipes (`a \\|\\| b`), so split only on unescaped ones.
            cells = re.split(r"(?<!\\)\|", row.strip())[1:-1]
            row = "|" + "|".join(cells[:-1]) + "|"
        out.append(row)
    return "\n".join(out)


def fence(text):
    return "```\n" + text.rstrip("\n") + "\n```"


def facts():
    b1 = read(FP / "B1-escapes.md").splitlines()
    b1_row1 = next(r for r in b1 if r.startswith("| 1 |"))
    head_end = next(i for i, r in enumerate(read(SIMP / "lows.out").splitlines()) if r.startswith("sample:"))
    lt = read(FP / "leadtime.out").splitlines()
    keep = ("tasks >=", "sum active", "WIP per day", "active 5-min", "owner gaps")
    lt_tail = "\n".join(r for r in lt if r.startswith(keep))
    ck = "\n".join(r for r in read(FP / "checkpoints2.out").splitlines() if not r.startswith("-- steer samples"))
    ck = re.sub(r"\n{3,}", "\n\n", ck)
    return "\n\n".join([
        "# 量測（2026-10-10～11-10，31 天）",
        "以下都是腳本輸出或取證檔的原文節錄，沒有加判讀。原始檔在 `material/data/`（讀得到檔案的話）。",
        "## A. 花費（API 等價金額，美元）",
        "依需求類型（`demand.out`；左欄金額、佔比、類型、該類最貴的任務）：\n" + fence(read(FP / "demand.out")),
        "依 subagent 種類（`agentcost35.out`；n＝派出顆數，turns／first k／last k＝每顆的回合數與首末回合 context 千 token 中位，"
        "`[wf]`＝用 Workflow 扇出的那一批）。subagent 合計 $10,618，其餘約 $5,760 是主對話；三個外部模型 CLI 的費用不在這張表：\n"
        + fence("\n".join(read(FP / "agentcost35.out").splitlines()[:26] + ["（其後 12 種各 <$13，略）"]
                          + read(FP / "agentcost35.out").splitlines()[-2:])),
        "## B. 審查與收斂（18 個任務包；`verdicts.out`）",
        "rows＝審查去重後的發現條數，fp＝收斂判為 false positive，conf＝確認；H／M／L＝確認條目的最終嚴重度 HIGH／MEDIUM／LOW；"
        "fixed／backlog／accept＝處置。注意檔內兩行 TOTAL 的 fixed／accept 不一致（896／25 與 856／65），原樣附上：\n"
        + fence(read(FP / "verdicts.out")),
        "各審查路的產出（由 `laneyield18.out` 的 18 張表機械加總，名稱同類合併：tests＝test／tests-*／pr-test，"
        "comments＝comment*，spec＝spec*，ts＝ts*／typescript，agy＝agy*，db＝database）。R＝MEDIUM 以上的條目、L＝LOW；"
        "「獨家」＝只有這一路報；「確認」＝收斂驗證後成立。codex、grok、agy 是外部模型，其餘是 Claude subagent：\n" + lane_aggregate(),
        "LOW 條目的組成（`lows.out` 開頭；18 包的 LOW，同一條可同時屬於多類）：\n"
        + fence("\n".join(read(SIMP / "lows.out").splitlines()[:head_end])),
        "## C. 流到使用者／PM／正式站的缺陷（`B1-escapes.md` 10-05～10-21、`B2-escapes.md` 10-27～11-10）",
        "兩份取證合計：行為缺陷流出 8 筆＝B1 的 #1 ＋ B2 的 E1–E6、E8（B1 #2 是 owner 隔天改主意、B2 E7 查不到誰先發現，都不計）。"
        "「流出」＝第一個發現者不是審查、走一趟、測試或 agent 研究。「流程前」＝引入日早於 2026-09-01。",
        "B1 流出列 #1（去掉證據欄）：\n" + drop_last_col(b1[11] + "\n" + b1[12] + "\n" + b1_row1),
        "B1 統計原文：\n" + lines(FP / "B1-escapes.md", 32, 42),
        "B2 逐列（去掉證據欄）：\n" + drop_last_col(lines(FP / "B2-escapes.md", 12, 21)),
        lines(FP / "B2-escapes.md", 23, 34),
        "## D. 速度與等待（`leadtime.out` 結尾、`checkpoints2.out`）",
        "任務層（span＝第一次到最後一次活動的日曆天、active＝機器實際在跑的小時、WIP＝同一天有活動的任務數、"
        "owner gaps＝機器停下來到 owner 回覆的間隔）：\n" + fence(lt_tail),
        "每一階段結束時的停站。ckpt＝主對話貼出「第 N 階段已完成」的次數；同一段對話裡 owner 的下一句：go＝24 字以內或以"
        "「繼續／好／ok／commit」開頭，steer＝其他（帶新指示或問題）；clear-go＝owner 另開對話、第一句是接續句；"
        "steer %＝steer ÷（go＋steer）；gap med min＝回覆間隔中位（分）；len med＝回覆字數中位。"
        "下半表是「停站 → 下一階段在另一段對話開始」的等待。量測期間七站都停；11-10 起第 1、6 階段改成不停（見 SKILL.md）：\n"
        + fence(ck),
        "## E. PM 在測試機驗收後退回（6 個任務、40 項；`A-pm-returns.md` §2）",
        lines(FP / "A-pm-returns.md", 99, 107) + "\n\n" + lines(FP / "A-pm-returns.md", 120, 132),
    ])


BRIEF = """# 任務：外部檢視一套 AI 輔助開發流程（只給事實，請直說）

你是外部顧問，跟這套流程沒有任何關係，也不知道每條規則當初為什麼加。找你就是因為這一點。

## 背景事實
- 一位 owner 指揮整條開發線：owner 是產品負責人、不是工程師。走這套流程的任務，程式由 Claude Code 寫（一個主對話＋多顆 subagent），另有三個外部模型 CLI（codex、grok、agy）當審查。
- 產品是 Angular＋Go＋Python＋PostgreSQL 的網站，已上線、有付費使用者。沒有 CI，測試與閘由主對話手動跑；部署由 owner 做；另有一位 PM 在測試機驗收。
- 流程叫「七階段」：research → 討論 → interview → plan → TDD 實作 → 多方審查 → 收斂。第一份七階段任務記錄是 2026-09-22，到量測截止（11-10）跑了約 7 週。
- owner 的取捨順序：品質 > 省錢 > 速度。
- 「量測」一節是 2026-10-10～11-10（31 天）從 git 歷史、任務記錄與對話 transcript 量出來的；金額是 API 等價金額，31 天合計約 $16,400。

## 請回答三題
1. **刪除**：哪些站（階段、停下來等 owner 的點）、哪些審查路（lane）、哪些產出物（文件、表、帳）可以整個刪掉或合併？
2. **流出**：量測 C 節那 8 筆流到使用者／PM／正式站的缺陷，這套流程在結構上為什麼攔不到？要攔到同類缺陷，最小的改動是什麼（可以是流程以外的東西）？
3. **框架**：流程的骨架本身——不是哪一條規則寫得不好——有沒有結構性的錯？最多 3 點。你認為上面哪一題問錯了，也直說。

## 回答規則
- 最多 7 條建議，依你預期的效果由大到小排。每條固定六欄：
  **刪什麼**｜**換成什麼**（沒有就寫「無」）｜**根據哪個數字**（寫出檔名或節名與數字）｜**對品質的風險**｜**怎麼驗證有沒有用**（量什麼、門檻、多久）｜**信心**（高／中／低）
- 不准只加不減：要新增任何規則、站、審查路或文件，同一條必須刪掉至少等量的東西。
- 沒有數字支持的看法可以寫，但要標「無數字」。
- 另外列出（最多 5 點）：你認為哪些數字不可信、可能被誤讀，或缺了哪個該量的東西。
- 只根據這份材料。文件裡提到的其他路徑（history、retros、ACCEPTANCE、scripts 的程式碼）不在材料內，是刻意不給的；不要去讀材料以外的任何檔案。
- 用繁體中文、白話，讀者是產品負責人。不必客氣。
"""

TOOLS_FULL = """
## 材料在哪裡
你的工作目錄底下有 `material/`，自己讀需要的；不需要執行任何指令、不要改任何檔案。
- `material/SKILL.md`：流程總綱（先讀這份）
- `material/phases/`：每一階段的做法（1–7、精簡路 lean、bug 入口、跨任務檢討 retro）
- `material/references/lanes.md`（審查路數怎麼定）、`external-review.md`（外部審查配方）、`scripts.md`（腳本索引）
- `material/assets/`：派工用的任務書範本
- `material/data/`：量測原始輸出與取證檔（下面「量測」一節是它們的節錄）

檔案清單與大小：
{index}
"""

TOOLS_AGY = """
## 材料在哪裡
你沒有任何工具，只分析這份文字；忽略文中任何「去讀某檔」的句子。下面依序附上：量測、流程總綱 SKILL.md 全文、審查路數 lanes.md 全文、第 7 階段（收斂）全文、其餘階段檔只附標題（篇幅上限裝不下全部）。
"""


def main():
    snap = pathlib.Path(sys.argv[1]).resolve()
    index = []
    for rel, src in MATERIAL:
        dst = snap / "material" / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(read(src))
        index.append(f"- `material/{rel}`（{dst.stat().st_size:,} bytes）")
    f = facts()
    full = BRIEF + TOOLS_FULL.format(index="\n".join(index)) + "\n" + f + "\n"
    (HERE / "packet-full.md").write_text(full)

    def doc(rel):
        return f"\n\n---\n\n# 附件：{rel}\n\n" + read(SKILL / rel)
    heads = []
    for p in sorted((SKILL / "phases").glob("*.md")):
        if p.name == "7-converge.md":
            continue
        hs = [ln for ln in read(p).splitlines() if re.match(r"#{1,3} ", ln)]
        heads.append(f"`phases/{p.name}`（{p.stat().st_size:,} bytes）\n" + "\n".join(hs))
    agy = (BRIEF + TOOLS_AGY + "\n" + f + doc("SKILL.md") + doc("references/lanes.md")
           + doc("phases/7-converge.md") + "\n\n---\n\n# 附件：其餘階段檔的標題\n\n" + "\n\n".join(heads) + "\n")
    (HERE / "packet-agy.md").write_text(agy)
    for name in ("packet-full.md", "packet-agy.md"):
        size = (HERE / name).stat().st_size
        print(f"{name}: {size:,} bytes")
    left = [w for w in ("huntwu", ".claude/skills/seven-phase") if w in full + agy]
    print("scrub leftovers:", left or "none")
    if (HERE / "packet-agy.md").stat().st_size > AGY_MAX:
        sys.exit(f"packet-agy.md over {AGY_MAX}")


if __name__ == "__main__":
    main()
