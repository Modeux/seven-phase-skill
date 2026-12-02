# 驗收判定 A（列 36, 37, 38, 39, 40, 43, 51, 52, 53, 56, 59）— 2026-12-02

共同限制（先讀）：
- `~/.claude/projects` 頂層 transcript 最早只到 11-02（10-20～11-01 的 session 檔已被清掉，只剩之後還被寫過的檔與 subagent 檔）。`tmp/<slug>/` 下 11-10 以前的任務，是 11-10 15:01 從 worktree 複製過來的，大多只帶 `.md`，`*.status.json`、`summary.json`、`*.out` 都不在。所以 10-20～11-01 的樣本，只能靠 committed 任務紀錄（`accept.py show` 取回）加上 tmp 留下的 md 產物。
- 輔助腳本都放在 scratchpad：`vA_tx.py`（抽 transcript 裡的工具呼叫）、`vA_agystat.py`／`vA_grokstat.py`（抽 transcript 印出過的 status JSON）、`vA_checktree.py`、`vA_ctprobe.py`、`vA_uilane.py`、`vA_tslint.py`、`vA_fedur.py`。

## [36] 第 6 階段 agy 跑不動交 owner 手動跑、不換鏡頭替補（10-29）
樣本：「下一個有 agy 的第 6 階段」＝ explore-revamp 包 1（11-01，規則 commit `d488763` 10-29 18:24 之後第一個）。另外補看之後 4 個有 agy 的第 6 階段：explore-revamp 包 2（11-02）、journey-revamp 包 2（11-02）、character-intro-pm-r2（11-03）、explore-revamp 包 3（11-03），用來判 ②③，因為事件 1 沒有走到手動那條路。
① 每份 agy 材料都有 rc 0 status，而且沒有「agy 沒跑、改派替補」→ **不過（範圍窄）**。agy-A 87KB、agy-B 73KB 都用 CLI 跑完：tmp `explore-revamp/review/lane-agy-{A,B}.md` 分別是 27KB 和 24KB；d787ec01 transcript 裡的目錄列表看得到 `lane-agy-A.status.json` 與 `lane-agy-B.status.json`，REVIEW 把兩路判為 acked。但 `git show dab5b7bfa:.claude/PRPs/plans/explore-revamp/REVIEW.md` 第 30 行寫「文件 diff 沒有進 agy，改由 comments-docs、codex、grok 覆蓋」。當時的規則 `external-review.md@d488763` 第 16 行明訂 agy 材料要含「文件 diff」，所以這是把 agy 的文件那一份換成別的鏡頭替補。之後 4 個第 6 階段沒有再出現替補：CLI 卡住或逾時的份都交 owner 手動跑，transcript 抽出的 status 是 `manual=True rc=0`，包括 review2 agy-rest、journey agy-b、character-intro agy-all、review3 agy-rest。journey-diary-redesign（11-06）遇到 429 時記「沒跑」，等 owner 決定，也沒有替補。
② 手動的份有落檔、reviewcov 收得到、地圖有來源 → 過。落檔：`tmp/explore-revamp/review2/lane-agy-rest.md` 26.6KB、`review3/lane-agy-rest.md` 12.4KB、`tmp/character-intro-pm-r2/review/lane-agy-all.md` 20.3KB。我今天重跑 `laneyield.py --review <commit 取回的 REVIEW> --strict`，兩個任務都 exit 0，來源表裡有 agy-rest（12 條）和 agy-all（8 條）。
③ 交 owner 手動的份，在 checkpoint 列了路徑與大小 → 過。包 2 PROGRESS（`d60f25fe6`）寫了「`packet-agy-rest.md`（468→325KB）交 owner 手動跑」；journey 包 2 PROGRESS（`da0a4eabd` 第 75 行）寫了「`tmp/journey-revamp/pkg2/review/agy-b/packet.md`（83KB）」。
判定：部分有效
處置（判準原文）：① 不過＝規則沒被執行，回來跟 owner 確認是不是還要 agy
驗證員意見：不過的只有事件 1 的「文件 diff 不送 agy」這一份。之後 4 輪 CLI 卡住都照手動路走，所以要問 owner 的是「agy 包要不要含文件 diff」，不是「還要不要 agy」。

## [37] agy 材料上限 90KB＋`--print-timeout 20m`＋timeout 判 124（10-29）
樣本：commit `f0ed025`（10-29 16:26）之後最先的 4 次 agy CLI 跑：explore-revamp 包 1 的 agy-A、agy-B（11-01），包 2 的 agy-1、agy-2（11-02）。「次」照基線的算法，指單次 CLI 跑。
① 4 次裡至少 3 次 rc 0 且 secs ≤900 → 過，4/4。agy-A 和 agy-B：REVIEW 判 acked（status 不是 failed），依序跑，packet 11:11 產出，報告 11:22 與 11:32 落檔，各約 ≤660s 和約 600s（由檔案時間推算，status 原檔沒留下來）。agy-1 682s rc0、agy-2 587s rc0（d787ec01 transcript 印出的 status）。延伸看 11-02～12-01 共 90 次 CLI：78 次 rc0，rc0 的最長 840s；其餘是 rc3 ×10（約 10 秒就失敗，額度問題）、rc124 ×1、rc2 ×1（材料過大不跑）。
② 沒有任何一次超過 20 分鐘還在等 → 過。唯一一次逾時是 journey-revamp 包 2 的 agy-b，跑到 1208s 被 timeout 收掉，rc124。11-03 character-intro be2 卡住，約 7 分鐘時人工停掉，也沒有等滿 20 分鐘。
③ rc124 那次的半截答案沒被當報告收 → 過。journey 包 2 的 REVIEW 寫「agy-b CLI 逾時（rc 124），待 owner 手動跑」，之後落的是 `manual: true` 的 lane-agy-b.md（`da0a4eabd` PROGRESS 第 28 行），transcript 也有 status `08:30Z rc=0 manual=True`。
判定：有用
處置（判準原文）：① 不過→再降上限或改依片拆包
驗證員意見：CLI log（`~/.gemini/antigravity-cli/log/`）最早只到 11-25，`stream idle timeout` 的計數做不了。另外，現在主要的失敗是 rc3 的額度錯（10 次），不是卡死。

## [38] 修→重走迴圈停損（10-19）
樣本：10-19 之後最先兩個有 UI 的完整包：age-gate-pm-rules-v2（第 5、7 階段，10-20～21）、character-intro-page（第 5、7 階段，10-26～28）。
① 每包修後重走 ≤3 輪 → 過。age-gate：第 5 階段只走一趟、沒有重走，第 7 階段重走 r2 一輪（`tmp/age-gate-pm-rules-v2/walk/r2/walk-report.md`）。character-intro-page：第 5 階段 r1 → FX1～FX4 → 重走 r2 一輪（`accept.py show` 取回 `725a42cee` PROGRESS 第 130 行，有 `walk/{A,B,C}/r2/run/summary.json`），第 7 階段 r3 一輪（`tmp/character-intro-page/walk/r3/report.md`），之後 S-N1 只重跑 r3new 套件 4 支。基線是 10 輪，這裡每階段都是 1 輪。
② 走查的「低」都進 BACKLOG／checkpoint、沒有開修片 → 過，有 1 處偏差。character-intro-page 的低進了 BACKLOG（PROGRESS 第 137、207 行）。age-gate 第 7 階段低 3 進 BACKLOG（第 56 行）。偏差是 age-gate 第 5 階段走一趟的 L1（18+ 縮圖不看 `media_gate`、與 INVARIANT 矛盾），由主 session 直接修（第 90 行）。這不是派出去的修片，但也沒有進清單。
③ 觸發迴圈條件時有外部討論報告＋停損 AskUserQuestion → 沒受測，兩包都沒觸發。
判定：有用
處置（判準原文）：任一不過→回來跟 owner 檢討門檻
驗證員意見：③ 從沒觸發過，停損那一半還沒被驗證。兩包的規模也比 journey-scene-layer 小，輪數少不能全歸功於規則。

## [39] 修片進場門檻：會紅的指令＋觸發表＋3–5 個假設（10-19）
樣本：10-19 之後最先兩個有「中」以上行為 bug 修片的包：age-gate-pm-rules-v2 的 FX-fe（R1 MEDIUM；FX-char、FX-deriv 只補測試或註解，FX-sw 是新功能，不算），以及 character-intro-page 的 FX1～FX4（第 5 階段）和 S-LB1、S-LB2、S-HOST、S-DER、S-VIS、S-N1、S-AP（第 7 階段）。
① 每個行為 bug 修片都有「指令、觸發表幾列、修後幾列符合預期」那一行 → 過。FX-fe：「指令＝vA 探針兩支…觸發表 38/38」（`0ed68c29f` PROGRESS 第 54、69 行）。FX3 11/12、FX1 13/14、FX2 全綠＋WebKit 12/12、FX4 11/12（`725a42cee` 第 123～126、135 行）。S-LB1 13 列、S-N1 7 支、S-AP 45 列寫在 PROGRESS。S-LB2、S-DER、S-VIS 的 PROGRESS 沒寫列數，但 `tmp/character-intro-page/converge/fix/*-brief.md` 有會紅的指令加觸發表草稿，`*-report.md` 有修後重跑結果（例如 S-DER-report 第 87 行「觸發表各列 PASS、沒有一列由綠變紅」）。
② 同一塊 ≤2 輪，而且沒有「觸發表原本綠、被修法弄紅」的中以上新 bug 流到重走 → 字面過。S-HOST 第 2 輪只改 spec，2 輪；其餘都是 1 輪。但 r3 的「中 N1」是 S-HOST 新加的 L17 失敗列造成的（按「重试」後焦點掉到 body），由修法帶出來、流到了重走。它不在任何觸發表上（`S-HOST-brief.md` 第 86～95 行的草稿沒有這格），所以不符合「原本綠被弄紅」的字面條件。之後 S-N1 一輪修好。
③ tdd-guide 中位牆鐘增加 ≤5 分（基線 19.5）→ 過。`tmp/accept/2026-12-02/row-39-1.out` 的近 14 天中位是 19.1 分（n=213）。樣本期（10-21～28）的 transcript 已經清掉，量不到。
判定：有用
處置（判準原文）：① 不過＝門檻沒被執行，改成收件時的機械檢查；② 不過＝門檻沒用，撤回、改回「修第二次才列表」；③ 不過＝把觸發表限縮到修片碰到的那一塊
驗證員意見：N1 這種「修法新加的 UI 本身有缺陷」不在觸發表能抓的形狀裡，靠的是重走的焦點探針抓到。

## [40] checktree 拿掉 differs 20 筆上限（10-18）
樣本：10-18 之後 checktree 回報超過 20 筆 mismatch 的事件。第一次是 11-02 explore-revamp（25 筆、94 筆），但兩次呼叫端都接了 `| head -12`／`| head -20`，從輸出看不出有沒有印全。取完整輸出的兩次：11-17 expression-loop-recipe（b479328c）、11-17 summary-fix（e33dae19）。另外做了一個探針。
① 印出的 differs 行數＝標頭的 `mismatches N` → 過。expression 26/26、summary-fix 28/28（`vA_checktree.py` 掃 transcript）。探針 `vA_ctprobe.py` 做 25 個不符：`checked 25, mismatches 25`，differs 行 25。原始碼 `checktree.py` 第 46～48 行也是 `for b in bad` 全印。
判定：有用
處置（判準原文）：（判準沒寫處置）
驗證員意見：上限是在腳本裡拿掉了，但呼叫端自己 `| head` 又會截回去（11-02 那兩次）。合回清單如果從截斷的輸出取，還是會漏。建議收件配方禁止對 checktree 輸出接 head。

## [43] 重走硬條件：沒有 summary.json 不派、不新寫 runN.mjs（10-19）
樣本：10-19 之後最先兩次有套件的重走：age-gate-pm-rules-v2 的 r2（10-21，第 7 階段，派 ui-lane-reviewer），以及 character-intro-page 的 r2（10-26，第 5 階段，主 session 自己跑）。另外補看第 3 次，chat-video-publish 的 walk7（10-28）。
① 每次任務書都附 summary.json、報告裡新寫的腳本 0 支 → 一半不過。age-gate 的 `tmp/age-gate-pm-rules-v2/walk/r2-brief.md` 全文沒有 summary.json：主 session 沒有先跑套件就派了，是 agent 自己跑 `run_kit.mjs --round r2`（報告第 29～30 行），違反「沒有 summary.json 不派」。新步驟照規定加進套件（step-20～24＋`kit/sw-serve.mjs`），沒有 runN.mjs。character-intro-page r2 是主 session 親跑 run_kit，產出 `walk/{A,B,C}/r2/run/summary.json`（PROGRESS 第 130 行），只多了驅動用的 `walk/main-r2.sh` 與 `sync-wt.py`，沒有另寫步驟腳本。補看的 walk7 完全合規：任務書第 10 行附主 session 預跑的 c7 summary，報告有「套件重跑」與「這輪新驗」兩節，新步驟加進套件。
② 中間輪沒有修片外的抽樣、checkpoint 前有一次 → 過。character-intro-page r2（中間輪）只跑 fx／repro 加整份套件；r3（checkpoint 前）有「抽樣回歸 A 14/19、B 26/33、C 14/16」。age-gate r2 本身就是 checkpoint 前那一趟。
③ 第 6 階段沒有「中間輪沒探索而流出」的中以上 → 過。character-intro-page 的 REVIEW 流出分析（`725a42cee` 第 281 行起）沒有這一類。age-gate 的 r2 在第 6 階段之後，不適用。
判定：部分有效
處置（判準原文）：③ 出現一條就撤回第 2 步的刪減（① 沒寫處置）
驗證員意見：第一次重走就沒照「先跑再派」，到第 3 次（walk7）才完全照做。樣本期的派工 transcript 已經清掉，「主 session 派前有沒有跑」只有 age-gate 這一份留存的任務書可以證。

## [51] run_external 參數一進來就轉絕對路徑（10-20）
樣本：commit `2612569`（10-20 12:25）之後最先兩次有 grok 的外審：age-gate-pm-rules-v2 的 PLAN 審查（10-20 16:31→16:45）和第 6 階段審查（10-20 18:33→18:52）。
① find 零筆 → 字面不過，實際過。今天 accept-run 的 find 回 5 個檔，我放寬成 `Failed to read '` 又多掃到 15 個，逐一看過內容，全都是自我引用：讀 `run_external.py` 第 43 行 INVARIANT 註解裡的那句、讀 ACCEPTANCE／history 表格。沒有一筆是 grok 真的報錯。
② 兩次 grok 的 status 都 ok，或失敗原因不是路徑 → 過。age-gate 第 6 階段 REVIEW lane 表寫「grok｜ok-zero」（`0ed68c29f` REVIEW 第 22、34 行）；PLAN 審查 grok 交 7 條（PROGRESS 第 109 行）。tmp 有 `lane-grok.md` 15KB 和 6.3KB。之後看得到的 status：11-05～11-17 共 12 個 lane-grok status，全部 rc0。
判定：有用
處置（判準原文）：① 不過＝還有別的路徑沒 resolve，回頭查
驗證員意見：這條量測指令會撈到自己的說明文字（ACCEPTANCE、history 和腳本註解都含這句），會一直報非零。要改成只看 `ext-grok*.log`，或只看 run_external 呼叫的 tool_result。

## [52] repo hook ts-lint.py（10-20）
樣本：照字面是 age-gate-pm-rules-v2（第 7 階段末 10-21；hook 是 10-21 14:09 才 commit）和 character-intro-page（10-26～28）。這兩包的 transcript 已經清掉，階段末全閘也沒有跑 `ng lint`（PROGRESS 第 70／104 行與 `725a42cee` 第 212～216 行只有 ng test／build／pretest），所以①②量不到。改用最先「量得到」的替代樣本：②③用 10-20～11-11 的 transcript；① 用最先有記 `ng lint` 的包：voice-byteplus-preset（11-21）、email-signup-notice（11-24），bond-entry（11-26）也一併看。
① 階段末 `ng lint` 對既存基線零新增 → 過（替代樣本）。voice-byteplus-preset 第 5、7 階段都記「`ng lint frontend` 過」；email-signup-notice「All files pass」；bond-entry 有 2 錯，都在本包沒碰的 spec，基線 `8b5c9b827` 同樣有。
② `ts-lint:` 有出現 → 過。10-20～11-11 有 120 個 transcript 收到 hook 訊息，去重後 1,090 則，大多在 subagent，例如 explore-revamp 包 1 的 11-01 片樹（`vA_tslint.py`）。
③ 沒有「照提醒刪掉 import、下一步又加回來」的重工 → 過。啟發式偵測（ts-lint 報 unused → 接下來的 Edit 從 import 刪掉那個名字 → 之後同檔又加回）結果是 0 筆。no-unused-vars 佔 833 則，看起來大多是「剛加、下一個 Edit 才用」的那種，和提醒措辭預期的一致。
判定：有用
處置（判準原文）：① 不過＝hook 沒擋到，查是哪類錯；② 零次＝片樹沒裝依賴，改查 `pnpm install` 時機；③ 出現＝提醒措辭要改
驗證員意見：照字面的樣本判不了，這個判定是靠替代樣本。另外，階段末全閘到 11-20 才開始有人跑 `ng lint`，規則檔沒有把它列成必跑閘，① 的資料來源要靠自覺。

## [53] 前端片收件跑該 project 整包（10-20）
樣本：age-gate-pm-rules-v2（第 7 階段）、character-intro-page（第 5、7 階段）。
① 階段末前端整包對基線零新增紅，「收件時綠、階段末才紅」的 spec 零支 → 判不了。兩包的 PROGRESS 都寫階段末＝基線（age-gate 427 檔，唯一紅是已知項；CIP 478 檔 12,288 支，只有 app.spec 2 支＋2 個 unhandled），也有 `tmp/character-intro-page/impl/base/BASELINE.md` 這份基線產物。但階段末和每片收件的原始輸出（`*gates.summary`、`converge/gate/`）都沒留下來，age-gate 的 gate 目錄只剩 pretest.out。照規則，這只能算自述。
② 每片收件的前端整包 ≤3 分 → 樣本判不了，替代資料在當期過，現在不過。樣本期沒有記秒數，transcript 也清掉了。替代：11-01～11-05 transcript 裡 5 次 vitest 全量（498～602 檔）是 79～170s。gate.py 的 `GATE fe` 前端全量（超過 1 萬支）按十天分段：11/01-10 中位 106s、191 次中 7 次超過 180s；11/11-20 中位 121s、11/231；11/21-30 中位 148s、86/317；12/01-02 中位 199s、85/143。
判定：判不了
處置（判準原文）：① 不過＝查是哪類漏網（環境、順序）；② 不過＝整包變慢了，先查原因，再考慮挑子集
驗證員意見：要補 ①，需要一支腳本，把每片 recv 的 `gate-*-fe.out` 和階段末的 gate fe 輸出逐名比紅（recv.py 現在會留輸出）。② 照現況已經觸發處置：12-01 起中位 199s、59% 超過 3 分，套件約 1.97 萬支，加上多 session 並行，要先查原因。

## [56] 流程工具四修：reviewcov 改名 status、lane 大寫、laneyield 多輪目錄、走一趟焦點探針（11-02）
樣本：commit `718dc73`（11-02 15:34）之後最先兩個任務：explore-revamp 包 3（11-03）、character-intro-pm-r2（11-03）。
① laneyield 的 DATA error 全是地圖真有的錯 → 過，0 條。我今天跑 `laneyield.py --review <commit 90e95661a／847d04b5c 的 REVIEW> --review-dir '包 1=…' '包 2=…' '包 3=…' --no-cost --strict`，兩個都 exit 0、沒有 DATA error，大寫的 agy-A／agy-B 和三輪目錄都認得。基線是 3＋1 條誤報。
② 失敗的外審路（含改名 status）0 條漏擋 → 過。兩個任務都是 `reviewcov … --waive agy=…` 附理由，exit 0。CLI 中途停掉的 agy 份由手動的 agy-all／agy-rest 補上（PROGRESS）。11-02 之後的 tmp 找不到改名的失敗 status。`test_reviewcov`＋`test_laneyield` 89 支 unittest 全綠（含改名 status 那幾支）。
③ 走一趟每步都有焦點探針結果、第 6 階段「按下後焦點掉到 body」流出 0 → 過。兩次走一趟的 transcript 都有實際呼叫：character-intro-pm-r2 走一趟（agent-a52591ef…）有 focusProbe 137 處、`focusDrops: probe.drops` 33 處；explore 包 3（agent-a9f6199d…）的 `tmp/explore-revamp/impl3/walk3/WALK-report.md` 第 99 行寫「11 顆鈕逐顆 Enter，0 筆落 body」。第 6 階段的 R2 是「跨 840px 改寬度」才掉 body，不是按下觸發，後來另立規則（11-03）。第 7 階段收尾 F2（續購卡 ✕）是 R1 修法新加的面，被 walk7 探針抓到。
判定：有用
處置（判準原文）：③ 沒帶＝規定沒被讀到，改成 `run_kit.mjs` 每步自動跑
驗證員意見：探針只按 Enter，改寬度那一類（R2）抓不到，這已經由列 57 處理。explore 包 3 的報告是「每顆鈕」而不是「每支 step」一筆，形式和判準字面不完全一樣。

## [59] ui-lane-reviewer 省 token 四修（11-03）
樣本：commit `43cd04b`（11-03 03:59Z）之後最先兩次 ui-lane-reviewer：11-03T04:39Z character-intro-pm-r2 第 6 階段 lane-ui（wf_8ac03909）、11-03T04:42Z explore-revamp 包 3 第 6 階段 UI lane（agent-a7d7d45d…）。
① 每次 Bash 輸出 ≤9 萬字元、單筆超過 1.5 萬 ≤1 → 總量不過，單筆過。兩次分別是 215,961 和 134,001 字元，Bash 113 次和 77 次；超過 1.5 萬的都是 0 筆，最大的是 `cat brief` 約 1.1 萬（`vA_uilane.py`）。同樣算法下，改動前 9 次（11-01～03）中位約 28.7 萬，降了 25～53%，但離 9 萬還遠。之後到 11-10 的 38 次，總量 3.9 萬～53.7 萬，大多在 15～30 萬。
② 峰值 context 中位 ≤20 萬 → 不過。兩次是 30.9 萬和 25.1 萬，中位 28 萬；之後 38 次大多 25～50 萬。
③ 品質不退 → 過（有但書）。這兩次是第 6 階段 lane 報告，依 `walk-kit.md` 第 72 行，「這輪新驗」那一節只出現在重走報告，這裡不適用。改看產出：`tmp/explore-revamp/review3/lane-ui.md` 6 條（2 中）、`tmp/character-intro-pm-r2/review/lane-ui.md` 3 條（1 高）。兩包 REVIEW 的流出分析裡沒有「看了截圖因裁太小漏掉」的條目（grep 截圖／裁）。截圖 Read 每次 30～42 張，和基線約 30 張差不多。
④ 沒有因白名單少工具而卡住 → 過。兩次都沒有 `No such tool`，plugin 工具使用 0。
判定：未達標
處置（判準原文）：① ② 不過＝規則沒被照做，查是哪類輸出再收緊；③ 不過＝撤回截圖裁切那條；④ 出現＝補回那個工具
驗證員意見：「單筆大輸出」那條規則有效，從約每次 1 筆降到 0。總量是被很多筆 5～11k 的 `sed -n`／`cat` 原始碼片段堆起來的，要壓總量得從呼叫數或改寫檔交接下手。我的量法和 11-03 的基線（17.6 萬）不一定同口徑，同口徑的改動前中位是 28.7 萬。

## 總表
| 列號 | 判定 | 一句理由 |
|---|---|---|
| 36 | 部分有效 | 第一個第 6 階段把 agy 的文件 diff 換給別的鏡頭；之後 4 輪 CLI 卡住都照手動路走、落檔、標路徑大小 |
| 37 | 有用 | 改後前 4 次 CLI 都 rc0 且 ≤11 分；延伸 90 次中 78 次 rc0、最長 840s；唯一 rc124 的半截沒被收 |
| 38 | 有用 | 兩包每階段只重走 1 輪（基線 10）、低進 BACKLOG；停損條件沒觸發過 |
| 39 | 有用 | 行為修片都有指令＋觸發表＋修後結果，≤2 輪；tdd-guide 中位 19.1 分 |
| 40 | 有用 | 完整輸出兩次 26/26、28/28，探針 25/25；呼叫端自接 head 仍會截 |
| 43 | 部分有效 | 第一次重走沒有 summary.json 就派；第二次主 session 親跑合規；第三次 walk7 完全照做 |
| 51 | 有用 | 沒有一筆真的 grok 路徑錯；find 撈到的 5 筆都是自我引用；改後兩次 grok 都 ok |
| 52 | 有用 | 替代樣本：hook 在 120 個 transcript 觸發、0 筆刪了又加的 import 重工、ng lint 零新增；照字面的樣本判不了 |
| 53 | 判不了 | 樣本的閘輸出與 transcript 已清；替代資料當期 ≤3 分，但 12-01 起中位 199s、59% 超過 3 分 |
| 56 | 有用 | laneyield strict 0 DATA error，失敗路都有 waive 理由，走一趟有焦點探針、按下型流出 0 |
| 59 | 未達標 | 單筆大輸出歸零，但 Bash 總量 13～22 萬、峰值 context 25～31 萬，都超過門檻 |

計數：有用 7、部分有效 2、未達標 1、判不了 1、沒用 0。
