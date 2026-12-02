# 第二輪外部顧問反駁報告（對主 session 合成草案）

---

## 一、逐條反駁主 session 合成草案

### 草案 1：五大流出家族改成機械閘，驗收改成「對歷史流出重放會紅」

1. **最強的反對理由**
   **「5 道單一機械閘擋住五大家族（不重複共 69 列），且靠 revert 歷史修法變紅驗收」在結構上對超過六成的列不成立，還把橫跨兩個 git repo、五個技術層的改造塞進同一個完整路大包。**
   核對 [leaks-summary.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/leaks-summary.md#L252-L275) 與 [leaks-rows.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/leaks/leaks-rows.md#L1-L170)，草案第 15 行列的具體做法有三個硬斷裂：
   - **第 5 族（後端鎖序／交易／ctx，7 任務 10 列）在做法裡完全缺席（0 道閘）**——因為 [leaks-rows.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/leaks/leaks-rows.md#L4-L7)（`arc-stage-pacing` R4/R11）、[L62-L63](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/leaks/leaks-rows.md#L62-L63)（`memory-saved-hint` R5/R7）、[L146](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/leaks/leaks-rows.md#L146)（`voice-byteplus-preset` L11）早已逐列確認：共用 `ctx` 被前置步驟耗盡、多筆 `FOR KEY SHARE` 對刪除死鎖、遠端不可逆呼叫後本地 DB 失敗，沒有便宜的全庫靜態機械閘。
   - **第 1＋3 族（扣掉重疊共 26 列）裡，草案提的「spec 禁同步 `of()` lint」與「共用 fixture 對真 DB CHECK」合計只打中 4 列**（`journey-scene-voice` R1、`portrait-prompt-revamp` R17 兩列同步 `of()`，及 `feed-chat-button` 原 bug／R10 兩列 CHECK）。第 1 族有 **11/17 列**的缺口是 `async-window-missing`（[leaks-summary.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/leaks-summary.md#L254)）——壓根沒寫「在途換房／被新請求取代」的測試格。**你把歷史正式碼修法 revert 掉，檢查 `*.spec.ts` 語法的 lint 規則根本不會變紅**（lint 掃的是測試怎麼寫，不是正式碼有沒有競態 bug）。
   - **跨 repo 大包違反規模閥門**：`run_kit.mjs` 住在 `seven-phase` skill 目錄，其餘四項住在 `deepweave` repo；且全站舊模板白名單（如 [leaks-rows.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/leaks/leaks-rows.md#L103-L107) 指出的全站 17 個 `aria-busy` 模板）只要一處卡住，整包五道閘就一起卡死無法交付，違反 [SKILL.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/process/SKILL.md#L74) 的拆包原則。

2. **證據哪裡讀錯或誇大**
   - **單例機械閘比例抄錯分子**：[draft-proposals.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/draft-proposals.md#L8) 寫「補救 72 列是機械閘，但其中 **24 列**只擋這一個實例」——讀錯了 [leaks-summary.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/leaks-summary.md#L198-L215)！`24 列` 是「`rule_existed=yes` 的 51 列機械閘裡有 24 列單例」；全部 72 列機械閘裡，只擋單例的其實高達 **35 列（48.6%，見 L215 `class 37, instance 35`）**。
   - **五大家族跨族重疊與遺漏**：五族毛加總 73 列（17+19+11+16+10），扣掉 4 列雙重標籤（`arc-stage-pacing` R1、`journey-scene-voice` R1、`email-signup-notice` R3 修法第一版、`qwen4-max-chat-rollout` R7）實為 **69 列**；同時漏了單包高發的「學齡／未成年內容閘」（4 任務 16 列，[leaks-summary.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/leaks-summary.md#L280)）。
   - **說明檔膨脹的成本影響被誇大**：拿檔案體積 `1.52→1.92MB` 當刪文依據（[draft-proposals.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/draft-proposals.md#L17)），但對照修正後總花費 `$15,506`（[taskcost21-fable52est.out](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/taskcost21-fable52est.out#L14)），21 天按需說明檔總載入費僅 **$238（1.5%）**，`a11y.md`＋`dom-testing.md`＋`provider-chain.md` 三份合計才 **$22**（[claudemdcost21.out](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/measure/claudemdcost21.out#L8-L10)）。且 [leaks-summary.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/leaks-summary.md#L173-L178) 有 4 列流出是因為 `paths:` 太窄**沒載入規則**，不是載入太多。
   - **`walk.focusProbe` 機制讀錯**：草案第 15 行寫「補按重複 Enter、**斷言零寫入零扣費**」，但 [walk-kit.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/process/assets/walk-kit.md#L13) 與 [ACCEPTANCE.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/process/ACCEPTANCE.md#L16) 早在 11-24 就讓 `focusProbe` **預設在網路層 abort 所有非 GET/HEAD/OPTIONS 請求**！跑探針時 DB 扣費本來就永遠是 0，真要斷言的是回傳陣列 `.blockedWrites.length === 0` 與欄位值不減。

3. **更好的替代做法**
   - **不開跨層大雜燴完整包，拆成 4 個獨立「精簡路任務」（每包 ≤300 行、只做會進 `gate.py` 的常駐硬閘）**：
     1. **擴充 `check-a11y-static.mjs`＋白名單只降不升水位鎖**：禁裸 `(keydown.enter)`（強制共用 IME 安全 directive）、禁 `role="alert"|"status"` 落在 `@if/@switch/@for` 內（含往下解一層子元件，擋 `voice-byteplus-preset` R10）、禁裸 `history.back()/location.back()`；實際違規數低於 allowlist 登記數時直接報紅。
     2. **前端非同步競態契約 helper（取代只禁 `of()` 的 lint）**：除了禁 store/host spec 裸塞同步 `of()`，提供共用 `assertStaleIgnored()`／`remountKeepRoot()` 測試底座，規定凡帶訂閱或遠端呼叫的 store action 必跑「在途換房＋被新請求取代」兩格，直接補齊 11 列 `async-window-missing`。
     3. **Go 組裝根 Provider 註冊表＋契約表測**：反射抓出所有實作 Provider 的套件，統一跑「無 HTTP 狀態碼錯、內容拒看豁免斷路器、ctx 取消、導演＋鏈總時限 ≤ Job Timeout」，少一格直接紅。
     4. **前端共用 Mock Fixture 寫入測試 DB 驗真 `CHECK`／`FK` 約束**。
   - 至於 `focusProbe` 連按 Enter：直接在 `seven-phase` 的 `walk_lib.mjs` 補 10 行（落點穩定後補發一次 `repeat: true` Enter，斷言 `.blockedWrites` 為空且輸入框值不減），不必綁進正式碼任務。

4. **那一項刪除安全嗎**
   - **刪 PLAN 第 11 條與 `rulesfor.py --check`**：砍「手填 20 列打勾表」安全，但注意兩點：① **不能刪 `rulesfor.py` 腳本本體**，因為 `mkbrief.py` 組第 5 階段任務包時還要靠路徑匹配附規則（[scripts.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/process/references/scripts.md#L15,L23)）；② 寫 PLAN 時主 session 只讀 `.go/.ts`，沒讀 `.html/.spec.ts`，刪掉後第 4 階段寫測試矩陣時不會自動看到 `a11y.md`／`dom-testing.md`（[4-plan.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/process/phases/4-plan.md#L25)）——應保留 `rulesfor.py` 只印檔名清單給寫 `tests.md` 參考，拿掉手填處置與 `--check`。
   - **每道閘落地同一包刪 `.claude/rules/` 對應散文：直接整段刪「不安全」！** 機械閘通常只蓋語法子集（例如禁裸 `(keydown.enter)` 與靜態畫面 `focusProbe`，蓋不到 `soul-forge-form-ux` R3 滑鼠雙擊指下移位、也蓋不到 `journey-second-door` R1 API 錯誤返回瞬間的焦點轉移）。若整段刪掉散文，第 6 階段純讀碼、無 Bash 的高產路 `a11y-architect`（16 條獨家、$4.0／條，[facts.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/measure/facts.md#L30)）會連判準依據都失去。
   - **安全改法與偵測**：散文改縮成「1 行指向機械閘檔名＋只留機械閘蓋不到的語義邊界」（30 行縮成 3 行）。**偵測**：接下來 6 包追蹤 `laneyield.py` 的 `a11y`／`security` 確認數，以及流出分析是否出現「舊散文有寫、新機械閘沒涵蓋」的條目（≥1 列即補回語義句）。

5. **驗收能不能真的量**
   - **現況不能照字面量，且前後自相矛盾**：
     1. 本專案硬禁令規定整包只有一個 `feat(x)` commit（[SKILL.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/process/SKILL.md#L12)），21 天後直接 `git revert` 歷史 commit 會大面積衝突或把整包 20 個檔案退掉；且如第 1 點所證，對 spec 的 lint 閘在 revert 正式碼修法時**不會紅**。
     2. 第 16 行前半說「當天結案、不再掛接下來 N 個任務的事件列」，後半卻又寫「接下來 8 個完整包同家族再現 ≤2 列」——沒掛進 `ACCEPTANCE.md`，`accept.py --due` 根本不會追蹤！且 [leaks-summary.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/leaks-summary.md#L250) 明言**家族標籤不是既有欄位**（`REVIEW.md` 流出分析沒有這一欄），8 包後無法用腳本數；加上五族每 8 包基線高達 ~19 列，只蓋 4 個子機制卻要求總數 ≤2 列，門檻必敗。
   - **改寫成能真量的驗收**：
     - **單包出場硬條件（寫進該精簡路 `PROGRESS.md`）**：每支新閘指定 ≥2 個歷史案例，用 `mutate.py` 或暫存樹最小重現該缺陷形狀（靜態／lint 閘則跑在該歷史 commit 的快照樹上），`gate.py` 必須 exit 非零且紅在該閘訊息。
     - **跨包有效性驗收（掛 1 列進 `ACCEPTANCE.md`，事件：接下來 6 個完整包；最晚 2027-01-15）**：規定 [7-converge.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/process/phases/7-converge.md#L30) 流出分析命中這四類時標註固定標籤 `[gate:a11y-static|async-stale|provider-contract|fixture-check]`；用 `accept.py show <slug> REVIEW.md` 搭配 `grep -c` 統計 6 包內**已落地閘對應子類**的同類再現 **≤2 列**（基線：近 23 包同四子類約 26 列，每 6 包約 6.8 列）。

---

### 草案 2：拉動：「重要」Backlog 配額＋上線才算完成

1. **最強的反對理由**
   **2:1 配額在算術上「入大於出」，Owner 付了新功能變慢的代價，`BACKLOG.md ## 重要` 卻仍會持續正成長；且對 32 包 `deploy` 只拆欄顯示、不設 WIP 硬上限，根本沒有建立「拉動（Pull）」。**
   看 [facts.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/measure/facts.md#L9-L16) 與 [tasks-since-1019.txt](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/measure/tasks-since-1019.txt#L2-L39)：11-11～12-02 的 21 天內團隊推進了 38 個任務（約 34 個交付包），期間 `## 重要` **新增 39 條、只關 2 條**——代表**每跑 1 個任務平均新製造 ~1.15 條「重要」債務**。照草案「每開 2 個新功能拉 1 條重要」，假設下個 21 天跑 30 包（20 包新功能＋10 包拉重要）：10 包就算關掉 12 條，那 20 包新功能（外加修債包自身第 6 階段發現的跨模組問題）仍會新灌入 **23–30 條** `## 重要`——**21 天後 `## 重要` 仍淨增 +11～+18 條（從 111 漲向 125+）**！庫存沒降、新功能先慢下來，這條規則兩週就會被放棄。

2. **證據哪裡讀錯或誇大**
   - **比值張冠李戴**：[draft-proposals.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/draft-proposals.md#L22) 寫「新增 39、關 2……以 **15:1** 的速度累積」——`39 ÷ 2 = 19.5:1`！`15:1` 是 [facts.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/measure/facts.md#L15) 全部 Backlog「新增 120、消失 8」的比值，主 session 抄錯行，反而低估了「重要」近 20:1 的惡化速度。
   - **把 `origin/master` 祖先關係等同「已部署上 prod」因果錯置**：`git merge-base --is-ancestor <commit> origin/master` 只證明程式碼進了遠端分支，不證明跑過 `deploy.sh` 上正式機，更反映不了 `ops/rollback.sh` 把線上二進位指回上一版 release 的情況（[leaks-rows.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/leaks/leaks-rows.md#L58,L90)）；況且本專案開發分支還涉及 `dev`（[4-plan.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/process/phases/4-plan.md#L13)）。
   - **「新功能速度變慢約三分之一」誇大代價**：`## 重要` 單一條目多屬精簡路或小包（正式碼 ≤300–800 行，免走第 2/3 階段原型與長訪談），單包時間與花費（$63–$120，[taskcost21.out](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/measure/taskcost21.out#L28-L41)）僅為完整路大包（$380–$1,390）的 **1/4～1/3**。每 2 包大功能夾 1 包精簡修債，新功能日曆推進只慢約 **12%–18%**，寫成「慢三分之一」會不必要地放大 Owner 的抗拒。

3. **更好的替代做法**
   - **① 配額與水位掛鉤＋一次關一簇**：當 `## 重要 > 80 條` 時，配額設為 **「每完成 2 個新功能，下一包必須關掉 ≥3 條同族 `## 重要`（或改為 1:1 拉動）」**，直到水位降回 ≤80 條才放寬為 2:1，確保淨流速真正小於 0。
   - **② 用 `deploy.sh` 自動推一個 `prod-deployed` git tag，並設「待驗收 ≤5 包」硬煞車**：在 `deploy.sh` 成功結尾加一行 `git tag -f prod-deployed HEAD && git push -f origin prod-deployed`，`board.py` 對這個 tag 判「未上線」vs「已上線・待驗收」才 100% 準確；且規定**「已上線・待驗收」＞5 包時，開新任務前先花 5 分鐘批次問完 prod 驗收查詢清掉，否則不開新功能**（真正的拉動上限，見 [web-research.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/web-research.md#L43,L109-L110)）。

4. **那一項刪除安全嗎**
   - **刪掉 `board.py --deployed` 手動標記「極不安全」，會讓所有已刪目錄的任務永遠卡死在看板上清不掉！**
   - 核對 [SKILL.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/process/SKILL.md#L53,L80) 與 [scripts.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/process/references/scripts.md#L29) 的實際運作：Owner push 時會刪掉 `.claude/PRPs/plans/<slug>/` 目錄，任務靠 `tmp/progress/ledger.json` 快照留存（且現有 `ledger.json` 只存 `next` 文字，**沒存 commit SHA**）。當 `board.py` 自動把任務歸入「已上線・待驗收」後，**「做完部署後 prod 查詢驗收 → 轉 `done`」這一步不會產生任何新的 git commit**！如果任務目錄已刪（沒有 `PROGRESS.md` 可改 `status: done`），又把 `board.py --deployed` 刪了，看板就沒有任何入口能把驗收完畢的任務結清！
   - **安全改法與偵測**：① commit 後跑 `board.py` 寫 `ledger.json` 時一併記下 `feat_sha`；② **保留結清旗標並改名為 `board.py --verified <slug…>`**（批次跑完部署後驗收才呼叫），刪掉的是「手動問 Owner 到底部署了沒」的猜測步驟；③ 用 `test_board.py` 測試「目錄刪除 → `prod-deployed` 包含 `feat_sha` → `--verified` 結清」完整閉環。

5. **驗收能不能真的量**
   - **草案第 2 條整段漏寫了「驗收」！**（違反 [draft-proposals.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/draft-proposals.md#L3) 自己寫的「每條附一項刪除與驗收」及 [retro.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/process/phases/retro.md#L27)）。
   - **補寫可真量的驗收（到期日：2026-12-23）**：
     - **指令**：`python3 ~/.claude/skills/seven-phase/scripts/board.py`（讀 `■ Backlog` 的 `重要` 列數，及「未上線」「已上線・待驗收」包數）；`git log --since=2026-12-03 --grep='docs(prps):' --oneline` 核對期間交付包來源。
     - **門檻**：① `BACKLOG.md ## 重要` 未結數從 **111 條降至 ≤98 條**（淨減 ≥13；基線：前 21 天 74→111 淨增 +37）；② 看板待部署／待驗收總包數從 **32 包降至 ≤8 包**（其中「已上線・待驗收」≤5 包）；③ 期間無任何已上線任務因漏跑部署後驗收而由 Owner 在實機撞見回歸 bug（基線：`pm-bug-1125`、`q4-trailing-residue`）。

---

### 草案 3：agent 手法：任務書附位置、等待與重跑改成防呆、修量尺；砍零產出的路

1. **最強的反對理由**
   **強制主 session 填「測試 harness → file:line」（`--check` 擋空欄）加上反引號無差別 grep，是把便宜 subagent 的搜尋逆向轉嫁給貴 3 倍、400k context 的主 session，反而更花錢，且對佔樣本搜尋 62% 的 `ui-lane-reviewer` 完全無效。**
   看 [method-audit.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/method-audit.md#L63-L69,L277,L412,L440) 與 [draft-proposals.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/draft-proposals.md#L6) 的算帳：
   - 中位數 `tdd-guide`（Opus 5.5 `high`，起點 19k context）整趟搜尋只花 **$0.85–$1.62**（`a8cf83`、`ad5265`）；而主 session 跑在 **275k–481k context**（若開 Fable 5.2 單價又是 Opus 的 2.5–3 倍、1h 快取寫入 2 倍，見 [SKILL.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/process/SKILL.md#L21,L115)）。[method-audit.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/method-audit.md#L423,L440) 坦言「哪些 helper 該重用需要主 session 判斷」，一旦 `mkbrief.py --check` 擋空欄，主 session 為了替每片填滿 helper 行號在 400k context 上多跑 5 回合 grep/read，燒掉的錢就超過 `tdd-guide` 省下的 $1！
   - 同時，任務書裡的反引號包含大量通用詞（`` `id` ``、`` `status` ``、`` `save()` ``、`` `ok: false` ``、`` `--apply` ``），自動全樹 grep 會噴出跨模組假命中或滿屏假 `WARN`；而在真正吃掉樣本 **155/250 步搜尋（62%）與 4,942/6,300 秒等待（78.4%）** 的 3 顆 `ui-lane-reviewer` 裡，任務書在磁碟上的 `a7748` **73 次搜尋只有 5 次（6.8%）是任務書寫出的識別字**（[method-audit.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/method-audit.md#L277)），其餘都在找 selector、文案、種資料表與 flag，草案第 29 行的做法對最大苦主幾乎零命中。

2. **證據哪裡讀錯或誇大**
   - **極端長尾抽樣被當成母體均值外推**：[method-audit.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/method-audit.md#L17-L26) 的 10 顆樣本刻意挑了 **4 顆全場最長／最貴的極端離群值**（`ab0ed5` 120.4 分、`a3813f` $23.36、`a7748` $30.51、`a71c2` $32.91）。光 `a3813f`＋`a7748`＋`a71c2` **3 顆就佔了樣本金額 $135 的 64.3%（$86.78）、搜尋步數的 71.2%（178/250）、等待秒數的 84.8%（5,340/6,300 秒）**！反觀中位數樣本 `a8cf83`（$5.34）與 `ad5265`（$5.88）**等待皆為 0 秒**、搜尋僅各 13 次呼叫。
   - **「10/10 顆第一次編輯前 context 已 123–356k」讀錯自家表格**：[method-audit.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/method-audit.md#L249) 的 `a7748aae75442e5a7` 明寫**「第一次編輯／探針前已到 40k」**（不是 123–356k！L448 跨樣本摘要自己抄漏，草案照抄）；且任務書還在磁碟上的樣本其實有 **4 顆**（含 `a7748` 的 `walk-brief.md`），併入後「任務書已寫識別字」占比從 23/78（29.5%）降為 **28/151（18.5%）**。
   - **把早在 11-06 就上線的功能當新提案**：草案第 31 行寫「`run_kit.mjs` 可只重跑失敗步驟」，但 [walk-kit.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/process/assets/walk-kit.md#L9,L64) 與 [ACCEPTANCE.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/process/ACCEPTANCE.md#L38) 明載 `run_kit.mjs --steps` 與自動印 `rerun: --steps a,b` **11-06 就有了**！`a71c2` 重跑 4 次整套 kit 是因為它在重種資料（Reseed）與換底層庫後跑全套最終驗證（[method-audit.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/method-audit.md#L313)）。
   - **砍路分母灌水與漏算第 4 階段**：草案第 35 行把同一批 23 包裡 `grok` 18 包＋`impact` 17 包相加寫成「4 條獨家／**35 包**」（實為 35 路次、不重複僅 19 包），且漏看了 [accept-verdict-B.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/accept-verdict-B.md#L124) 第 4 階段 PLAN 審查裡 **`grok` 兩包拿了 10 條獨家採納（比 `codex` 的 6 條還多）**。另外一次把 5 組共 13 項改動綁在一起，也違反草案第 10 行自引的 Anthropic「一次只收折一顆 subagent／單變因量測」建議（[web-research.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/web-research.md#L12,L64)）。

3. **更好的替代做法**
   - **零人工的機械符號索引**：不掃反引號、不叫主 session 手填 `--check`！改讓 `mkbrief.py` 讀取該片已有的目標檔案清單，**自動掃描該片 `.go/.ts` 與同目錄 `*_test.go/*.spec.ts` 的函式／型別／`stub*`/`fake*`/`fixture*` 宣告行號（外加引用的 `sqlc` 型別行號）**，在 brief 末附一張 2KB 速查表——主 session 零額外回合、零假命中，連沒有 `matrix.md` 的第 7 階段修片都自動受惠。
   - **`recv.py` 預演直接不跑閘**：不必做「比對樹 sha 沿用 dry-run 閘結果」的複雜快取——把不帶 `--apply` 的 `recv.py` 改成預設只驗交付檔齊全、檔案範圍、skip/only 與突變還原（1 秒結束），只有 `recv.py --apply` 才跑一次 `gate.py`（紅了本來就會停住不合回，見 [5-implement.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/process/phases/5-implement.md#L23)），直接砍半跑閘與主 session 等待回合。
   - **等待防呆只改 Hook、不改三支工具**：Bash `run_in_background: true` 本來就會發 `<task-notification>`（[ui-lane-reviewer.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/agents/ui-lane-reviewer.md#L42)），不必替 `gate.py`/`mutate.py`/`run_kit.mjs` 再造一套背景模式；只需擴充既有 sleep hook 擋前景 `while|until … sleep` 與 `pgrep` 輪詢，並在 SubagentStop 自動回收殘留子程序。
   - **語言 Reviewer 直接拔掉 `Bash` 工具**：改寫 `go-reviewer`、`typescript-reviewer`（及不連 DB 時的 `database-reviewer`）清單的同時，從 frontmatter `tools:` **移除 `Bash`**（比照全場 CP 值最高的 `a11y-architect`，[lanes.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/process/references/lanes.md#L31)），物理根絕它們偷跑 `go vet`/`eslint`（省掉 33%–48% `tool%`）。

4. **那一項刪除安全嗎**
   - **刪 5 份零呼叫 agent 檔**：前 4 份安全，但刪 `doc-updater.md` 時**必須同步刪掉 [SKILL.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/process/SKILL.md#L111) 與 [lanes.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/process/references/lanes.md#L49) 的殘留點名**，否則下次產 codemap 派工會撞 `not found`。
   - **停派 `grok`**：**必須寫清楚只停「第 6 階段常駐 `grok`」**（碰 18+／學齡字表包才條件加開，因 `grok` 唯一 2 條第 6 階段獨家都在 `vibe-entry-revamp`，見 [laneyield-full.out](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/measure/laneyield-full.out#L322)）。若連第 2 階段外部討論（[2-discuss.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/process/phases/2-discuss.md#L16)）與第 4 階段 PLAN 審查（[4-plan.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/process/phases/4-plan.md#L29)）一起停，不但折損 PLAN 階段有效外審，還會讓 `reviewcov.py` 因少一路直接報錯擋關。
   - **砍獨立 `impact` 併進 `spec`：有漏掉「未列在 SPEC 的外部第三方 caller」的風險！** `lane-reviewer` 跑 `spec` 時要讀整份 `SPEC.md`，context 中位已達 **232k–253k、末回合 319k–364k**（[turns21.out](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/measure/turns21.out#L6,L11)、[agentcost21.out](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/measure/agentcost21.out#L4,L9)），硬塞 `impact` 容易只看 SPEC 點名的檔案而漏查外部 caller（`impact` 抓到的 `qwen38-max-retire`、`voice-byteplus-preset` 獨家皆屬此類）。
   - **修正偵測法**：草案寫看流出分析「本該由 grok／impact 攔」是抓不到的——第 6 階段漏掉的跨層錯誤會撞在**全閘、走一趟或上線後 bug**，且流出分析欄位從不填已刪除的第 6 階段路名（[leaks-summary.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/leaks-summary.md#L33)）。應改看：合併後的 `spec` 報告必須有獨立 `## 外部呼叫點核對` 節（逐一核對任務書貼入的 `graphify affected` 清單），且接下來 6 包在收尾全閘／走一趟／上線後出現「改了共用函式卻漏改外部 caller」≥1 件即回補。

5. **驗收能不能真的量**
   - **三個指標目前不能真量或方向顛倒**：
     1. **`method-audit-scripts/` 目錄根本不存在**！腳本實際叫 `audit_tl.py`，住在 `/private/tmp/.../scratchpad/`（[method-audit.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/method-audit.md#L484)），重開機就消失，且違反 [ACCEPTANCE.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/process/ACCEPTANCE.md#L5)「不准指向 `tmp/`」的硬規則；拿 4 顆偏態樣本當基線也不具代表性。
     2. **`tdd-guide` 首次編輯 context 降 ≥30% 物理上不切實際**：中位 `tdd-guide` 首次編輯前的 195k–256k 裡，>85% 是工具定義、任務書、`CLAUDE.md` 與必要的目標碼／測試檔全文讀取（`N:read`），`grep` 結果只佔 <5%。不改讀檔範圍而只少 grep，首次編輯 context 約降 5%–15%，達不到 30%。
     3. **「`tests lane` 獨家已確認不降」把成功判成失敗（邏輯反了）**！當你把 `go`/`db`/`ts` 改強（它們開始抓到以前只有 `tests` 抓到的 bug，讓 `tests` 從「獨家」變成「多路同報」），又讓第 5 階段 `tdd-guide` 寫出更完整的測試（漏進第 6 階段的測試洞變少），**`tests` 路的「獨家已確認」必然下降**！
   - **改寫成能真量的驗收（事件：接下來 6 個完整包；最晚 2027-01-15）**：
     - ① 先在正式 `scripts/turns.py` 加兩欄 `search/run` 與 `firstEditCtx`，對過去 21 天全母體 313 顆 `tdd-guide` 算出真實中位數基線；6 包內 `search/run` 中位降 **≥30%**、`tdd-guide` 全回合 context 中位（基線 224k，[turns21.out](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/measure/turns21.out#L3)）降 **≥15%（≤190k）**；
     - ② 跑既有的 `python3 ~/.claude/skills/seven-phase/scripts/uilane_audit.py --since <啟用日>`：`poll% = 0`、`fgWait% ≤ 10%`；跑 `wallclock.py`：`go`/`ts` 的 `tool%` 降至 **≤10%**；
     - ③ 跑 `laneyield.py`：改寫後的 **`go`＋`db`＋`ts` 三路合計「已確認中以上（`R ok`）」每包平均不低於基線**（23 包基線：23+12+24＝59 條，每包 2.56 條），且無跨層外部 caller 漏改逃逸。

---

## 二、沒放進草案的四項：理由站不站得住？該換掉哪一條？

1. **合併第 2＋3 階段停站（「11-11 已量過、這次沒有新數字」）→ 一半站不住**
   - 主 session 自己剛跑出來的 [auq_answers.out](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/auq_answers.out#L1-L6) 就是最新鐵證：**在 11-10 停站 7→5 生效之後的 21 天內**，主 session 仍問了 Owner **1,067 題（每天 51 題！停擺 82 次／62.2 小時，見 [turns21.out](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/measure/turns21.out#L4)），且 Owner 高達 91.3%（974/1,067）直接選第一個推薦項**（產品設計類 `other` 806/880＝91.6% 選推薦）！病灶在 [3-interview.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/process/phases/3-interview.md#L6) 硬規定「一次一題」串行盤問。不過 [accept-verdict-B.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/accept-verdict-B.md#L8-L28,L188-L203) 證實第 2 階段有原型或三取向時先定方向確實有用（[41]、[54]），無分歧時 [2-discuss.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/process/phases/2-discuss.md#L34) 本就可直通第 3 階段，故真正該改的是「第 3 階段同批併問 ≤5 題真取捨、其餘進假設表」，不必硬併停站。
2. **LOW 不單獨修（「量不到 LOW 修片花費；先補量測」）→ 勉強站得住**
   - 雖然已知 23 包產出 **>1,100 條 LOW**（[facts.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/measure/facts.md#L28-L42)）且 `doc-slice` 燒了 192 顆／$635（[agentcost21.out](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/measure/agentcost21.out#L5)），加上 Claude Code 官方文件明言「全修只會堆出多餘抽象與無用測試」（[web-research.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/web-research.md#L13)）；但既然 Owner 11-10 兩度堅持修 LOW，先在 `recv.py` 記下修片嚴重度拿到精確帳單再議，作為排序取捨站得住。
3. **主 session 預設 `/clear`（「checkpoint 協定已要求判斷；沒有新證據顯示做法錯」）→ 完全站不住腳！**
   - 這句話直接被主 session 自己新補的 [taskcost21-fable52est.out](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/taskcost21-fable52est.out#L1-L14) 推翻：**主 session 21 天真實花費不是 $1,575（17%），而是 $7,573（佔全體 $15,506 的 49%）！** 單包主對話最高燒到 **$593**（`affinity-denumeric`）、**$403**（`journey-intimate`），而 Opus 5.5 任務只要 **$45–$90**！
   - 為什麼現行「寫一句能不能 `/clear`」失靈？第一，[checkpoint.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/process/assets/checkpoint.md#L17-L25) 把 `/compact` 放主推預設，導致主對話中位仍卡在 **227k、p90 414k**，≥200k 區間吃掉 **61% 主對話花費（折合真實金額約 $4,620！）**（[turns21.out](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/measure/turns21.out#L4,L38)）；第二，[SKILL.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/process/SKILL.md#L21) 規定「開工選了 Fable，中途不切換」，害第 5–7 階段純機械的派工、`recv.py` 收件、跑閘全在 300k–480k context 上用 2.5–3 倍價的 Fable 逐回合重刷！
4. **驗收帳上限 15／12 列（「草案 1 改成當場重放會讓新增事件列變少」）→ 完全站不住腳（因果錯置）！**
   - [ACCEPTANCE.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/process/ACCEPTANCE.md#L10-L82) 的 71 列待驗全是**改 `seven-phase` skill、hooks、外審模型的流程改動**；產品 repo 裡的機械閘（流出分析落點 1）**本來就不進 `ACCEPTANCE.md`**（只有落點 3 改 skill 才進，見 [7-converge.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/process/phases/7-converge.md#L25-L30)）！就算今天結清 8 列還剩 **63 列**，不設上限與清倉，驗收帳照樣塞死。

### 哪一項比草案裡某一條更值得做？
**用「主 session 階段交接預設 `/clear`＋第 5–7 階段切回 Opus 5.5 調度（併入 `_usage.py` Fable 計價與拔掉語言 reviewer 的重複 lint／停第 6 階段 `grok`）」換掉草案第 3 條（或其後半繁瑣的 subagent 組包反引號 grep 與砍 `impact`）。**
- **為什麼換掉草案 3**：
  1. **省錢槓桿差 8 倍、工程成本近乎零**：草案 3 動了 6 支腳本與 2 支 hook，最多省下 `tdd-guide` 搜尋與 `impact` 路合計約 **$300–$450／21 天（<3% 總花費）**；而第 4 階段 PLAN 定案寫入真相源後預設 `/clear`，上下文瞬間歸零，此時依 [SKILL.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/process/SKILL.md#L115)（「切模型只在 `/clear` 之後」）無痛切回 Opus 5.5 跑第 5–7 階段調度與收件，只需改 5 行流程文字，21 天就能直砍 **$2,500–$3,500（約 20% 總花費）**！
  2. **品質更安全**：不冒砍 `impact` 漏掉跨層 caller 的風險，且讓主 session 在第 7 階段做裁決時維持 <120k 的清醒上下文，不再於 480k 長對話末端注意力退化（[web-research.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/web-research.md#L73)）。

---

## 三、第一輪兩處修正對結論的影響

1. **`db` 路的彙總修正（`facts.md` 漏併 `arc-stage-pacing` 的 `database` 全名列：實為 13 包出報告、12 包計費共 $69.66、獨家已確認 2 條＝$34.8／獨家，見 [laneyield-full.out](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/measure/laneyield-full.out#L7,L181,L376)）**
   - **結論不受影響，反而更支持第一輪「保留 `db`、只改寫公版定義」的決定。** 第一輪我在正文已點出 `db` 實為 12 包 2 條獨家、並未提議刪除 `database-reviewer`（只提砍 `grok` 與獨立 `impact`）。單價從誤記的 $63.1 修正為 **$34.8／獨家** 後，與 `spec`（$35.4）、`timing`（$31.1）同級，證明連頂著錯誤的 Supabase RLS 範本它都能抓到 2 條獨家，拔掉 46% 牆鐘的重複 `psql` 並換成本專案鎖序／`SET NULL`／FK 清單後價值更高；只需把第 6 階段驗收裡 `go+db+ts` 的歷史獨家基線從 6/23 包微調為 **7/23 包（每 6 包 1.8 條）**。
2. **`ACCEPTANCE.md` 結案列數修正（原為 11 列而非 14 列；加上今日 [accept-verdict-B.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/accept-verdict-B.md#L223-L235) 新結 8 列後共 19 列）**
   - **「待驗嚴重積壓（71→63 列）與純文字提醒失靈」的結論不變，但要修正「歷史結案有用＝0」的判斷，並補強一項關鍵洞察**：今日結清的 8 列裡有 **3 列判「有用」**（[41] 原型差異表逐列對片、[44] 驗證員起草流出分析、[48] 拆包理由促成合包），而 [47] 手填規則對照表與 [45] 原型軟觸發判「沒用」。這組對照清楚劃出分水嶺：**改變交付物結構或換獨立角色把關的規則有用，叫同一個寫作者填表自清的規則必敗**；同時 [accept-verdict-B.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/accept-verdict-B.md#L79-L85) 抓到 [44] 在前 3 包過關後出現**後期漂移**（`arc-stage-pacing` 6 列全填接受、主 session 3 次把驗證員機械閘草稿改成接受），證明常態機械閘比事後靠人維持紀律更可靠。

---

## 四、三條全採的衝突／重複，以及「只能先做一條」的首選

### 三條全部採用時的衝突與重複（4 處）
1. **排程與產能衝突（草案 1 × 草案 2）**：`BACKLOG.md ## 重要` 裡原本就躺著焦點按住 Enter、選字 Enter 靜態檢查、raw persona 全欄消毒等跨模組機械閘條目（[leaks-rows.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/carbon/leaks/leaks-rows.md#L32,L42,L47,L113)）。若草案 1 另開一個大完整包，同時草案 2 又強制拉 `## 重要`，兩邊會搶同一份開發產能且重複做同一批題目。**解法**：取消草案 1 的獨立大包，直接把草案 1 的四支機械閘當成草案 2 前四輪從 `## 重要` 拉出來的精簡路任務！
2. **第 5 階段硬閘 vs 第 6 階段 Reviewer 清單重複與指標互打（草案 1 × 草案 3）**：草案 1 把換房 async、同步 `of()`、provider 錯誤表做成第 5 階段硬閘，草案 3 第 32 行又把同一批主題寫進 `go`/`db`/`ts` 審查清單，還會打壞草案 3 自己的「`tests lane` 獨家不降」驗收。**解法**：已在第 5 階段有 100% 機械閘的不進第 6 階段清單；`go`/`db`/`ts` **專抓草案 1 機械閘擋不到的第 5 族語義漏洞**（共用 `ctx` 耗盡、多筆鎖序環、遠端扣款後本地 DB 失敗、扣費前 1MiB 配置成本）。
3. **同一支腳本雙重施工（草案 1 × 草案 3 的 `run_kit.mjs`）**：兩條都要改 `run_kit.mjs`（自動補按重複 Enter vs 背景一行判定），自動加跑連按 Enter 會拉長每步時間，反過來推高草案 3 要壓低的 `ui-lane-reviewer` 等待時間。**解法**：只改 `walk_lib.mjs` 的 `focusProbe` 內部補按一次 `repeat` Enter，`run_kit.mjs` 不重工。
4. **驗收視窗不一（草案 1 看 8 包 vs 草案 3 看 6 包）**：分兩次結算徒增檢討負擔，統一為**「接下來 6 個完整包」**同批驗收。

### Owner 只能先做一條時：選「修正後的草案 2（`## 重要` 拉動配額＋`prod-deployed` 自動分流與待驗收上限）」
- **為什麼不選草案 3**：Owner 鐵律是 **品質 > 省錢 > 速度**，草案 3 只省小錢與時間、不增品質（`_usage.py` 加兩行 Fable 單價屬於修量尺 bug，2 分鐘順手修掉即可，不佔檢討名額）。
- **為什麼「修正後的草案 2」優於「草案 1」**：
  1. **直接消滅「正活在正式機上的已知高風險漏洞」，而非只前移內部攔截點**：草案 1 針對的 139 列流出，有 90%（125 列）其實在第 6/7 階段**上線前就已經被審查攔下修掉了**（[leaks-summary.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/leaks-summary.md#L229)），它們對線上用戶的真正傷害，是團隊把跨模組根治標成「超出本包 → 塞進 `BACKLOG ## 重要`」後永不拉動，加上 32 包停在 `deploy` 沒走完正式機驗收（導致 `feed-chat-button`、`pm-bug-1125`、`q4-trailing-residue` 漏上線）。在品質優先下，**清掉線上真實存在的 111 個錢／權限／未成年破窗與部署盲飛（草案 2）**，優先級高於把內部第 6 階段抓得到的錯前移到第 5 階段（草案 1）。
  2. **草案 2 是「會自動把草案 1 分批做出來的母機制」**：[leaks-summary.md](file:///Users/huntwu/.claude/skills/seven-phase/retros/2026-12-02-measure/r2/leaks-summary.md#L149) 顯示全部流出裡被引用最多次的前車之鑑，正是躺著沒做的 `BACKLOG.md` 同類條目（**19 列，排名第 1**）！草案 1 只是單次專案；而啟動修正後的草案 2（「優先拉一條就能關一類機械閘的 `## 重要`」），頭四輪拉動就會以小批量精簡路把草案 1 的四支核心機械閘全部落地，之後還能持續自動清理剩餘的 100 條重要債務與部署驗收積壓，一條規則同時解決根因防呆與價值流閉環。
