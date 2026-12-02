# 結清流程驗收：驗證員 B（列 41、42、44、45、46、47、48、54）

通用說明
- 任務目錄已刪的包，一律 `git show <commit>:.claude/PRPs/plans/<slug>/<檔>` 從「七階段記錄」commit 取回。這次用到的 commit：derivative-ui-ux `06fee9be4`、journey-process-depth `22f0cbf7f`、derivative-public-reuse `5725cb8b4`、chat-image-publish `775500ef7`、journey-scene-layer `183d1f498`、age-gate-pm-rules-v2 `0ed68c29f`、character-intro-page `725a42cee`、chat-video-publish `3590e4917`、journey-revamp `1a210bcd4`、explore-revamp `dab5b7bfa`／`90e95661a`、voice-byteplus `e05136fa8`、portrait-prompt-revamp `03852b306`、home-loading-speed `680f9a728`、home-banner-activity `7ab413bc4`。
- 證據的限制：transcript 最舊只到 11-02（10 月的已過保留期）；`tmp/` 下還在的只有 age-gate-pm-rules-v2、character-intro-page、chat-video-publish、explore-revamp。derivative-*、chat-image-publish、journey-scene-layer、journey-revamp 的 `tmp/` 都已刪。
- 腳本都在 scratchpad 的副本上跑（commit 版 PLAN＋同一 commit 的規則樹）。沒有改 repo，也沒跑 `accept.py --run`。

## [41] 原型＝交付參照＋SPEC 原型差異表＋PLAN 逐列對片（10-19）
樣本：10-19 後第 5 階段結束、有交付參照原型且有差異表的前兩個 UI 包。
- character-intro-page：第 5 階段 10-26 結束。SPEC D15 把 Figma 定為交付參照，寫明「比照 owner 帶來的 UI 原型預設是交付參照」。
- voice-byteplus：11-05 結束。原型是 HTML `tmp/voice-byteplus/proto-wait/index.html`，C 變體。
- 不算樣本：explore-revamp SPEC 明寫「Figma 有交付參照 frame 但沒有原型」，沒做差異表。

① 差異表在第 3 階段 checkpoint 前就有、每列都有處置 → 過
- character-intro-page：三份附錄 `diff-{A-intro,B-detail,C-visual}.md` 共 173 列（照做 64／已定 37／衝突 16／需問 56）。用腳本比對，72 條衝突＋需問全部出現在 SPEC「覆寫表」，0 缺。
  - 時間：附錄 mtime 10-21 15:55–16:41（`tmp/character-intro-page/diff/`）。第 3 階段紀錄寫「覆寫表處置全部 16 條衝突與 56 條需問」之後才進第 4 階段（owner 10-21 答 §0.4）。
- voice-byteplus：`research/proto-diff.md` 72 列，處置欄 0 空（照做 60、刻意不同 12）。第 3 階段 11-04 逐題問衝突（PROGRESS:47）。

② PLAN 每個「照做」列都對到片 → 過
- character-intro-page：照做＋已定 101 列，在 `plan-appendix/{BD,BM,FD,FI,FV}.md` §4 全部出現（0 缺）。每列都有負責片和測試編號。
- voice-byteplus：PLAN `## §6 原型差異對照` 72 列都有片和驗收。唯一沒有片的是 P5，它是「刻意不同」列。

③ 第 5 階段因原型範圍翻案 0、為對齊原型開的修片 ≤2 → 過
- 基線：journey-scene-layer 翻案 1 次，修片 UA／UB＋FX5～FX9。
- character-intro-page：修片 FX1～FX5。和 Figma 對齊有關的是 FX1（燈箱手機面板照 Figma 2031／2033）和 FX3 裡的一項（空狀態框），共 2。FX2、FX4 是行為 bug；FX5 是 owner 10-26 定的橫拿版面，Figma 沒畫。沒有翻案。
- voice-byteplus：只有 FX1，修的是狀態機與跳轉（PROGRESS:118）。0 翻案。

判定：有用
處置（判準原文）：① 或 ② 不過＝沒執行，改成 `scripts/` 檢查（SPEC 有原型連結卻沒差異表就擋 checkpoint）；③ 不過＝差異表沒用，回來跟 owner 檢討。三條都過，不觸發。
驗證員意見：
- character-intro-page 的 ③ 剛好壓在上限 2，而且「FX3 算對齊修片」是我的歸類。
- 規則只管「原型」，不管 Figma 定稿。character-intro-page 自願比照做了差異表；explore-revamp 包 2／3 有 Figma 交付參照 frame，卻沒做。要不要把 Figma 交付參照也納入，是另一個題目，不影響本列判定。

## [42] PLAN 審查處置點名測試（`reviewcov.py --plan-tests`；10-19）
樣本：10-19 後走到第 7 階段的前兩個大包（numstat 判定為大包）。
- character-intro-page：第 7 階段 10-26，正式碼 17,182 行。
- journey-revamp：10-28，+5,703 行。
- 對照組（不進判定）：age-gate-pm-rules-v2（10-21，939 行，PROGRESS 自記「小包行數」，但碰 18+ 跑了 PLAN 審查）、chat-video-publish（10-28，786 行，照大包審）。

① 兩包 exit 0，「無測試：」占「改 PLAN」≤20% → 比例過，exit 只驗得到一包
- character-intro-page：今天重跑 `reviewcov.py tmp/character-intro-page/plan-review <PLAN@725a42cee> --section "PLAN 審查地圖" --plan-tests`，rc=0，45/45；無測試 3／改 PLAN 29＝10%，過。
- journey-revamp：`tmp/journey-revamp/` 已刪，不能重跑 exit。用 reviewcov 的計數器數 commit 版 PLAN：無測試 6／改 PLAN 38＝16%，過。exit 0 只有 PROGRESS:337 的自述（「agy 共用 log 與 agy-be 暫時 waive」），算判不了。
- 對照組：
  - age-gate：10／24＝42%。今天重跑 rc=1，原因是 agy 報告格式 `mixed`，不是點名缺測試；當時 PROGRESS:111 記 `--ack-manual agy` exit 0。
  - chat-video-publish：7／17＝41%，rc=0。
  - 兩包的「無測試」逐列都是註解、文件、閘定義、排程、文字更正。

② 流出分析「PLAN 審查已點到、測試卻測錯格」0 列 → 不過，1 列
- character-intro-page 流出分析 R7：PLAN 審查 inner#9（地圖 R17：「聊天影片重讀一次即定論，網路錯早到時伺服器還有約 55 s 可提交」）的處置是「改 PLAN（D-CV-REREAD；測試 PR-T14、FD-T36）」。
- 第 7 階段 R7 原文：「inner#9 只處理網路錯早到，5xx 照舊立刻讀的前提沒回頭對照…矩陣沒有『結果不明的 503』一列」。
- 這是同一個「結果不明」狀態，測試只蓋了其中一臂，和基線 chat-image-publish R1 同形。
- journey-revamp 的 3 列流出，PLAN 審查都沒點到過（我對過地圖）。

判定：部分有效
處置（判準原文）：① 無測試 >20%＝繞閘，收緊「無測試」可用的情況；② 不過＝點名不夠，改成第 6 階段開工前由驗證員逐條對照反例與測試。
驗證員意見：
- ② 照判準處置執行。
- 修法不能只是再加一個「編號存在」檢查：`--plan-tests` 本來就只驗點名的編號存在，驗不到測試有沒有蓋到審查指出的那一臂，R7 正是漏在這裡。
- ① 在大包過。>20% 的兩包都是小／高風險包，逐列看都是文字更正，不是繞閘。若之後要收緊，先把純文件／註解更正從分母拿掉再量，否則會逼人替文字更正硬掛測試。

## [44] 流出分析（第 7 階段 §3；10-16）＋驗證員起草
樣本：10-16 後走到第 7 階段的前三個完整路包。
- derivative-ui-ux（10-17）、journey-process-depth（10-17）：就是 10-17 期中那 2/3。
- derivative-public-reuse（10-18）。

① 不是全填「接受」或沒填 → 過（讀各 commit 的 REVIEW.md `## 流出分析`）
- derivative-ui-ux 9 列：機械閘 8／接受 1。
- journey-process-depth 10 列：機械閘 1／接受 9。期中記 2／8，我只數到 1／9。
- derivative-public-reuse 11 列：機械閘 7／接受 4，其中 3 列是 owner 已接受的產品取捨。

② 主 session 沒把驗證員草稿改成接受，驗證員草稿本身也不是全接受 → 過（只能靠表內的起草欄證明）
- 起草欄：DUU 驗證員 8／9 列、JPD 8／10、DPR 10／11，其餘列由主 session 自寫。「驗證員→主改」0 列。
- 驗證員起草的列，落點分布：DUU 機械閘 8／接受 0；JPD 1／7；DPR 6／4。沒有一包全是接受。
- 原始草稿 `tmp/<slug>/converge/v-*.md` 三包都已刪，10 月 transcript 也過了保留期，無法逐條比對。
- 改抽查一個原稿還在的後期包：chat-video-compressed 四列的起草欄，和 `tmp/chat-video-compressed/converge/verify-V{1,2}.md` 的「建議落點」逐條一致。表內標籤可信。

判定：有用
處置（判準原文）：① 全是＝撤回流出分析；② 不過＝起草升級成 codex 外審。都不觸發。
驗證員意見：樣本之後有漂移，下次檢討值得看。用 leaks-rows.md（11-11 後 31 包、139 列）重數：
- 落點：機械閘 81、接受 47。
- arc-stage-pacing 6 列全是接受（落點 4）。
- 「驗證員→主改」18 列裡，有 5 列改成接受：
  - 主 session 自己改的 3 列：arc-stage-pacing R1（另加流程）、life-thread L5、qwen4-max-chat-rollout L13。
  - owner 選的 2 列：portrait-prompt-revamp R4、qwen38-max-retire R16。
- 拿現在的包重判，① 與 ② 都會有包不過。

## [45] 原型觸發擴成三條（第 2／3 階段；10-16）
樣本：10-16 後第 2 階段開工的前三個有 UI 的包（都有走一趟）：derivative-public-reuse（第 2 階段 10-17）、journey-scene-layer（10-17）、chat-image-publish（10-18）。
基線：10-16 前的 UI 包 journey-choice-grammar、derivative-ui-ux、journey-process-depth。

判準「『方向／手感不對』類條目比之前的 UI 包少」→ 不過
- 讀了六包 PROGRESS（owner 驗收與決定）和 REVIEW（第 6 階段 UI lane 地圖）。
- 基線三包：owner 改方向 0 次。只有一條手感小項：JPD「去这里」右縮 12px，交 owner 目視。
- 樣本：journey-scene-layer 有一次整包方向翻案，DPR、CIP 都是 0。
  - PROGRESS 原文：「owner 10-18 改方向：整份對齊原型 A」，owner 原話「我發現你省略超多 UI/UX」。
  - 後果：UA／UB＋FX5～FX9。
- 樣本 1 次大翻案，基線 0 次，沒有減少。
- 觸發器在樣本裡的實際情況：
  - CIP：SPEC 寫明跳過理由。
  - DPR：SPEC 沒有任何「原型」字樣，沒記判斷。
  - JSL：用的原型 v5 開工前就在（`tmp/journey-ux-overlap/proto`），不是這次擴充的觸發產生的。

判定：沒用
處置（判準原文）：沒減少就撤回觸發擴充。
驗證員意見：照判準字面是沒用，但歸因很弱。
- 樣本裡沒有一包是因為擴充後的三條觸發才做原型。
- 唯一的翻案發生在「有原型、卻只當方向參考」，這是 10-19 [41] 改掉的問題，不是缺原型。
- 樣本 3 包、基線事件 0 次，這個判準本身沒有鑑別力。
- 撤回前，建議 owner 先看擴充後真的觸發過的包（voice-byteplus 第 3 階段的等候體驗原型、bond-entry 的原型）有沒有方向翻案。

## [46] PLAN 審查（大包第 4 階段四路；10-17）
樣本：10-17 後走到第 7 階段的前兩個跑了 PLAN 審查的包：derivative-public-reuse（10-18）、chat-image-publish（10-18）。

① 流出分析「本該攔＝PLAN」條數下降（基線：journey-process-depth 10 列裡 7 列、derivative-ui-ux 9 列裡 8 列）→ 不過
- DPR 11 列：指向 PLAN／矩陣的 7 列（R1、R2／R9、R6、R5、R7、L8、L13）；另有 3 列「無（產品取捨）」、1 列修片。
- CIP 10 列：指向 PLAN 的 8 列（R1–R7、L5）；2 列修片（F11、F13）。
- 條數 7、8，對基線 7、8，沒降。
- 比例 15/21＝71%，對基線 15/19＝79%。降下來的部分全是 DPR 那 3 列產品取捨；扣掉後是 15/18＝83%。
- 補充（不進判定）：第三個包 journey-scene-layer（10-19）是 5/10；11-04 檢討量到 77%，11-10 檢討量到 66%。

② 外審三路在兩包內至少有一條獨家被採納 → 合計讀法下過
- 計數方式：PLAN 審查地圖裡單一來源、處置為「改 PLAN」的列。
- codex：DPR 4 條（R10–R13）、CIP 2 條（R3、R7）；另 CIP R4 交 owner 後改 SPEC。
- grok：DPR 5 條（R2、R15–R18）、CIP 5 條（R11、R17–R20）。
- agy：兩包都沒跑。材料超過 170KB 上限，兩包各用內部的 timing／security 路替補。

判定：部分有效
處置（判準原文）：② 不過才「回來跟 owner 檢討路數」；① 判準沒寫不過時的處置。
驗證員意見：
- 若「三路」要逐路各有一條獨家，agy 兩包都是 0（根本沒跑），會觸發「檢討路數」。10-29 已把 agy 材料上限降到 90KB，問題不只出在這兩包。
- 11-04 檢討已指出 ① 這個指標有事後偏誤。兩包的審查地圖分別 38、30 列，幾乎全是「改 PLAN」，這才是 PLAN 審查較直接的產出證據。

## [47] 規則對照（第 4 階段第 11 條、`scripts/rulesfor.py`；10-18）
樣本：10-18 後才寫 PLAN、且走到第 7 階段的前三個完整路包：chat-image-publish（PLAN 10-18）、age-gate-pm-rules-v2（10-21）、character-intro-page（10-28）。journey-scene-layer、DPR 的 PLAN 寫在 10-17，沒有這一節，不計。

① 三包 PLAN 都有 `## 規則對照`，且 `--check` 過 → 過
- 做法：從 commit 取出三份 PLAN，規則樹用同一 commit 的 `.claude/rules`＋子目錄 CLAUDE.md，跑 `rulesfor.py --root <該 commit 的樹> --check <PLAN>`。
- age-gate：OK。character-intro-page：OK。
- chat-image-publish：缺 `frontend/chat-image-publish.md`、`gateway/derivative-chat-publish.md` 兩列。這兩個檔都是該包自己的 feat commit `efedee902`（10-19）新增的，PLAN checkpoint（10-18）時還不存在，算過。
- 拿現在的規則樹跑，三份都會 FAIL 20–25 項；那是規則樹後來長大，不算。

② 流出分析裡「規則早就有、PLAN 沒套用」的列，三包合計 ≤2 → 不過，約 11 列（從嚴計 ≥5）
- chat-image-publish 3 列：
  - R1：`worker/derivative.md`「COMMIT 錯曖昧就不做不可逆動作」。原文：「PLAN 規則對照沒列成 gateway 的套用項」。
  - R5：`internal/derivative/CLAUDE.md` §刪除⑤。
  - R7：`backend-golang/CLAUDE.md`「同 tx 不關 check-then-act」。
- age-gate：0 列。
- character-intro-page 8 列：
  - R5：`age-gate.md`。
  - R7：`derivative-chat-publish.md:39`。
  - R10：`angular-workspace/CLAUDE.md` 的「何時重讀」條款。
  - R12：`INVARIANT[derivative-parent-visible]`。
  - R28：`a11y.md:15`。
  - R29：原文「規則對照只列 aria-disabled，沒對照 `character-portrait-pair.md:23`」。
  - R31：`dom-testing.md:38`。
  - R33：`derivative-create-grid-viewer.md:27`。
  - 另有 R8：規則對照有對到片，但矩陣沒承接（不計入 8 列）。
- 對基線：10-17 檢討 4 包 19 列約 6 列（32%）；樣本 30 列約 11 列（37%）。

③ 每包表格 ≤約 20 列，標「不相關」被 PLAN 審查或第 6 階段推翻的 ≤1 條 → 過
- 表格 22／21／23 列；其中「不相關」列 7／6／2。
- chat-image-publish 被推翻 1 條：`worker/derivative.md` 標「不相關：§二創影片 job-per-tick」，但 COMMIT 曖昧那條規則就寫在這一節第 13 行，第 7 階段 HIGH R1 指的正是它。
- age-gate 被推翻 1 條：`a11y.md` 標「不相關：本包不新增或移動焦點行為」，第 6 階段 L3 confirmed：本包讓隱藏的「暂停动画」可聚焦鈕出現在每個成年人的 18+ 收藏卡上。
- character-intro-page：0 條。

判定：沒用
處置（判準原文）：① 或 ② 不過→改成第 6 階段開工前由驗證員對照、撤掉 PLAN 這條；③ 太長→收窄命中範圍（例如只列規則檔、不列子目錄 CLAUDE.md）。
驗證員意見：
- ② 的分類是我逐列讀「為什麼沒攔」判的。從嚴只算原文明說「規則對照／PLAN 沒套用」的，也有 CIP R1、R5 和 intro R7、R29、R8，已超過 2。
- 表格本身照做了。失效點在「標了套用或不相關之後，測試矩陣沒有承接那條規則的格」。所以改成驗證員對照時，應該拿規則去對測試矩陣，而不是再填一張表。
- 11-11 後的包仍常出現「同形規則早就寫在 X」（email-signup-notice R2「同形狀規則已在 `auth-pages.md`，沒套到換步驟」、bond-entry R11、journey-scene-voice R1「`journey.md` 已出現過兩次」），看不到改善。

## [48] 拆包每一刀寫明換到什麼＋驗證帳欄（10-17）
樣本：10-17 後第一個多包大功能 journey-revamp（SPEC §0.2 四包，10-25）。另補看後兩個：explore-revamp（三包，10-30）、portrait-prompt-revamp（ROADMAP 三包，11-05）。

判準「每刀都有理由、驗證帳有填；若每刀都填③或填了也沒合過任何一包＝判準太鬆」→ 大致過
- journey-revamp：
  - 理由：四刀都有「拆這一刀換到什麼」，分別是 ①③、②、①③、②，不是全③。
  - 合包：第 3 階段 owner 把四包合成兩包，理由是「固定驗證成本 ×2 而非 ×4」（SPEC §1 第 2 題）。
  - 驗證帳：SPEC 包表沒有驗證帳欄；PLAN §6.2「整包驗證帳」逐項寫了最低證明層與次數，但只有包 1。
- explore-revamp：三刀理由 ①③、②③、③。驗證帳寫在各包規格裡（SPEC:331「走一趟 2 次＋owner 試用 1 次；prod 查詢 0」、SPEC:457「…部署後 prod 查詢 1 次」），包表本身沒有這一欄。
- portrait-prompt-revamp：ROADMAP 包表有「這一刀換到什麼」和「驗證帳」兩欄，三包都填了。owner 11-05 定包 1 不再內拆（「省一輪審查與收斂」）。

判定：有用
處置（判準原文）：若每刀都填「③」或填了也沒合過任何一包，回頭檢討判準是否太鬆。不觸發：理由有混用，也合過兩次包。
驗證員意見：第一個樣本的驗證帳沒寫在包表，只在 PLAN 補了包 1；做拆包決定時，包 2 還沒有驗證帳。到 portrait-prompt-revamp 才是完整的欄位。格式不一致，但不影響判定。

## [54] 第 2 階段「簡報前：三取向架構對照」（10-20；④ 11-05 加）
樣本：
- ①②③：10-20 後觸發、而且真的跑了的前兩包：character-intro-page（第 2 階段約 10-21，`tmp/character-intro-page/arch/{A,B,C}.md` 還在）、journey-revamp（10-25）。
- 同期（10-20～10-25）其餘完整路包：age-gate-pm-rules-v2、chat-video-publish。
- ④：11-05 後觸發的前兩包：home-loading-speed（第 2 階段 11-09）、home-banner-activity（11-10）。

① 符合觸發卻沒跑的包 0 個，跑了的方向決議有 A／B／C 各一列 → 過
- age-gate：「只拆閘、無新結構」，不觸發。
- chat-video-publish：「有可照抄的既有模式」。10-20 版的觸發條文（`git -C ~/.claude/skills/seven-phase show 26f12d4:phases/2-discuss.md`）明列「研究已找到可照抄的既有模式」不觸發，合規。
- journey-revamp：SPEC §0.4 否決表裡 A、C、B 原樣各一列。
- character-intro-page：A、B 寫在 D1 列的否決欄，C 寫在決議欄。三個都有，但格式不是各一列。

② 兩包裡至少一包：選定方案不同於原推薦，或否決理由有 RESEARCH 沒寫的取捨 → 過，兩包都「是」
- journey-revamp：是。SPEC §0.4 寫「取向 C（主 session 原推薦）… owner 選 B」。
- character-intro-page：是。選的是 C，和 RESEARCH C2／C8 推的方向一致；但否決理由裡「告別硬刪後私人副本比對話活得久、回填約 2 萬列」「DB VIEW＋單一 WorkDetail 約 5,500–7,000 行」這些取捨，RESEARCH 裡 grep 告別／硬刪／回填／VIEW 都是 0 命中。

③ 三顆合計 ≤ 該包總花費 5% → 判不了
- `taskcost.py --slug character-intro-page` 和 `--slug journey-revamp` 都回 main $0、sub $0：10 月 transcript 已過保留期。
- 連 11-09 的 home-loading-speed、home-banner-activity 也回 $0（data quality: unpriced 8540），taskcost 對主 session 的歸屬本身有問題。
- 旁證（不是樣本）：`retros/2026-12-02-measure/agentcost21.out` 近 21 天 code-architect 31 顆、$65.84，每顆 $2.12；三顆約 $6，低於同期任何完整路包總額的 5%。

④ 比較表固定欄（定死的決定、路徑數、舊路徑何時刪、新概念數）→ 不過
- home-loading-speed：沒照做。SPEC 否決表只有理由欄，SPEC、RESEARCH、PROGRESS 裡 grep「定死／新概念／路徑數」都是 0。
- home-banner-activity：有欄位，但沒改變推薦（判「否」）。
  - 有的欄位：「這個任務會定死的決定與日後改選的代價」表，加上「路徑數…新概念 6 個」。沒有寫舊路徑何時刪，因為沒有被取代的路徑。
  - B 的否決理由用了「多出的四樣都沒有 owner、PM 或 BACKLOG 的句子要求」。
  - 但推薦的改變（撤回主 session 原推薦的固定欄位混合案）來自三家外審，不是來自這些欄位。

判定：部分有效
處置（判準原文）：① 不過＝沒執行，改成看板或 checkpoint 檢查；② 兩包都否＝三顆只在重述主 session 的想法，撤回或縮成「owner 與主 session 分歧時才派」；③ 不過＝收緊交件或改兩顆（A／B）；④ 兩包都否＝欄位只是重述，撤回。
驗證員意見：
- ①② 都過，三顆 code-architect 本身有用。
- ④ 一包沒照做、一包有欄位但沒改變推薦，照字面接近「兩包都否→撤回欄位」。但 home-loading-speed 屬於沒執行，不是欄位沒用。撤回前可以再看一包（affinity-denumeric，比較表在 RESEARCH）。
- ③ 要量得到，得修 taskcost 的主 session 歸屬，或在第 2 階段結束時把 code-architect 花費記進 PROGRESS（transcript 約 30 天就清掉）。

## 總表
| 列 | 判定 | 一句理由 |
|---|---|---|
| 41 | 有用 | 兩包差異表都在第 3 階段前完成且每列有處置，照做列全對到片；第 5 階段 0 翻案，對齊修片 2／0（基線翻案 1＋7 片） |
| 42 | 部分有效 | 大包的無測試占比 10%／16%、點名編號都存在；但 character-intro-page R7 是「審查點到、測試只蓋一臂」，和基線同形 |
| 44 | 有用 | 三包都不是全接受、起草欄沒有主改成接受；但樣本後漂移：arc-stage-pacing 全接受，主 session 3 次把草稿改成接受 |
| 45 | 沒用 | 樣本裡的方向翻案（journey-scene-layer 1 次）比基線（0）多；歸因弱，觸發器在樣本裡實際沒發動過 |
| 46 | 部分有效 | 「本該攔＝PLAN」條數 7、8，與基線 7、8 相同，沒降；codex／grok 在兩包都有獨家被採納，agy 兩包都沒跑 |
| 47 | 沒用 | 表格與 `--check` 都照做，但「規則早有、PLAN 沒套用」約 11 列，遠超上限 2，比例也不比基線 32% 好 |
| 48 | 有用 | 每刀有理由、理由混用；拆包理由兩次促成合包（4→2、包 1 不內拆）；驗證帳格式到第三個包才完整 |
| 54 | 部分有效 | ①② 過（兩包都有 RESEARCH 沒寫的取捨或改選）；③ transcript 已清、判不了；④ 一包沒照做、一包欄位沒改變推薦 |

計數：有用 3（41、44、48）、部分有效 3（42、46、54）、沒用 2（45、47）、未達標 0、判不了 0（54 的 ③ 單條判不了）。
