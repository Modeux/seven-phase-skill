# 主 session 合成草案（2026-12-02，送 Carbon 第二輪反駁用）

前提：取捨順序品質 > 省錢 > 速度；檢討規則一次最多 3 條、每條附一項刪除與驗收。

## 新量到、Carbon 第一輪沒有的數字
- **花費口徑修正**：`_usage.py` 只有 `claude-fable-5-1` 的價、沒有 `claude-fable-5-2`，Fable 5.2 主 session 全算 $0。把 5.2 照 5.1 計價重跑（`taskcost21-fable52est.out`）：21 天總額 $9,508 → 約 **$15,506**；主 session 約 **$7,573（49%）**，不是 $1,575。用 Fable 當主 session 的任務，主 session 每個任務 $180–600；用 Opus 的約 $45–90。
- **owner 被問的題數**（`auq_answers.out`，主 session 的 AskUserQuestion，11-11 以後）：1,067 題，選第一個（推薦）選項 974（91%）、選別的選項 60（6%）、自己打字 14（1.3%）、多選 18。分類：commit 21/21 選推薦、prod 查詢 64/68、分流／下一步 39/44、模型 44/54、其他（產品與設計取捨為主）806/880。
- **流出分類**（另一顆 agent 把 139 列逐列分類，`leaks-summary.md`）：本該攔在第 4 階段 98 列（測試矩陣 66、PLAN 32）；**125 列是這次改動自己帶進來的**（舊碼 11）；「規則早就有」95 列，其中 60 列規則確實寫到這個情況；補救 72 列是機械閘，但其中 24 列只擋這一個實例、沒擋這一類。跨任務反覆的家族：換頁／換房後舊回應蓋新狀態 12 任務 17 列、焦點交接 9 任務 19 列（列內自寫第 4～7 次）、測試替身重現不了真實失敗 9 任務 11 列、供應商錯誤分類與斷路器 8 任務 16 列、後端鎖序／交易／ctx 7 任務 10 列。
- **今天結清的驗收（部分）**：規則對照（PLAN 第 11 條）判「沒用」（「規則早有、PLAN 沒套用」約 11 列，門檻 ≤2）；PLAN 審查四路「部分有效」（PLAN 該攔的列數沒降，7、8 列）；原型差異表、拆包理由、流出分析「有用」；Backlog 入口規則「未達標」。
- 網路證據（`web-research.md`）：Anthropic 2026-10 建議「一次把一顆 subagent 併回主流程，併回去分數變差才留」；Claude Code 文件「一行規則一再加強調仍被漏掉，就該變成 hook」；OpenAI harness 團隊「文件不夠就把規則升級成程式碼」；DORA「批次上線才算完成」；審查路在第二家不同模型之後報酬變平（單一來源、信心低）；驗證要建立在執行上，不是另一顆模型的意見。

## 草案三條

### 1. 五大流出家族改成機械閘，驗收改成「對歷史流出重放會紅」（品質，根因）
- 做法：另開一個完整路任務，對上面五個家族各做一道會紅的閘，擋整類不擋單例——例：前端非同步 API 的 store／host spec 禁同步 `of()`、改用要手動放行的受控替身（lint 規則）；`run_kit.mjs` 每一步自動跑焦點探針並補按重複 Enter、斷言零寫入零扣費；模板禁裸 `(keydown.enter)`（共用指令）；Go 供應商註冊表＋契約表測（無狀態碼錯、內容拒看、ctx 取消、總時限）一個 provider 少一格就紅；共用 mock fixture 對真 DB CHECK 驗。
- **驗收方式本身換掉**：每道閘落地時，在暫存樹把歷史上那幾列流出的修法 revert 掉，閘要當場變紅（附 commit 與紅的輸出）；變紅才算驗收、當天結案，不再掛「接下來 N 個任務」的事件列。之後的流出分析裡同家族再現 ≤2 列（接下來 8 個完整包）。
- **刪除**：PLAN 第 11 條「規則對照」與 `rulesfor.py --check` 閘（驗收判沒用）；每道閘落地同一包刪掉 `.claude/rules/` 裡對應的散文段落（說明檔 21 天 1.52→1.92MB，三份卡在 40KB 上限邊緣）。
- 品質：閘擋整類、在第 5 階段寫碼當下就紅，比第 6 階段 reviewer 憑讀碼發現更早更穩；誤報用具名白名單＋只降不升的數量鎖處理。

### 2. 拉動：「重要」Backlog 配額＋上線才算完成（品質＋流動，根因；挑戰 owner 11-10 兩個不採）
- 做法：①每開 2 個新功能任務，下一個任務必須從 `## 重要` 拉一條（優先拉一條就能關一類的）；②看板用 `git merge-base --is-ancestor <任務 commit> origin/master`（或部署標記）自動把 `deploy` 拆成「未上線」「已上線・待驗收」，已上線的部署後驗收批次做完就轉 `done`。
- 證據：「重要」21 天 74→111（新增 39、關 2）——錢、權限、未成年、可用性的已知缺陷以 15:1 的速度累積；32/39 任務掛在 deploy，看板最大的一區分不出真沒上線還是忘了結。owner 11-10 不採的理由是「等部署的大部分已上 prod」——這正好表示這個狀態是雜訊。
- **刪除**：`board.py --deployed` 手動標記那一步；看板「等部署驗收」改成自動兩欄後不再手動維護 status。
- 品質：直接減少線上已知的高風險缺陷；新功能速度變慢約三分之一，這是代價，要 owner 決定。

### 3. agent 手法：任務書附位置、等待與重跑改成防呆、修量尺；砍零產出的路（加速與省錢，不碰品質）
- 證據（`method-audit.md`，現地抽樣 10 顆 subagent＋1 段主 session，1,346 步、$135）：浪費 22%（$30）。①為了找程式碼位置而搜尋 250 步（18.6%）、$21（15.9%，最大）；任務書還在的 3 顆 78 次搜尋裡 23 次搜的符號任務書逐字寫著、只缺位置，35 次是任務書沒提的測試 fixture／helper。②等待只有 54 步卻占 27.8% 時間：前景 `until/while … sleep` 迴圈（約 180 秒一次、在 425–546k context 上）、hand-back 後背景等待 job 沒收。③收件 `recv.py` 每片 dry-run＋apply 同一組閘跑兩次；整套 kit 重跑 4 次。④乘數：10/10 顆第一次編輯前 context 已 123–356k。
- 做法（都是機械的）：
  - `mkbrief.py` 對任務書裡每個反引號識別字自動附 `file:line`（找不到印 WARN），任務書模板加「測試 harness：要重用的 fixture／helper／fake → file:line」欄，`--check` 擋空欄。
  - repo hook 擋前景 `until|while … sleep` 輪詢迴圈；`gate.py`／`mutate.py`／`run_kit.mjs` 提供「背景跑、完成印一行判定」；hand-back 前還有背景 job 就擋。
  - `recv.py --apply` 樹的 sha 沒變就沿用 dry-run 的閘結果；`run_kit.mjs` 可只重跑失敗步驟。
  - `go-reviewer`／`database-reviewer`／`typescript-reviewer` 拿掉外部公版內容（Supabase RLS、`database/sql`、React `dangerouslySetInnerHTML`）與「自己跑 `go vet`／`golangci-lint`／`psql`」（`gate.py` 已跑；這兩路 tool% 48%、46%），改成本專案陷阱清單（取自流出家族：鎖序、ctx、Signal 時序、換房 async）。
  - 量尺：`_usage.py` 加 Fable 5.2 價格；`away_spans` 把 hand-back 後被通知叫醒的時間算 away（抽樣一顆牆鐘 120 分實際 39 分）；`recv.py` 收件時記 agent id、第一次編輯時 context、搜尋次數（補「片 ↔ agent ↔ 缺陷」的連結）。
- **刪除**：停派 `grok`（18 包 2 條獨家、17 包零）與獨立 `impact` 路（17 包 2 條獨家、$164）、併進 `spec` 路；刪 5 份 21 天零呼叫的 agent 定義檔（architect、code-reviewer、fastapi-reviewer、performance-optimizer、doc-updater）。
- 品質：前四項不改任何判斷工作、只少找與少等；砍的兩路合計 4 條獨家／35 包，codex 留著當異源外審（16 包 15 條獨家）。試 6 包，流出出現「本該由 grok／impact 攔」的跨層逃逸 ≥1 條就回補。
- 驗收：接下來 6 個完整包，tdd-guide 每顆 grep 次數中位與第一次編輯時 context 中位各降 ≥30%（`recv.py` 新欄位；基線用 `method-audit-scripts/` 重跑）；ui-lane-reviewer 等待占牆鐘 ≤10%；tests lane 獨家已確認不降。

## 我沒放進去的（理由）
- 合併第 2＋3 階段停站：11-11 已量過、owner 11-10 把停站從 7 減到 5；這次沒有新數字。
- LOW 不單獨修：量不到 LOW 修片佔多少花費（Carbon 也承認缺這個量測）；先補量測。
- 主 session 預設 `/clear`：checkpoint 協定已經要求判斷能不能 `/clear`；沒有新證據顯示做法本身錯。
- 驗收帳上限 15／12 列：11-10 owner 不採；草案 1 把機械閘的驗收改成當場重放，會直接讓新增的事件列變少，先看這條的效果。
