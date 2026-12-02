# TPS 檢討＋Gemini Carbon 外審（2026-12-02）

owner 要求：「跟 gemini carbon 一起優化我的工作流，品質優先，檢視 agents 作業流程、手法是否有可以改善之處，加速開發，可以上網，TPS 精神」；Carbon 用 high（該模型上限）。範圍 11-11～12-02（21 天，約 50 個任務）。判準：品質 > 省錢 > 速度。觸發：驗收到期 21 列（≥5）。

## 0. 怎麼做
| 步 | 誰 | 產出（都在 `2026-12-02-measure/`） |
|---|---|---|
| 結清 21 列到期驗收 | 主 session 2 列、`converge-verifier` 2 顆各判一半 | `accept-verdict-A.md`、`accept-verdict-B.md` |
| 三面量測 | 主 session（現成腳本） | `taskcost21.out`、`agentcost21.out`、`wallclock21.out`、`turns21.out`、`ctxio*.out`、`claudemdcost21.out`、`laneyield-full.out`、`docsize.out` |
| 139 列流出逐列分類 | `lane-reviewer` | `leaks-summary.md`、`leaks-classified.csv`、`classify_leaks.py` |
| 現地現物：逐步看 10 顆 subagent＋1 段主 session 怎麼做事 | `lane-reviewer` | `method-audit.md`、`method-audit-scripts/` |
| owner 被問的題、選推薦項的比例 | 主 session | `auq_answers.py`、`.out` |
| 網路一手資料 | general-purpose | `web-research.md` |
| Carbon 第一輪：獨立看材料（不給主 session 結論） | `agy --model gemini-4-carbon --effort high`，cwd＝抹過帳號的材料夾，它自己讀檔 | `carbon/`（材料）、`carbon-r1.md` |
| Carbon 第二輪：反駁主 session 的草案 | 同上 | `r2/`（材料）、`draft-proposals.md`、`carbon-r2.md` |

工具發現：agy 的 Carbon 在 headless 模式**可以自己讀 cwd 的檔案**（探針 `carbon-probe/`），所以材料不必塞進 prompt、不受 90KB 上限；`references/external-review.md` 寫「headless 對任何工具自動拒絕」對 Carbon 不成立（Neon 未驗）。

## 1. 驗收結清（21 列）
| 判定 | 列 |
|---|---|
| 有用 10 | 37 agy 上限＋timeout、38 修→重走停損、39 修片進場門檻、40 checktree 全印、41 原型差異表、44 流出分析、48 拆包理由、51 run_external 絕對路徑、52 ts-lint hook、56 流程工具四修 |
| 部分有效 5 | 36 agy 交 owner 手動跑（第一次換了鏡頭）、42 PLAN 審查點名測試（R7 同形再現）、43 重走硬條件（第一次沒附 summary.json）、46 PLAN 審查四路（PLAN 該攔的列數沒降：7、8 列）、54 三取向對照 |
| 未達標 3 | 17 Backlog 入口（未結 379，門檻 300；21 天新增 120、關 8）、50 檢討本身（此前結案 11 列 0 列有用）、59 ui-lane 省 token（Bash 總量 13–22 萬字元、峰值 context 25–31 萬，門檻 9 萬、20 萬） |
| 沒用 2 | 45 原型觸發擴成三條、47 規則對照（「規則早有、PLAN 沒套用」約 11 列，門檻 ≤2） |
| 判不了 1 | 53 前端收件整包（樣本輸出已清）；但前端整包 12-01 起中位 199 秒、59% 超過 3 分，照判準要先查原因 |

**樣態**：判「有用」的 10 列有 6 列是工具或腳本改動（機械），2 列判「沒用」都是 PLAN／討論階段的文字規則。附帶：51 的 find 指令會撈到驗收表自己的說明文字、永遠非零，要改量法；40 呼叫端自己接 `| head` 仍會截掉清單。

## 2. 三面量測
**花費**（口徑修正後）：`_usage.py` 沒有 `claude-fable-5-2` 價格，Fable 5.2 主 session 全算 $0（unpriced 23,321 則）。照 5.1 計價重估（`taskcost21-fable52est.out`）：21 天約 **$15,506**（帳面 $9,508）；主 session 約 **$7,573（49%）**；subagent $7,933。用 Fable 當主 session 的任務，主 session 每任務約 $180–600，Opus 約 $45–90。
**agent**：tdd-guide 313 顆 $1,967（subagent 的 25%）、context 中位 224k；ui-lane-reviewer 70 顆 $830、單趟中位 27 分、平均 152 回合、工具時間只占 12%；blind-judge 541 顆 $251。
**owner 這一站**：主 session 問 owner 1,067 題，**選推薦項 91%**、選別的選項 6%、自己打字 1.3%（commit 21/21、prod 查詢 64/68、分流 39/44、模型 44/54、產品與設計取捨 806/880）；≥1 小時的等待 43 次、353 小時。
**說明檔**：165 份 1.52MB → 1.92MB（+26%，22 天）；三份卡在 40KB 上限下 5–170 bytes；讀一個 worker 檔會掛上 140–160KB 規則。

## 3. 價值流（TPS）
```
想法 ─▶ 七階段 ─▶ commit ─▶ 上線 ─▶ 部署後驗收
  ▲         │                         │
  │         ├─▶ △ Backlog 379（重要 111；21 天 +39／−2）
  │         └─▶ △ 流程待驗 72 列
  └── △ 32/39 任務掛 deploy（分不出真沒上、還是忘了結）
```
| 浪費 | 證據 |
|---|---|
| 不良（自己做出來的缺陷） | 139 列流出 125 列是這次改動自己帶進來的；98 列本該在第 4 階段（測試矩陣 66、PLAN 32）攔下；同一家族跨 7–12 個任務反覆（換頁／換房舊回應蓋新狀態 12 任務、焦點交接 9 任務「第 4～7 次」、測試替身失真 9、供應商錯誤分類 8、鎖序／交易／ctx 7） |
| 過度加工（文字規則疊文字規則） | 95 列「規則早就有」、其中 60 列規則寫到了這個情況；規則對照判沒用；說明檔 +26% |
| 庫存 | 重要 Backlog 以 15:1 累積；32 個任務等部署驗收；待驗 29→47→72 |
| 動作（找東西） | 現地抽樣：為找程式碼位置而搜尋占 18.6% 步數、15.9% 花費；三成搜的是任務書點了名、沒給位置的符號 |
| 等待 | 前景 sleep 迴圈只占 4% 步數，卻占 27.8% 時間；hand-back 後背景 job 沒收（一顆牆鐘 120 分、實際 39 分） |
| 重複加工 | 收件 dry-run＋apply 同一組閘跑兩次；kit 整套重跑 4 次 |
| 停線太多 | owner 的 91% 回答是「照推薦」：每一題都是一次全線停等 |

## 4. 外部證據（`web-research.md`，摘最相關的）
- Anthropic（2026-10）：一次把一顆 subagent 併回主流程，併回去分數變差才留；多 agent 用 3–15 倍 token，寫程式的工作可平行的部分比研究少。
- Claude Code 文件：一行規則一再加強調仍被漏掉，就該變成 hook；「被要求找問題的 reviewer 一定會找到什麼，每條都修會長出多餘的抽象與不可能的測試」。
- OpenAI harness 團隊：大份規則檔「立刻腐爛」；文件不夠就把規則升級成程式碼，lint 訊息直接帶修法。
- DORA：批次上線才算完成；小批次抵消 AI 帶來的不穩定；重量級外部審批沒有降低失敗率。
- 審查：多份審查合併能提升 F1，但第二家不同模型之後報酬變平（單一來源、信心低）；驗證要建立在執行上，不是另一顆模型的意見。

## 5. Carbon 第一輪（`carbon-r1.md`）與主 session 核對
| Carbon 說 | 核對 |
|---|---|
| go／database／typescript reviewer 是沒專案化的公版（Supabase RLS、`database/sql`、React `dangerouslySetInnerHTML`），還叫它重跑 `go vet`／`golangci-lint`／`psql`（tool% 48%／46%） | **成立**（`~/.claude/agents/*.md` grep 到原文；database-reviewer 末行「adapted from Supabase Agent Skills」） |
| 計價缺 Fable，主 session 被低估 | **成立**：缺 `claude-fable-5-2`；重估見 §2 |
| 價值流兩頭堆積：重要 Backlog 與 32 個 deploy；根因是單一人類瓶頸上的推式生產、零 WIP 上限 | 成立（與 11-10 TPS 檢討同一判斷，數字更糟） |
| 「規則早寫了卻沒套用」約 53 列、五類，要換機械閘 | 方向成立；逐列分類是 95 列「早有」、60 列規則真的寫到 |
| 停派 grok、刪 impact、合併第 2＋3 停站、LOW 不單獨修、主 session 預設 `/clear`、待驗上限 12 | 都撞 owner 既有決定；Carbon 第四節逐條挑戰（見 §6 主 session 的取捨） |
| 資料瑕疵：結案 11 列（主 session 寫 14）、30 個不重複任務（寫 31）、doing／owner 各 2、`db` 彙總漏併一列 | **都成立**，已更正 |

## 6. Carbon 第二輪（`carbon-r2.md`）：反駁主 session 草案
採納的修正：
- 草案 1「revert 歷史修法、閘要變紅」對 spec 寫法的 lint 不成立（lint 看測試怎麼寫，不看正式碼有沒有競態）；第 5 家族（鎖序／ctx）沒有便宜的全庫閘；一個跨 repo 大包違反拆包原則 → 改成 4 個各自小包，每道閘用「在暫存樹或 `mutate.py` 重現該缺陷形狀，`gate.py` 紅在這道閘」當出場條件；`focusProbe` 已在網路層擋寫入，該斷言的是 `.blockedWrites` 為空。
- 散文不能整段刪：閘只蓋語法子集，第 6 階段無 Bash 的 a11y 路還要靠它 → 縮成「一行指向閘＋閘蓋不到的語義邊界」。`rulesfor.py` 本體留著（`mkbrief.py` 要用），只刪 PLAN 手填表與 `--check`。
- 草案 2 的 2:1 配額算術上仍淨增（每個任務平均新增約 1.15 條重要）→ 配額跟水位掛鉤；`--is-ancestor origin/master` 不等於已上 prod → 由 `deploy.sh` 打 `prod-deployed` 標記；`board.py --deployed` 不能刪（目錄刪了就沒有結清入口）→ 改名 `--verified`、ledger 記 feat commit。比值是 19.5:1 不是 15:1；草案 2 漏寫驗收。
- 草案 3：主 session 手填 helper 位置會把便宜的搜尋轉嫁到昂貴的主 session → 改成 `mkbrief.py` 機械掃該片目標檔與同目錄測試的宣告；抽樣偏向長尾（3 顆佔 64% 金額）、`a7748` 第一次編輯前只有 40k；`run_kit --steps` 11-06 就有了；grok 在第 4 階段 PLAN 審查兩包拿 10 條獨家採納 → 只停第 6 階段常駐 grok；impact 併進 spec 有漏外部 caller 的風險 → 不砍；語言 reviewer 直接拿掉 Bash（物理上不能重跑 lint）；驗收的「tests 獨家不降」邏輯反了。
- 「沒放進去」的四項：**主 session 預設 `/clear` 站不住**——主 session 是 49% 花費，Fable 跑第 5–7 階段的派工與收件是最大單一槓桿；驗收帳上限的理由因果錯置（產品閘本來就不進 ACCEPTANCE）。
- Carbon 的排序：只能做一條就做修正後的草案 2，並把草案 1 的四道閘當成草案 2 頭幾輪拉動的題目（重要 Backlog 裡本來就躺著這幾條）。

主 session 不採的：Carbon 說「草案 3 只省小錢、該整條換成 `/clear`」——手法防呆有一半是加速（等待占 27.8% 牆鐘），而且全是機械改動、不碰判斷工作；保留成第 3 條，`/clear`＋模型另立第 2 條。

## 7. 提案（3 條）
| # | 提案 | 層級 | 刪除 | 對品質 | 驗收 |
|---|---|---|---|---|---|
| 1 | **拉動＋防呆閘**：重要 >80 條時，每做完 2 個新功能，下一個任務關掉一簇 ≥3 條重要（<80 改 2:1）；頭四輪就做四道整類閘（模板靜態閘＋只降不升數量鎖、前端非同步「在途換房／被取代」測試底座、Go 供應商契約表、共用 fixture 對真 DB 約束），各自精簡路小包，出場條件＝重現歷史缺陷形狀時閘會紅。`deploy.sh` 打 `prod-deployed` 標記、看板拆「未上線／已上線待驗收」、已上線待驗收 >5 個時先批次驗完再開新任務 | 根因（推式→拉式；文字→機械） | PLAN 第 11 條「規則對照」手填表與 `rulesfor --check`（驗收判沒用）；閘落地時對應散文縮成一行指標 | 直接減少線上已知的錢／權限／未成年缺陷；新功能變慢（估 12–33%，看拉到的條目大小） | 12-23：重要 ≤98（基線 111、前 21 天 +37）；待部署＋待驗收 ≤8（基線 32）；四道閘各附「重現時紅」的輸出。接下來 6 個完整包：流出分析標 `[gate:…]` 的同類再現 ≤2 列 |
| 2 | **主 session 換檔**：第 4 階段 checkpoint 一律 `/clear`（真相源已在 PLAN／PROGRESS），第 5–7 階段的派工、收件、跑閘、裁決用 Opus 5.5；Fable 只留第 1–4 階段與找根因。修 `_usage.py` 補 Fable 5.2 價 | 根因（主 session 佔 49% 花費） | 「開工選了模型中途不切換」改成「切換點固定在第 4 階段 `/clear`」；checkpoint 預設附 `/clear` 接續句、`/compact` 只在要延續對話時用 | skill 本來就寫「範圍明確的實作與收斂用 Opus」；裁決依據全在檔案。風險：Fable 在收斂裁決上較強——看下面的品質欄 | 12-23（修好計價後）：完整路任務主 session 花費中位降 ≥40%；主 session context 中位 ≤150k；同期流出分析每包列數不升、第 5 階段後方向翻案 0 |
| 3 | **agent 手法防呆**：`mkbrief.py` 機械附該片目標檔與同目錄測試的宣告位置表；`recv.py` 預演不跑閘、只有 `--apply` 跑一次；hook 擋前景 `while/until … sleep` 與輪詢、subagent 結束時收掉殘留背景程序；go／ts reviewer 拿掉公版內容與 Bash、改抓第 5 家族語義（ctx 耗盡、鎖序、遠端扣款後本地失敗），database-reviewer 拿掉 Supabase 內容；量尺：`away_spans` 修正、`turns.py` 加「每顆搜尋次數」「第一次編輯時 context」 | 緩解（找、等、重跑三種浪費）＋根因（reviewer 定義錯配） | 停第 6 階段常駐 grok（第 2／4 階段與 18+ 包照開）；刪 4 份 21 天零呼叫的 agent 檔（architect、code-reviewer、fastapi-reviewer、performance-optimizer） | 不改任何判斷工作；grok 第 6 階段 18 包 2 條獨家（都在同一包）；impact 不砍 | 接下來 6 個完整包：tdd-guide 每顆搜尋次數中位 −30%、context 中位 ≤190k（基線 224k）；`uilane_audit.py` poll% 0、前景等待 ≤10%；go／ts tool% ≤10%；go＋db＋ts 每包「中以上已確認」≥2.56 條 |

另記（不佔名額）：前端整包 12-01 起中位 199 秒、59% 超過 3 分，照驗收 53 的判準要先查原因；驗收 51 的量法會撈到自己、要改；`references/external-review.md` 補「Carbon 在 headless 能讀 cwd 檔案」；owner 一題一題被問（1,067 題、每次呼叫平均 1.4 題），第 3 階段同批併問是下一輪候選。

## 7b. 多餘地圖（owner 追問：「agent 手法是我最想知道能不能優化的，擔心有些工作方式是多餘的」）
補量：doc-slice 192 顆＝合成審查報告 53（$127）、PM 項目卡 37、規則檔 26、其他；收斂裁決 24 個任務 1,282 條：誤報 118（9%）、降級 227、升級 1、不修 216、交 owner 拍板 122。

| 判斷 | 項目 | 證據 |
|---|---|---|
| **不多餘（留）** | tdd-guide、pr-test-analyzer、a11y、comment、silent、security、codex、收斂驗證員、第 5 階段真瀏覽器走一趟 | tests 58 條獨家 $6／條；a11y $4／條；驗證員擋掉 9% 誤報＋18% 嚴重度灌水（降 227、升 1） |
| **多餘（已在第 3 條）** | 第 6 階段常駐 grok；4 份零呼叫 agent 檔；go／ts 重跑 lint；收件 dry-run 再跑一次閘；PLAN 手填規則對照（第 1 條） | 見 §7 |
| **多餘（證據夠，待拍板）** | 第 6 階段 UI lane（第 5 階段已走一趟、之後沒改前端時）；「原型觸發擴成三條」 | ui 17 包 $157、4 條獨家、15 包零；驗收 45 判沒用 |
| **可能多餘（一次拿掉一顆試 3 包，流出不升才正式拿掉）** | impact 路；timing 路（改成碰串流／佇列／斷路器才開）；大包 PLAN 審查四路；沒改 SQL 時的 database-reviewer | impact 17 包 $164／2 條；timing 18 包 $124／4 條；PLAN 審查判部分有效（PLAN 該攔的列數沒降）；db 沒改 SQL 的包本來就沒東西審 |
| **多餘的是「量」不是 agent** | 每任務約 53 條審查發現、5 條交 owner 拍板；owner 被問 1,067 題、91% 照推薦 | 外部證據：「被要求找問題的 reviewer 一定找得到什麼」（Claude Code 文件） |

## 8. 拍板（owner 12-02）
- **採用 1** 拉動＋防呆閘。
- **採用 3** agent 手法防呆，加上 owner 追加的兩項：**UI 兩次合一次**（第 5 階段走一趟兼做畫面／UX 審查；第 6 階段只在之後改過前端才派 UI lane。owner 問「UI 審查是否全移到第 6 階段並行」，主 session 反對：走一趟在 20 包裡有 6 包找到要開修片的 bug，並行會讓 10 多路審查審到要改的舊碼，且走一趟後是 owner 決定花第 6 階段錢的停站；並行每包只省約 25 分）與**改善工具箱**（只看主要工位：主 session、tdd-guide、ui-lane-reviewer、lane-reviewer；檢討時跑）。`_usage.py` 補 Fable 5.2 價屬量尺修正，併入 3。
- **不採**：2 主 session 第 4 階段後換 Opus；impact／timing／PLAN 審查「一次拆一顆試 3 包」；沒改 DB 不派 database-reviewer；撤回原型觸發三條。
- 驗收：21 列結清移到「結案」；新增待驗 4 列（提案 1 兩列、提案 3 一列、工具箱一列）；待驗 70→53 列。

## 9. 落地清單（新 session 照做；做完逐項勾，改 skill 的同時在 `references/history.md` 加列）
提案 1
- [x] SKILL.md「排序」加拉動配額（重要 >80：每 2 個新功能後下一個任務關一簇 ≥3 條；≤80：2:1）；「已上線待驗收 >5 先批次驗完再開新任務」。
- [x] `phases/4-plan.md` 刪第 11 條手填規則對照與 `rulesfor.py --check` 閘（`rulesfor.py` 本體留給 `mkbrief.py`；`reviewcov`／`planview` 若有檢查 `## 規則對照` 一併拿掉）；`phases/7-converge.md` 流出分析加 `[gate:…]` 標籤規則。
- [~] `board.py`：讀 `prod-deployed` 標記拆「未上線／已上線待驗收」；`--deployed` 改名 `--verified`；ledger 記 feat commit。repo `ops/deploy.sh` 成功後打 `prod-deployed` 標記（碰部署腳本，交 owner 過目）。（12-02：board.py 部分完成；`deploy.sh` 改動稿待 owner 過目——做成推 `prod-deployed` 分支而非 tag，`git fetch` 才會跟著動）
- [ ] 四道整類閘對到 BACKLOG「重要」既有條目（先 grep，有就改狀態為任務），各開精簡路任務，排進頭四輪拉動；出場條件＝在暫存樹或 `mutate.py` 重現歷史缺陷形狀時閘紅；閘落地時對應 `.claude/rules/` 散文縮成一行指標＋閘蓋不到的語義邊界（不整段刪）。
提案 3
- [x] `_usage.py` 補 `claude-fable-5-2` 價（先查 claude-api skill 的價目）；`away_spans` 把 hand-back 後被通知叫醒的時間算 away；`turns.py` 加「每顆搜尋次數」「第一次編輯時 context」。
- [x] `mkbrief.py`：機械掃該片目標檔與同目錄測試的函式／型別／`stub*`／`fake*`／`fixture*` 宣告，附位置表（不掃反引號、不要主 session 手填）。
- [x] `recv.py`：不帶 `--apply` 只驗交付檔、範圍、突變還原，不跑閘；`--apply` 跑一次。
- [ ] repo hook：擋前景 `while|until … sleep` 與 `pgrep` 輪詢；SubagentStop 收殘留背景程序。
- [ ] `~/.claude/agents/go-reviewer.md`、`typescript-reviewer.md` 拿掉公版段落與 Bash，改本專案陷阱清單（第 5 家族：ctx 耗盡、鎖序、遠端扣款後本地失敗、扣費前大請求成本；TS：Signal 時序、換房 async）；`database-reviewer.md` 拿掉 Supabase／RLS／`psql` 段落。
- [ ] `references/lanes.md`、`phases/6-review.md`：停第 6 階段常駐 grok（第 2／4 階段與碰 18+／學齡字表的包照開；`reviewcov.py` 不因少一路擋關）；UI 兩次合一次（`phases/5-implement.md` 走一趟任務書加畫面／UX 檢查清單，第 6 階段 UI lane 條件化）。
- [ ] 刪 `~/.claude/agents/` 的 architect、code-reviewer、fastapi-reviewer、performance-optimizer（先 grep skill 與 repo 有沒有點名）。
- [ ] 工具箱 `scripts/kaizen.py`：把 `2026-12-02-measure/method-audit-scripts/` 收進 `scripts/`，一個指令對四種工位出卡（抽樣分類、基準、產出、對策、`--since <日期>` 前後比）；`recv.py --agent-id`、`synth.py` 引入片欄、`phases/bug.md` 修 bug commit 帶 `Origin:`。
另記
- [ ] 查前端整包變慢（12-01 起中位 199 秒、59% 超過 3 分；驗收 53）。
- [ ] `references/external-review.md` 補「Carbon headless 能讀 cwd 檔案」，評估 agy 改用讀檔材料夾（可解 90KB 上限）。
