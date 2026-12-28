# 第 7 階段：收斂

目標：每條發現都有裁決（confirmed／false positive／won't fix／unverified／owner 拍板），confirmed 的修掉，重跑全閘，寫總結。**不 commit。**

## 1. 收斂驗證（只驗值得驗的）
- 挑出**有爭議、HIGH 以上、或需要 owner 拍板**的條目，派 1–2 路 `converge-verifier`（大包依條目量分路，同層的放一路）。派工訊息只逐字附上它負責條目的地圖列與 lane 原文段落，其他 lane 全文列「需要時再讀」。純註解／文件措辭類不另派驗證——修的人邊修邊確認。驗證員一波派完，吃 Docker 的指令包 `scripts/dockerslot.py`（第 5 階段「共用資源」）；不要為了快把條目拆得更細：每顆約 20–30 分、和負責幾條幾乎無關（`references/lanes.md`「收斂驗證」）。
- **不必驗證的條目先修**：派驗證員的同一則訊息，把不在驗證名單、也不需拍板的條目組成修復片一起派出（照 §4 的做法）。條件：該片的檔案和任何待驗／待拍板條目的檔案不重疊，也不同根因（同根因、同一刀修得到的跟著待驗那條走）。這些片從第 6 階段的快照起樹；驗證與拍板完成後，剩下的片從合併後的主樹重新 `mkpatch.py`／`mkworktree.py` 起樹。為什麼：這些條目本來就由修的人確認，等驗證員與拍板只是排隊。
- 任務書用 `assets/converge-brief.md`：驗證員的工作是**試著推翻**每條宣稱（宣稱的情境可達嗎？HEAD 其實也一樣嗎？有別的機制已經擋住嗎？），推不翻才建議 confirmed；判定類別與報告格式照範本。false positive 要附推翻它的證據；推不翻也證實不了（缺環境、資料或重現不出來）的建議 `unverified`，並寫缺什麼證據、下一步、誰能補——缺證據不等於不成立。
- 需要 prod 數據才能下結論：驗證員寫出**確切查詢**與它會怎麼改變判定，由主 session 用 AskUserQuestion 問 owner 能不能跑（SKILL.md 的 prod 規則）。
- 驗證員會推翻審查 lane（例：lane 說某文件錯、驗證顯示文件對而 lane 錯）——這正是這一步的價值，裁決以驗證證據為準，並在修復任務包裡寫明「不要照 lane 原建議改」。

## 等的時候先做
- **驗證員在跑**：剩下修復片的切法與 brief 骨架（檔案範圍、閘指令、條目原文先放，裁決與修法留空）；自己要寫的流出分析列（沒派驗證的條目）；收尾走一趟的任務書（從第 5 階段套件起手，修過的條目清單留空）。
- **修復片在跑**：PROGRESS 本階段的紀錄骨架、裁決表已定的列、下一批修復片的 brief。
- **收尾走一趟在跑**：BACKLOG 分流、流出分析、規則檔要搬的耐久結論（§5）。
- **不做**：替還沒驗完的條目先寫修法或先問拍板題——驗證員會推翻，依據要用它的實測數字（§2）。

## 2. owner 拍板
需要拍板的條目用 AskUserQuestion 一次問完（最多 4 題）：每題兩三句白話脈絡、選項寫後果、推薦項排第一、關鍵對比寫進選項說明（選項不帶 `preview`，工具會整題退回）。依據要來自驗證報告的實測數字，不要用審查 lane 的原始宣稱。

**第 6 階段的 checkpoint 在這裡**（SKILL.md「Checkpoint 協定」第 7 條；第 6 階段因為有事已經停過的不重複）：第 6 階段晚到的測試那一路要先併進地圖（`synth.py` 印的 `late:` 指令 exit 0；它還沒交件就等它，這裡是最後一個等它的地方），要驗證的條目補派驗證員。驗證交件後照 checkpoint 形狀回報——第 6 階段摘要（路數、CRITICAL 數、最強訊號）、驗證結果（confirmed／false positive／unverified 各幾條、推翻了哪些 lane 宣稱）、§1 已先派的修復片在修什麼——再問拍板題。沒有拍板題也停這一次；owner 回覆後才切 §4 剩下的修復片。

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
- **整類閘標籤**：這一列屬於下列四個家族之一時，「本該攔的閘」欄開頭寫 `[gate:<slug>]`——閘還沒落地也標，量的是落地之後還有沒有同類再現：
  `a11y-static`（模板寫法：裸 `(keydown.enter)`、live region 落在 `@if` 裡、裸 `history.back()`，由 `check-a11y-static.mjs`＋只降不升的白名單擋）；`async-stale`（換頁／換房／被新請求取代時舊回應蓋掉新狀態，由共用的在途測試底座擋）；`provider-contract`（Go 供應商錯誤分類：無狀態碼錯、內容拒看、ctx 取消、總時限，由註冊表＋契約表測擋）；`fixture-check`（共用測試替身與真 DB 的 CHECK／FK 不一致）。新的整類閘落地時在這裡補一個 slug。為什麼：12-02 檢討 139 列流出裡同一家族跨 7–12 個任務反覆；提案 1 的驗收是「接下來 6 個完整包，標籤的同類再現 ≤2 列」，用 `accept.py show <slug> REVIEW.md | grep -c '\[gate:'` 數，不標就只能人工重分類。
- **落檔**：REVIEW.md 在裁決表之後另起 `## 流出分析` 標題（不放在收斂裁決標題底下），表頭 `| 編號 | 起草 | 本該攔的閘 | 為什麼沒攔 | 落點 |`，起草欄寫 `驗證員`／`主 session`，主 session 改了草稿的閘或落點寫 `驗證員→主改（原：<原落點>）` 並在「為什麼沒攔」寫理由（驗收要看主改有沒有把草稿改成「接受」）；欄名不得含「來源」「裁決」，否則 `laneyield.py`／`reviewcov.py` 會把它當地圖或裁決表讀。精簡路寫在 PROGRESS.md 同名標題下。落點 1、2 併進 §4 的修復片（進 `feat` commit）；大到要另開任務或碰別的模組就進 BACKLOG，出處指到流出分析那一列。

## 4. 修復
- 依檔案範圍切片（每個檔只屬於一片），`assets/fixplan.md` 當共用任務包：背景、owner 拍板、環境規則、紅的歸屬、交付格式。§1 已先派的片不重切，這裡只切剩下的條目。每片另寫一份 `<片號>-brief.md`（`scripts/mkbrief.py`）：從裁決表與驗證報告**逐字**摘出歸這片的條目（含建議新文字、測試設計、探針原文），不要叫每片去讀全部驗證報告。
- agent：程式碼片用 `tdd-guide`（`references/lanes.md`「實作與修復」）；文件片用 `doc-slice`。註解類條目在任務包寫明「先回程式碼確認宣稱成立再改，不成立就在報告標 false positive」。
- 碰拍板語義的紅由**主 session 先寫好、紅跑存檔**，再派實作；派工訊息點名主寫的測試不准改。
- 小修（1–3 檔、內容已確定，例如 SPEC／PLAN／openapi 描述、幾行註解）主 session 直接改；同一層、各自預估 <20 分鐘的修復片合成一片。
- 行為 bug 的修片照 SKILL.md「修片進場門檻」（會紅的指令＋觸發表寫進 brief，agent 照 `assets/fixplan.md`「行為 bug 的回饋迴圈」）。連會紅的指令都做不出來時，主 session 載入 `mattpocock-skills:diagnosing-bugs` 走完整的重現→最小化→假設→驗證。
- 每片交件：主讀 red-run（紅的原因對）、比對主寫測試未動、自己抽一個突變（`scripts/mutate.py`）；改語義的片另跑 `phases/5-implement.md`「舊語義字樣全樹 grep」、碰版面的片另跑同檔「極端資料情境」；受影響包與合回一律 `scripts/recv.py`（照同檔「主親跑閘」，前端片＝該 project `ng test` 整包，片交件前跑過同一份內容就沿用）。
- **修後複查只看裁決過的條目，不重開整包審查**（第 6 階段已經是完整審查）。主 session 驗不完、要派人複查時（修法改了跨層行為、或修片偏離裁決），任務書只給：該片負責的裁決條目原文、修片 diff、受影響呼叫點（`graphify affected`）。複查員逐條回「已修／未修」附 file:line——「改過」不等於「已修」，原缺陷要真的不在了；另報修片本身引入的新問題。修片 diff 以外的發現照 §3「範圍」分流，不觸發下一輪。
- **同一條修兩輪仍未收斂 → 停止原樣重派**：回頭重讀驗證證據、重定根因層或修法，或回報 owner 調整範圍。輪數或花費到頂代表該裁決了，不代表通過。
- 文件片（CLAUDE.md）可與程式碼片平行，但「Locked by／測試名清單」這類依賴程式碼片結果的句子留到最後由主 session 補。

## 5. 全閘與收尾
- 主 session 親跑 PLAN 的全閘，輸出存 `tmp/<slug>/converge/gate/`，逐項對既存紅基線（判準「零新增」；lint／ruff 這類要逐條比對，不只比數字）。
- 涉 UI：修復後的真瀏覽器走一趟派 `ui-lane-reviewer`，做法同第 5 階段：與全閘同時跑（最後一片合回後就用快照樹派出）、上一輪單顆 ≥30 分就拆兩顆、從走一趟套件起手，修過的條目逐條親手重驗（`assets/walk-kit.md`）。
- 耐久結論搬進子目錄 CLAUDE.md／`.claude/rules/` 之後跑 `python3 ~/.claude/skills/seven-phase/scripts/board.py --docsize`，checkpoint 回報這包讓說明檔淨增減多少（「vs HEAD」欄）；有一份被推過上限的（輸出標「過大」），這包內就合併改寫或拆成規則檔，拆出去的那份 `paths:` 收到它講到的檔；輸出末段「一起載入」最重的幾組裡有這包碰過的說明檔時，一併回報那一組的大小（SKILL.md「說明檔大小」）。
- 確認改動檔集合＝原本的檔＋收斂新增的檔：`checktree.py` 對 baseline，「清單外」warning 就是多出來的檔，逐條確認是收斂新增還是並行 session 的改動，沒有無關檔。
- **收尾清理（硬閘）**：突變紀錄等證據先歸檔到 `tmp/<slug>/`（放在樹外面），再跑 `python3 ~/.claude/skills/seven-phase/scripts/cleanup.py --slug <slug> --root <任務所在的樹> --apply`。它依序停掉這包起的 gateway 與頁面伺服器、刪走查資料庫、移除 `tmp/<slug>/` 底下所有審查／修復／走查樹、刪 gateway 執行檔、頁面建置與過期 pid 檔、清殘留測試容器與 go 的暫存夾；報告、log、截圖、閘輸出是證據，不刪。第一行 `CLEANUP <slug> OK … left=0` 才算過，這一行貼進 PROGRESS 的閘結果與 checkpoint 回報；`LEFT` 的每一條照它寫的原因處理（資料庫還有別的連線、樹的狀態存不了、git 不認得的樹目錄），處理不了就在回報裡點名。不要再手打 `git worktree remove --force`：工具移除前會把每棵樹的完整狀態存成 git 樹物件（`tmp/<slug>/cleanup-trees.txt`，約兩週內可還原）。owner 之後要再修一輪，`env.sh` 與 `mkworktree.py` 會重建。為什麼：owner 11-17「開發完之後該清理的檔案或程序都要清理掉」；當天盤點，已交付的兩個任務還留著 3 個走查資料庫與 2 份 99MB 的 gateway 執行檔。
- **記時間（每個任務都做）**：`python3 ~/.claude/skills/seven-phase/scripts/kaizen.py --task <slug>`（約 45 秒，背景跑）更新時間帳與 `tmp/progress/time.html`；最後一行（機器幾小時、等 owner 幾小時、幾個 AI、最花時間的三件事）原樣貼進 checkpoint 回報。為什麼：原始紀錄 30 天就刪，不記就沒得比；owner 12-02 批准、12-16 又問「為什麼請你記錄詳細的手法跟開發時間 也不願意」。
- PROGRESS 寫第 7 階段紀錄與「下一步」（commit 範圍、主樹上不屬於本包的改動、部署後驗收）；backlog 照 SKILL.md「backlog 的家」分三路，重要／有感寫進 `.claude/PRPs/BACKLOG.md`，PROGRESS 只寫一行「backlog：重要 N、有感 N、只留記錄 N」。
- 記憶只更新「進行中」那一條的狀態，技術結論放子目錄 CLAUDE.md。
- 本包改了 **docs／templates／`.sql`／`openapi.yaml`／任何 `CLAUDE.md`／`.claude/rules/`** 嗎？有 → checkpoint 總結加一行「graphify 圖已過期（post-commit hook 只刷 AST 層），要不要 `/graphify . --update` 由你決定」；**不自跑 `--update`**（owner 10-05：傘狀全做完才一次更新）。

→ Checkpoint：白話總結（裁決數、拍板結果、閘結果、流出分析的落點——等 owner 決定的流程改動逐條列、owner 會看到的外部變化如警報文案），附 `/compact`，等 owner 說 commit。commit 形狀與 `git commit --only` 規則見 SKILL.md。
