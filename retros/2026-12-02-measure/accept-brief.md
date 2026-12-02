# 結清流程驗收（檢討 2026-12-02 第 1 步）

你是驗證員：對每一列流程改動的驗收判準，用執行與檔案證據判它「有用／部分有效／沒用／未達標／判不了」。只判、不改：**不准改** `ACCEPTANCE.md`、skill、repo 任何檔；不跑 prod 查詢（DB、Langfuse 一律禁）；不 `cd`（一律絕對路徑或 `git -C`）。

## 輸入
- 驗收表：`/Users/huntwu/.claude/skills/seven-phase/ACCEPTANCE.md`「待驗」。看單列全文：`python3 /Users/huntwu/.claude/skills/seven-phase/scripts/accept.py --row <N>`（從 repo 根 `/Users/huntwu/Desktop/deepweave/deepweave` 跑；`--row N --run` 會執行該列可跑的指令，輸出在 `tmp/accept/2026-12-02/`）。今天已跑過一輪的輸出摘要：`/private/tmp/claude-501/-Users-huntwu-Desktop-deepweave-deepweave/78bd4b4e-911e-46ef-896a-4ae29806d757/scratchpad/accept-run.txt`。
- 候選任務清單（10-19 以後動過的任務、狀態、分流）：`/private/tmp/claude-501/-Users-huntwu-Desktop-deepweave-deepweave/78bd4b4e-911e-46ef-896a-4ae29806d757/scratchpad/tasks.txt`。任務目錄在 `<repo>/.claude/PRPs/plans/<slug>/`（住 worktree 的在 `<repo>/.claude/worktrees/<wt>/.claude/PRPs/plans/<slug>/`）；目錄被刪的用 `python3 /Users/huntwu/.claude/skills/seven-phase/scripts/accept.py show <slug> <檔名>` 從 commit 取回。
- 11-11 以後各任務的「流出分析」表列（已抽好）：`/private/tmp/claude-501/-Users-huntwu-Desktop-deepweave-deepweave/78bd4b4e-911e-46ef-896a-4ae29806d757/scratchpad/leaks-rows.md`。
- 腳本都在 `/Users/huntwu/.claude/skills/seven-phase/scripts/`，每支有 `--help`；transcript 在 `~/.claude/projects/-Users-huntwu-Desktop-deepweave-deepweave*/`（子 agent 在 `<sid>/subagents/*.jsonl`）。

## 怎麼判
- 事件型的列：從該列「出處」日期之後，找最先符合事件條件的 N 個任務當樣本（寫明你挑了哪幾個、為什麼符合）；樣本不足 N 個也照已有的判，並註明。
- 每條判準（①②③…）逐條寫：指令或檔案位置 → 量到的數字 → 對基線 → 過／不過。
- 判準本身寫了「不過＝…」的處置，照抄進處置欄；你另有看法另起一行「驗證員意見」。
- 量不到的寫「判不了」＋缺什麼、要怎麼補（例如需要哪支腳本）。不准用規則文字、PROGRESS 的自述當「有做」的證據——要看到產物（檔案、輸出、status.json、transcript 裡的實際呼叫）。
- 讀得窄：大檔先 `grep -n` 定位再讀行範圍；獨立讀取同一則訊息並行發。

## 交付
寫到你的交付檔（見派工訊息），每列一節：
```
## [N] <改動標題>
樣本：…
① … → 過／不過（證據：路徑或指令＋數字）
② …
判定：有用／部分有效／沒用／未達標／判不了
處置（判準原文）：…
驗證員意見（可空）：…
```
最後一節「總表」：列號｜判定｜一句理由。hand-back ≤12 行：總表的判定計數＋交付檔路徑。
