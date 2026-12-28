# 第 6 階段：多方審查

目標：從不同鏡頭找缺陷，每條附嚴重度、file:line、具體證據，全部寫進 `REVIEW.md` 的去重地圖。

## 1. 定路數
先跑 `scripts/numstat.py` 看實際規模，對照 SKILL.md「依規模分級」與 `references/lanes.md` 定 lane 清單。拿不準就往完整走。

## 2. 準備審查對象（凍結快照）
1. `scripts/mkpatch.py` 產 `change*.patch`、`baseline.sha256`、`files.txt`（排除無關的任務目錄與 `tmp/`）。
2. `scripts/mkworktree.py` 建 **唯讀快照**（所有 lane 的 file:line 以它為準），突變一律 `scripts/mutate.py`：只改 `.go` 的走 overlay，直接在快照上跑、不碰樹；前端、Python 或 `.sql` 才要另建一棵**突變樹**，指定唯一 writer（通常 pr-test-analyzer）。兩種都有時分成兩份 manifest、兩棵樹**同時開跑**，派工單把兩棵樹的路徑都寫上。
3. 為什麼不讓 lane 直接看主樹：有 Bash 的 lane 遇到「想驗證」的衝動就會寫檔；快照的免疫力來自「沒有人寫它」。可寫的樹在**所有** lane 的共用任務書明寫「唯一 writer＝X」，不只寫在 X 的 prompt。
4. 快照裡放一份 `tmp/review-input/`（SPEC、PLAN、patch、files.txt），給外審用。
5. **測試檢查員在第 5 階段已經先派的**：先確認它落檔了（`lane-test.status.json` 有 `baseline`），凍結後、派工前跑 `python3 scripts/reviewcov.py tmp/<slug>/review --list` 看 `test` 那一列（其他路還沒交件，顯示 missing 是正常的）。`ok`＝之後沒改過檔，沿用它的報告，這次扇出不派 `lane-test`。`stale` 會列出它跑完之後改過的檔（走一趟的修片）：多寫一張 `tasks/test-delta.md`，加派一路 `lane-test-delta`（自己一個 Workflow，見 §4；`pr-test-analyzer`；必讀 `lane-test.md` 與這幾個檔的 diff，只查這幾個檔），它過了 `test` 那一列才會放行；改過的檔超過原本一半，就不做補查、整路重派 `lane-test`。那顆還在跑，就先派其他路，它落檔後再照這條判。

## 3. 共用任務書
從 `assets/review-brief.md` 填：這包在做什麼（白話）、真相源、審查對象與新檔清單、環境規則（唯讀、禁在 host 跑會重建共用環境的指令、測試配方、禁連 prod 與量測 API）、證據規則（註解與文件不是證據、任務書裡的事實是待否證的假設）、**已知既存紅**（不要報）、owner 指定的重點面 F1…、報告格式與「已查證無問題」一節。
任務書本身加必讀材料照 SKILL.md「任務包瘦身」控制在約 90KB 內（審查對象的 diff 與程式碼不算）：SPEC／PLAN 只逐字摘與本包相關的節，全文路徑列「需要時再讀」；規格忠實度 lane 例外，可讀 SPEC 全文。
任務書裡每條 invariant 都標出處（SPEC 條號或參照實作的 file:symbol）並先回查——它同時是第 7 階段的裁決依據，寫錯會把正確實作判成違規。「某功能只在使用者觸發時才跑」「某欄位有讀者」這類要 grep 到實際呼叫點才寫。

## 4. 派工
- **內部 lane 一律用 `Workflow` 扇出**（owner 10-07；先載 `workflow-authoring`）：每路一份派工單 `tmp/<slug>/review/tasks/<名>.md`（鏡頭、必讀／需要時再讀、可跑的指令），script 只放 `{key, agentType}` 清單＋一段共用交件句，`agent(prompt, {agentType, label: 'lane-<名>', schema})`（不傳 model／effort，frontmatter 會保留；關注面 lane 用 `lane-reviewer`，不用 general-purpose）。Workflow 內的 subagent 寫不了報告檔 → schema 帶 `report_markdown`（全文）＋`summary`＋`counts`（`{critical, high, medium, low}`，該路自己數的條數）；**script 只回 summary／counts**（全文不灌回主 session），收件時 `scripts/wf_reports.py` 從 run 的 `journal.jsonl` 抽 `report_markdown` 落檔成 `lane-<名>.md`、`counts` 存進 status 檔給 `reviewcov.py` 對帳。外審三路是 CLI，不進 Workflow，同一則訊息用 `run_external.py` 背景跑。
- **扇出前把規則檔分給各路**：快照凍結了、派工單也都寫完，跑一次 `python3 scripts/rulesfor.py --assign tmp/<slug>/review --root <快照>`。這次改動命中的每一份 `.claude/rules/` 與子目錄 `CLAUDE.md` 恰好分給一路，寫進那張派工單的「歸你核對的規則」，對照存成 `rules.json`；之後增減派工單就再跑一次。測試、真瀏覽器、`-delta` 與外審不分。為什麼：檢查員讀碼有 96% 是 Bash 一次串好幾個檔，這種讀法不會載入規則，12-22 換模型後每人拿到的規則檔從 7–12 份掉到 1–5 份，沒有任何地方會報錯。
- 外審三路照 `references/external-review.md`：先 `git -C` 確認在 repo 根、`wc -c` 材料、agy 材料要自含且 ≤90KB（`run_external.py` 的 `AGY_MAX_BYTES`，超過直接 exit 2）；全部背景跑，大包前 8 分鐘 0 輸出屬正常。
- lane 死掉或外審跑不了：記清楚是「沒跑」還是「空跑」，**換一個不同鏡頭替補**，不同質重跑（常被漏的鏡頭見 `references/lanes.md`）；agy 例外：CLI 跑不動不替補，材料包交 owner 手動跑（`references/external-review.md`「材料包」agy 條），屬 §6 的「照舊停」；跑不了的原因（例如缺金鑰）屬 owner 的設定，主 session 不改 owner 的 CLI 設定、也不去讀它的憑證。
- 規格忠實度 lane 要主動列「本節沒處理的 3 個情境」——fan-out 抓錯誤行為，case walk-through 才抓缺少的行為。
- 註解 lane 分「該刪（複述程式碼）／該補（非直覺處沒寫）／該修（與行為不符或過時）」。
- 測試 lane 用突變驗證 PLAN 記的閘指令（`-run` regex、`--include`）真的跑得到本包測試——否則 PROGRESS 的「全綠」可能是空集合全綠。有維度表的另做兩個突變：在取值來源加一個新值、讓一個出口繞過單一閘點，窮舉表測都必須紅。
- **突變先跑相關測試，沒抓到才整包**：manifest 的 `test:` 寫 PLAN 閘指令原樣。閘指令本身帶 `--run`／`--include`／pytest 路徑的照原樣跑；整包的（沒有篩選），每個突變加一行 `narrow:`，只寫篩選、旗標寫全名——突變檔同名 `_test.go`／`.spec.ts`／`test_*.py` 裡的測試，加上你預期會抓到它的測試（`--run ^TestFoo` 用前綴涵蓋一族；前端寫 `projects/<project>/src/` 底下的 spec 檔，不寫 glob）。`mutate.py` 先跑子集，抓到就是 KILLED，例外三個：每條 `test:` 的第一個子集殺死會再用 `test:` 跑一次、以它的結果定案（它跑不起來就是 INVALID，不拿子集的殺死頂）；`test:` 沒抓到子集抓到的，那條 `test:` 之後的突變直接跑 `test:`；Go 的殺死全來自既存紅子測試的上層測試時交給 `test:`。子集沒抓到、沒跑到測試、等不到槽、或未突變就不綠，自動改用 `test:` 判；報告第二行 `NARROW tried=… fell_back=… disagreed=… checked=… unnarrowed=… fb_survived=… fb_missed=… fb_unusable=…`，`unnarrowed` 不是 0＝有整包閘的突變沒寫 `narrow:`；`fell_back` 分三種：`fb_survived`＝整包也沒抓到（這是測試漏洞，不是子集挑壞）、`fb_missed`＝整包抓到而子集沒抓到（子集漏了那支測試）、`fb_unusable`＝其餘，先看那個突變的 `narrow result:` 與 `result` 行再動手：只有未突變不綠、沒對到測試才是 `narrow:` 要改；等不到槽、殺死只來自既存紅子測試的上層、`test:` 自己 INVALID 都不是。Go 的 `test:` 點了好幾個 package 時，`narrow:` 要在每個 package 都命中至少一支測試，有一個沒有，`mutate.py` 在開跑前就整份退回：給那個突變自己的 `test:`（閘指令原樣、只留放那些測試的 `--pkg`），在那裡存活的要再用完整閘指令跑過才能報成測試漏洞。`WARN overlay-blind` 點名的守衛照舊在實檔副本證明。為什麼：測試 lane 在 12 輪內審有 8 輪最後交件，其他路交完後它多跑的 127 分鐘裡，89 分鐘在等逐個突變重跑整包（history 12-14 突變子集列）。
- 涉 UI 的 UI/UX lane（`ui-lane-reviewer`）以 SPEC 的 UI/UX 條目驗收：design system 一致性、無障礙（語意標籤、鍵盤、焦點）、loading／empty／error 狀態、響應式；用瀏覽器實際渲染、截圖為證，每次量測附 DOM 指紋證明量的是本包。驗不了的標「需人工目視」交 owner。第 5 階段的走一趟套件只給起環境的部分（`env.sh`、`login.js`、種資料），不給量測腳本與上一輪結果（`assets/walk-kit.md`「誰能用哪部分」）。
- 測試 lane 的整合突變與閘經 `mutate.py`／`gate.py` 跑、自己拿 Docker 槽，不包 `scripts/dockerslot.py`；其他吃 Docker 的指令才照第 5 階段「共用資源」包；內審同一則訊息一次派完、不分波，分兩個 Workflow：**測試那一路（`test`／`test-delta`）自己一個，其他各路合一個**。為什麼：Workflow 要裡面每一路都交件才通知，12-07～12-28 有 21 批的最後一路讓其他人多等超過 15 分鐘，至少 17 批是它；拆開後其他路到齊就能合成（§5 `--late`）。測試 lane 的突變與測試批次背景跑（帶 `--out`），沒事可做時用 `mutate.py --await`／`gate.py --await` 一次等到結果，不用 `ls`／`date`／`sleep` 查進度、不寫 waiter（`pr-test-analyzer` 規則；11-07：它是審查波最慢的一路；12-08：每次約 40 次查進度、佔該路花費約三分之一）。
- 會寫檔的突變只在突變樹做；主 session 在審查期間起的 dev server／`go run` 記下啟動時間——「檔案已還原」不等於「跑著的程序已還原」。

## 等的時候先做
- **各路在審**：PROGRESS 本階段的紀錄骨架；第 7 階段兩份任務書的固定段落——修復任務包（`assets/fixplan.md`）與收斂驗證（`assets/converge-brief.md`）的背景、owner 拍板、環境規則、閘指令，條目留空，放 `tmp/<slug>/converge/`。
- **合成在跑**：照 `findings-index.md` 先讀全部 CRITICAL／HIGH 的原文（§5 核對時本來就要讀）。
- **不做**：改主樹（審完要對 baseline，修片也從快照起樹）；合成派出去之前讀 lane 報告（§5）。

## 5. 收件與去重
- 每份報告先 `grep -i truncated`；審完 `scripts/checktree.py --baseline <review 目錄>/baseline.sha256 <主 checkout>` 驗一次：baseline 檔不符＝有 lane 寫到主樹；「清單外」warning 逐條看是不是並行 session／owner 的正常改動（主 checkout 是共用的，所以預設只警告）。
- lane 回報與任務書的 invariant 衝突時，先驗 invariant 再驗 finding；invariant 的勘誤寫進 REVIEW.md（只在對話裡說，compact 後第 7 階段會沿用錯版本）。
- **合成交給 `doc-slice`**（owner 10-05 定），**派工零手工**：其他各路那個 Workflow 的完成通知一到就跑 `python3 scripts/synth.py --review-dir tmp/<slug>/review --review-md <REVIEW.md> --journal <run 的 journal.jsonl> [--section <輪標題字>] [--ack-manual <lane>] [--waive <lane>=<理由>] [--late test] [--note "<這輪特殊事項>"]`——它依序做 `wf_reports.py` 落檔、盤點每一路（內審 `tasks/*.md`、外審 `ext-*.log`／status）、`reviewcov.py --index`、照 `assets/synth-brief.md` 產 `synth-task.md`，最後印一行派工句；外審還沒交件就 exit 3 並列出哪幾路（等它們的背景通知再跑一次，或 `--waive`），不要自己 sleep 等。主 session 在這之前**不讀 lane 報告**（核對在合成之後）。為什麼：11-07 量 16 次審查，內審跑完到合成開工中位 6.2 分、共 170 分，其中 165 分是主 session 自己在讀報告與手寫合成任務書，工具等待只 5 分。任務書給各 lane 報告路徑、索引路徑、本節格式與 intake gate；計數表直接貼進「執行結果」、逐條清單當核對單，不手數；去重、合併與嚴重度判斷仍讀報告原文。它寫 REVIEW.md 的 lane 配置表、執行結果、重點面結論表（每個 F 一列＋主要證據 lane）、**去重地圖**（放在標題含「去重地圖」的節；R1…＝MEDIUM 以上、L1…＝LOW；表頭至少有編號、宣稱嚴重度、一句話、位置、**來源**——來源格只寫條目編號 `<lane>#<n>`（索引裡的 id），備註另開欄；最後附幾路同報；一份 REVIEW 放多輪或多包時每輪各自一節、各自編號），intake gate 擋下的條目列進「未收錄」一節、各附一句理由。
- **測試那一路晚到**：合成時它還沒交件就加 `--late test`（補查用 `--late test-delta`），不等它；失敗的不算晚到。它交件後，主 session 跑 `python3 scripts/wf_reports.py --journal <它的 journal.jsonl> --out-dir tmp/<slug>/review --only lane-<名>`，讀那一份報告，把每一條補進同一張去重地圖（併進既有列的來源格，或接著編號），再跑 `synth.py` 最後印的 `late:` 那條指令到 exit 0。最晚在第 7 階段的 checkpoint 之前補完（`phases/7-converge.md` §2）。
- **主 session 核對而不逐份重讀**：`scripts/reviewcov.py tmp/<slug>/review <REVIEW.md>` 要 exit 0（一份 REVIEW 放多輪時加 `--section <該輪標題字>`）：預期的每一路（`tasks/*.md`＋`ext-*.log`＋`*.status.json`）都交件且狀態 ok（失敗、缺件、空檔、早於快照的舊報告、同一份報告混了別種 `[SEVERITY]` 標題形狀或標題黏在前一段文字後、Workflow 的 `counts` 與標題數不合都會擋），每條發現都在地圖表格的「來源」欄或未收錄節（只出現在敘述、其他欄位或收斂裁決表裡不算），地圖編號不重複，來源沒有指到不存在的條目（`go#9` 而 go 只有 8 條、拼錯的 lane 名）；缺「位置」欄或條目沒有位置行只印 WARN；沒照標題格式的報告（常是外審）主 session 親讀後加 `--ack-manual <lane>`，併進地圖時來源格寫 lane 名不帶編號（`grok(HIGH)`），`--index` 會把它沒編號的 `[SEVERITY]` 行另列一節；跑不了而換鏡頭替補的加 `--waive <lane>=<理由與替補>`；再讀全部 CRITICAL／HIGH 原文、隨機抽 3 條 MEDIUM 原文對地圖。合錯（兩條不同的被併成一條）就拆開並在地圖註明。
- **`rules-missing`**（`synth.py` 與 `reviewcov.py` 都擋）：有規則檔沒出現在任何一份報告的「## 規則核對」。只缺一兩份，主 session 自己讀完對 diff，寫一份 `lane-rules.md` 補上（要有「## 已查證無問題」與「## 規則核對」兩節）；缺得多就寫 `tasks/rules.md`、重跑 `rulesfor.py --assign`（只會分到還沒核對的），補派一路 `lane-reviewer`。忘了分、沒有 `rules.json` 的也照這樣補。
- intake gate：只有「嚴重技術債」或「潛在 bug 風險」（含跨層漂移、誤導性註解）才進地圖；審美、風格偏好、PLAN「不做清單」裡的東西不進（除非證明本包讓它變糟）。
- 收件後 lane 報告原文留在 `tmp/`，REVIEW.md 只留地圖與結論。

## 6. 審完接著做第 7 階段（不停）
寫 PROGRESS，發一則摘要（路數、零／幾條 CRITICAL、最強訊號、哪幾條會進拍板題），明說接著派收斂驗證，然後直接照 `phases/7-converge.md` §1 派收斂驗證與不必驗證的修復片（SKILL.md「Checkpoint 協定」第 7 條）。摘要裡不問拍板題（那些在第 7 階段 §2 用 AskUserQuestion 問），不修待驗證或待拍板的條目。快照與突變樹留著給第 7 階段用。

有 CRITICAL、有發現質疑 SPEC 的方向或範圍、某一路跑不了而替補要 owner 決定（含 agy 要 owner 手動跑）、`reviewcov.py` 沒過，或 PROGRESS 開頭分流行寫了「每站都停」 → 照舊停 Checkpoint（回報附：路數、零／幾條 CRITICAL、最強訊號、哪幾條要 owner 拍板），owner 說「繼續」才進第 7 階段。
