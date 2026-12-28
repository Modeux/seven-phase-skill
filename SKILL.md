---
name: seven-phase
description: owner 的七階段開發工作流（research → 討論 → interview → plan → TDD 實作 → 多方審查 → 收斂），含每階段做法、審查／驗證路數分級、checkpoint 協定、commit 規則與可重用腳本。Use this whenever the owner wants a feature or fix taken through the seven-phase workflow (七階段、七階段工作流、走完整流程), reports a behavior bug to fix or asks for an urgent prod fix (修 bug、緊急修正、止血), pastes the workflow text, says 「繼續」／「下一階段」 at a checkpoint, asks to review／converge／commit a task that has a task directory under `.claude/PRPs/plans/`, or when resuming such a task after a /compact or a new session — compaction drops details like model names and lane rules, so reload it rather than working from the summary. Also use it when the owner says 「檢討」 (cross-task retro over quality／cost／speed, `phases/retro.md`) or when a process change needs an acceptance row in `ACCEPTANCE.md`.
---

# 七階段工作流

owner 是產品負責人不是工程師。這套流程把方向控制權與 token 用量留在 owner 手上：在 owner 要做決定的地方停下來回報、等「繼續」（第 2、3、4、5、7 階段結束，以及第 7 階段收斂驗證交件後；第 1、6 階段回報後接著做，見「Checkpoint 協定」第 7 條）；需求簡單的走精簡路，只在交付時停（見「分流」）。流程規則以本 skill 為準；記憶只放 owner 偏好與進行中任務的狀態。規則看起來多餘時，到 `references/history.md` 用日期或關鍵字 grep 那一列，看它在防什麼（那是一張 96KB 的表，不要整份讀）。

## 硬禁令（compact 之後接回來的只有開頭這一段，所以放最前面）
- **compact 之後先重新載入本 skill，再讀 PROGRESS**，不要靠摘要做事（接回來的只有開頭這一段，摘要會掉模型名與路數）。
- **禁 git commit／push**，直到 owner 明說（owner 要在進歷史之前看過整包結果）。commit 形狀＝兩個：`feat(x): ...`（程式碼＋CLAUDE.md／`.claude/rules/`＋契約）與 `docs(prps): <slug> 七階段記錄`（任務目錄；拉動任務加「（拉動：關 N 條重要）」，見「排序與拉動」）。工作樹常有別人／別任務的已暫存改動：**一律 `git commit --only -F <msg> -- <明確路徑>`**（新檔先 `git add` 那幾個路徑），絕不用裸 `git commit` 或 `git add -A`。push 前 `git fetch` 並確認 ahead-only。
- **prod**：**任何 prod 查詢（DB、Langfuse 等量測 API）都先用 AskUserQuestion 問 owner**，附確切查詢、它要回答什麼、答案會怎麼改變決定；只看聚合數字也一樣要問（owner 09-28 定）。核准後由主 session 跑，subagent 一律禁打。DB 只下 SELECT；Langfuse 額度與 prod 警報輪詢器共用。不讀使用者對話內容、不印任何金鑰。
- **不開 fast mode**（owner 11-06：「我會破產」）：單價 2 倍、走 usage credits；要快從少回合與工具下手。
- **subagent 一律 opus-5.6，effort 只能由 agent frontmatter 決定**（`~/.claude/agents/*.md` 的 `model:`／`effort:`；prompt 寫 effort 是安慰劑；Agent 工具的 `model` 參數勿傳）。分級名單在「模型與 agent」。
  - **唯一例外：graphify 語意抽取**派 quick-task 時傳 `model: "sonnet"`（現在是 Sonnet 5.6 high；配方是在 5.5 上量的），或改走 agy `gemini-4-hydrogen --effort high` 細切；不用 Haiku。配方與量測在 repo `docs/graphify.md`。
- **graphify 只准查詢**，改完 docs／sql／openapi 只提醒圖過期，沒 owner 指示不跑 `--update`。
- **交付前跑 `scripts/cleanup.py --slug <slug> --apply`，`left=0` 才回報**（程序、走查 DB、樹、測試容器、go 暫存夾；`phases/7-converge.md` §5）。

## 開工第一步
1. **問模型**：新任務開工前用 AskUserQuestion 問 owner 要不要 `/model` 切到 fable（或當時更強的模型）當主 session，**問句附成本與判準**：fable-5.2 輸入／輸出單價是 opus-5.6 的 2 倍（$8／$40 對 $4／$20），主 session 的輸出大半是思考，換模型會直接放大這筆；官方說 fable 適合目標模糊、找根因、架構決策、長時間自主工作，範圍明確的實作與收斂用 opus-5.6。推薦項依任務類型給。owner 選維持就用當前模型（預設 opus-5.6），**中途不切換**（換模型的下一回合整段重讀、沒有快取）。續接既有任務不必再問。
   - 同一則 AskUserQuestion 第二題問**分流**（精簡路／完整七階段，推薦項第一＋一句理由，判準見「分流」）。回報的行為 bug 這題改到診斷完才問；符合止血條件時連模型也不問、沿用當前模型（`phases/bug.md`）。
2. 找現況：`.claude/PRPs/plans/<slug>/PROGRESS.md` 存在就讀它開頭的分流、階段表與「下一步」，從那裡接。看板印了「拉動」或「先驗收」就先照「全程規則」的「排序與拉動」，再開新任務。不知道是哪個任務、或 owner 問「進度」：看 SessionStart 注入的進度看板，沒有就跑 `scripts/board.py`。
3. 讀當前階段的檔案：`phases/<n>-*.md`；精簡路讀 `phases/lean.md`；回報的行為 bug 讀 `phases/bug.md`（只讀當前這一份，別一次全讀）。

| 階段 | 檔案 | 產出 |
|---|---|---|
| 1 Research | `phases/1-research.md` | RESEARCH.md（現況摘要＋挑戰結論） |
| 2 討論 | `phases/2-discuss.md` | SPEC.md 首段「方向決議」 |
| 3 Interview | `phases/3-interview.md` | SPEC.md 完整規格 |
| 4 Plan | `phases/4-plan.md` | PLAN.md（大包含 PLAN 審查地圖；owner 核准前禁寫實作碼） |
| 5 TDD 實作 | `phases/5-implement.md` | 程式碼＋PROGRESS 切片紀錄 |
| 6 多方審查 | `phases/6-review.md` | REVIEW.md 去重地圖 |
| 7 收斂 | `phases/7-converge.md` | 裁決表、修復、全閘、總結 |
| 精簡路 | `phases/lean.md` | 一份 PROGRESS.md（計畫、審查地圖、結果） |
| Bug 入口（診斷後接精簡路或完整路；含止血軌） | `phases/bug.md` | PROGRESS.md `## 診斷`／`## 止血` |
| 跨任務檢討（owner 說「檢討」） | `phases/retro.md` | `retros/<日期>.md`、`ACCEPTANCE.md` 結案與新列 |

參考檔**用得到時才讀**，開工時不要全讀（評測時多讀兩份參考檔，除了多花 token 沒有好處）：`references/lanes.md`（第 4 階段定路數、第 6／7 階段派工時）、`references/external-review.md`（第 6 階段派外審、大包第 4 階段 PLAN 審查時）、`references/history.md`（想推翻或放寬某條規則時，grep 那一列）、`references/project-deepweave.md`（在 deepweave repo 要跑測試、閘或碰 prod 時）、`references/scripts.md`（要用某支腳本、或想確認有沒有現成的時）。
範本：`assets/`（審查任務書、PLAN 審查任務書、合成任務書、收斂驗證任務書、修復任務包、checkpoint 回報、走一趟套件）。腳本：`scripts/`（名稱索引見最後的「腳本」一節）。

## 分流：精簡路或完整七階段
開工判一次（回報的行為 bug 診斷完才判，見 `phases/bug.md`），寫進 PROGRESS.md 開頭。**審查不分流**：兩條路都照「依規模分級」派該派的 reviewer，含外審（owner 10-05、10-06：「唯獨 review 不能省」）。止血 commit 前跑 2 路，完整審查併進後續的修復任務（owner 11-05）。
- **精簡路**——三條都成立才走：
  1. **需求明確**：修法已定或只有一種合理做法，不需要 owner 做設計／文案取捨（backlog 寫好修法的條目、根因已定位的 bug、補測試、一行級 UI 修正）。
  2. **不碰重要面**：credits、權限、18+／未成年、跨層不變式、prod 資料、全站可用性（斷路器、retry、逾時預算）。
  3. **小**：正式碼約 300 行內。
- **完整七階段**：其餘一律。重要功能、要 owner 定方向的使用者有感功能，正是討論與訪談存在的理由——把方向錯誤提前到寫程式之前。
- 拿不準走完整。精簡路途中撞到上面任一條 → 依 `phases/lean.md`「升級」停下改走完整。

## Checkpoint 協定（完整路，硬規則；第 1、6 階段不停，見第 7 條；精簡路只在交付時停，見 `phases/lean.md`）
owner 吃過「一路衝到底、末端才發現前提錯」的虧，也要自己決定何時 compact——所以 owner 要做決定的地方都停。
1. 結論與下一步寫進 PROGRESS.md（階段表那一列＋「## 下一步」＋「## 第 N 階段紀錄」五行：做了什麼／關鍵裁決／紅→綠或證據／閘結果／殘留），**同時改檔頭 frontmatter**：`status`（`owner` 等 owner 拍板／說繼續／commit／push、`doing` 做到一半被打斷、`blocked` 等外部、`deploy` 已 commit 剩部署驗收、`done`）＋`next`（一句話：下一步是什麼、誰要動）；任務住在 worktree 加 `worktree: <名稱>`，多包任務或階段表推不出來時加 `phase:`（如 `第三包 5/7`）。改完跑 `scripts/planview.py <slug>` 產任務頁（第 2／3／4 階段另有導讀頁；兩者的形狀見 `assets/checkpoint.md`）。精簡路在建檔與交付時各改一次；owner 說 commit 並 commit 完，改成 `status: deploy`、`commit: <feat 的短 hash>`（看板靠它判斷上線沒）、`next` 寫部署要點，**這一次手動跑 `python3 ~/.claude/skills/seven-phase/scripts/board.py`**（任務目錄可能在下一次開 session 前就被刪，ledger 要先存到部署要點）；其他 checkpoint 不手動跑，看板由 SessionStart hook 在 startup／`/clear`／`/compact` 重算。
2. **完全停止**，白話回報：做了什麼、發現什麼、為什麼這樣決定、接下來幹嘛。
3. 附一段可直接貼的 `/compact <摘要>`（位置、真相源檔、下一步、全程規則），用 `assets/checkpoint.md` 的形狀；**並明說現在能不能 `/clear`**（判準同檔第 6 條；owner 不要多個任務的 context 混在一起）。
4. **等 owner 說「繼續」**才進下一階段。不得順勢往下做，也不得在回報裡先問下一階段的問題。例外三個：第 5 階段等走一趟時先寫第 6 階段的任務書與派工單，只寫不派（`phases/5-implement.md`「等的時候先做」）；有走一趟的包，測試檢查員跟走一趟同時派（同檔「測試檢查員同時派」）；第 1、6 階段照第 7 條接著做。
5. 背景 subagent 在 checkpoint 之後才交件：併進記錄，下一則回覆一句話告知，並給更新版 `/compact`。
6. **compact 要趁暖、要早**：`/compact` 在 owner 離開**之前**貼（主對話快取 1h，`~/.claude/settings.json` 的 `promptCacheTtl`；用量超額時降為 5m；冷的 compact 會把整段歷史按未快取價重讀），主 context 到 400k 就在下一個斷點停下、主動報用量並附 `/compact`（owner 12-19 定；停下來會傷品質時可以超過，超過要說明為什麼；工作途中由 strategic-compact 的 `context_nudge.py` 提醒）。回來發現冷了（`/usage` 的 `Prompt cache (main)` 顯示 cold）而且下一階段不需要延續對話 → `/clear` 再讀 PROGRESS，不要 compact；要放棄一條路用 `/rewind`（回到已快取的前綴，比 compact 便宜）。
7. **第 1、6 階段回報後接著做，有事才停**（owner 11-10：只在 owner 要做決定的地方停）。照第 1 條寫 PROGRESS（`status: doing`）、照第 2 條發一則白話摘要並明說「接著做下一階段，要停就打字」，不附 `/compact`、不等回覆，同一段對話直接往下：
   - **第 1 階段** → 直接準備第 2 階段的簡報（含條件觸發的三取向對照），停在第 2 階段。照舊在第 1 階段結束就停的情況：挑戰結論推翻任務前提或 owner 指定的做法、有 prod 查詢等 owner 核准、預估規模大到要提 ROADMAP 拆任務。
   - **第 6 階段** → 合成與核對做完（`phases/6-review.md` §5）直接照 `phases/7-converge.md` §1 派收斂驗證與不必驗證的修復片；**checkpoint 移到驗證交件之後**（`phases/7-converge.md` §2）：一則回報放第 6 階段摘要、驗證結果與拍板題，沒有拍板題也停這一次，owner 回覆後才切剩下的修復片。照舊在第 6 階段結束就停的情況：有 CRITICAL、有發現質疑 SPEC 的方向或範圍、某一路跑不了而替補要 owner 決定（agy CLI 跑不動一律算：它不換鏡頭、要 owner 手動跑，`references/external-review.md`「材料包」agy 條）、`reviewcov.py` 沒過。
   - owner 開工時說「每站都停」，整個任務照舊每階段停：當下寫進 PROGRESS.md 開頭的分流行（`分流：完整七階段｜每站都停`），續接的 session 讀到這幾個字就照舊每階段停（`/clear` 的接續句不帶這句話，只有 PROGRESS 帶得過去）。

   為什麼：這兩站的回覆幾乎都只是貼接續句、沒有新指示，等待的那段時間機器閒著（量測在 history 11-10 停站列）。「有事才停」拿掉的是放行，不是煞車。代價 owner 已知：審查後每包約 $15–80 的驗證與修復會在 owner 回覆前派出去。

## 全程規則
commit／push、prod 查詢、fast mode、subagent 模型、graphify 的禁令與 commit 形狀在最前面的「硬禁令」，這裡不重複。
- **真相源**＝`.claude/PRPs/plans/<slug>/{RESEARCH,SPEC,PLAN,REVIEW,PROGRESS}.md`＋`plan-appendix/`（PLAN 的機器面：矩陣符號／行號、測試整表；不放 repo root，會被當暫存清掉）。耐久結論另外搬進最近的子目錄 `CLAUDE.md`——任務文件會被刪。**先過收錄門檻：Claude 讀程式碼找得到、而且會去看的，不寫**；檔案或符號清單改成一行 grep 指令，呼叫點旁已有 `WHY`／`INVARIANT` 註解的只留一行指標，已有靜態檢查或測試擋住的只留規則與一句理由。留下的是踩過的坑、看起來像可以改回去的決定、跨檔要對齊的地方。母檔開頭有「主題規則」索引的（worker、backend-golang、angular-workspace），寫進 `.claude/rules/<area>/*.md`、不寫回母檔，沒有合適主題就新建規則檔（`paths:` 寫 repo 根相對的錨定 glob、不加 `**/`）；檔名看不出主題、或邏輯不在它 `paths:` 內的，才在母檔索引加一行。寫成 pattern：規則＋一句理由＋落點（路徑／符號／slug），不帶任務代號、日期、commit、測試名清單與實驗經過；同主題就合併改寫既有段落，不往後追加。為什麼：子目錄 CLAUDE.md 讀到就整份載入、之後每回合重讀，逐次追加會一路堆大（worker 那份曾堆到 277KB）；只規定怎麼寫、沒規定什麼不該寫，三輪瘦身後都長回來。
- **主 session 讀得窄**：主 session 是整個流程裡開最久的 context，讀進的每一行到下次 compact／`/clear` 前每一回合都再付一次。讀程式碼帶行號範圍、搜尋先用 `grep -l`／`-c`／`-m` 量大小；大範圍探索派 code-explorer（先跑 graphify、prompt 帶「圖給的起點」節再派，沒帶整份 prompt 會被 hook 退回；同一波派幾顆就先一次查完再寫各顆的 prompt，配方在 `phases/1-research.md`）；agent 報告先讀 hand-back 摘要，要裁決的條目才開全文；真瀏覽器操作派 `ui-lane-reviewer`。親跑閘照舊（輸出寫檔再 grep）。
- **註解不可信**：任何階段不得用註解、CLAUDE.md、SPEC、記憶推斷程式行為；只信執行＞程式碼。註解與行為不符＝必修 issue，誤導性註解嚴重度視同邏輯 bug。新文字不得以任務代號（「包 A」「R8」「REVIEW §x」）當唯一說明；可寫 slug。
- **owner 溝通**：先講人話再附技術細節；技術縮寫首次出現附一句白話。拍板題一律 AskUserQuestion（推薦項排第一標 Recommended、選項寫「選了會發生什麼」；關鍵對比寫進問題或選項說明，要圖或對照表就先貼在同一則回覆裡再問，問題本身仍要單獨看得懂；選項只傳 label 與 description，帶 `preview` 整題會被工具退回），一次一件事。選項先寫對使用者的差別、再寫我們的成本；對使用者沒差別就明說。
- **挑戰 owner**：有證據的立場要堅持並攤開證據、被說服才改；owner 新資訊推翻結論要坦白更新。發現更好的做法要反向挑戰並附理由。
- **規模閥門**：小而明確的走精簡路（見「分流」）；明顯太大可提議 ROADMAP.md 拆子任務（owner 同意）。
  - **拆包每一刀寫明換到什麼**（ROADMAP 拆子任務、PLAN 切成可各自部署的包都適用）：只認三種——①真的會分開部署或分開回滾；②兩包之間 owner 要親手試、可能因此改方向；③不拆的話單包會超過大包門檻（「依規模分級」），或把重要面和大量一般改動混在同一份 diff。三種都沒有就合成一包、內部照樣分片。為什麼：每包都付一次固定的驗證成本（審查路數、收斂驗證員、走一趟、全閘、部署驗收），拆 N 包就付 N 次（history 10-17「一起去一趟」）。
  - 子任務表（ROADMAP）或包表（PLAN）每包加「驗證帳」欄：這包的驗收項各自要到哪一層才證明得了（單元／pin＜指定整合＜全閘＜走一趟＜探針盲評＜部署後 prod 查詢），走一趟、探針、prod 查詢各幾次。比較切法時比各包加總，不只比單包。
- **backlog 的家是 `.claude/PRPs/BACKLOG.md`，入口只收會被拉走的**（不在任何任務目錄裡）：收斂或交付時沒修的發現、後續小包、另開任務，當下分三路——
  - **重要**（錢、權限、未成年、全站可用性、資料遺失，或最終嚴重度 HIGH 以上）→ `## 重要`；
  - **使用者有感、而且寫得出修法**（`方向：` 是一個做法，不是「再查」）→ `## 有感`；
  - **其餘**（低項、寫不出修法的有感、已知限制、純技術債）→ 不進 BACKLOG，只留在任務的 REVIEW.md／PROGRESS.md（隨 `docs(prps)` commit 進歷史，`accept.py show <slug> REVIEW.md` 取回）。
  格式：每條 `- [ ] **白話標題** — 一句影響。方向：…。出處：\`路徑\` 條目 @<hash>｜狀態：未開／等外部：…／任務：<slug>（進行中）`；出處寫 commit 過的路徑，**不准指向 `tmp/`**（會被清掉）。開成任務就改狀態，做完就刪那一行。看板（`board.py`）只讀這兩組；其他 `## ` 標題底下有條目、或出處指向 `tmp/`，看板會報數。11-10 以前的「其餘」「已知限制」在 `.claude/PRPs/BACKLOG-archive.md`（看板不讀；第 7 階段查「同類以前出現過」時一起 grep）。為什麼：owner push 時會刪任務目錄，所以要有個家；但寫進去不會被做的條目只是庫存，還把重要的埋住（history 11-10 Backlog 入口列）。
- **排序與拉動**：backlog、後續小包與 ROADMAP 依「重要（錢、權限、未成年、全站可用性、資料遺失）＞使用者有感」排（owner 10-06：「優先重要功能跟使用者有感功能，其餘收斂」）。開新任務前照看板做兩件事（owner 12-02 採用）：
  - **拉動配額**：BACKLOG `## 重要` 超過 80 條時，每記錄完 2 個新功能，下一個任務關掉一簇 ≥3 條重要（同一塊程式、一包修得完）；80 條以下維持 2:1、條數不限。看板該拉時印「拉動」一行（數最近一個帶「拉動」的記錄 commit 之後記錄了幾個別的任務）；拉動任務的記錄 commit 寫 `docs(prps): <slug> 七階段記錄（拉動：關 N 條重要）`。頭四次拉動做四道整類閘（`phases/7-converge.md`「整類閘標籤」四個家族，各自精簡路小包，出場條件＝在暫存樹或 `mutate.py` 重現歷史缺陷形狀時閘會紅）。止血（`phases/bug.md`）不受配額限制、也不算新功能；owner 指定先做的新功能照做，回報寫一句「這次跳過拉動」。
  - **已上線待驗收超過 5 個，先批次驗收再開新任務**：看板把等部署驗收拆成「未上線／已上線待驗收」（依 `origin/prod-deployed`，`ops/deploy.sh` 部署成功後更新），超過 5 個時印一行；主 session 先提議一次批次驗收（`pm-acceptance`，或 owner 自己點），驗完 `board.py --verified <slug…>`。
  - 為什麼：重要 BACKLOG 21 天新增 39、關 2，32 個任務掛「等部署驗收」分不出沒上線還是忘了結；兩個新功能平均新增約 2.3 條重要，一次關 ≥3 條水位才會降（`retros/2026-12-02-tps-carbon.md` §7）。
- **修→重走的迴圈要停損**（owner 10-19；第 5／7 階段與精簡路的「修片→重走」都適用）：
  - 走查找到的「低」不開修片：照「backlog 的家」分流（低項屬「其餘」，只留任務記錄、不進 BACKLOG），或在 checkpoint 交 owner 目視；「中」以上才修。
  - 重走只量剛修的條目、沿用既有腳本（套件用 `run_kit.mjs`）；抽樣回歸只在 checkpoint 前跑一次。
  - **修片進場門檻**（「中」以上的行為 bug，第一次修就適用；註解、文件、守衛測試不適用）：派修片前，主 session 把兩樣東西寫進該片 `<片號>-brief.md`（回報的 bug 同樣要這兩樣，診斷時就做，`phases/bug.md` 依編號引用）：
    1. **會紅的指令**：已經跑過、紅在回報的**那個症狀**上（不是附近另一個失敗），附指令與紅的輸出。只有真引擎重現得出來就用真引擎：套件步驟（`run_kit.mjs --steps`）、真執行的 curl／整合測試；走一趟找到的，`ui-lane-reviewer` 交件時已附重現步驟（`assets/walk-kit.md`「repro」）。做不出來就不派修片：寫下試過什麼，向 owner 要能重現的環境或錄下的證據（HAR、log、附時間點的螢幕錄影）。
    2. **觸發表**：會影響同一塊的觸發情況（狀態×動作、在途×另一動作、0／>0、失敗、到底）逐列用同一種指令跑過，記下現在紅或綠。修法會讓原本會成功的動作改成被拒的，加一欄「被拒時畫面說什麼」（怎麼列見 `phases/4-plan.md` 同名那條）。
    agent 照 `assets/fixplan.md`「行為 bug 的回饋迴圈」做；收件時主 session 重跑那條指令與整張觸發表，PROGRESS 該片紀錄寫一行：指令、觸發表幾列、修後幾列符合預期。
    只有真瀏覽器看得到的 bug，派工訊息附走一趟環境（唯讀，規則見 `assets/fixplan.md` 環境規則「真瀏覽器」）；修片報告的「主 session 要量的點」**逐條有腳本跑過、存了輸出才算收件**，沒腳本的點＝還沒收。
  - **同一塊（同一元件或行為）修了兩輪、重走仍冒「中」以上的新 bug＝迴圈**：停開修片；把這塊歷輪的走查發現與量測、相關程式碼、觸發表組成一份證據包（與 reviewer 手上的同一份事實），交 codex／grok／agy 並行討論「做法本身對不對、該換什麼設計、哪些要真引擎測」（`run_external.py --purpose opinion`）；收件合成後用 AskUserQuestion 問 owner「採用收斂出的做法（附預估時間）／停損（記 BACKLOG）」，答之前不開下一片。
  - 為什麼：修片→重走曾經跑了十輪、每輪約 1 小時，後幾輪的新 bug 都是上一輪修法帶出來的，低項也走完整循環（history 10-19）。進場門檻借自 `mattpocock-skills:diagnosing-bugs`：第一次修就跑過整張觸發表，才擋得到修法在別的觸發情況帶出的新 bug；修片 agent 沒有 Skill 工具、載不了那份 skill，所以要點直接寫進任務包。
- **改流程就登記驗收**：改本 skill、repo 的 hook／agent 檔／settings，或 CLAUDE.md 結構，同一次就在 `ACCEPTANCE.md`「待驗」加一列（到期日、指令、判準＋基線、出處）；驗收指令不准指向 `tmp/`。看板在 SessionStart 列出到期的列；看到「驗收到期」，在下一次回報時跟 owner 提一句。為什麼：沒登記、或驗收腳本放在會被清掉的地方，規則就一直加卻不知道哪些有用（history 10-17）。
- **說明檔大小**：看板列出超過 40KB（幾乎每次都載入的幾份另有更低的上限，數字在 `scripts/board.py` 的 `DOC_HOT_CAPS`）或比上次檢討長 20% 以上（且至少多 2KB）的 CLAUDE.md／`.claude/rules/` 檔。第 7 階段搬耐久結論後跑 `scripts/board.py --docsize`，checkpoint 回報淨增減；把一份推過上限的，同一包內合併改寫或依「全程規則」拆規則檔；拆出去的那份 `paths:` 收到它實際講到的檔，不沿用原檔的 glob。`--docsize` 末段「一起載入」列出讀一個檔會掛上最多說明的幾組（上限 100KB），這包讓其中一組變重的，checkpoint 一併回報。為什麼：只靠文字規則「合併改寫、不往後追加」守不住大小，瘦身後 11 天總量就多了五成（history 10-17）；單檔上限靠拆檔就能過，同一條 glob 的兩份每次一起載、載入量沒少（history 11-30）。

## 依規模分級（2026-09-28 owner 定；優先於 history 裡的舊規則）
在 Plan 階段用 `scripts/numstat.py` 或估算標出「正式程式碼行數（不含測試與文件）＋是否碰錢／權限／跨層不變式」，第 6 階段開工前用實際 diff 再確認一次：
- **小包**（正式碼 ≤1500 行，且不碰 credits／權限／跨層不變式）：審查必開 6–8 路（碰到的每一層一個語言 reviewer，加 5 路固定必開），涉 UI、碰使用者輸入時另加條件路（a11y、UI/UX、security，不算在 6–8 內）；收斂驗證只驗「有爭議／HIGH 以上／需 owner 拍板」的條目，1 路。
- **大包或高風險包**：第 4 階段 checkpoint 前多一輪 PLAN 審查（內部 `lane-reviewer`＋codex＋grok＋agy，見 `phases/4-plan.md`「PLAN 審查」）；第 6 階段完整路數（含 grok／agy 外審）、收斂驗證依條目量分路。
- 拿不準就往完整走。路數組成見 `references/lanes.md`。
- **主 session vs subagent**：1–3 檔、內容已確定的小改（照報告改註解、改 SPEC／PLAN）主 session 直接做；彼此獨立的多片、需要大量閱讀而主 session 不必記住的、審查（要新視角）交 subagent。主 session context 已很長時偏向 subagent（每一步都重送整段對話）。

## 模型與 agent
- **取捨順序：品質 > 省錢 > 速度**（owner 10-16）。評估降 effort、換模型、拆片、砍路數，一律照這個順序判：
  - 省錢先動不碰品質的槓桿（依 laneyield 砍「零獨家已確認」的路、任務包瘦身、少回合、久等前先縮 context），換模型排最後。
  - 要判斷的工作（審查、收斂驗證、規劃、實作片）不降模型；不為了讓小模型接手而把片切得更細——本專案的 bug 多在接縫（跨層漂移、三處對齊），切細等於把接縫切掉，錯誤只是移到整合與收斂才被抓。
  - 降檔／換模型的 A/B 除了正確性，必驗**完整性**（以原設定產出為答案，比檔案清單／命中數／節點數，不得少）與**下游**（同一份產出餵同一顆 reviewer，已確認 findings 不得變少）；任一不過就維持原設定。sha 對上不代表沒漏。
  - Sonnet／Haiku 的延遲優勢不構成換模型的理由；fast mode 不開（「硬禁令」）。
- 主 session：簡報、訪談、規劃、委派協調、**親跑測試與閘**、一切最終裁決。subagent 只回結論與證據，**不代表 owner 做任何決定**。
- subagent 的 effort 分級（模型與「不傳 `model`」的規則、graphify 抽取的例外在「硬禁令」）：
  - **xhigh（要判斷）**：planner、database-reviewer、security-reviewer、pr-test-analyzer、a11y-architect、`lane-reviewer`（關注面 lane）、`ui-lane-reviewer`（真瀏覽器的 UI lane 與走一趟）、`converge-verifier`（收斂驗證）、`code-architect`（三取向對照）。（12-02 刪了 21 天零呼叫的 architect、code-reviewer、fastapi-reviewer、performance-optimizer。）
  - **high（範圍已定，或 A/B／laneyield 證實不掉品質）**：tdd-guide、comment-analyzer、go-reviewer、silent-failure-hunter、typescript-reviewer、python-reviewer（見 `references/lanes.md` §effort）、`doc-slice`（文件片）、doc-updater（codemap／README）、code-explorer、quick-task（graphify 抽取除外，見「硬禁令」）、`blind-judge`（盲評，不載 CLAUDE.md；11-10 對 xhigh 的 A/B 分不出差別、xhigh 貴五成，維持 high）。
  - **內建 agent（general-purpose、Explore、Plan）沒有 frontmatter，effort 跟著主 session 走**：主 session 開 max 它就跑 max，開 medium 就跑 medium。有固定用途的工作一律派上面的專用 agent，general-purpose 只留給不屬於任何一類的雜務。
  - agent 檔改動不必重啟，但要等**下一則使用者訊息**才生效：改既有檔的 frontmatter，同回合再派、背景通知叫醒的回合都還是舊設定；新建或刪除的檔同理（同回合派會 not found）；已在跑的那顆維持舊設定跑完。驗證看 `~/.claude/projects/<proj>/<sid>/subagents/*.jsonl` 的 `"model"` 與 `"effort"`。內建 agent 的模型靠 `~/.claude/settings.json` 的 `CLAUDE_CODE_SUBAGENT_MODEL`（這個改了同回合就生效）；`fork` 永遠跑主 session 的模型與 effort。花費用 `scripts/agentcost.py` 量。
- **派工前確認 agent 的工具集**：comment-analyzer／planner 等沒有 Write（交付要主 session 落檔或改用有 Write 的 agent）；沒 Bash 的跑不了測試；lane-reviewer 只有 Read／Write／Bash／Grep／Glob、quick-task 多一個 Edit（少背約 15k token 的工具定義），要瀏覽器的派 `ui-lane-reviewer`。有 `tools:` 白名單的 agent 只拿得到列出的工具；定義都不列 `LSP`（從工作目錄看被 git 忽略的路徑——`tmp/` 樹、從主 checkout 查 `.claude/worktrees/*`——找引用與跳定義回假的空結果），找符號與呼叫點一律 grep 加任務包的 caller 清單；定義都有回合規則（獨立的讀取同一則訊息並行發；每回合重付整段 context，回合數就是錢；`scripts/turns.py` 量每回合呼叫數）；每顆都有 `maxTurns`（約 1.3–1.5 × 實測最大回合數，失控保險，到頂會硬停、hand-back 可能不完整）。
- **主 session 的模型與等待**：Fable 每次呼叫約 Opus 5.5 的 3 倍，閒置失效在 700–800k context 一次 $7–10；派出一批要等 10 分鐘以上的 subagent 之前先縮 context（checkpoint ＋ `/compact` 或 `/clear`）；切模型只在 `/clear` 之後（切了就是全量重寫）；effort 在 Fable／Opus 5.5 以後的版本切換不打斷快取，派工／收件／寫記錄階段可降 `high`。
- 專案專用 agent 優先於通用 agent；語言專門 reviewer 不能用 general-purpose＋好 prompt 取代（內建清單打的是別的方向）。
- 委派：自足任務包（目標、輸入路徑、環境規則、交付格式）；**長交付一律寫檔**，hand-back 只要 ≤12 行摘要＋檔案路徑；並行 agent 的中間檔／交付檔名帶片號或 lane 名（共用 scratchpad 會互截）。交付檔名不要用 `report`／`summary` 開頭（大小寫都算），任務書與事後叫它收尾的訊息都一樣：subagent 寫這種檔名會被 harness 擋（「Subagents should return findings as text」），全文改塞進 hand-back；用 `walk-<輪次>.md`、`<片號>-report.md`、`lane-<名>.md` 這種開頭（12-08 查：10-01 起被擋 78 次，檔名全是這兩種開頭；`walk-report.md`、`REVIEW.md` 照樣寫得進去）。
- **交件最後一行是 `Environment problems:`**（每顆 agent 檔結尾那段）：不是 none 就當下處理（修任務書／腳本）或記進 PROGRESS「殘留」，不略過；跨任務彙總跑 `scripts/envflags.py`。為什麼：沒人看著 subagent 跑，它默默繞過的擋路主 session 看不到。
- **任務包瘦身**：派工訊息分「必讀」與「需要時再讀」兩欄。必讀只放這片用得到的段落，從原文**逐字摘錄**進 `<片號>-brief.md` 並附出處路徑（用 `scripts/mkbrief.py`，不手抄、不每次現寫摘錄腳本），不改寫成摘要（摘要會引入錯誤，也不是證據）；全文路徑一律留在「需要時再讀」。必讀合計 ≤ 約 90KB（`wc -c`，約 3 萬 token），超過要在派工訊息寫理由。不算在內的：審查對象本身（diff、程式碼）、agent 自己決定去讀的程式碼。為什麼：subagent 的花費七成以上是每一回合重讀累積的上下文，前面多讀一段，後面每一回合都再付一次；逐字摘錄加上保留全文路徑，品質不會因此下降。
- **>5 顆 agent 共用一份沒實測過的處方 → 先派一顆探針**。
- **派出去之後不乾等**：第 5–7 階段各有一節「等的時候先做」，先做完不必等結果的下一步才停（Stop hook `stack_nudge.py` 每波提醒一次）。停下之後由 `stall_watch.py` 盯：有 agent 遠比同時派出去的慢、或連續沒跑成，會用 `stall-watch:` 叫醒你。收到就去看它的輸出並處理，不要只回「還在跑」；它不看有沒有動靜，因為反覆重試的 agent 一直都很忙。

## 腳本
`scripts/` 每支都有 `--help`（`python3 ~/.claude/skills/seven-phase/scripts/<name>.py --help`），一支一行的用途索引在 `references/scripts.md`。要量、要組包、要收件之前先查有沒有現成的，不要現寫：
- 規模與樹：`numstat`、`mkpatch`、`mkworktree`、`checktree`、`merge_back`
- 任務包與審查：`extract`、`mkbrief`、`mkpacket`、`rulesfor`、`run_external`、`synth`、`wf_reports`、`reviewcov`
- 閘與收件：`gate`、`mutate`、`recv`、`dockerslot`、`dbq`、`cleanup`
- 走一趟：`run_kit.mjs`、`walk_lib.mjs`、`walk_env.sh`（頁面由 `walk_static` 供應）
- 看板、任務頁、驗收：`board`、`planview`、`accept`
- 等待時的提醒（hook）：`stack_nudge`、`stall_watch`
- 量測（檢討與調路數）：`taskcost`、`agentcost`、`laneyield`、`claudemdcost`、`wallclock`、`critpath`、`uilane_audit`、`turns`、`slotwaits`、`ctxio`、`tx`、`envflags`

Bash 一律絕對路徑或 `git -C`／`go test -C`，**不要 `cd`**（工作目錄會殘留，下一個 bridge 或 pathspec 會跑錯樹）。
