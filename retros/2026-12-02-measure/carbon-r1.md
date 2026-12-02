# 一人＋AI Agent 七階段開發流程外部檢視報告（TPS 視角）

> **閱讀說明**：本報告依 [00-BRIEF.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/00-BRIEF.md#L1-L31) 要求，僅基於本資料夾 2026-11-11～12-02（21 天）的實測檔案進行診斷，依「**品質 > 省錢 > 速度**」排序。首次出現的技術詞均附白話解釋。

---

## 一、回答四個核心問題

### 1. 價值流：工作在哪裡等待、堆積？最大的一堆根因是什麼？

以 **TPS（豐田生產方式：消除不產生客戶價值的浪費、用下游消化能力拉動上游開工、把防錯內建在工序裡的生產管理法）** 盤點，七大浪費在本資料夾皆有明確數字證據：

| TPS 浪費類型 | 實測證據與規模（21 天） | 證據出處 |
|---|---|---|
| **1. 庫存（Inventory）**<br>（**WIP 在製品**：已投入成本但尚未交付上線產生價值的半成品與待辦） | ① **待部署堆積**：39 個近期任務中 **32 個（82%）停在 `status: deploy`**，真正改正式碼且走完部署驗收 `done` 的僅 **1 個**（`q4-chat-writing-r2`）。<br>② **Backlog 堆積**：未結從 267 → **379 條**（淨增 +112；新增 120、真關閉 ≤8）；其中**「重要」（錢、權限、未成年、全站可用性、HIGH 以上）從 74 → 111 條**（新增 39、僅關 ≤2）。<br>③ **流程待驗堆積**：待驗改動從 29 → 47 → **71 列**（21 列已過期，歷史結案中「有用」＝**0 列**）。 | [measure/facts.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/facts.md#L4-L23)、[measure/tasks-since-1019.txt](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/tasks-since-1019.txt#L1-L39)、[process/ACCEPTANCE.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/process/ACCEPTANCE.md#L10-L97) |
| **2. 等待（Waiting）** | ① **機器等 Owner**：共 3,093 次，其中 **≥1 小時的長等待 43 次、合計 353 小時**（佔 21 天總日曆時數 504h 的 70%）；`AskUserQuestion` 停擺 82 次／**62.2 小時**。<br>② **Agent 內部空轉**：`ui-lane-reviewer` 單趟**牆鐘時間**（Wallclock：扣掉斷線後實際流逝的分鐘數）中位 **26.9 分、p90 70.2 分、最長 751 分**，但工具實際執行占比 `tool%` 僅 **12%**，88% 時間在等模型逐回合串行思考（外加斷線／閒置 `away` 1,467 分鐘）。 | [measure/turns21.out](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/turns21.out#L4-L65)、[measure/wallclock21.out](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/wallclock21.out#L4-L58) |
| **3. 過度加工（Over-processing）** | 第 6 階段每包開 8–21 路審查：後段低產路（`impact` $82.1／獨家、`go` $71.9／獨家、`db` $63.1／獨家、`ui` $39.2／獨家、`spec` $35.4／獨家、外審 `grok` 18 包中 17 包零獨家）重複讀同一份程式碼；且 23 包產出 **>1,100 條 LOW（低嚴重度）**，全數推進合成與第 7 階段派片修復。 | [measure/facts.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/facts.md#L26-L42)、[measure/laneyield-full.out](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/laneyield-full.out#L1-L413) |
| **4. 動作浪費（Motion）** | 11-07 雖規定「一則訊息並行發 3–6 個讀取呼叫」，但所有帶 Bash 工具的主力 agent 單呼叫回合占比（`1-call%`）仍高達 **77%–91%**（`pr-test-analyzer` 91%、`go` 91%、`ts` 91%、`lane-reviewer` 87%、`ui-lane` 82%、`tdd-guide` 77%）；重複讀同一檔案 `dupRd` 在 `ui-lane-reviewer` 達 **37%**、`tdd-guide` **21%**。 | [measure/turns21.out](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/turns21.out#L3-L22)、[process/ACCEPTANCE.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/process/ACCEPTANCE.md#L29) |
| **5. 搬運（Transportation）** | ① 主 session **Context（上下文視窗：對話中累積的全部文字與圖片，後面每回合都要整包重讀重付費）** 中位 **227k、p90 414k**，灌入 100.3M 字元工具結果（其中 Bash 吐了 58.2M 字元，`grep`/`sed`/`cat` 佔大宗）。<br>② **Prompt Cache 冷快取重寫**（快取過期後下一句用原價重寫整包歷史，主對話快取 1h、subagent 僅 5m）：共燒掉 **$307**（單筆最高 566k context／$3.20）。<br>③ 按需說明檔在各 **Worktree（獨立工作樹：為平行改碼切出的獨立程式碼目錄副本）** 重複載入花掉 **$238**。 | [measure/turns21.out](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/turns21.out#L3-L80)、[measure/ctxio21.out](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/ctxio21.out#L1-L44)、[measure/claudemdcost21.out](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/claudemdcost21.out#L1-L27) |
| **6. 不良與重工（Defects / Rework）** | 30 個任務在第 6/7 階段（或上線後）才攔到 **139 列高風險／同類再現流出**，連帶撐大收斂驗證（`converge-verifier` 104 顆／$640／1,835 分鐘）與大量修片 `tdd-guide`／`doc-slice`。 | [leaks/leaks-rows.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/leaks/leaks-rows.md#L1-L171)、[measure/agentcost21.out](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/agentcost21.out#L7-L15) |
| **7. 過度生產（Overproduction）** | 持續生產沒人消化的 Backlog 條目（21 天 +120 條）、沒人結案的流程驗收列（71 列）、以及 `agents/` 下 5 份 21 天呼叫 **0 次**的千行公版 agent 定義檔。 | [measure/facts.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/facts.md#L15-L23)、[measure/agentcost21.out](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/agentcost21.out#L1-L35) |

#### 最大的一堆與根因
- **最大的一堆**：價值流兩端的**「未閉環庫存雙頭堆積」**——末端 **32/39 個任務卡在 `status: deploy`**（未完成部署後驗收閉環），前端 **`BACKLOG.md` 累積 379 條（含 111 條錢／權限／未成年／可用性的「重要」漏洞，按每 21 天只關 ≤2 條的流速要 3.2 年才清得完）**；在時間軸上則表現為 **353 小時的 Owner ≥1h 等待**。
- **根因（兩條結構性錯置）**：
  1. **單一人類瓶頸上的「推式生產（Push：不管下游清完沒一直開新工）」且零 WIP 上限**：Owner 同時是「階段拍板（寫碼前停 3 站）」「手動部署與 prod 查詢核准」「流程驗收」唯一的閘口，但系統沒有設「待部署驗收上限」與「重要 Backlog 拉動配額」，前包沒驗完就一直推新包進場。即使如 Owner 11-10 所說「等部署的大部分已上 prod」（[process/ACCEPTANCE.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/process/ACCEPTANCE.md#L108)），那更證明**「部署後驗收」名存實亡**——看板上 32 盞紅燈全亮等於沒有燈，既分不出哪包真沒上線，也漏掉了只有測試機／正式機才抓得到的問題（如 `pm-bug-1125` 淺色白字、`q4-trailing-residue` 正式機閘道結尾殘渣）。
  2. **第 6/7 階段處置嚴重不對稱（「局部 LOW 全修」vs「全局 HIGH 塞倉庫」）**：對「本包範圍內」連 LOW 與散文漂移都派 agent 修到完美，卻把同一次審查抓到的「跨模組重要漏洞（HIGH／錢／18+）」標成「超出本包 → 進 BACKLOG 重要」然後永不拉動（[process/ACCEPTANCE.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/process/ACCEPTANCE.md#L109)）。

---

### 2. 品質：139 列流出分析中，哪幾類反覆在同一種閘漏掉？「規則早寫了卻沒套用」的有幾類，要換成什麼機械閘？

統計 [leaks/leaks-rows.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/leaks/leaks-rows.md#L1-L171) 全數 **139 列**，「本該攔的閘」有 **106 列（76.3%）落在第 4 階段 PLAN 與測試矩陣**（與 11-04 檢討基線 77% 幾乎持平，證明靠加寫 PLAN 文字檢查清單已達極限），其餘落在測試夾具失真（31 列，部分與 PLAN 重疊）、研究漏盤入口（12 列）與靜態守衛盲區（11 列）。

#### 反覆在同一種閘漏掉的五大問題家族
1. **【PLAN 矩陣＋前端測試夾具】非同步在途 × 換面／離頁／被新請求取代（≥18 列）**：例如點數預檢還沒回來就關層或換房（`journey-scene-voice` R1，第 3 次）、舊請求晚到覆蓋新狀態（`bond-entry` R1、`journey-second-door` R3）、SPA 路由切換重建元件 vs 整頁載入（`arc-stage-pacing` R1，第 3 次）。測試沒攔是因為 **jsdom**（不開真瀏覽器、用程式模擬網頁結構的輕量測試環境）裡習慣用同步回傳 `of(...)` 當假資料，「等待中」的時間窗長度為 0，測試一寫就假綠。
2. **【PLAN 矩陣＋走查探針＋靜態檢查】焦點交接落點誤觸付費／清空、按住或選字 Enter、播報區消失（≥16 列，檔案明載同族第 4～7 次）**：按鈕消失或解除 loading 後焦點落到下一顆鈕或輸入欄，使用者按住 Enter 直接觸發付費生成或清空內容（`journey-second-door` R1 第 4 次、`email-signup-notice` R3 第 5 次、`soul-forge-form-ux` R1 第 6 次、`voice-byteplus` F7-2 HIGH）；輸入法選字 Enter 當送出（`soul-forge-small-fixes` 第 1 項，4 頁各抄一份）；螢幕閱讀器播報區被父層 `@if` 拆掉（`portrait-prompt-revamp` R17、`voice-byteplus-preset` R10）。
3. **【PLAN 失敗路徑表】外部供應商不可逆扣費／非 HTTP 錯誤碼／逾時鏈超支（≥14 列）**：廠商已扣款但本地暫時失敗誤標 `released` 退費（`voice-byteplus` R2，第 3 次）、串流錯誤不帶 HTTP 狀態碼掉成終局失敗（`qwen4-max-chat-rollout` R11、`voice-tts3` R1）、使用者輸入觸發內容拒看卻計入全站**斷路器**（Circuit Breaker：外部服務連錯時自動切斷保護全站的開關，`portrait-prompt-revamp` R14、`unusable-reply-failover` R3）、重試鏈漏算前置導演時間超過 Job 總時限（`qwen38-max-retire` R9）。
4. **【RESEARCH 入口盤點＋字表測試】18+／學齡閘多入口漏盤與單向測試（≥18 列）**：只看 UI 沒看 API 原文寫入 `raw persona` 或「套用歷史」（`intimacy-notes-chat` R8、`portrait-prompt-revamp` R10）、學齡登記表手設假旗標沒驗真實欄位來源（`life-thread` R2，WHY 自承連漏三個功能）、敏感詞豁免被貼在別處放行未成年（`vibe-entry-revamp` 11 列）。
5. **【DB 並行與部署程序】多筆鎖序死鎖／FK 語義＋混版回滾／探針路由失真（≥11 列）**：多筆子列上鎖與刪除房間反序造成 PostgreSQL `40P01` 死鎖（`arc-stage-pacing` R11、`voice-byteplus-preset` L11）、自動回滾後資料庫版本超前（`qwen38-max-retire` L3 第 2 次）、上線前探針沒走正式機閘道（`q4-trailing-residue`）。

#### 「規則早就寫了卻沒套用」共有 **5 類（合計約 53 列，佔全部流出 38%）**——必須換成的 **Poka-Yoke（防呆機械閘：違反就會自動變紅擋下的測試、腳本或 Hook 攔截器）**

| 「規則早寫了卻沒套用」的類型（列數） | 為什麼加文字沒用（實例） | 要換成的機械閘（Poka-Yoke） |
|---|---|---|
| **① 跨目錄未載入類（~10 列）**<br>規則寫在 A 目錄說明檔，但在 B 組裝根／宿主寫碼時沒觸發 `paths:` 載入 | `credit/CLAUDE.md` 早有「退款文案誠實閘」，但警報寫在 `cmd/server/wire_voice_speech.go` 沒載入（`voice-byteplus-preset` R20）；FK 等鎖寫在 `derivative/`，改 `worker/` 看不到（`memory-saved-hint` R7）。 | **不透明型別（Opaque Type）＋組裝根全樹掃描測試**：把退款文案函式的參數改成只能由真實退款結果產生的專屬型別（沒真退就編譯失敗），加 **AST（抽象語法樹：把程式碼拆成語法結構自動掃描）** 測試掃 `cmd/server/` 警報字串。 |
| **② 逐處手抄／字面太窄類（~15 列）**<br>規則要每個新元件手動抄寫，或字面只寫「鈕」沒寫「表單欄位／子元件」 | `a11y.md` 第 32/36 行早寫撐寬與擋按住重複鍵、4 頁早修過選字 Enter，新表單照漏（`soul-forge-form-ux` R1/R19、`soul-forge-small-fixes`、`pm-bug-1125` 漏 `appMediaPreferWebp`）。 | **擴充 `check-a11y-static.mjs`（進 `gate.py fe` 硬閘）＋強化 `walk.focusProbe`**：① 靜態禁寫裸 `(keydown.enter)`（強制用共用 directive）、禁 `<img [appMediaSrc]` 無 `appMediaPreferWebp`、禁播報元件包在 `@if` 內、禁裸 `history.back()`；② `focusProbe` 轉移焦點後自動補發 `repeat Enter` 並斷言零寫入／零扣費／欄位值不減。 |
| **③ 測試夾具失真假綠類（~13 列）**<br>`dom-testing.md`／`tdd-guide.md` 早禁同步假資料與違反後端約束的 mock，但寫 `of()` 最省事 | `journey-scene-voice` R1 規則第 3 次再現，因 spec 用同步 `of()` 讓等待窗＝0；`feed-chat-button` mock 回傳違反 **DB CHECK（資料庫欄位硬約束）** 的私人貼文，測試全綠、線上全 404。 | **預設掛起的非同步測試底座＋Fixture 對真 DB 約束驗證**：① 前端 lint／`recv.py` 禁止在 host/store spec 對非同步 API 直接塞裸 `of(...)`，強制用需手動 `.flush()` 的受控替身；② 整合測試把前端共用 mock fixture 塞進真測試資料庫驗證 CHECK 約束。 |
| **④ 多供應商／多入口漏掛類（~11 列）**<br>`provider-chain.md`／消毒規則長達數千字，新開一條 API 或 provider 就漏一格 | 無 HTTP 狀態碼錯誤分類、內容拒看豁免斷路器、raw persona 未消毒反覆重演（`qwen4-max-chat-rollout` R7/R11、`unusable-reply-failover` R3、`intimacy-notes-chat` R8）。 | **Go 介面註冊表＋反射窮舉契約測試**：組裝根測試自動抓出所有實作 Provider 的套件與所有 `max=` 角色欄位，統一餵入「無狀態碼錯、內容拒看、ctx 取消、全欄位學齡污染卡、導演＋鏈總時限 ≤ Job Timeout」標準矩陣，少一格直接紅。 |
| **⑤ 規則寫錯或白名單腐敗類（~4 列）**<br>規則檔配方本身在多筆時會死鎖，或靜態白名單改完沒下調 | `migrations-sqlc.md` 的 `FOR KEY SHARE` 配方單筆對、多筆對刪除直接死鎖（`arc-stage-pacing` R11）；`template-heavy-users` R29 改了白名單舊檔卻沒降 allowlist 數字。 | **白名單水位鎖（Ratchet）＋回滾腳本版本閘**：靜態檢查實際違規數低於 allowlist 登記數時直接報紅逼下調；`rollback.sh` 執行時查 DB migration 版本領先二進位檔就強制紅字攔截。 |

---

### 3. Agents 與手法：哪些做法的「手法本身」該換？怎麼改能加速又不掉品質？

1. **`tdd-guide`（313 顆、$1,967 佔 subagent 24.8%、牆鐘 6,545 分鐘、平均 63 回合、起始 19k → 末回合 275k、`1-call%` 77%、重複讀檔 `dupRd` 21%）**
   - **病灶**：把「單步 grep 摸索程式碼 → 寫紅 → 寫綠 → 修編譯 → 跑閘」全塞在同一顆長壽對話裡。前 20 回合摸索塞進去的 200k 原始碼，讓後 40 回合改碼每一步都重付高額快取費與延遲；且第 7 階段修片切太碎（單包動輒數十顆 agent，如 `affinity-denumeric` 113 顆、`life-thread` 216 顆），每顆重載說明檔、重跑 2 分鐘前端 15,000 支測試。
   - **換手法**：① **任務包預摘目標程式碼**——比照外審 `mkpacket.py`，讓 `mkbrief.py` 依 `plan-appendix/matrix.md` 行號把要改的函式與 1 支同目錄 spec 骨架直接內聯進 `<片號>-brief.md`，省去前段盲搜與 21% 重複讀檔；② **同層同模組切片／修片強制合併**——同一模組的修復合併成一棵樹一顆 `tdd-guide` 一次跑閘。
2. **`ui-lane-reviewer`（合計 99 顆、$1,058 佔 13.3%、總牆鐘 3,811 分鐘＋斷線閒置 1,467 分鐘；非 wf 版單趟中位 26.9 分、p90 70.2 分、平均 152 回合、`tool%` 僅 12%、`Edit` 改腳本 84.1 分、`dupRd` 37%）**
   - **病灶**：讓最貴的 `opus-5.5 xhigh` 一邊開著高解析截圖（像素留在 context 裡每回合重算 token），一邊花 100 多回合互動式試錯寫 `kit/step-*.js` 腳本！對比 `wallclock21.out` 裡範圍固定的 `[wf]` 版（p90 30.4 分、`tool%` 63%），非 wf 版 p90 暴衝到 70.2 分純粹是因為「邊寫腳本除錯邊審圖」。
   - **換手法**：**「無圖跑通套件」與「有圖視覺＋探索審查」拆成兩步**。第 5 階段末先由寫前端片的 `tdd-guide`（或 `quick-task` high，不讀圖片）寫好 `step-*.js` 並用 `run_kit.mjs` 跑出 `summary.json` 與截圖檔；再派 `ui-lane-reviewer`（xhigh）進場——第 1 回合批次讀完截圖看排版／對比度，接著只花 20–30 回合測 3 個「SPEC 沒寫的破壞性情境」。不降 xhigh 視覺判斷品質，但砍掉 100+ 回合帶圖除錯。
3. **語言專門 Reviewer（`go-reviewer`、`database-reviewer`、`typescript-reviewer`）與關注面三路（`spec`/`impact`/`timing`）**
   - **病灶**：翻開 [agents/go-reviewer.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/agents/go-reviewer.md#L17-L75)、[agents/database-reviewer.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/agents/database-reviewer.md#L17-L94)、[agents/typescript-reviewer.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/agents/typescript-reviewer.md#L17-L85)，裡面竟是**未經專案化的外部公版範本**！`go` 與 `db` 被指示去重跑 `go vet`/`golangci-lint`/`psql`（導致 `tool%` 高達 **48% 與 46%**，完全重複 `gate.py` 的工作！），檢查清單卻在查本專案根本不用的 Supabase RLS、React `dangerouslySetInnerHTML`、`database/sql` 字串拼接，結果 `go` 18 包只產出 1 條獨家（$71.9）、`db` 12 包只產出 2 條獨家！反觀已改寫成專案專屬清單的 [agents/security-reviewer.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/agents/security-reviewer.md#L19-L52) 精準有效。
   - **換手法**：把 `go`/`db`/`ts` 改寫成「不跑重複 lint、專抓 139 列流出真兇（pgx 鎖序、共用 ctx、Angular Signal 時序、扣費前大請求成本）」的薄型獵人；並把重複讀同一包程式碼的 `spec`＋`impact` 合併為單一「規格與跨層接縫」路，`timing` 改為串流／佇列條件觸發。
4. **主 Session 操作手法（543 段 run、context 中位 227k／p90 414k、Bash 30,882 次吐 58.2M 字元）**
   - **換手法**：主 session 停用 Bash `grep`/`sed`/`cat` 讀大檔，改用帶行數上限的 `Read`/`Grep` 與 `code-explorer`（`call/msg` 2.26 全場最佳）；每個 Checkpoint 寫完 `PROGRESS.md` 後預設 `/clear` 重開乾淨對話接下一階段，消除 ≥200k 區間佔掉 61% 主對話費用的肥大尾巴與冷快取重寫。

---

### 4. 該刪什麼？（規則、路數、階段、檔案、腳本清單）

1. **刪路數**：① 停派第 4/6 階段常駐外審 `grok`（18 包中 17 包零獨家，且拖慢合成 30–40 分鐘）；② 刪除獨立 `impact` 審查路（併入 `spec` 成單一接縫路）；③ `timing` 路從大包必開改為「碰串流／佇列／斷路器／計時器」才開（其餘 14 包零獨家）；④ 第 5 階段已跑過走一趟且未改前端執行碼時，停派第 6 階段重複的 `ui-lane-reviewer`（17 包中 15 包零獨家）；⑤ 取消 `agy-split` 碎分片（前端碎分片獨家確認全為 0）。
2. **刪階段停站與 LOW 重工**：① 合併第 2 階段（討論）與第 3 階段（訪談），砍掉中間那一次完整 Checkpoint 停站；② 刪除第 6/7 階段對 LOW 發現的裁決與單獨派片修復。
3. **刪檔案**：直接刪除 [agents/](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/agents/architect.md) 下 21 天呼叫數為 **0** 的 5 份冗餘公版定義檔——[agents/architect.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/agents/architect.md#L1-L191)、[agents/code-reviewer.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/agents/code-reviewer.md#L1-L246)、[agents/fastapi-reviewer.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/agents/fastapi-reviewer.md#L1-L77)、[agents/performance-optimizer.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/agents/performance-optimizer.md#L1-L408)、[agents/doc-updater.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/agents/doc-updater.md#L1-L110)（共 1,032 行 React／Webpack／Django 廢話），並刪掉 [process/phases/1-research.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/process/phases/1-research.md#L5) 第 1 步「每次開工重讀 agent 職責」的規定。
4. **刪規則與死帳**：① 刪除 [process/phases/4-plan.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/process/phases/4-plan.md#L25) 第 11 條手填 20 列 `rules.md`「套用／不相關」文書作業（`rulesfor.py` 改為只在 `mkbrief.py` 自動附規則，不再叫人填表打勾）；② 清掉 [process/ACCEPTANCE.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/process/ACCEPTANCE.md#L10-L82) 已過期／已達事件卻未驗的 55+ 列死帳，撤回對有 Bash agent 無效的「文字版回合規則」；③ 機械閘落地同 commit 刪掉 `.claude/rules/` 對應散文。

---

## 二、具體改善提案（5 條）

### 提案 1：建立「重要 Backlog 拉動配額＋部署狀態自動分流」，停修審查 LOW 雜訊
- **證據**：[measure/facts.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/facts.md#L4-L17) 顯示 39 包中 **32 包卡在 `status: deploy`**；`BACKLOG.md` 未結 21 天從 267 漲到 **379 條**（淨增 +112，違反 11-10 驗收門檻 ≤300），其中「重要」從 74 漲到 **111 條**（新增 39、僅關 ≤2）。同期 23 包審查產出 **>1,100 條 LOW**（[measure/facts.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/facts.md#L28-L42)），吃掉 `doc-slice` 192 顆／$635（[measure/agentcost21.out](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/agentcost21.out#L5)）與大量修片時間。
- **層級**：**根因**——用**拉動式生產（Pull：下游消化完、騰出配額才准開新工）**取代無上限推式開工，把產能從磨局部微瑕轉回消滅全站高風險庫存與部署閉環。
- **一項刪除**：**刪除第 6/7 階段對所有審查路 LOW 條目的收斂裁決與單獨派片修復**（比照 [process/SKILL.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/process/SKILL.md#L83) 走查低項規則：LOW 只留報告備查，僅在同檔修中以上問題時順手改）。
- **對品質的影響**：直接提升線上真實品質——每開 2 個新功能強制從 `BACKLOG.md ## 重要` 拉 1 條關閉（優先拉共用機械閘條目），且 `board.py` 依 git `master` 包含關係自動把 `deploy` 拆為「未上線（上限 ≤5 包）」與「已上線・待跑驗收查詢」，不再漏跑部署後驗收。風險：少數真 bug 被低標為 LOW——既有合成規則「多路同報取最高嚴重度、拿不準升 MEDIUM」（[process/assets/synth-brief.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/process/assets/synth-brief.md#L23-L27)）已擋住大半，另追蹤上線 bug 有無曾被歸為 LOW 者。
- **驗收**：到期日 **2026-12-23**。跑 `board.py` 與檢查 `BACKLOG.md`：① `重要` 未結數從 111 降至 **≤95**（基線：21 天淨增 +37）；② `status: deploy` 總數從 32 降至 **≤8**（其中「未上線」≤5）；③ 上線後回報的行為 bug 源自本階段未修 LOW 者 **0 件**。

---

### 提案 2：用四支全站常駐「機械閘」取代反覆失效的說明檔文字與手填規則對照表
- **證據**：[leaks/leaks-rows.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/leaks/leaks-rows.md#L1-L171) 139 列中 **106 列（76.3%）** 在 PLAN 漏攔（基線 77% 未降），且約 **53 列（38%）** 在 `.claude/rules/` 或 `CLAUDE.md` 早已寫過文字規則仍反覆再現：焦點連按／選字 Enter／播報區 **16 列**（最高第 6–7 次再現，如 L32、L47、L103、L113、L163）、非同步換面＋同步 `of()` 假綠 **18 列**（如 L2、L44、L49）、供應商非 HTTP 錯／扣費終局／逾時鏈 **14 列**（如 L81、L87、L92、L151）、跨目錄未載入 **10 列**（如 L63、L145）；同時說明檔載入 21 天仍耗 **$238**（[measure/claudemdcost21.out](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/claudemdcost21.out#L1)）。
- **層級**：**根因**——文字規則靠 AI 記憶與路徑匹配必有漏網，換成進 `gate.py` 會直接變紅的編譯／靜態／執行期契約。
- **一項刪除**：**刪除 [process/phases/4-plan.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/process/phases/4-plan.md#L25) 第 11 條手填 `plan-appendix/rules.md` 逐節打勾儀式**，並在四支機械閘落地時**同步刪除 `.claude/rules/` 與 `CLAUDE.md` 內對應的重複提醒段落**。
- **對品質的影響**：把四大高頻再現缺陷（① 模板裸 `(keydown.enter)`／漏 `appMediaPreferWebp`／`@if` 包播報區／裸 `history.back()` 靜態紅燈＋白名單只降不升水位鎖；② `focusProbe` 自動補發 `repeat Enter` 驗零扣費零清空；③ 前端 host/store spec 禁裸同步 `of()`＋共用 fixture 對真 DB CHECK 測試；④ Go 組裝根掃描全 Provider 與年齡閘跑統一錯誤／扣費／逾時契約表測）從第 6/7 階段前移到第 5 階段寫碼當下攔截。風險：靜態閘初期誤報合法例外——以「具名白名單＋計數上限鎖」處理，不關閘。
- **驗收**：到期日 **2027-01-05**（接下來 8 個完整包）。讀 `REVIEW.md ## 流出分析` 與跑 `claudemdcost.py --days 21`：① 四大家族的「同類再現」流出合計 **≤2 列**（基線：每 8 包平均 ~13 列）；② 按需說明檔 21 天載入花費較 $238 降 **≥25%（≤$178）**。

---

### 提案 3：重構兩大耗時王——`ui-lane-reviewer` 首走拆「無圖跑套件 → 有圖審視覺」，`tdd-guide` 改「預摘程式碼＋同層併片」
- **證據**：這兩種 agent 佔 subagent 總花費 **38.1%（$3,024／$7,933）** 與總牆鐘 **44%（10,356／23,597 分鐘）**（[measure/agentcost21.out](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/agentcost21.out#L2-L3,L11)、[measure/wallclock21.out](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/wallclock21.out#L3-L4,L11)）。其中 `ui-lane-reviewer`（非 wf 70 顆）中位 **26.9 分、p90 70.2 分、平均 152 回合**，`tool%` 僅 **12%**（光 `Edit` 修腳本就花 84.1 分、`dupRd` 重複讀檔 **37%**，[measure/wallclock21.out](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/wallclock21.out#L38)、[measure/turns21.out](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/turns21.out#L5)）；`tdd-guide` 313 顆起始 19k 膨脹 14.5 倍至末回合 **275k**、`1-call%` **77%**、`dupRd` **21%**。
- **層級**：**根因**——切斷「帶圖除錯百回合」與「前段盲搜塞爆上下文、後段每回合重付費」的結構性複利浪費。
- **一項刪除**：**刪除第 6 階段重複派發的 `ui-lane-reviewer`**（只要第 5 階段末已走過真瀏覽器且未再改前端非測試碼即停派；[measure/facts.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/facts.md#L37) 顯示第 6 階段 `ui` 17 包花 $157 僅 4 條獨家、其中 15 包為 0，程式碼級無障礙已由 `a11y` $4.0／獨家覆蓋）。
- **對品質的影響**：① 首走先由寫前端片的 `tdd-guide`（或無圖 `quick-task`）產出 `kit/step-*.js` 並跑出 `summary.json` 與截圖，再交給 `ui-lane-reviewer`（維持 `opus-5.5 xhigh`）第一回合批次看圖審對比／裁切、專心跑 3 個「SPEC 沒寫的破壞性情境」，注意力不被 120 回合腳本除錯稀釋；② `mkbrief.py` 依 `matrix.md` 機械內聯目標函式與 1 支參考 spec 骨架，並把同層同模組修片併成單顆 `tdd-guide`，減少跨片接縫漏網。風險：預摘行號漏掉外圍輔助函式——全文路徑仍列「需要時再讀」，以第 6 階段 `tests` 路確認數監控。
- **驗收**：到期日 **2026-12-23**。跑 `wallclock.py --days 21`、`turns.py --days 21`：① `ui-lane-reviewer` 單趟牆鐘中位從 26.9 分降至 **≤14 分**、p90 從 70.2 分降至 **≤28 分**、平均回合 ≤55、`dupRd` ≤15%；② `tdd-guide` 平均回合從 63 降至 **≤45**、末回合 context 從 275k 降至 **≤195k**；③ 走查報告「這輪新驗」維持 ≥3 情境，線上 UI／版面逃逸 0 新增。

---

### 提案 4：重整第 6 階段審查陣容——保留 6 高產路、合併關注面、把公版語言 Reviewer 改寫為專案陷阱獵人
- **證據**：[measure/facts.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/facts.md#L26-L42) 與 [measure/laneyield-full.out](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/laneyield-full.out#L1-L413) 顯示，前 6 路（`tests` 58、`comment` 24、`a11y` 16、`codex` 15、`silent` 12、`security` 8）貢獻 **81.6%（133/163）** 獨家已確認中以上發現（Claude 均價 **$5.9／獨家**）；反觀 `impact`（17 包 $164／2 獨家＝$82.1）、`go`（18 包 $72／1 獨家＝$71.9）、`grok`（18 包中 **17 包零獨家**）、`agy` 前端碎分片（獨家確認全 0）產出極低。根因在 [agents/go-reviewer.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/agents/go-reviewer.md#L68-L75)、[agents/database-reviewer.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/agents/database-reviewer.md#L50-L55)、[agents/typescript-reviewer.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/agents/typescript-reviewer.md#L34-L85) 沿用外部公版範本，花 33%–48% 牆鐘重跑 `gate.py` 已跑過的 `vet`/`lint`/`psql`（[measure/wallclock21.out](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/wallclock21.out#L15-L21)），並檢查不存在的 Supabase RLS 與 React 語法。
- **層級**：**根因**（修正語言 reviewer 檢查清單與技術棧錯配）＋**緩解**（裁併重疊路數減少等待與合成負擔）。
- **一項刪除**：① **刪除第 4/6 階段常駐 `grok` 外審、獨立 `impact` 路與 `agy-split` 碎分片**（`spec`＋`impact` 併為 1 路「規格與跨層接縫」；`timing` 改為碰串流／佇列／斷路器才開）；② **刪除 `agents/` 下 5 份 21 天零呼叫的公版檔**（`architect`、`code-reviewer`、`fastapi-reviewer`、`performance-optimizer`、`doc-updater`，共 1,032 行；[measure/agentcost21.out](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/agentcost21.out#L1-L35)）及 `1-research.md` 開工重讀定義步驟。
- **對品質的影響**：6 條主力高產路 100% 保留；而改寫後的 `go`/`db`/`ts` 拔掉重複 lint 指令，改專抓本專案高頻漏網項（Go：共用 ctx 耗盡、扣費前 1MiB 請求配置成本、River 雙鏈；DB：多筆 `FOR KEY SHARE` 對刪除死鎖、`SET NULL` 雙義、未提交交易 FK 等鎖，且無 SQL 改動不派；TS：Angular Signal `effect` 同 task 讀取、換房 async 續行），有效命中率只升不降。風險：少掉 `grok` 與獨立 `impact`——由必開無邊界外審 `codex` 與任務書機械附上的 `graphify affected` 清單承接，若收斂後發現跨層呼叫點逃逸 ≥1 條即回補。
- **驗收**：到期日 **2027-01-05**（接下來 6 個完整包）。跑 `laneyield.py`、`wallclock.py`：① 每包平均審查路數從 ~16 路降至 **≤9 路**，單包第 6 階段審查花費降 **≥35%**；② `go`/`db`/`ts` 的 `tool%` 從 33%–48% 降至 **≤15%**，且三路合計每 6 包獨家已確認 **≥4 條**（基線折算每 6 包 1.6 條）；③ `synth.py` 因等外審 exit 3 的次數降 ≥50%。

---

### 提案 5：合併第 2＋3 階段停站、交接預設 `/clear` 瘦身主 Session，並補齊 Fable 計價與驗收帳硬上限
- **證據**：[measure/turns21.out](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/turns21.out#L4-L40) 主 session context 中位 **227k、p90 414k**，≥200k 區間吃掉主對話 **61% 花費（$959／$1,575）**，`AskUserQuestion` 停擺 82 次／**62.2h**；[measure/ctxio21.out](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/ctxio21.out#L3-L25) 主 session 跑了 30,882 次 Bash 灌入 **58.20M 字元**（大量 `grep`/`sed`/`cat`）；[measure/taskcost21.out](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/taskcost21.out#L43) 有 **23,321 筆主對話訊息 `unpriced`**（Fable 任務主對話顯示 $0–$4，帳單嚴重失真）；[measure/facts.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/facts.md#L20-L21) `ACCEPTANCE.md` 待驗 **71 列**（21 列過期，結案「有用」0 列）。
- **層級**：**根因**——消除跨階段長對話重讀與冷快取重寫，並修復成本量測與流程驗收（PDCA）的失明。
- **一項刪除**：① **合併第 2 階段（討論）與第 3 階段（訪談），刪除第 2 階段獨立 Checkpoint 停站**（研究後一次問完方向與 ≤4 題關鍵邊界直接產 `SPEC.md`）；② **清倉 `ACCEPTANCE.md` 過期／已滿事件的 55+ 列舊帳（撤回對有 Bash agent 失靈的文字版回合規則），設待驗硬上限 ≤12 列**，並撤回第 4–7 階段維持 Fable 主對話的做法（第 4 階段 `/clear` 後固定回預設 Opus 5.5 做調度與跑閘）。
- **對品質的影響**：每個 Checkpoint 結論已寫入 `PROGRESS.md`／`SPEC.md`／`PLAN.md` 真相源，階段間預設 `/clear` 能讓主 session 永遠在 <150k 的清醒上下文做裁決，避免 400k 長對話中段遺忘；修補 `_usage.py` 加入 Fable 單價讓成本決策回到真實數字。風險：方向未定就問細部訪談題會白問——規定「有架構／方向分歧時先問 1 題方向，無分歧才同批問細節直接出 `SPEC.md`」。
- **驗收**：到期日 **2026-12-23**。跑 `turns.py --days 21`、`ctxio.py --days 21`、`taskcost.py --days 21`、`accept.py --due`：① `unpriced` 訊息數 **= 0**（基線 23,375）；② 主 session context 中位從 227k 降至 **≤150k**、≥200k 花費佔比 ≤30%、Bash 輸出字元 ≤29M；③ `ACCEPTANCE.md` 待驗列 **≤12 列**、逾期 >7 天未結 **0 列**；④ 完整路寫碼前 `AskUserQuestion` 總等待時數降 **≥30%**，第 5 階段後方向翻案 **0 次**。

---

## 三、資料裡看起來不對、或我驗證不了的

1. **主對話超過一半訊息（57.2%）未計價（`unpriced`），導致「總花費 $9,508、主對話僅佔 17%」嚴重低估**：
   - [measure/turns21.out](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/turns21.out#L4,L36) 顯示主對話共 40,796 筆訊息，但 [measure/taskcost21.out](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/taskcost21.out#L43) 標記 **`unpriced 23321`**（子代理另有 53–54 筆）。交叉比對 [measure/tasks-since-1019.txt](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/tasks-since-1019.txt#L4-L39) 與 [measure/taskcost21.out](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/taskcost21.out#L2-L39)：凡標註主對話切到 **Fable 5.2** 的大任務（如 `journey-intimate`、`journey-threshold`、`vibe-entry-revamp`、`soul-forge-form-ux`），`main $` 全是 **$0～$1**；而用 Opus 5.5 的任務 `main $` 都是 **$45～$90**。可見計價腳本 `_usage.py` 缺了 Fable 價目表（[process/SKILL.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/process/SKILL.md#L21,L115) 明載 Fable 單價是 Opus 5.5 的 2.5～3 倍），真實主對話成本可能高達 **$5,000+**，而非表上的 $1,575。
2. **輸出與隱藏思考（Thinking）Token 少算 5–10 倍，`xhigh` 與 `$/獨家` 口徑失真**：
   - [process/references/lanes.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/process/references/lanes.md#L65) 明載：「transcript 多數訊息只記串流開頭的 `output_tokens`（少算 5–10 倍、thinking 又遮蔽），腳本的 output 金額不可信」。這代表所有 `xhigh` agent 的真實帳單顯著高於 `agentcost21.out` 帳面數字；同時外審三家（`codex`、`grok`、`agy`）在表上計為 `—`（曾因 `gpt-6.2-astra` 用量太兇撤回，卻無金額與牆鐘紀錄可對比）。
3. **檔案間的四處具體數字矛盾**：
   - **`ACCEPTANCE.md` 結案列數**：[measure/facts.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/facts.md#L21) 寫「『結案』14 列」，但 [process/ACCEPTANCE.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/process/ACCEPTANCE.md#L84-L97) `## 結案` 表格實際只有 **11 列**（且第 88 行「維持 high」不在 `facts.md` 的分類詞中，疑似拆算子判準或漏貼舊列）；「待驗」實際為 **71 列**。
   - **流出分析任務數**：[00-BRIEF.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/00-BRIEF.md#L13) 寫「31 個任務共 139 列」，但 [leaks/leaks-rows.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/leaks/leaks-rows.md#L57-L60) 把同一個任務 `life-thread` 分成 `(PROGRESS.md)` 與 `(REVIEW.md)` 兩段，實際是 **30 個不重複任務**。
   - **任務狀態計數**：[measure/facts.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/facts.md#L4) 寫「3 個做到一半、1 個等 owner」，但 [measure/tasks-since-1019.txt](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/tasks-since-1019.txt#L32-L39) 實際是 **2 個 `doing`、2 個 `owner`**（另有 32 `deploy`、3 `done`）。
   - **審查路加總漏併**：[measure/facts.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/facts.md#L42) 記 `db` 為「11 包、獨家 1、$63」，但核對 [measure/laneyield-full.out](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/laneyield-full.out#L7,L376) 發現主 session 合併路名時漏了第 7 行寫全名 `database` 的 `arc-stage-pacing`（$6.60、獨家 1），連同 `life-thread` 無得分列實為 **13 包、有計費 12 包共 $69.66、獨家已確認 2 條**（平均 $34.8／獨家）；此外彙總表漏列了 `python`（2 條獨家，$1.39）、`cost`（2 條獨家，$13.74）與 `seam`（0 條獨家，$16.37）。
4. **缺少而無法驗證的關鍵量測**：
   - **缺「第 5 階段初寫 vs 第 7 階段修片」的 `tdd-guide` 切分**：`taskcost21.out` 只有每任務總額，算不出 313 顆 `tdd-guide`（$1,967）裡有多少比例花在收斂返工（無法驗證 `ACCEPTANCE.md` 第 71 行「修復佔 tdd-guide ≤22%」）。
   - **缺「端到端交期（開工→commit→真上 prod）」與「線上真實逃逸率」**：無法區分 32 個 `deploy` 裡哪些已上線、哪些躺在庫存，也沒有上線後總 bug 數當分母。
   - **缺「第 4 階段 PLAN 審查四路」的 `laneyield` 與 `uilane_audit.py` 輸出**：無法驗證大包第 4 階段多跑四路 PLAN 審到底有無獨家攔截價值，也無法直接核驗 `ACCEPTANCE.md` 第 38–39 行 `ui-lane-reviewer` 的輪詢率（`poll%`）與前景等待率（`fgWait%`）。

---

## 四、我不同意 Owner 既有決定的地方

1. **挑戰決定 ①：2026-11-10「不固定每週拉『重要』Backlog，且本包 LOW（含文字類 LOW）全部照修」**（[process/ACCEPTANCE.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/process/ACCEPTANCE.md#L109-L110)）
   - **憑什麼數字反對**：這條決定在結果上直接違反您自己定的「**品質 > 省錢 > 速度**」與「**重要＞有感**」。21 天內團隊修了上千條審查出的本包 LOW（含大量不會影響執行行為的散文措辭，`doc-slice` 跑了 192 顆），但關乎**錢、權限、未成年、全站可用性與 HIGH 嚴重度**的 `BACKLOG.md ## 重要` 卻從 **74 條暴增 50% 到 111 條（新增 39、僅關 ≤2）**（[measure/facts.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/facts.md#L9-L17)）。把有限時間拿去擦新功能的地板，卻讓全站已確認的 111 個破窗戶空等 3 年，整體網站品質是在倒退而非前進。
   - **建議怎麼試**：試跑 6 個任務（見提案 1）——LOW 只留紀錄不單獨開修片，省下的時間強制「每 2 包新功能拉 1 條『重要』Backlog」，6 包後驗收線上 bug 與 `重要` 庫存變化。

2. **挑戰決定 ②：2026-11-10「不採『完成＝上線、看板自動判部署』（理由：等部署的大部分已上 prod）」**（[process/ACCEPTANCE.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/process/ACCEPTANCE.md#L108)）
   - **憑什麼數字反對**：39 個任務有 **32 個掛在 `status: deploy`**（[measure/tasks-since-1019.txt](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/tasks-since-1019.txt#L1-L39)）。若真如您所言大部分已上 prod，代表 **30 多包的「部署後驗收」在看板上沒有被追蹤完畢**——而 [leaks/leaks-rows.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/leaks/leaks-rows.md#L36,L71-L72,L85) 證明 `feed-chat-button`、`pm-bug-1125`、`q4-trailing-residue` 都是單元測試全綠、只有真上測試機／prod 才現形的缺陷。讓「真未部署」跟「已部署未消帳」混成 32 包同一狀態，看板就失去了預警功能。
   - **建議怎麼試**：不必改人工部署權限，只讓 `board.py` 自動比對 `origin/master` 分成「未上線」與「已上線・待驗收」兩欄，每週花 5 分鐘批次跑完「已上線・待驗收」的確認查詢並歸入 `done`。

3. **挑戰決定 ③：2026-10-17「不採小包停派 `go-reviewer`」與 2026-11-04「`grok` 保留」**（[process/ACCEPTANCE.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/process/ACCEPTANCE.md#L102,L104)）
   - **憑什麼數字反對**：當時樣本不足，如今 23 個完整包數據已出爐（[measure/facts.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/facts.md#L40-L41)、[measure/laneyield-full.out](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/laneyield-full.out#L1-L413)）：`grok` 跑 18 包有 **17 包零獨家**（還常拖慢收件 30–40 分鐘）；公版 `go-reviewer` 跑 18 包花 $72、48% 時間重跑 lint，也有 **17 包零獨家（$71.9／條，比 `tests` 貴 11 倍）**。這符合 [process/SKILL.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/process/SKILL.md#L104) 您自己定的「省錢先動不碰品質的槓桿：依 laneyield 砍零獨家已確認的路」。
   - **建議怎麼試**：試 6 個任務停派第 4/6 階段常駐 `grok`（保留高產無邊界外審 `codex`），小包無並行／大請求風險停派 `go-reviewer`、大包改用重寫後的專案陷阱版（提案 4），6 包後對照流出分析檢驗是否漏網。

4. **挑戰決定 ④：2026-10-19「不採主對話過 200k 預設 `/clear`」＆ 2026-11-04／11-10「不採流程待驗上限與機械閘落地刪文字」**（[process/ACCEPTANCE.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/process/ACCEPTANCE.md#L92,L103-L104,L108)）
   - **憑什麼數字反對**：拒絕 `/clear` 後，主對話中位仍卡在 **227k（p90 414k）**，≥200k 區間吃掉 **61% 帳面主對話費**與單筆最高 $3.20 的冷快取重寫（[measure/turns21.out](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/carbon/measure/turns21.out#L38,L70)）；拒絕待驗上限與刪文字後，待驗帳膨脹到 **71 列（結案有用＝0）**，說明檔也漲破 1.37MB 且 38% 流出仍是「寫了沒套用」。
   - **建議怎麼試**：不強制任務中途盲目 `/clear`，改為**只在階段 Checkpoint 已寫完 `PROGRESS.md` 真相源時預設 `/clear` 接下一階段**；並對 `ACCEPTANCE.md` 試行 **12 列硬上限（進一退一）**，每落地一支機械閘同步刪掉對應說明檔散文。
