# 任務：外部檢視一套 AI 輔助開發流程（只給事實，請直說）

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

## 材料在哪裡
你的工作目錄底下有 `material/`，自己讀需要的；不需要執行任何指令、不要改任何檔案。
- `material/SKILL.md`：流程總綱（先讀這份）
- `material/phases/`：每一階段的做法（1–7、精簡路 lean、bug 入口、跨任務檢討 retro）
- `material/references/lanes.md`（審查路數怎麼定）、`external-review.md`（外部審查配方）、`scripts.md`（腳本索引）
- `material/assets/`：派工用的任務書範本
- `material/data/`：量測原始輸出與取證檔（下面「量測」一節是它們的節錄）

檔案清單與大小：
- `material/SKILL.md`（29,434 bytes）
- `material/phases/1-research.md`（5,197 bytes）
- `material/phases/2-discuss.md`（5,169 bytes）
- `material/phases/3-interview.md`（4,969 bytes）
- `material/phases/4-plan.md`（13,797 bytes）
- `material/phases/5-implement.md`（10,060 bytes）
- `material/phases/6-review.md`（10,172 bytes）
- `material/phases/7-converge.md`（12,917 bytes）
- `material/phases/bug.md`（8,149 bytes）
- `material/phases/lean.md`（4,321 bytes）
- `material/phases/retro.md`（4,013 bytes）
- `material/references/lanes.md`（11,698 bytes）
- `material/references/external-review.md`（7,100 bytes）
- `material/references/scripts.md`（10,573 bytes）
- `material/assets/checkpoint.md`（3,337 bytes）
- `material/assets/converge-brief.md`（5,123 bytes）
- `material/assets/fixplan.md`（5,522 bytes）
- `material/assets/plan-review-brief.md`（6,430 bytes）
- `material/assets/review-brief.md`（4,246 bytes）
- `material/assets/synth-brief.md`（4,662 bytes）
- `material/assets/walk-kit.md`（11,748 bytes）
- `material/data/verdicts.out`（1,800 bytes）
- `material/data/demand.out`（836 bytes）
- `material/data/checkpoints.out`（5,312 bytes）
- `material/data/checkpoints2.out`（1,652 bytes）
- `material/data/agentcost35.out`（5,182 bytes）
- `material/data/laneyield18.out`（25,517 bytes）
- `material/data/leadtime.out`（6,327 bytes）
- `material/data/taskcost35.out`（10,533 bytes）
- `material/data/B1-escapes.md`（17,370 bytes）
- `material/data/B2-escapes.md`（18,364 bytes）
- `material/data/A-pm-returns.md`（25,473 bytes）
- `material/data/lows.out`（6,070 bytes）

# 量測（2026-10-10～11-10，31 天）

以下都是腳本輸出或取證檔的原文節錄，沒有加判讀。原始檔在 `material/data/`（讀得到檔案的話）。

## A. 花費（API 等價金額，美元）

依需求類型（`demand.out`；左欄金額、佔比、類型、該類最貴的任務）：
```
  8916  54.4%  新功能（其餘）   top: explore-revamp 1229, age-gate-unify 982, character-intro-page 902, portrait-prompt-revamp 696, voice-byteplus 606
  4369  26.7%  旅程（旗標未開）   top: journey-revamp 1822, journey-scene-layer 707, journey-entry-and-home 556, journey-choice-grammar 379, journey-diary-redesign 264
  1229   7.5%  PM 退回   top: character-intro-pm-r2 361, age-gate-pm-rules-v2 266, pm-feedback-3 214, pm-feedback-4 213, pm-feedback-2 91
  1128   6.9%  流程本身（檢討、工具、探針、未歸屬）   top: (none) 626, pm-acceptance 73, backlog-1109 72, progress 56, pm 48
   737   4.5%  缺陷／事故／效能修正   top: home-loading-speed 213, message-retention-restore 111, db-statement-timeout 104, expression-reaction-gates 96, breaker-slow-failures 87
 16379  total (rows read 120)
```

依 subagent 種類（`agentcost35.out`；n＝派出顆數，turns／first k／last k＝每顆的回合數與首末回合 context 千 token 中位，`[wf]`＝用 Workflow 扇出的那一批）。subagent 合計 $10,618，其餘約 $5,760 是主對話；三個外部模型 CLI 的費用不在這張表：
```
type                                                           n        $  share    $/n  turns first k  last k  effort
tdd-guide                                                    484  3453.18  32.5%   7.13     77      22     274  {'high': 41431}
ui-lane-reviewer                                             122  1219.17  11.5%   9.99    114      29     364  {'xhigh': 14995}
lane-reviewer [wf]                                           112   854.86   8.1%   7.63     87      21     362  {'xhigh': 9546}
doc-slice                                                    141   607.26   5.7%   4.31     50      22     240  {'high': 7912}
pr-test-analyzer [wf]                                         47   467.86   4.4%   9.95    111      21     362  {'xhigh': 4664}
converge-verifier [wf]                                        60   455.56   4.3%   7.59     77      30     351  {'xhigh': 4630}
converge-verifier                                             56   430.30   4.1%   7.68    106      30     342  {'xhigh': 5761}
code-explorer                                                120   419.11   3.9%   3.49     49      23     239  {'high': 5913}
general-purpose                                               49   358.67   3.4%   7.32     75      50     311  {'xhigh': 3133, 'high': 206, 'max': 378}
comment-analyzer [wf]                                         65   352.60   3.3%   5.42     56      22     348  {'high': 3482}
lane-reviewer                                                 33   264.97   2.5%   8.03     93      20     402  {'xhigh': 2635}
planner                                                       18   221.77   2.1%  12.32    116      21     507  {'xhigh': 1864}
quick-task                                                   318   207.02   1.9%   0.65      7      20      73  {'high': 3783}
security-reviewer [wf]                                        33   185.94   1.8%   5.63     70      23     299  {'xhigh': 2325}
ui-lane-reviewer [wf]                                         15   156.04   1.5%  10.40     97      28     375  {'xhigh': 1590}
database-reviewer [wf]                                        23   142.26   1.3%   6.19     81      23     298  {'xhigh': 1795}
silent-failure-hunter [wf]                                    44   138.08   1.3%   3.14     46      21     217  {'high': 1894}
typescript-reviewer [wf]                                      35   135.64   1.3%   3.88     51      23     255  {'high': 1144, 'xhigh': 533}
blind-judge                                                  180   129.01   1.2%   0.72      4       5      51  {'high': 556, 'xhigh': 291}
go-reviewer [wf]                                              36   128.53   1.2%   3.57     48      22     236  {'high': 1725}
code-architect                                                27    97.18   0.9%   3.60     28      20     171  {'xhigh': 1084}
a11y-architect [wf]                                           12    66.70   0.6%   5.56     57      24     292  {'xhigh': 595}
fork                                                           8    35.26   0.3%   4.41     48      44     197  {'high': 227, 'xhigh': 202}
None                                                           3    19.33   0.2%   6.44    106      91     490  {'xhigh': 177, 'high': 106}
performance-optimizer                                          1    12.54   0.1%  12.54    128      25     412  {'xhigh': 128}
（其後 12 種各 <$13，略）
total $10617.87 across 2073 agents (18 project dirs)
data quality: unpriced 79  no_usage 0  no_message_id 0  bad_json 0  no_timestamp 0
```

## B. 審查與收斂（18 個任務包；`verdicts.out`）

rows＝審查去重後的發現條數，fp＝收斂判為 false positive，conf＝確認；H／M／L＝確認條目的最終嚴重度 HIGH／MEDIUM／LOW；fixed／backlog／accept＝處置。注意檔內兩行 TOTAL 的 fixed／accept 不一致（896／25 與 856／65），原樣附上：
```
task                         rows  fp conf    H   M   L   fixed backlog accept
age-gate-unify                 69   0   69   10  22  37      53      14      2
character-intro-page           85   3   82    4  20  58      64      16      2
character-intro-pm-r2          40   2   38    3  15  20      35       2      1
chat-history-loading           49   2   47    1  16  30      42       5      0
chat-image-publish             53   3   50    0   7  43      47       2      1
chat-video-publish             24   1   23    0   8  15      22       1      0
db-statement-timeout           39   0   39    0  11  28      30       6      3
derivative-public-reuse        54   0   54    1  11  42      53       1      0
explore-revamp                161  13  148    2  33 113     127      17      4
expression-reaction-gates      17   0   17    0   5  12      13       2      2
journey-diary-redesign         55   3   52    1  19  32      37      11      4
journey-revamp                 57   1   56    2  15  39      42      14      0
journey-scene-layer            74   2   72    1  30  41      62      10      0
message-retention-restore      26   1   25    0   4  21      22       2      1
pm-feedback-3                  65   8   57    0  25  32      47       9      1
pm-feedback-4                  42   1   41    0  13  28      37       4      0
portrait-prompt-revamp         66   4   62    2  17  43      50       9      3
voice-byteplus                137   5  132    3  55  74     113      18      1
TOTAL                        1113  49 1064   30 326 708     896     143     25
severity x disposition: H:accept=2  H:backlog=5  H:fixed=23  L:accept=49  L:backlog=126  L:fixed=533  M:accept=14  M:backlog=12  M:fixed=300
TOTAL                        1113  49 1064   30 326 708     856     143     65
```

各審查路的產出（由 `laneyield18.out` 的 18 張表機械加總，名稱同類合併：tests＝test／tests-*／pr-test，comments＝comment*，spec＝spec*，ts＝ts*／typescript，agy＝agy*，db＝database）。R＝MEDIUM 以上的條目、L＝LOW；「獨家」＝只有這一路報；「確認」＝收斂驗證後成立。codex、grok、agy 是外部模型，其餘是 Claude subagent：
| 審查路（同類合併） | 出現在幾包 | R | R 確認 | 獨家 R | 獨家 R 確認 | 佔獨家確認 | L | 獨家 L |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| tests | 18 | 77 | 77 | 58 | 58 | 25% | 89 | 82 |
| comments | 18 | 104 | 104 | 41 | 41 | 18% | 210 | 163 |
| a11y | 9 | 41 | 41 | 25 | 25 | 11% | 59 | 48 |
| silent | 18 | 48 | 48 | 18 | 18 | 8% | 64 | 39 |
| ui | 15 | 40 | 40 | 18 | 18 | 8% | 58 | 39 |
| spec | 18 | 69 | 68 | 12 | 11 | 5% | 91 | 51 |
| timing | 17 | 44 | 43 | 11 | 11 | 5% | 86 | 50 |
| impact | 17 | 54 | 54 | 10 | 10 | 4% | 68 | 39 |
| ts | 16 | 45 | 44 | 10 | 9 | 4% | 43 | 17 |
| security | 16 | 26 | 26 | 9 | 9 | 4% | 31 | 24 |
| agy | 11 | 56 | 49 | 11 | 7 | 3% | 75 | 38 |
| codex | 18 | 33 | 32 | 7 | 6 | 3% | 32 | 19 |
| db | 12 | 18 | 18 | 4 | 4 | 2% | 33 | 17 |
| go | 16 | 28 | 28 | 2 | 2 | 1% | 40 | 15 |
| grok | 9 | 22 | 22 | 1 | 1 | 0% | 11 | 5 |
| cost | 1 | 4 | 4 | 1 | 1 | 0% | 4 | 1 |
| perf | 1 | 0 | 0 | 0 | 0 | 0% | 5 | 3 |
| 合計 | 18 | 709 | 698 | 238 | 231 | 100% | 999 | 650 |

LOW 條目的組成（`lows.out` 開頭；18 包的 LOW，同一條可同時屬於多類）：
```
L rows in maps: 572
  code behaviour / other: 242 (42%)
  comment / doc wording: 188 (33%)
  test quality: 98 (17%)
  touches an important surface (keyword): 97 (17%)
  a11y / UI detail: 44 (8%)
verdict rows found for L ids: 535  -> other 298, backlog/record 122, fixed 109, false positive 6
of the important-surface L rows: other 37, backlog/record 22, fixed 17
```

## C. 流到使用者／PM／正式站的缺陷（`B1-escapes.md` 10-05～10-21、`B2-escapes.md` 10-27～11-10）

兩份取證合計：行為缺陷流出 8 筆＝B1 的 #1 ＋ B2 的 E1–E6、E8（B1 #2 是 owner 隔天改主意、B2 E7 查不到誰先發現，都不計）。「流出」＝第一個發現者不是審查、走一趟、測試或 agent 研究。「流程前」＝引入日早於 2026-09-01。

B1 流出列 #1（去掉證據欄）：
| # | 修正 commit／任務 | 症狀（白話） | 誰先發現 | 根因一句 | 引入 commit 與日期 | 引入時審查 | 潛伏天數 | 漏網類別 | 最早能攔的閘 |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `aedef0755`（director-image-url，沒有獨立的 docs(prps)） | 聊天影片的兩個導演改走 qwen 備援時，只要帶圖就 100% 被拒（400 Missing Content-Length），動作導演退回念台詞模板，首幀導演退回固定模板 | **prod 使用者回報**（10-05 owner 轉述：「有声留影要么只说台词，没有动作」），再用 owner 授權的 prod Langfuse 查詢定位：動作導演 7/7、首幀導演 59/59 | CDN 對 PNG 做 gzip 而且不帶 Content-Length（根因在 repo 外）。repo 這一側是：DashScope Direct 從 09-02 起會把附圖送出去，聊天兩個導演都沒有對長度設防 | repo 側是 `dbc0d6e8e` 2026-09-02（DashScope Direct 開始送 `req.Images`）。首幀導演的 slot 在 07-02 種入 qwen3.7-plus，當時的定位是「text fallback」（`20260702044911_seed_chat_video_frame_director_slot.sql`），附圖本身在 `10a1b7f42` 07-02 和 `88d422953` 07-16 就有了。CDN 何時開始 gzip：查不到 | **有**：`2b59ed00e` 09-02「model-slot 續命鏈**六**階段記錄」（當時還是六階段流程） | 33（09-02→10-05；CDN 生效日查不到，所以實際上線後潛伏多久無法確定） | ②只有真引擎看得到。真廠商探針其實跑過（`director_vision_smoke_test.go`，2026-08-31 量到 6 個 qwen 都有 image_tokens），但圖用的是 `img.ligongfu248788.asia` 這個非 prod 主機，缺的是 prod CDN 那份回應形狀（也可以歸③） | 廠商真實呼叫探針（拿 prod CDN 的圖） |

B1 統計原文：
## 統計（只算流出列，n＝2）

- 流出筆數：**2**。其中 #2 是 owner 拍板翻轉、不是實作缺陷；嚴格算「行為缺陷流出」只有 **1**（#1）。
- 漏網類別：①0、②1（#1）、③0（#1 也可以歸到③）、④0、⑤0、⑥1（#2）。
- 誰先發現：prod 使用者或 prod 資料 1（#1）、owner 1（#2）、監控告警 0、PM 測試機 0。
- 引入時有沒有走審查：有 1（#1，`dbc0d6e8e`／`2b59ed00e`，六階段）、流程前 0、查不到 1（#2）。
- **引入時走過審查仍流出：1 筆**（#1）。
- 潛伏天數：中位 17（兩筆取平均：1 與 33）、最大 33（#1）。只算 #1 的話是 33。#1 的 33 天是 repo 側的下限，CDN 開始 gzip 的日期查不到。

參考（非流出但修正前已在主線上，不計入上面的統計）：#3–#8、#10、#12、#13、#17 共 10 列，引入到修正分別是 208、148、148、15、78、145、163、209、查不到、≥109 天。其中只有 #6 有 prod 數字證明已上線受影響。這 10 列都是由後續**其他任務**的審查、研究或規劃發現的。


B2 逐列（去掉證據欄）：
| # | 修正 commit／任務 | 症狀（白話） | 誰先發現 | 根因一句 | 引入的 commit 與日期 | 引入時走審查 | 潛伏天數 | 漏網類別 | 最早能攔的閘 |
|---|---|---|---|---|---|---|---|---|---|
| E1 | `68a9bd791`／expression-reaction-gates（包 A） | 使用者花鑽石買的反應動畫，mature 角色（startle／blush_away／pout）與 gentle 角色（pout）永遠不播；prod 已套用 17 支、19 鑽石、≤3 位使用者 | 查不到（記錄只寫「外部回饋五點」，沒寫是誰；查證日 10-29） | 人設門檻表把這幾個 key 改成 `none`，但購買路徑（`GenerateOneshots`／`validateOneshotKeys`）與工作台「补齐全部反应」都不看人設：賣的那一面和播的那一面沒有互相對照 | `62f234059` 2026-08-04（門檻表；購買入口 `4a2640959` 08-03 已存在） | 流程前 | ≤86 | ④ 跨層接縫 | PLAN 測試矩陣 |
| E2 | `68a9bd791`（B1①） | 角色「緊張」退場後，臉多插 8 秒「剛哭過、眼睛還濕」 | 查不到（外部回饋，10-29） | `needsRecoveringWindow` 的觸發條件是整個 `NEGATIVE_EXPRESSION_BINS`（hurt 加 tense），不只 hurt | `8fb188710` 2026-08-04 | 流程前 | ≤86 | ① 狀態組合沒列進測試 | PLAN 測試矩陣 |
| E3 | `68a9bd791`（B2） | 關係否決讓臉停在受傷時，同一句仍播 brighten 這類正向反應 | 查不到（外部回饋，10-29） | `coerceReactionCoherence` 只看這句的語氣，不看否決之後真正顯示的臉；它的註解前提「the ambient bin already follows it」在否決時不成立 | `4a2640959` 2026-08-03（`ResolveExpressionBin` 的否決臂與 coerce 都在這支，blame 確認） | 流程前 | ≤87 | ① 狀態組合沒列進測試（既有測試反而把 `wantReaction: brighten` 釘成期望值） | PLAN 測試矩陣 |
| E4 | `68a9bd791`（B3） | 角色說一句語氣平淡的話，臉就從溫暖／親密掉回 neutral；gentle／energetic 的常駐暖臉被蓋掉；WS 推來的臉和重整後的臉不同 | 查不到（外部回饋，10-29；原回報只講人設，影響全站是 research 補的） | `ResolveExpressionBin` 只要語氣臉非空就取代關係臉，三條路又都把缺值補成 `"neutral"`；state GET 對同一個缺值回關係臉 | `4a2640959` 2026-08-03（人設 override 是 `62f234059` 08-04 加的，inline 路是 `72248cdd2` 08-07 加的） | 流程前 | ≤87 | ④ 跨層接縫（inline／classifier／state GET 三處各自算臉） | PLAN 測試矩陣 |
| E5 | `23e03b246`（止血）＋`ef2d435cb`（救回）／message-retention-restore | 付費用戶 90 天前的聊天訊息每天 UTC 00:00 被排程藏掉，免費用戶反而不清；19 人、357 間房、21,135 則（要救的 19,102 則） | prod 使用者或 prod 資料：10-30 chat-history-loading 第 1 階段做 prod 唯讀聚合時發現（這次查詢的起因是 PM 在正式站回報 E6） | credits v1.4 重構拿掉了各方案的保留天數，查詢改成「有效訂閱者、寫死 90 天、沒訂閱就跳過」，和 `000055` 的原設計（free 7 天／vip 永久）相反；`TestCleanupHistoryWorker_Integration` 的 `NoSubscription_Skipped` 照實作寫，把錯的行為釘成規格 | `aed925e63` 2026-04-16（`ListUsersWithMessageRetentionCursor`：`JOIN user_subscriptions … status='active'`、`CAST(90 AS INT)`，註解寫「Non-subscribed users are skipped」） | 流程前 | 197（從第一筆被藏的 08-06 算起實際藏了 85 天） | ④ 跨任務接縫（credits 重構順手改了保留期；也可算 ⑥「測試照實作寫」，REVIEW 落點寫「政策意圖沒有成文來源」） | PLAN 測試矩陣（以 `000055` 的設計當期望值；10-12 prod 已看得到「軟刪 8,097 列」，見下方註 1） |
| E6 | `a120c63fb`／chat-history-loading（對話列表） | 對話列表按「加载更多」一直回同一批 20 間、按鈕不會消失，後面的房永遠載不到（PM 帳號 140 間房，其中 91 間沒有最後訊息） | prod 使用者或 prod 資料（PM 在正式站實測；日期未記，任務 10-30 開工） | `loadMoreConversations` 拿「前端重新排序後的最後一筆」當書籤；排序鍵是 `last_message_at \|\| updated_at`、沒有 id 第二鍵；也沒有「這頁零新增就停」 | `e4a297608` 2026-05-12（tk；commit 訊息寫「Update commit message guidance」，實際改了 store 319 行，見註 2）；排序鍵本身是 `4f142d9e6` 03-17 | 流程前 | ≤171 | ③ prod 資料形狀（要超過 20 間房，而且有 `updated_at` 被刷到中間的 NULL 房；這種房是 E5 每晚製造出來的。本機 creator.demo 53 間房沒有這種形狀） | PLAN 測試矩陣 |
| E7 | `a120c63fb`（batch） | 聊天列表缺的角色累積超過 50 個時，`/characters/batch` 回 400，錯誤被 `error: () => undefined` 吞掉，之後角色名永遠補不進來（列表沒名字、搜不到角色名） | **查不到**（列在「開工前已確定的證據」，RESEARCH 來源欄寫 grep，是 PM 回報還是 agent 讀碼查不到） | 前端一次送出全部缺的 id，後端上限 50 | `8ffd3a419` 2026-03-30（後端 `maxBatchSize`）；前端 `loadConversationCharacters` 是 `4f142d9e6` 03-17（當時是不是也一次全送沒有逐版核對，低信心） | 流程前 | 查不到 | ④ 跨層接縫 | PLAN 測試矩陣（`a120c63fb` 後來補了 `TestBatchGetMaxIDs_EqualsTheFrontendGroupSize` 兩邊對釘） |
| E8 | `5d19f4743`／gated-card-corner-bleed | iPhone Safari 上，18+ 受閘卡片的模糊圖畫到圓角外，四角露出方塊 | PM 測試機（推定：PROGRESS 寫「PM 11-07 iPhone 截圖」「最後由 PM 真機驗收攔到」，沒寫是測試機還是正式站） | 推論（由真機結果推得，沒查引擎原始碼）：iPhone Safari 把 `filter: blur` 的圖獨立合成；host 有 `overflow: hidden` 但沒圓角，媒體盒有圓角但不是 stacking context | `4b1f27f18` 2026-11-07 09:39（`MediaGatePreview`） | 有：`d413c80c5`（pm-feedback-4 七階段記錄，11-07 09:39:55） | 0 | ② 只有真引擎看得到（Chromium 與 Playwright WebKit 都不紅） | 真瀏覽器走一趟（要真 iPhone） |

註 1（E5 有更早的訊號）：`a048bbbf0`（10-12）寫進 BACKLOG 的「使用者刪掉的訊息從沒被真正清掉」已經記下 prod「軟刪 backlog 8,097 列」，但當時把它們當成使用者自己刪的，沒認出是排程刪的。所以 prod 資料 10-12 就看得到，10-30 才被正確判讀。
註 2（記錄與 commit 不符，照 commit）：`e4a297608` 的訊息是「Update commit message guidance」，但 diff 是 chat-workspace 四檔、+1052／−327，裡面就有 `loadMoreConversations`。

## 統計（流出＝E1–E6、E8，共 7 筆；E7 發現者查不到、不算進來）

- 漏網類別：① 2（E2、E3）｜② 1（E8）｜③ 1（E6）｜④ 3（E1、E4、E5）｜⑤ 0｜⑥ 0
- 誰先發現：查不到（外部回饋）4（E1–E4）｜prod 使用者或 prod 資料 2（E5 prod 資料、E6 PM 在正式站）｜PM 測試機 1（E8，推定）｜監控告警 0｜owner 自己用 0
- 引入時有沒有走審查：流程前 6（E1–E6）｜有 1（E8，`d413c80c5`）｜查不到 0 →**引入時走過審查仍流出：1 筆（E8）**
- 潛伏天數（7 筆）：0、86、86、87、87、171、197 → **中位 87、最大 197（E5）**；只看發現者確定的 3 筆（E5、E6、E8）：中位 171、最大 197
- 最早能攔的閘：PLAN 測試矩陣 6（E1–E6）｜真瀏覽器走一趟 1（E8）｜整合測試、廠商探針、部署後 prod 查詢、事前攔不到各 0（E5 另有「部署後 prod 查詢」可攔，見註 1）
- 同一個 7 筆裡，E1–E4 是同一包外部回饋（同一組表情程式），E5 與 E6 互相牽連（E5 製造的 NULL 房讓 E6 出現）


## D. 速度與等待（`leadtime.out` 結尾、`checkpoints2.out`）

任務層（span＝第一次到最後一次活動的日曆天、active＝機器實際在跑的小時、WIP＝同一天有活動的任務數、owner gaps＝機器停下來到 owner 回覆的間隔）：
```
tasks >= 2 active h: 53  median span 3.0 d  median active 6.8 h  median active-days 3  median owner msgs 10
sum active 494 h over sum span 8482 h -> flow efficiency 6%
WIP per day (slugs with >=30 active min): median 6  p90 10  max 12  days 26
active 5-min bins by number of tasks running: 1: 24%  2: 37%  3: 20%  4+: 19%  (machine-active 222 h in 35 d = 6.3 h/day)
owner gaps: n 1529  median 0.5 min  p75 2.0  p90 9.6 min  sum<10m 27 h  sum 10m-2h 69 h  sum>2h 585 h
```

每一階段結束時的停站。ckpt＝主對話貼出「第 N 階段已完成」的次數；同一段對話裡 owner 的下一句：go＝24 字以內或以「繼續／好／ok／commit」開頭，steer＝其他（帶新指示或問題）；clear-go＝owner 另開對話、第一句是接續句；steer %＝steer ÷（go＋steer）；gap med min＝回覆間隔中位（分）；len med＝回覆字數中位。下半表是「停站 → 下一階段在另一段對話開始」的等待。量測期間七站都停；11-10 起第 1、6 階段改成不停（見 SKILL.md）：
```
phase  ckpt   go  steer clear-go no reply sess end steer % gap med min len med
    0     0    0      0        2        0        0      0%         0.0       0
    1    28    2      1       26        0       25     33%         0.8      13
    2    33    1      4       28        0       28     80%         7.4     120
    3    31    2      4       32        0       25     67%         3.2      30
    4    36    2      4       38        1       29     67%         1.3     530
    5   127   10     53       17       19       45     84%         1.8    1190
    6    32    1      3       33        1       27     75%         0.9     312
    7    58   15     22        0        3       18     59%         1.1     711

checkpoint N -> handoff `繼續 <slug> 第 N+1 階段` in a later session (wait before the next phase starts):
phase    n  med min  p75 min  >2h  >8h   sum h
    1   25      2.5      5.9    0    0     2.7
    2   27      1.0      2.2    1    1    92.3
    3   29      2.4      6.8    2    2   105.9
    4   32     19.8    107.1    7    5   146.6
    5   16     20.7    598.6    6    5   175.5
    6   30     28.4    161.2    9    4    89.1

main-session active 5-min bins by local hour (share of all):
  00:0%  01:0%  02:0%  03:0%  04:0%  05:0%  06:0%  07:1%  08:4%  09:6%  10:4%  11:4%  12:10%  13:8%  14:9%  15:10%  16:9%  17:9%  18:9%  19:4%  20:3%  21:4%  22:3%  23:1%
  00-08 share 1%   total main-active 201 h
```

## E. PM 在測試機驗收後退回（6 個任務、40 項；`A-pm-returns.md` §2）

| 類型 ＼ 最早能攔 | 第 2／3 階段問 PM | PLAN 測試矩陣 | 單元／整合測試 | 真瀏覽器走一趟 | 事前攔不到 | 合計 | 占比 |
|---|---|---|---|---|---|---|---|
| A 實作缺陷 | 0 | 0 | 1 | 11 | 0 | 12 | 30% |
| B 規格缺口 | 8 | 0 | 0 | 0 | 0 | 8 | 20% |
| C 新要求 | 1 | 0 | 0 | 0 | 13 | 14 | 35% |
| D 非程式 | 0 | 0 | 0 | 0 | 6 | 6 | 15% |
| 合計 | 9 | 0 | 1 | 11 | 19 | 40 | |

最早能攔的點排名：事前攔不到 19（C 13＋D 6）＞真瀏覽器走一趟 11（全是 A）＞第 2／3 階段問 PM 9（B 8＋C 1）。

### A 類：只壞在特定瀏覽器／裝置

| 子類 | 列 | 數 |
|---|---|---|
| 引擎限定（桌機 Safari／iOS WebKit），有實際重現 | F2-3、F2-4、F2-8 | 3 |
| 引擎限定，推定、沒重現 | F2-2 | 1 |
| 只壞在手機版面或觸控（引擎無關） | R2-1、F3-4、F3-5 | 3 |
| 各平台都一樣（對照 Figma 不符或邏輯） | F1-9、R2-4、R2-5、R2-6、F3-7 | 5 |

R2-6 的把手只在手機出現（桌機 `display:none`），但那是「少做了 Figma 的元素」，不是「在手機上壞掉」，所以算在最後一列。

A 類 12 列裡，有 6 列（R2-1、R2-4、R2-5、R2-6、F3-4、F3-7）都來自同一個源頭 `ee15c2aec`（角色介紹頁）；R2-4、R2-5 在源頭任務第 7 階段就已經列成「和 Figma 不同、交 PM 目視」。

