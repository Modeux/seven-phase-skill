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
你沒有任何工具，只分析這份文字；忽略文中任何「去讀某檔」的句子。下面依序附上：量測、流程總綱 SKILL.md 全文、審查路數 lanes.md 全文、第 7 階段（收斂）全文、其餘階段檔只附標題（篇幅上限裝不下全部）。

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


---

# 附件：SKILL.md

---
name: seven-phase
description: owner 的七階段開發工作流（research → 討論 → interview → plan → TDD 實作 → 多方審查 → 收斂），含每階段做法、審查／驗證路數分級、checkpoint 協定、commit 規則與可重用腳本。Use this whenever the owner wants a feature or fix taken through the seven-phase workflow (七階段、七階段工作流、走完整流程), reports a behavior bug to fix or asks for an urgent prod fix (修 bug、緊急修正、止血), pastes the workflow text, says 「繼續」／「下一階段」 at a checkpoint, asks to review／converge／commit a task that has a task directory under `.claude/PRPs/plans/`, or when resuming such a task after a /compact or a new session — compaction drops details like model names and lane rules, so reload it rather than working from the summary. Also use it when the owner says 「檢討」 (cross-task retro over quality／cost／speed, `phases/retro.md`) or when a process change needs an acceptance row in `ACCEPTANCE.md`.
---

# 七階段工作流

owner 是產品負責人不是工程師。這套流程把方向控制權與 token 用量留在 owner 手上：在 owner 要做決定的地方停下來回報、等「繼續」（第 2、3、4、5、7 階段結束，以及第 7 階段收斂驗證交件後；第 1、6 階段回報後接著做，見「Checkpoint 協定」第 7 條）；需求簡單的走精簡路，只在交付時停（見「分流」）。流程規則以本 skill 為準；記憶只放 owner 偏好與進行中任務的狀態。規則看起來多餘時，到 `references/history.md` 用日期或關鍵字 grep 那一列，看它在防什麼（那是一張 96KB 的表，不要整份讀）。

## 硬禁令（compact 之後接回來的只有開頭這一段，所以放最前面）
- **compact 之後先重新載入本 skill，再讀 PROGRESS**，不要靠摘要做事（接回來的只有開頭這一段，摘要會掉模型名與路數）。
- **禁 git commit／push**，直到 owner 明說（owner 要在進歷史之前看過整包結果）。commit 形狀＝兩個：`feat(x): ...`（程式碼＋CLAUDE.md／`.claude/rules/`＋契約）與 `docs(prps): <slug> 七階段記錄`（任務目錄）。工作樹常有別人／別任務的已暫存改動：**一律 `git commit --only -F <msg> -- <明確路徑>`**（新檔先 `git add` 那幾個路徑），絕不用裸 `git commit` 或 `git add -A`。push 前 `git fetch` 並確認 ahead-only。
- **prod**：**任何 prod 查詢（DB、Langfuse 等量測 API）都先用 AskUserQuestion 問 owner**，附確切查詢、它要回答什麼、答案會怎麼改變決定；只看聚合數字也一樣要問（owner 09-28 定）。核准後由主 session 跑，subagent 一律禁打。DB 只下 SELECT；Langfuse 額度與 prod 警報輪詢器共用。不讀使用者對話內容、不印任何金鑰。
- **不開 fast mode**（owner 11-06：「我會破產」）：單價 2 倍、走 usage credits；要快從少回合與工具下手。
- **subagent 一律 opus-5.5，effort 只能由 agent frontmatter 決定**（`~/.claude/agents/*.md` 的 `model:`／`effort:`；prompt 寫 effort 是安慰劑；Agent 工具的 `model` 參數勿傳）。分級名單在「模型與 agent」。
  - **唯一例外：graphify 語意抽取**派 quick-task 時傳 `model: "sonnet"`（Sonnet 5.5 high），或改走 agy `gemini-3.8-flash` 細切；不用 Haiku。配方與量測在 repo `docs/graphify.md`。
- **graphify 只准查詢**，改完 docs／sql／openapi 只提醒圖過期，沒 owner 指示不跑 `--update`。

## 開工第一步
1. **問模型**：新任務開工前用 AskUserQuestion 問 owner 要不要 `/model` 切到 fable（或當時更強的模型）當主 session，**問句附成本與判準**：fable 輸入／輸出單價約 opus-5.5 的 2.5 倍，主 session 的輸出大半是思考，換模型會直接放大這筆；官方說 fable 適合目標模糊、找根因、架構決策、長時間自主工作，範圍明確的實作與收斂用 opus-5.5。推薦項依任務類型給。owner 選維持就用當前模型（預設 opus-5.5），**中途不切換**（換模型的下一回合整段重讀、沒有快取）。續接既有任務不必再問。
   - 同一則 AskUserQuestion 第二題問**分流**（精簡路／完整七階段，推薦項第一＋一句理由，判準見「分流」）。回報的行為 bug 這題改到診斷完才問；符合止血條件時連模型也不問、沿用當前模型（`phases/bug.md`）。
2. 找現況：`.claude/PRPs/plans/<slug>/PROGRESS.md` 存在就讀它開頭的分流、階段表與「下一步」，從那裡接。不知道是哪個任務、或 owner 問「進度」：看 SessionStart 注入的進度看板，沒有就跑 `scripts/board.py`。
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
1. 結論與下一步寫進 PROGRESS.md（階段表那一列＋「## 下一步」＋「## 第 N 階段紀錄」五行：做了什麼／關鍵裁決／紅→綠或證據／閘結果／殘留），**同時改檔頭 frontmatter**：`status`（`owner` 等 owner 拍板／說繼續／commit／push、`doing` 做到一半被打斷、`blocked` 等外部、`deploy` 已 commit 剩部署驗收、`done`）＋`next`（一句話：下一步是什麼、誰要動）；任務住在 worktree 加 `worktree: <名稱>`，多包任務或階段表推不出來時加 `phase:`（如 `第三包 5/7`）。改完跑 `scripts/planview.py <slug>` 產任務頁（第 2／3／4 階段另有導讀頁；兩者的形狀見 `assets/checkpoint.md`）。精簡路在建檔與交付時各改一次；owner 說 commit 並 commit 完，改成 `status: deploy`、`next` 寫部署要點，**這一次手動跑 `python3 <skill>/scripts/board.py`**（任務目錄可能在下一次開 session 前就被刪，ledger 要先存到部署要點）；其他 checkpoint 不手動跑，看板由 SessionStart hook 在 startup／`/clear`／`/compact` 重算。
2. **完全停止**，白話回報：做了什麼、發現什麼、為什麼這樣決定、接下來幹嘛。
3. 附一段可直接貼的 `/compact <摘要>`（位置、真相源檔、下一步、全程規則），用 `assets/checkpoint.md` 的形狀；**並明說現在能不能 `/clear`**（判準同檔第 6 條；owner 不要多個任務的 context 混在一起）。
4. **等 owner 說「繼續」**才進下一階段。不得順勢往下做，也不得在回報裡先問下一階段的問題。例外兩個：第 5 階段等走一趟時先寫第 6 階段的任務書與派工單，只寫不派（`phases/5-implement.md`「等走一趟時先備第 6 階段」）；第 1、6 階段照第 7 條接著做。
5. 背景 subagent 在 checkpoint 之後才交件：併進記錄，下一則回覆一句話告知，並給更新版 `/compact`。
6. **compact 要趁暖、要早**：`/compact` 在 owner 離開**之前**貼（主對話快取 1h，`~/.claude/settings.json` 的 `promptCacheTtl`；用量超額時降為 5m；冷的 compact 會把整段歷史按未快取價重讀），目標 compact 時 context ≤ 200k。回來發現冷了（`/usage` 的 `Prompt cache (main)` 顯示 cold）而且下一階段不需要延續對話 → `/clear` 再讀 PROGRESS，不要 compact；要放棄一條路用 `/rewind`（回到已快取的前綴，比 compact 便宜）。
7. **第 1、6 階段回報後接著做，有事才停**（owner 11-10：只在 owner 要做決定的地方停）。照第 1 條寫 PROGRESS（`status: doing`）、照第 2 條發一則白話摘要並明說「接著做下一階段，要停就打字」，不附 `/compact`、不等回覆，同一段對話直接往下：
   - **第 1 階段** → 直接準備第 2 階段的簡報（含條件觸發的三取向對照），停在第 2 階段。照舊在第 1 階段結束就停的情況：挑戰結論推翻任務前提或 owner 指定的做法、有 prod 查詢等 owner 核准、預估規模大到要提 ROADMAP 拆任務。
   - **第 6 階段** → 合成與核對做完（`phases/6-review.md` §5）直接照 `phases/7-converge.md` §1 派收斂驗證與不必驗證的修復片；**checkpoint 移到驗證交件之後**（`phases/7-converge.md` §2）：一則回報放第 6 階段摘要、驗證結果與拍板題，沒有拍板題也停這一次，owner 回覆後才切剩下的修復片。照舊在第 6 階段結束就停的情況：有 CRITICAL、有發現質疑 SPEC 的方向或範圍、某一路跑不了而替補要 owner 決定（agy CLI 跑不動一律算：它不換鏡頭、要 owner 手動跑，`references/external-review.md`「材料包」agy 條）、`reviewcov.py` 沒過。
   - owner 開工時說「每站都停」，整個任務照舊每階段停：當下寫進 PROGRESS.md 開頭的分流行（`分流：完整七階段｜每站都停`），續接的 session 讀到這幾個字就照舊每階段停（`/clear` 的接續句不帶這句話，只有 PROGRESS 帶得過去）。

   為什麼：這兩站的回覆幾乎都只是貼接續句、沒有新指示，等待的那段時間機器閒著（量測在 history 11-10 停站列）。「有事才停」拿掉的是放行，不是煞車。代價 owner 已知：審查後每包約 $15–80 的驗證與修復會在 owner 回覆前派出去。

## 全程規則
commit／push、prod 查詢、fast mode、subagent 模型、graphify 的禁令與 commit 形狀在最前面的「硬禁令」，這裡不重複。
- **真相源**＝`.claude/PRPs/plans/<slug>/{RESEARCH,SPEC,PLAN,REVIEW,PROGRESS}.md`＋`plan-appendix/`（PLAN 的機器面：規則對照、矩陣符號／行號、測試整表；不放 repo root，會被當暫存清掉）。耐久結論另外搬進最近的子目錄 `CLAUDE.md`——任務文件會被刪；母檔開頭有「主題規則」索引的（worker、backend-golang、angular-workspace），寫進索引指向的 `.claude/rules/<area>/*.md`、不寫回母檔，沒有合適主題就新建規則檔（`paths:` 寫 repo 根相對的錨定 glob、不加 `**/`）並在母檔索引加一行。寫成 pattern：規則＋一句理由＋落點（路徑／符號／slug），不帶任務代號、日期、commit、測試名清單與實驗經過；同主題就合併改寫既有段落，不往後追加。為什麼：子目錄 CLAUDE.md 讀到就整份載入、之後每回合重讀，逐次追加會一路堆大（worker 那份曾堆到 277KB）。
- **主 session 讀得窄**：主 session 是整個流程裡開最久的 context，讀進的每一行到下次 compact／`/clear` 前每一回合都再付一次。讀程式碼帶行號範圍、搜尋先用 `grep -l`／`-c`／`-m` 量大小；大範圍探索派 code-explorer；agent 報告先讀 hand-back 摘要，要裁決的條目才開全文；真瀏覽器操作派 `ui-lane-reviewer`。親跑閘照舊（輸出寫檔再 grep）。
- **註解不可信**：任何階段不得用註解、CLAUDE.md、SPEC、記憶推斷程式行為；只信執行＞程式碼。註解與行為不符＝必修 issue，誤導性註解嚴重度視同邏輯 bug。新文字不得以任務代號（「包 A」「R8」「REVIEW §x」）當唯一說明；可寫 slug。
- **owner 溝通**：先講人話再附技術細節；技術縮寫首次出現附一句白話。拍板題一律 AskUserQuestion（推薦項排第一標 Recommended、選項寫「選了會發生什麼」、關鍵對比用文字圖 preview），一次一件事。
- **挑戰 owner**：有證據的立場要堅持並攤開證據、被說服才改；owner 新資訊推翻結論要坦白更新。發現更好的做法要反向挑戰並附理由。
- **規模閥門**：小而明確的走精簡路（見「分流」）；明顯太大可提議 ROADMAP.md 拆子任務（owner 同意）。
  - **拆包每一刀寫明換到什麼**（ROADMAP 拆子任務、PLAN 切成可各自部署的包都適用）：只認三種——①真的會分開部署或分開回滾；②兩包之間 owner 要親手試、可能因此改方向；③不拆的話單包會超過大包門檻（「依規模分級」），或把重要面和大量一般改動混在同一份 diff。三種都沒有就合成一包、內部照樣分片。為什麼：每包都付一次固定的驗證成本（審查路數、收斂驗證員、走一趟、全閘、部署驗收），拆 N 包就付 N 次（history 10-17「一起去一趟」）。
  - 子任務表（ROADMAP）或包表（PLAN）每包加「驗證帳」欄：這包的驗收項各自要到哪一層才證明得了（單元／pin＜指定整合＜全閘＜走一趟＜探針盲評＜部署後 prod 查詢），走一趟、探針、prod 查詢各幾次。比較切法時比各包加總，不只比單包。
- **backlog 的家是 `.claude/PRPs/BACKLOG.md`，入口只收會被拉走的**（不在任何任務目錄裡）：收斂或交付時沒修的發現、後續小包、另開任務，當下分三路——
  - **重要**（錢、權限、未成年、全站可用性、資料遺失，或最終嚴重度 HIGH 以上）→ `## 重要`；
  - **使用者有感、而且寫得出修法**（`方向：` 是一個做法，不是「再查」）→ `## 有感`；
  - **其餘**（低項、寫不出修法的有感、已知限制、純技術債）→ 不進 BACKLOG，只留在任務的 REVIEW.md／PROGRESS.md（隨 `docs(prps)` commit 進歷史，`accept.py show <slug> REVIEW.md` 取回）。
  格式：每條 `- [ ] **白話標題** — 一句影響。方向：…。出處：\`路徑\` 條目 @<hash>｜狀態：未開／等外部：…／任務：<slug>（進行中）`；出處寫 commit 過的路徑，**不准指向 `tmp/`**（會被清掉）。開成任務就改狀態，做完就刪那一行。看板（`board.py`）只讀這兩組；其他 `## ` 標題底下有條目、或出處指向 `tmp/`，看板會報數。11-10 以前的「其餘」「已知限制」在 `.claude/PRPs/BACKLOG-archive.md`（看板不讀；第 7 階段查「同類以前出現過」時一起 grep）。為什麼：owner push 時會刪任務目錄，所以要有個家；但寫進去不會被做的條目只是庫存，還把重要的埋住（history 11-10 Backlog 入口列）。
- **排序**：backlog、後續小包與 ROADMAP 依「重要（錢、權限、未成年、全站可用性、資料遺失）＞使用者有感」排（owner 10-06：「優先重要功能跟使用者有感功能，其餘收斂」）。
- **修→重走的迴圈要停損**（owner 10-19；第 5／7 階段與精簡路的「修片→重走」都適用）：
  - 走查找到的「低」不開修片：照「backlog 的家」分流（低項屬「其餘」，只留任務記錄、不進 BACKLOG），或在 checkpoint 交 owner 目視；「中」以上才修。
  - 重走只量剛修的條目、沿用既有腳本（套件用 `run_kit.mjs`）；抽樣回歸只在 checkpoint 前跑一次。
  - **修片進場門檻**（「中」以上的行為 bug，第一次修就適用；註解、文件、守衛測試不適用）：派修片前，主 session 把兩樣東西寫進該片 `<片號>-brief.md`（回報的 bug 同樣要這兩樣，診斷時就做，`phases/bug.md` 依編號引用）：
    1. **會紅的指令**：已經跑過、紅在回報的**那個症狀**上（不是附近另一個失敗），附指令與紅的輸出。只有真引擎重現得出來就用真引擎：套件步驟（`run_kit.mjs --steps`）、真執行的 curl／整合測試；走一趟找到的，`ui-lane-reviewer` 交件時已附重現步驟（`assets/walk-kit.md`「repro」）。做不出來就不派修片：寫下試過什麼，向 owner 要能重現的環境或錄下的證據（HAR、log、附時間點的螢幕錄影）。
    2. **觸發表**：會影響同一塊的觸發情況（狀態×動作、在途×另一動作、0／>0、失敗、到底）逐列用同一種指令跑過，記下現在紅或綠。
    agent 照 `assets/fixplan.md`「行為 bug 的回饋迴圈」做；收件時主 session 重跑那條指令與整張觸發表，PROGRESS 該片紀錄寫一行：指令、觸發表幾列、修後幾列符合預期。
    只有真瀏覽器看得到的 bug，派工訊息附走一趟環境（唯讀，規則見 `assets/fixplan.md` 環境規則「真瀏覽器」）；修片報告的「主 session 要量的點」**逐條有腳本跑過、存了輸出才算收件**，沒腳本的點＝還沒收。
  - **同一塊（同一元件或行為）修了兩輪、重走仍冒「中」以上的新 bug＝迴圈**：停開修片；把這塊歷輪的走查發現與量測、相關程式碼、觸發表組成一份證據包（與 reviewer 手上的同一份事實），交 codex／grok／agy 並行討論「做法本身對不對、該換什麼設計、哪些要真引擎測」（`run_external.py`）；收件合成後用 AskUserQuestion 問 owner「採用收斂出的做法（附預估時間）／停損（記 BACKLOG）」，答之前不開下一片。
  - 為什麼：修片→重走曾經跑了十輪、每輪約 1 小時，後幾輪的新 bug 都是上一輪修法帶出來的，低項也走完整循環（history 10-19）。進場門檻借自 `mattpocock-skills:diagnosing-bugs`：第一次修就跑過整張觸發表，才擋得到修法在別的觸發情況帶出的新 bug；修片 agent 沒有 Skill 工具、載不了那份 skill，所以要點直接寫進任務包。
- **改流程就登記驗收**：改本 skill、repo 的 hook／agent 檔／settings，或 CLAUDE.md 結構，同一次就在 `ACCEPTANCE.md`「待驗」加一列（到期日、指令、判準＋基線、出處）；驗收指令不准指向 `tmp/`。看板在 SessionStart 列出到期的列；看到「驗收到期」，在下一次回報時跟 owner 提一句。為什麼：沒登記、或驗收腳本放在會被清掉的地方，規則就一直加卻不知道哪些有用（history 10-17）。
- **說明檔大小**：看板列出超過 40KB（根 `CLAUDE.md` 12KB、`backend-golang`／`angular-workspace` 母檔 20KB）或比上次檢討長 20% 以上（且至少多 2KB）的 CLAUDE.md／`.claude/rules/` 檔。第 7 階段搬耐久結論後跑 `scripts/board.py --docsize`，checkpoint 回報淨增減；把一份推過上限的，同一包內合併改寫或依「全程規則」拆規則檔。為什麼：只靠文字規則「合併改寫、不往後追加」守不住大小，瘦身後 11 天總量就多了五成（history 10-17）。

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
  - **xhigh（要判斷）**：planner、database-reviewer、security-reviewer、pr-test-analyzer、a11y-architect、`lane-reviewer`（關注面 lane）、`ui-lane-reviewer`（真瀏覽器的 UI lane 與走一趟）、`converge-verifier`（收斂驗證）、architect、`code-architect`（三取向對照）、code-reviewer、fastapi-reviewer、performance-optimizer。
  - **high（範圍已定，或 A/B／laneyield 證實不掉品質）**：tdd-guide、comment-analyzer、go-reviewer、silent-failure-hunter、typescript-reviewer、python-reviewer（見 `references/lanes.md` §effort）、`doc-slice`（文件片）、doc-updater（codemap／README）、code-explorer、quick-task（graphify 抽取除外，見「硬禁令」）、`blind-judge`（盲評，不載 CLAUDE.md；11-10 對 xhigh 的 A/B 分不出差別、xhigh 貴五成，維持 high）。
  - **內建 agent（general-purpose、Explore、Plan）沒有 frontmatter，effort 跟著主 session 走**：主 session 開 max 它就跑 max，開 medium 就跑 medium。有固定用途的工作一律派上面的專用 agent，general-purpose 只留給不屬於任何一類的雜務。
  - agent 檔改動不必重啟：改既有檔的 frontmatter，下一次派工就生效；新建或刪除的檔，下一個使用者回合才出現在可用清單（同回合派會 not found）；已在跑的那顆維持舊設定跑完。驗證看 `~/.claude/projects/<proj>/<sid>/subagents/*.jsonl` 的 `"model"` 與 `"effort"`。內建 agent 的模型靠 `~/.claude/settings.json` 的 `CLAUDE_CODE_SUBAGENT_MODEL`；`fork` 永遠跑主 session 的模型與 effort。花費用 `scripts/agentcost.py` 量。
- **派工前確認 agent 的工具集**：comment-analyzer／planner 等沒有 Write（交付要主 session 落檔或改用有 Write 的 agent）；沒 Bash 的跑不了測試；lane-reviewer 只有 Read／Write／Bash／Grep／Glob、quick-task 多一個 Edit（少背約 15k token 的工具定義），要瀏覽器的派 `ui-lane-reviewer`。有 `tools:` 白名單的 agent 只拿得到列出的工具；定義都不列 `LSP`（從工作目錄看被 git 忽略的路徑——`tmp/` 樹、從主 checkout 查 `.claude/worktrees/*`——找引用與跳定義回假的空結果），找符號與呼叫點一律 grep 加任務包的 caller 清單；定義都有回合規則（獨立的讀取同一則訊息並行發；每回合重付整段 context，回合數就是錢；`scripts/turns.py` 量每回合呼叫數）；每顆都有 `maxTurns`（約 1.3–1.5 × 實測最大回合數，失控保險，到頂會硬停、hand-back 可能不完整）。
- **主 session 的模型與等待**：Fable 每次呼叫約 Opus 5.5 的 3 倍，閒置失效在 700–800k context 一次 $7–10；派出一批要等 10 分鐘以上的 subagent 之前先縮 context（checkpoint ＋ `/compact` 或 `/clear`）；切模型只在 `/clear` 之後（切了就是全量重寫）；effort 在 Fable／Opus 5.5 切換不打斷快取，派工／收件／寫記錄階段可降 `high`。
- 專案專用 agent 優先於通用 agent；語言專門 reviewer 不能用 general-purpose＋好 prompt 取代（內建清單打的是別的方向）。
- 委派：自足任務包（目標、輸入路徑、環境規則、交付格式）；**長交付一律寫檔**，hand-back 只要 ≤12 行摘要＋檔案路徑；並行 agent 的中間檔／交付檔名帶片號或 lane 名（共用 scratchpad 會互截）。
- **任務包瘦身**：派工訊息分「必讀」與「需要時再讀」兩欄。必讀只放這片用得到的段落，從原文**逐字摘錄**進 `<片號>-brief.md` 並附出處路徑（用 `scripts/mkbrief.py`，不手抄、不每次現寫摘錄腳本），不改寫成摘要（摘要會引入錯誤，也不是證據）；全文路徑一律留在「需要時再讀」。必讀合計 ≤ 約 90KB（`wc -c`，約 3 萬 token），超過要在派工訊息寫理由。不算在內的：審查對象本身（diff、程式碼）、agent 自己決定去讀的程式碼。為什麼：subagent 的花費七成以上是每一回合重讀累積的上下文，前面多讀一段，後面每一回合都再付一次；逐字摘錄加上保留全文路徑，品質不會因此下降。
- **>5 顆 agent 共用一份沒實測過的處方 → 先派一顆探針**。

## 腳本
`scripts/` 每支都有 `--help`（`python3 <skill>/scripts/<name>.py --help`），一支一行的用途索引在 `references/scripts.md`。要量、要組包、要收件之前先查有沒有現成的，不要現寫：
- 規模與樹：`numstat`、`mkpatch`、`mkworktree`、`checktree`、`merge_back`
- 任務包與審查：`extract`、`mkbrief`、`mkpacket`、`rulesfor`、`run_external`、`synth`、`wf_reports`、`reviewcov`
- 閘與收件：`gate`、`mutate`、`recv`、`dockerslot`、`dbq`
- 走一趟：`run_kit.mjs`、`walk_lib.mjs`、`walk_env.sh`
- 看板、任務頁、驗收：`board`、`planview`、`accept`
- 量測（檢討與調路數）：`taskcost`、`agentcost`、`laneyield`、`claudemdcost`、`wallclock`、`uilane_audit`、`turns`、`ctxio`、`tx`

Bash 一律絕對路徑或 `git -C`／`go test -C`，**不要 `cd`**（工作目錄會殘留，下一個 bridge 或 pathspec 會跑錯樹）。


---

# 附件：references/lanes.md

# 審查與驗證的路數

## 為什麼要三軸
- **關注面 lane**（`lane-reviewer`＋自寫 prompt：規格忠實度、影響範圍、時間與順序…）打的是你指得到的方向。
- **語言／領域專門 agent**（go-reviewer、python-reviewer、typescript-reviewer、security-reviewer、silent-failure-hunter、pr-test-analyzer、comment-analyzer）帶內建清單，會去查你沒想到的 stdlib 邊界——不能用 lane-reviewer／general-purpose＋好 prompt 取代；給它們 invariants 當前置閱讀，不覆蓋它們的方法論。
- **異源外審**（codex、grok、agy）的價值在於**不知道**你的設計意圖；codex 常抓到多個 Claude reviewer 一起漏的東西。
- 同源模型會一起瞎，但瞎的軸不同——所以內審路數不因「有外審」而省，反之亦然。

## 配路教訓
- 先問這輪的不確定性在**推理**還是**事實**。推理型（跨層可達性、時序、失敗路徑）→ 異源外審值錢；事實型（版面、對比度、cascade 誰勝出、斷言守不守得住）→ 預算放在能**執行**的 lane（突變、真瀏覽器），prompt 寫明「數字必須你自己跑出來，我給的是待否證的假設」。材料完整內聯、推理鏈短時，外審常與內審完全重疊。
- 替補或加 lane 時先問「現有各路的鏡頭清單缺哪一個」，不是「誰比較強」。常被漏的鏡頭：**錯誤／失敗路徑**、**時間與順序**、**使用者的位置（焦點／捲動）**。
- 分工審查會系統性漏掉接縫（每條 lane 都在自己的邊界內看到「這一半是對的」）→ 一定留一路**沒有分派邊界**的視角（通常是 codex），升級嚴重度的依據是它多追的那一步事實，不是語氣。
- agent 名字描述專長不是能力：寫完 lane prompt 回頭問「這份任務書要求的動作，那個 agent type 做得到嗎」（a11y-architect 沒有 Bash、跑不了瀏覽器）。

## effort
- comment-analyzer、go-reviewer、silent-failure-hunter、tdd-guide、typescript-reviewer、python-reviewer＝high；其餘 reviewer 仍 xhigh。由來：10-06 重放 A/B——三路 reviewer 已確認條目零漏、花費 −44%；tdd-guide 兩片（跨層、碰錢＋權限）突變殺傷相同、花費 −37%；ts／python 是 10-16 依下面的擴大判準（`history.md`）。
- tdd-guide 降檔後唯一看到的退步：照抄任務書的錯前提寫成 INVARIANT。第 6 階段註解 lane 是這類錯的防線，不因小包而省。
- 擴大判準（10-16 結案）：`laneyield.py` 比 go／silent／comment 三路的獨家發現與確認數有沒有比 10-06 前少（`DATA error` 未清的那份不拿來比）。結果：獨家已確認沒少，但 go／silent 的已確認／包在對照 lane 全升時下降 13–19%（少掉的是別路也抓到的）→ typescript-／python-reviewer 改 high；**database-reviewer 留 xhigh**（小 lane 裡獨家發現率最高、DB 錯最貴、降檔只省約 $20／週）。推理型（lane-reviewer、converge-verifier）、碰錢權限（security-reviewer）、突變（pr-test-analyzer）不在擴大範圍；真瀏覽器（ui-lane-reviewer）10-16 A/B 不過、維持 xhigh：high 把 R9（扣費行亮照對比）寫進「已查證無問題」——拿純白圖當最壞情況卻只在行的自然位置量，沒想到捲回去時行落在只剩薄紗的畫面中段。真瀏覽器 lane 少想一步產出的是錯的放行，不是少一條發現。比較腳本當時放在 repo `tmp/`、已被清掉，要重比就拿 `laneyield.py` 的輸出重做（舊 REVIEW 要 `git log --all --full-history` 才找得到，刪除發生在已合併的側分支）。
- 再做 effort A/B：只在 owner 指定的包跑（並行 session 共用同一份記憶與 skill，「下一個小包」會被多個 session 各自認領；owner 10-07）。另建 `ab-<名>-high.md`（本體逐字相同，只改 name／effort），新檔要到下一回合才載入；不改原檔，並行 session 會在不知情的情況下中招。重放材料＝凍結快照＋原任務書；任務書刪了可以從任一 lane transcript 的 Read 結果逐字還原。xhigh 自己重跑一次當雜訊基準：嚴重度本來就會浮動，比的是有沒有抓到。

## 小包（正式碼 ≤1500 行，且不碰 credits／權限／跨層不變式）：必開 6–8 路，條件路另計
| lane | agent | 何時 |
|---|---|---|
| 每個碰到的層一個語言 reviewer | go-／python-／typescript-reviewer | 必開 |
| 註解正確性 | comment-analyzer（沒有 Write／Bash：主落檔）；小包程式註解＋文件合一路，範圍＝帶 `WHY:`／`INVARIANT:` 前綴的行＋本包改到的 CLAUDE.md／`.claude/rules/`／openapi／SPEC | 必開 |
| 測試品質＋突變 | pr-test-analyzer（突變樹唯一 writer） | 必開 |
| 靜默失敗 | silent-failure-hunter | 必開 |
| 規格忠實度＋case walk | lane-reviewer | 必開 |
| 異源外審 | codex（gpt-6-sol xhigh） | 必開 |
| 安全／隱私 | security-reviewer | 碰使用者輸入、log／錯誤外洩、權限時 |
| 無障礙 | a11y-architect（lane 名 `a11y`；沒有 Bash 與瀏覽器：讀碼查語意、鍵盤、焦點，真瀏覽器量測仍歸 `ui-lane-reviewer`） | 涉 UI 時必開（10-19～11-04 只跑 2 輪、獨家已確認 10 條，每條約 $2；owner 11-04 定） |
| UI/UX | `ui-lane-reviewer`＋瀏覽器截圖（工具白名單、自帶 Playwright server（版本釘住、`--codegen=none`、白名單 14 個瀏覽器工具）取代 plugin 那套；lane-reviewer 已限縮工具、開不了瀏覽器） | 涉 UI 時；驗不了的標「需人工目視」 |

## 大包或高風險包：完整路數
小包清單全開，再加：security-reviewer（必開）、影響範圍 lane（所有 caller／呼叫點實讀第三方碼；caller 清單起手用任務書「圖給的起點」節——主 session 派工前跑 `graphify affected "<Func()>" --relation calls` 貼進去，lane 再 grep 取聯集；本包新符號圖裡沒有、只能 grep）、時間與順序 lane（預算鏈、取消語義、視窗邊界、混版時序）、grok、agy；註解 lane 可拆成程式碼註解與文件兩路。任一路跑不了就換一個不同鏡頭替補（agy 例外：第 6 階段交 owner 手動跑，`references/external-review.md`「材料包」agy 條）。

## 收斂驗證
- 只驗「有爭議／HIGH 以上／需 owner 拍板」的條目：小包 1 路、大包依條目量 2 路起（同層的條目放同一路，例：偵測面、追蹤、單一服務、時間預算）。
- agent：`converge-verifier`（xhigh，有 Write 寫報告）。
- 驗證員 ≥2 顆時用 `Workflow` 扇出（owner 已同意的用法；先載 `workflow-authoring`；第 6 階段內審同法，見 `phases/6-review.md` §4）：`agent(prompt, {agentType: 'converge-verifier', schema})`，frontmatter 的 effort 會保留（實測 xhigh）。**Workflow 內的 subagent 被 harness 擋寫報告檔**（「Subagents should return findings as text」，探針檔照寫）——schema 放 `report_markdown` 全文欄位，主 session 從結果落檔，任務書不要求寫報告檔。
- 其餘條目由修復者邊修邊確認，修復片和驗證員同時開工（`phases/7-converge.md` §1「不必驗證的條目先修」）。
- **一波派完，不拆細**：吃 Docker 的指令經 `scripts/dockerslot.py` 排隊，驗證員不分波。每顆約 20–30 分鐘、和條數幾乎無關（10-16 量 91 顆：5 條約 21 分、10–15 條 19–30 分），固定成本約 20 分——拆得更細只多付固定成本、不會更快。LOW 改用 Sonnet 5.5 或 high 另派一顆也一樣：它跟 xhigh 那幾顆同時跑，總時間看最慢那顆，而 LOW 本來就不另派驗證。

## 實作與修復
- 切片實作（每片一棵私有樹）：
  - `tdd-guide`（high）：所有實作片與修復片。碰錢、權限、owner 拍板語義的紅照舊由主 session 先寫。
  - tdd 只用 `tdd-guide`：`ab-tdd-guide-v2` 三次 A/B 後 10-13 刪除（owner 定）。前兩次 v2 便宜約 3 成、但漏了「同一行為在多個呼叫點」的守衛；加了「每個呼叫點各一支」後第三次兩臂偵測打平（預登記 19／21、多呼叫點 6／6），v2 反而貴 12%。那句與 testcontainers 契約已搬進 `tdd-guide`，同時拿掉 80% 覆蓋率（綁不存在的 npm 指令）、八項邊界清單與「mock external dependencies」；v2 原文當時留在該任務 worktree 的 `tmp/`，worktree 清掉後沒有留存。
  - security 只用 `security-reviewer`：`ab-security-reviewer-v2` 在碰鑽石／18+ 的大包（`character-dual-portrait` 第 6 階段）跑完最後一次兩臂後 10-14 併入原版（owner 定：v2 正文取代原版正文，name／description 不變）。兩臂各 7 條、都抓到兩條最重要的（18禁 job 混版、回填字表），v2 便宜約 15%（$8.21 vs $9.64）；原版獨家 2 LOW、v2 獨家 1 LOW。v2 原文的備份同樣隨那棵 worktree 清掉了。多臂比較時合併前仍由主 session 跑交叉突變（同一語義突變、各臂自己的程式碼、`go test -overlay`），不信各臂自報。
- 文件片：`doc-slice`（high，每句先回程式碼確認）；codemap／README 生成才用 doc-updater。
- 探索／定位：code-explorer（high）；判斷性探索用 general-purpose／Explore（effort 跟主 session）。
- 組材料包、批次文字改寫：quick-task（high）。graphify 抽取：quick-task 傳 `model: "sonnet"`，或 agy Flash 細切（repo `docs/graphify.md`）。
- 三取向架構對照（第 2 階段簡報前，觸發條件見 `phases/2-discuss.md`）：`code-architect`（xhigh）三顆、任務書只差取向一行。
- 丟棄式原型（第 2／3 階段，觸發條件見 `phases/2-discuss.md` 第 3 步）：general-purpose，照 SKILL.md「硬禁令」不傳 `model`。原型雖然會丟，做工粗糙會讓 owner 因「醜」否決對的方向，做工就是判斷的一部分，不降模型。
- 真瀏覽器走一趟（第 5／7 階段末）：`ui-lane-reviewer`（xhigh），與全閘同時跑、交件附走一趟套件（`phases/5-implement.md`「主 session 的驗收」、`assets/walk-kit.md`）。不拆給多顆同時走：共用 dev DB 與測試帳號會互踩，每顆都重付起環境與讀碼，還會切斷「重整後狀態」這類跨流程的接縫。
- 盲評（模型／提示詞探針）：`blind-judge`（high、不載 CLAUDE.md、只有 Read／Write／Glob；11-10 對 xhigh 的 A/B 分不出差別、維持 high，數字在 `retros/2026-11-10-skill-audit/blind-judge-ab-plan.md`「結果」）；位置由主 session 隨機化後才交給它。

## 派工前檢查
- agent 的工具集（有沒有 Write／Bash；lane-reviewer、quick-task 沒有瀏覽器與 MCP）。
- 共用任務書已寫明每棵可寫樹的唯一 writer。
- 並行 agent 的交付檔名帶 lane／片號。
- 任務書裡每條吃 Docker 的指令都包了 `scripts/dockerslot.py`，並寫了 Bash `timeout: 600000`。
- 共用一份沒實測過的處方且 >5 顆 → 先一顆探針。

## 成本參考
調路數前先跑 `scripts/laneyield.py <slug>…`（每一路的獨家發現、確認數與花費）與 `scripts/taskcost.py --slug <slug>`（各階段目錄花費）。transcript 多數訊息只記串流開頭的 `output_tokens`（少算 5–10 倍、thinking 又遮蔽），腳本的 output 金額不可信；比較時看回合數與 cache 讀寫。

### 2026-09-28，正式碼約 1000 行的一包
13 路審查＋5 路收斂驗證（每路 24–30 萬 token）＋4 片修復（約 100 萬）。13 條 MEDIUM 有 7 條是註解／文件——這是依規模分級的由來。


---

# 附件：phases/7-converge.md

# 第 7 階段：收斂

目標：每條發現都有裁決（confirmed／false positive／won't fix／unverified／owner 拍板），confirmed 的修掉，重跑全閘，寫總結。**不 commit。**

## 1. 收斂驗證（只驗值得驗的）
- 挑出**有爭議、HIGH 以上、或需要 owner 拍板**的條目，派 1–2 路 `converge-verifier`（大包依條目量分路，同層的放一路）。派工訊息只逐字附上它負責條目的地圖列與 lane 原文段落，其他 lane 全文列「需要時再讀」。純註解／文件措辭類不另派驗證——修的人邊修邊確認。驗證員一波派完，吃 Docker 的指令包 `scripts/dockerslot.py`（第 5 階段「共用資源」）；不要為了快把條目拆得更細：每顆約 20–30 分、和負責幾條幾乎無關（`references/lanes.md`「收斂驗證」）。
- **不必驗證的條目先修**：派驗證員的同一則訊息，把不在驗證名單、也不需拍板的條目組成修復片一起派出（照 §4 的做法）。條件：該片的檔案和任何待驗／待拍板條目的檔案不重疊，也不同根因（同根因、同一刀修得到的跟著待驗那條走）。這些片從第 6 階段的快照起樹；驗證與拍板完成後，剩下的片從合併後的主樹重新 `mkpatch.py`／`mkworktree.py` 起樹。為什麼：這些條目本來就由修的人確認，等驗證員與拍板只是排隊。
- 任務書用 `assets/converge-brief.md`：驗證員的工作是**試著推翻**每條宣稱（宣稱的情境可達嗎？HEAD 其實也一樣嗎？有別的機制已經擋住嗎？），推不翻才建議 confirmed；判定類別與報告格式照範本。false positive 要附推翻它的證據；推不翻也證實不了（缺環境、資料或重現不出來）的建議 `unverified`，並寫缺什麼證據、下一步、誰能補——缺證據不等於不成立。
- 需要 prod 數據才能下結論：驗證員寫出**確切查詢**與它會怎麼改變判定，由主 session 用 AskUserQuestion 問 owner 能不能跑（SKILL.md 的 prod 規則）。
- 驗證員會推翻審查 lane（例：lane 說某文件錯、驗證顯示文件對而 lane 錯）——這正是這一步的價值，裁決以驗證證據為準，並在修復任務包裡寫明「不要照 lane 原建議改」。

## 2. owner 拍板
需要拍板的條目用 AskUserQuestion 一次問完（最多 4 題）：每題兩三句白話脈絡、選項寫後果、推薦項排第一、關鍵對比附 preview。依據要來自驗證報告的實測數字，不要用審查 lane 的原始宣稱。

**第 6 階段的 checkpoint 在這裡**（SKILL.md「Checkpoint 協定」第 7 條；第 6 階段因為有事已經停過的不重複）：驗證交件後照 checkpoint 形狀回報——第 6 階段摘要（路數、CRITICAL 數、最強訊號）、驗證結果（confirmed／false positive／unverified 各幾條、推翻了哪些 lane 宣稱）、§1 已先派的修復片在修什麼——再問拍板題。沒有拍板題也停這一次；owner 回覆後才切 §4 剩下的修復片。

## 3. 裁決落檔
REVIEW.md 加「第 N 階段收斂裁決」表（標題含「收斂裁決」）：每條一列（編號、裁決、最終嚴重度、依據、處置／修在哪一片）＋名單外交叉發現（併入修復或記錄不修）。裁決欄以 `confirmed`／`confirmed-部分`／`false positive`／`won't fix`／`unverified`／`owner 拍板` 開頭（補充放括號），還沒定的寫 `pending`，修完回填——「修片確認」這類自創詞腳本認不得。宣稱嚴重度留在地圖，「最終嚴重度」欄只在這張表（`laneyield.py` 用它分 R／L），格內只放一個嚴重度字，原值或理由放括號（`LOW（原 HIGH）`）。寫完跑 `scripts/laneyield.py <slug> --no-cost --strict`：未辨認／pending／缺裁決的 R、來源認不出 lane、編號重複都會列出，exit 0 才算表齊。多包任務（同一份 REVIEW.md 有好幾輪、各輪審查目錄不同）每輪各指一個：`--review-dir "包 1=tmp/<slug>/review" --review-dir "包 2=tmp/<slug>/review2"`（等號左邊是該輪標題裡的字）。HIGH 以上的 `unverified` 不得在表裡停著：進 §2 owner 拍板，或寫進 `.claude/PRPs/BACKLOG.md`（附缺的證據與下一步）。UI 純主觀偏好不逕改，單列給 owner 拍板。SPEC／PLAN 依拍板修訂（標「第 7 階段」與日期）。
**範圍**：本包引入的、擋驗收的、擋安全上線的問題一律處置，包括審查才發現、超出原範圍的；與它同根因、同一刀修得到的既有缺口可併修（寫明哪些是既有的）。與本包無關的既有問題照 SKILL.md「backlog 的家」分三路（重要／有感進 BACKLOG，其餘只留在 REVIEW.md），不併進本包；其中碰重要面（錢、權限、未成年、資料遺失、全站可用性）或最終嚴重度 HIGH 以上的，不能只進 backlog，在 checkpoint 回報逐條點名給 owner。審查前就已 defer 的 MEDIUM／LOW 不重開。

**流出分析**（根因問「為什麼發生」，這裡問「為什麼沒更早被攔下」）：裁決落定、切修復片之前，對下列條目各答一次「哪一道閘本該更早攔下它、為什麼沒攔」。
- **誰起草**：派去驗證的條目由 `converge-verifier` 在報告附流出草稿（`assets/converge-brief.md`「流出草稿」）；主 session 審稿（回原文抽查「為什麼沒攔」的缺口），只自己寫沒派驗證的條目（本包修的上線 bug、§5 走一趟才抓到的、HIGH 以下的同類再現）。為什麼：PLAN 是主 session 寫的，自己檢討容易替計畫找理由；驗證員沒寫 PLAN、手上已有證據、本來就在試著推翻（owner 10-16 選這條，不加外審）。
- **問哪些**：最終嚴重度 HIGH 以上的 `confirmed`（含名單外交叉發現、§5 走一趟才抓到的）；同一類問題以前出現過的（子目錄 CLAUDE.md、`.claude/rules/`、BACKLOG 或 `BACKLOG-archive.md` 已有同形狀條目，graphify＋grep 查）；本包修的 bug 本身是上線後才發現的，被修的那個也算一條。其餘不問——每條都問會變成儀式。
- **答到具體的閘與缺口**：閘＝PLAN 測試矩陣、tdd 的紅、全閘的某支 pin／audit、第 6 階段某一路、hook；缺口＝矩陣沒列這個情境、pin 只蓋三個呼叫點中的兩個、那一路的任務書沒列這個面、閘沒跑到這條路徑。缺口回原文或執行確認（「註解不可信」照樣適用）。「粗心」「模型漏看」不是答案——那不是閘。
- **落點四選一**（這一例的回歸測試修片本來就會寫，這裡要的是整類）：
  1. **機械閘**：蓋全部呼叫點的守門測試、audit 腳本、hook、lint。**同類再現只能選這條或 4**：上次的文字規則已經被跳過一次，再加文字沒用（history 10-13）。
  2. **形狀規則**：照全程規則寫進子目錄 CLAUDE.md／`.claude/rules/`，讓之後的 PLAN 與實作套得到。
  3. **流程**：PLAN 矩陣欄位、審查任務書、`references/lanes.md` 的檢查面——這是改本 skill，**不自己改**，列進 checkpoint 由 owner 決定。
  4. **接受**：沒有划算的更早閘，寫一句理由（例：只有真瀏覽器看得到，第 6 階段 UI lane 已是最早的閘）。
- **落檔**：REVIEW.md 在裁決表之後另起 `## 流出分析` 標題（不放在收斂裁決標題底下），表頭 `| 編號 | 起草 | 本該攔的閘 | 為什麼沒攔 | 落點 |`，起草欄寫 `驗證員`／`主 session`，主 session 改了草稿的閘或落點寫 `驗證員→主改（原：<原落點>）` 並在「為什麼沒攔」寫理由（驗收要看主改有沒有把草稿改成「接受」）；欄名不得含「來源」「裁決」，否則 `laneyield.py`／`reviewcov.py` 會把它當地圖或裁決表讀。精簡路寫在 PROGRESS.md 同名標題下。落點 1、2 併進 §4 的修復片（進 `feat` commit）；大到要另開任務或碰別的模組就進 BACKLOG，出處指到流出分析那一列。

## 4. 修復
- 依檔案範圍切片（每個檔只屬於一片），`assets/fixplan.md` 當共用任務包：背景、owner 拍板、環境規則、紅的歸屬、交付格式。§1 已先派的片不重切，這裡只切剩下的條目。每片另寫一份 `<片號>-brief.md`（`scripts/mkbrief.py`）：從裁決表與驗證報告**逐字**摘出歸這片的條目（含建議新文字、測試設計、探針原文），不要叫每片去讀全部驗證報告。
- agent：程式碼片用 `tdd-guide`（`references/lanes.md`「實作與修復」）；文件片用 `doc-slice`。註解類條目在任務包寫明「先回程式碼確認宣稱成立再改，不成立就在報告標 false positive」。
- 碰拍板語義的紅由**主 session 先寫好、紅跑存檔**，再派實作；派工訊息點名主寫的測試不准改。
- 小修（1–3 檔、內容已確定，例如 SPEC／PLAN／openapi 描述、幾行註解）主 session 直接改；同一層、各自預估 <20 分鐘的修復片合成一片。
- 行為 bug 的修片照 SKILL.md「修片進場門檻」（會紅的指令＋觸發表寫進 brief，agent 照 `assets/fixplan.md`「行為 bug 的回饋迴圈」）。連會紅的指令都做不出來時，主 session 載入 `mattpocock-skills:diagnosing-bugs` 走完整的重現→最小化→假設→驗證。
- 每片交件：主讀 red-run（紅的原因對）、比對主寫測試未動、自己抽一個突變（`scripts/mutate.py`）；改語義的片另跑 `phases/5-implement.md`「舊語義字樣全樹 grep」；受影響包與合回一律 `scripts/recv.py`（照同檔「主親跑閘」，前端片＝該 project `ng test` 整包）。
- **修後複查只看裁決過的條目，不重開整包審查**（第 6 階段已經是完整審查）。主 session 驗不完、要派人複查時（修法改了跨層行為、或修片偏離裁決），任務書只給：該片負責的裁決條目原文、修片 diff、受影響呼叫點（`graphify affected`）。複查員逐條回「已修／未修」附 file:line——「改過」不等於「已修」，原缺陷要真的不在了；另報修片本身引入的新問題。修片 diff 以外的發現照 §3「範圍」分流，不觸發下一輪。
- **同一條修兩輪仍未收斂 → 停止原樣重派**：回頭重讀驗證證據、重定根因層或修法，或回報 owner 調整範圍。輪數或花費到頂代表該裁決了，不代表通過。
- 文件片（CLAUDE.md）可與程式碼片平行，但「Locked by／測試名清單」這類依賴程式碼片結果的句子留到最後由主 session 補。

## 5. 全閘與收尾
- 主 session 親跑 PLAN 的全閘，輸出存 `tmp/<slug>/converge/gate/`，逐項對既存紅基線（判準「零新增」；lint／ruff 這類要逐條比對，不只比數字）。
- 涉 UI：修復後的真瀏覽器走一趟派 `ui-lane-reviewer`，做法同第 5 階段：與全閘同時跑（最後一片合回後就用快照樹派出）、從走一趟套件起手，修過的條目逐條親手重驗（`assets/walk-kit.md`）。
- 耐久結論搬進子目錄 CLAUDE.md／`.claude/rules/` 之後跑 `python3 <skill>/scripts/board.py --docsize`，checkpoint 回報這包讓說明檔淨增減多少（「vs HEAD」欄）；有一份被推過上限的（根 `CLAUDE.md` 12KB、`backend-golang`／`angular-workspace` 母檔 20KB、其餘 40KB），這包內就合併改寫或拆成規則檔（SKILL.md「說明檔大小」）。
- 確認改動檔集合＝原本的檔＋收斂新增的檔：`checktree.py` 對 baseline，「清單外」warning 就是多出來的檔，逐條確認是收斂新增還是並行 session 的改動，沒有無關檔。
- 突變紀錄等證據先歸檔到 `tmp/`，再 `git worktree remove --force` 清掉所有審查／修復樹。
- PROGRESS 寫第 7 階段紀錄與「下一步」（commit 範圍、主樹上不屬於本包的改動、部署後驗收）；backlog 照 SKILL.md「backlog 的家」分三路，重要／有感寫進 `.claude/PRPs/BACKLOG.md`，PROGRESS 只寫一行「backlog：重要 N、有感 N、只留記錄 N」。
- 記憶只更新「進行中」那一條的狀態，技術結論放子目錄 CLAUDE.md。
- 本包改了 **docs／templates／`.sql`／`openapi.yaml`／任何 `CLAUDE.md`／`.claude/rules/`** 嗎？有 → checkpoint 總結加一行「graphify 圖已過期（post-commit hook 只刷 AST 層），要不要 `/graphify . --update` 由你決定」；**不自跑 `--update`**（owner 10-05：傘狀全做完才一次更新）。

→ Checkpoint：白話總結（裁決數、拍板結果、閘結果、流出分析的落點——等 owner 決定的流程改動逐條列、owner 會看到的外部變化如警報文案），附 `/compact`，等 owner 說 commit。commit 形狀與 `git commit --only` 規則見 SKILL.md。


---

# 附件：其餘階段檔的標題

`phases/1-research.md`（5,197 bytes）
# 第 1 階段：Research

`phases/2-discuss.md`（5,169 bytes）
# 第 2 階段：討論（方向收斂）

`phases/3-interview.md`（4,969 bytes）
# 第 3 階段：Interview

`phases/4-plan.md`（13,797 bytes）
# 第 4 階段：Plan
## PLAN 審查（大包／高風險包；小包與精簡路不跑）

`phases/5-implement.md`（10,060 bytes）
# 第 5 階段：TDD 實作
## 紅由誰寫（2026-09-23 放寬）
## 併發派工（2026-09-23）
## 主 session 的驗收（不放寬）
## 加速

`phases/6-review.md`（10,172 bytes）
# 第 6 階段：多方審查
## 1. 定路數
## 2. 準備審查對象（凍結快照）
## 3. 共用任務書
## 4. 派工
## 5. 收件與去重
## 6. 審完接著做第 7 階段（不停）

`phases/bug.md`（8,212 bytes）
# Bug 入口
## 止血軌
## 1. 定位與重現
## 2. 觸發表
## 3. 假設與根因
## 4. 分流（這時才判）

`phases/lean.md`（4,321 bytes）
# 精簡路
## 1. 定位與前提
## 2. 紅→綠
## 3. 審查（不省）
## 4. 收斂
## 5. 交付（唯一的 checkpoint）
## 升級

`phases/retro.md`（4,013 bytes）
# 跨任務檢討（不是第 8 階段）
## 為什麼不是每個任務的第 8 階段
## 何時跑
## 步驟
## 不要做的事
