# DeepWeave

<!-- 維護者註：區塊級 HTML 註解在注入 context 前會被剝掉（不耗 token），用 Read 打開本檔時仍看得到——只給「改本檔的人」看的規則放這裡。
根層收錄判準：條目同時 (a) 會套用到還沒寫的程式碼、且 (b) 沒有 `.claude/rules/skill-triggers.md` 或呼叫點 anchor 註解涵蓋，才留在根層。機制細節一律在指到的文件裡；根層只留觸發詞、不可逆的禁令、指標。根層每回合載入，新增前先問「刪掉這行，Claude 會不會犯錯？」。
-->

## Iron Laws（偏離前先與 owner 確認）

### Credits 系統 v1.4（最高優先）
- 三幣種：`daily_point`（聊天）、`permanent_point`（購買/轉換）、`diamond`（圖片/影片生成）
- 所有 credits 變動**只能** `INSERT INTO point_transactions`（trigger `fn_point_tx_update_balance` 處理 balance）；**嚴禁**直接 `UPDATE user_currency_balances` 或任何 balance 欄位（`trg_user_balance_guard` 阻擋）
- generation 開始前扣：點數定價走 `ConsumeCredits`（mixed: daily→permanent；如聊天、建角），鑽石定價走 `ConsumeDiamonds`（如圖片/影片）；regenerate 照扣（`is_regenerate = TRUE`）
- 失敗退款走 `failed_generation_refunds` + `failed_generation_refund_items` + `RefundCreditsWorker`；每日重設走 `DailyResetSweepWorker`（hourly sweeper, timezone in data）
- **註冊獎勵 v1.5（campaigns-driven）**：同時至多一個 active campaign；無 active 時**禁** fallback hardcoded amounts。`postRegistrationHook.GrantSignupBonus`（`cmd/server/routes.go`）**不是 best-effort**：手機註冊／綁手機路徑在 user 列 commit 後呼叫、任何錯映 500；email `Register` 不發。細節見 `backend-golang/internal/credit/CLAUDE.md` §註冊獎勵

### NSFW 不可變
- `is_nsfw` 建立後**不可變更**（API 回 400；已生成媒體與 content rating 綁定）。DB 層 `trg_characters_is_nsfw_immutable` 擋繞過 API 的直接 UPDATE（pin `character/nsfw_immutable_trigger_integration_test.go`）。

### 資料庫 Migration
- Migration 檔案**必須**透過 `just migrate-create <name>` 建立（goose 產生時間戳版本號與 Up/Down 骨架），嚴禁手動建檔
- 編輯 `db/migrations/*.sql` 或 `db/queries/*.sql` 後**必須**跑 `just sqlc`

## 註解（硬規：只寫 WHY）

- 只寫程式碼推導不出來的：決策與理由（看到勿改回）、不變式與禁令（改了壞哪裡）、跨檔耦合（改一處對齊哪幾處）。行為描述交給命名與測試——測試名就是文件，漂移會紅。
- 固定前綴（`//`／`#`／`*` 之後）：`WHY:` 決策與理由；`INVARIANT:` 不變式／禁令／跨處對齊。被 `CLAUDE.md` 指到的加 slug（`WHY[river-no-periodic-interval]:`、`INVARIANT[identity-portrait-clothed]:`）——文件寫 slug 不寫檔名行號，`grep -rn '\[slug\]'` 零列＝指標斷了。
- 審查只核對帶前綴的行與程式碼是否矛盾（矛盾即 bug，判定哪邊錯見 `.claude/rules/evidence-and-root-cause.md`）；其他註解不核對、不維護、不開清理專案。改到的函式順手刪 WHAT 註解、給 WHY 補前綴。

## Operational Traps (反覆出現的失敗模式)

### 環境（第一個指令就會踩）

- **Angular build/test cwd**: `npx ng test` / `npx ng build` **必須**從 `angular-workspace/` 執行，從 repo root 報 `could not determine executable`
- **Bash cwd 會持續 + 同名檔跨層 = git pathspec 靜默解析錯**: cwd 停在子目錄時 `git diff -- CLAUDE.md` 解析到子目錄那份（diff 空輸出 ≠ 無改動）；確認工作樹用不帶 pathspec 的 `git status --porcelain`，`grep`／`Read` 相對路徑同理。
- **Go 走 `GOTOOLCHAIN=auto`**: 測試／建置 recipe 包了 `env -u GOROOT`，但 `dev-gateway`／`export-marketing-sheet`／`dialogue-length-report`／`classify-characters` 是裸 `go run`（炸 toolchain 非 code 問題）；手打 `go test`／`go run` 自己補 `env -u GOROOT`。
- **repo 無 CI，「CI gate」一律是手動閘**: 改 tx／isolation／sqlc 命名後跑 `bash scripts/audit-pgx-tx-patterns.sh`；HEAD 本有既存 finding、`exit 1` 是常態，判準是「不新增 finding」。
- **任務記錄不放 repo root**（通用檔名會被當暫存物清除），放 `.claude/PRPs/plans/<feature-name>/`。耐久結論搬進最近的子目錄 `CLAUDE.md` 或對應規則檔，寫成「規則＋一句理由＋落點」，不帶任務代號、日期與實驗經過；同主題改寫既有段落、不往後追加。

### 形狀規則（會套用到還沒寫的程式碼）

- **WS 推播是加速層，不是可靠層**: Redis Pub/Sub 無 replay；重整後必須正確的媒體狀態要三層復原（REST 補齊 → 非終態輪詢 → 終態不可覆寫 merge）＋ handler 的 `conversation_id === loadedConversationId()` guard（有例外；新事件先對照 `features/chat-workspace/CLAUDE.md` §conversation guard 的例外清單）。`chat_video_*` 前端收不到（polling-primary），接 WS 不是補個 case。anchor `INVARIANT[ws-accelerator-not-reliable]`
- **Retry dedupe over LLM output is unsafe**: retry／idempotent guard 禁比對 LLM 生成內容（assistant message、extraction、persona output、suggestion），改比對「使用者輸入＋時間窗＋dialogue shape」；`time.Since(remote_clock_field)` 必加 `age >= 0` fail-closed（時鐘偏差 → silent data loss），偏快方向（年齡虛增、提早逾時）也要有答案。參考：`internal/worker/reflection_pressure.go`、`milestones.go`、`arc_stage.go`。
- **Personalization-attribute fail-closed-to-neutral**: categorical 屬性（gender、age_range、ethnicity、sexual_orientation、scene actor、camera perspective…）→ prompt text 的 helper 遇 unknown／empty／大小寫／dash 變體／中文 token／parse error **必須** fail-closed，**禁** silent binary fallback。形狀：正規化 → 嚴格 whitelist switch → default arm 選**風險最低**而非最常見。範本 `internal/cocreation/pronouns.go::pronounConstraintForGender`（被多檔引為形狀，勿刪）；現役見 `.claude/rules/worker/chat-image.md`。
- **Internal-service 5xx ↔ Go retry 白名單**: `aiclient.IsRetryable` 只重試 429/502/503/504＋網路錯 → **transient 一律映 503**（500＝silent loss）；**確定性**拒絕**禁映 503**，Go 需另走分支（取消＋獨立指標）時才映不可重試 4xx＋頂層 `code`。新增 internal endpoint 或改錯誤映射前先對照 Go caller 的 retry/swallow 分支；見 `ai-service/CLAUDE.md` §Transient upstream failures → 503 與 §Deterministic upstream refusal → 422
- **記憶三條不變式各自跨層，改一處三處對齊**：(a) 讀閘≠存閘，面板文案綁**存**閘（說錯是誠實性紅線）；(b) `memory_add` 是獨立佇列，growthhealth 三處同進同出；(c) 白名單全 fail-closed，`memory_kind` Go／ai-service 兩份、主動提起 kind 三份，只改一側＝零列靜默。符號與細節：`.claude/rules/worker/memory-gates.md`、`proactive-recall.md`、`ai-service/CLAUDE.md`、`backend-golang/internal/{conversation,companion}/CLAUDE.md`。

不在根層的規則（各自文件是真相源）：
- **River periodic jobs 禁 `PeriodicInterval`** → `worker/CLAUDE.md` §Maintenance Workers ＋ `WHY[river-no-periodic-interval]`
- **enum flat-map 共用 canonical key** → `internal/cocreation/CLAUDE.md` §Enum labels ＋ `INVARIANT[enum-label-canonical-key]`

## Architecture

```
Angular 22 (frontend + admin)  →  Go Gateway (Chi, :7500)  →  LLM／媒體 APIs (DashScope / BytePlus / xAI / carrothub / qwen)
                                        ↕                  └──→  Python AI Service (FastAPI, :8000)
                                  PostgreSQL 18 + pgvector + River ↕ Mem0
                                  Redis
```

Tech stack 固定不可更改：
- **Frontend** (`angular-workspace/`): Angular 22 Zoneless + Signals + standalone（禁 NgModule）+ Tailwind v4
- **Gateway** (`backend-golang/`): Go net/http + chi（禁 Fiber/Gin/Echo）+ River
- **AI Service** (`ai-service/`): Python FastAPI + Mem0 (pgvector)
- **DB／Cache**: PostgreSQL 18+（嚴格 3NF）；Redis 放快取與 Pub/Sub，不當 source of truth（PostgreSQL 才是）

## Quick Reference

`just --list` 列出全部 recipe；`just setup` 檢查前置、建 `.env`（變數說明在 `.env.example`）、裝工具、起 infra、跑 migration；前端依賴另跑 `cd angular-workspace && pnpm install`。

- 測試與 lint：`just test-gateway`、`just test-integration-pkg <pkg>`（需 Docker）、`just test-frontend`、`just test-ai`、`just lint-gateway`
- 單一測試：`cd backend-golang && env -u GOROOT go test -run TestName ./internal/<pkg>/...`；`cd angular-workspace && npx ng test frontend --watch=false --include <spec path>`；`cd ai-service && uv run pytest <test path>`

justfile 註解沒寫的：
- `just seed-dev` — demo logins + funded dev accounts，手動驗證前置
- `just up-infra` — 只有 PG＋Redis（dev-* 前置）
- `just dev-gateway` — port 由 `GATEWAY_PORT` 決定（預設 7500）；8080 是 code-level fallback

## Subdirectory Docs

子目錄 `CLAUDE.md` 在 Read／Write／Edit 該目錄檔案時自動載入；`.claude/rules/{worker,gateway,frontend}/*.md` 碰到 `paths:` 內的檔案時載入（`backend-golang/`、`internal/worker/`、`angular-workspace/` 三份母檔開頭有索引）。規劃跨模組功能前先讀相關的那幾份（`backend-golang/internal/<域>/`、`db/`、`ai-service/`、`angular-workspace/` 的 `features/`／`shared/` 之下；主題落點用 graphify 找）。

還沒讀到那份就要知道的三條：`internal/companion` 純前端、勿後端化；`internal/voice` 勿加 tier 閘；`internal/journey` 的契約是 `docs/api-contracts/journey-contract.md`。

`INVARIANT`：規則檔 `paths:` glob 寫 repo 根相對的錨定形式、不加 `**/` 前綴（`tmp/` 下的手動 worktree 由自己那份 `.claude/rules/` 匹配，加了會被主 checkout 那份再載一次）。

## graphify

統一知識圖在 `./graphify-out/`；god nodes 與 communities 在 `graphify-out/GRAPH_REPORT.md`。安裝、範圍與已知陷阱 → `docs/graphify.md`，安裝壞掉或範圍存疑才讀。

- `graphify query "<行為關鍵詞>" --context call --budget 1500`（不帶 `--context` 會被 hook 擋）／`path "<A>" "<B>"`／`explain` 從 repo 根跑（讀 CWD 的 `graphify-out/graph.json`）；用於架構／跨模組問題、加模組前找既有等價物，單一已知檔或符號直接讀。⚠ 在 `.claude/worktrees/*` 裡圖描述的是複製當下的來源分支：新符號查不到、行號會漂移。
  - **「X 在哪裡發生／由誰決定」且答案可能不只一處 → 先 graphify 再 grep**（graph 管召回、grep 管精確；只 grep 會漏掉換了用詞的 provider 分支／fallback／後處理）。找 caller 用 `graphify affected "<Func()>" --relation calls`；worktree 內加 `--graph <主 checkout>/graphify-out/graph.json`。code-explorer／planner／architect 沒有 Bash：主 session 先跑、把 `Start:` 與 caller 清單貼進 prompt。
- `/plan` 前先用同一配方查 feature 主題；規則的 WHY 多在節點的 `rationale` 屬性。
- 重構或刪除前先用同一配方查目標模組——god-nodes 表內或 >3 個 dependents 的節點，未經明確確認不得移除。
- post-commit hook 只刷新 AST 層。改了 **docs、templates、`.sql`、`openapi.yaml`** 後告訴 owner 圖已過期、由 owner 決定是否 `/graphify . --update`（最貴的一步，勿自行啟動）。
