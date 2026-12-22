# 第 5 階段：TDD 實作

嚴格 red → green → refactor。為什麼：紅測試是把 owner 決策與規格釘成可執行斷言的唯一方式；「一寫就綠」的測試什麼都沒證明。

## 紅由誰寫（2026-09-23 放寬）
- **一般切片／修復包**：一個 agent 一包寫紅＋綠——`tdd-guide`（high），見 `references/lanes.md`「實作與修復」。主給**測試設計清單**（每支測什麼、期望紅的原因），不給測試碼。agent 必交 `<片號>-red-run.out`（每支紅的失敗訊息逐字）；**紅跑存檔後不准再改那些測試**（用測試檔 sha 或 mtime 對 red-run.out 核）。
- **主審紅，不寫紅**：讀 red-run.out 判「紅的原因對不對」——編譯紅、fixture 紅、import 錯、跑錯 include 都不算紅；再抽 2–3 支做一次突變（把修法 revert 或用 `go test -overlay`／scratch 副本），該支必須紅，擋「測試跟著實作寫」。
- **仍由主寫紅**：碰 owner 拍板語義、錢、跨層不變式（credits、白名單、配額、告別 anchor 這類）。理由：agent 能寫對測試，但不知道哪些語義是 owner 拍板過的。主寫的紅測試在派工訊息裡點名「不准改」，收件時比對那段的 sha。
- **守衛測試**（對已正確的行為補釘）寫完就是綠的：改交**突變證明** `<片號>-mutation-run.out`（施加最小突變→該支紅→還原）。manifest 的 `test:` 只跑被證明的那支（`--run ^TestX$`；Python 寫到 `tests/x.py::test_y`；前端最小只能 `--include` 它的 spec 檔，同檔別支也會跑），`killed by` 要有這支守衛的完整名稱，不加 `narrow:`：要證的是這一支會紅，跑整包時別支殺的不算。`mutate.py` 印 `WARN overlay-blind` 時，被點名的守衛讀的是磁碟原檔、看不到 overlay 突變：那幾支的證明要另附實檔副本的結果（`assets/fixplan.md` 守衛測試條），收件時沒附就不算已殺。
- **維度表**（`phases/4-plan.md` 第 5 條）：單一閘點與窮舉表測排在該規則的第一片，後面的片只接上閘點、在取值來源加值。red-run 要印出組合數與失敗的組合；主審紅時確認組合從活的來源產生，不是手抄。
- **文件包無紅**：主寫 grep pin 腳本（派工前新句全 0、舊句全 1），agent 落句後同一支腳本翻面；另跑「只改註解行」的 diff 檢查。

## 併發派工（2026-09-23）
- PLAN 的 wave 內、檔案集合互斥的片**同時派**多個實作 agent（一則訊息裡同時起）。
- **每片一份 `<片號>-brief.md`**：PLAN 裡歸這片的段落、`plan-appendix/matrix.md` 該片的符號／行號／呼叫者節、`plan-appendix/tests.md` 該片的測試列、相關 invariant，用 `scripts/mkbrief.py` 從一份 manifest 一次組好（逐字摘錄並附出處）；SPEC／PLAN 全文列「需要時再讀」（SKILL.md「任務包瘦身」）。
- **隔離**：每片一棵私有 worktree。工作樹有未 commit 的改動時，`isolation: "worktree"` 起在預設分支、看不到這些改動——改用 `scripts/mkworktree.py`（detach 到本 HEAD＋套 `mkpatch.py` 產的 patch＋驗 sha）自己建樹，派工訊息寫明樹的絕對路徑。**每次重跑 `mkpatch.py` 凍結新基準、派那一波第一片之前，同一份 patch 多建一棵不給任何人改的基準樹**（放在那份 patch 的資料夾裡，`<patch 資料夾>/wt-snap`；不沿用上一波的樹）：收件時 `recv.py --snapshot` 要的是這棵樹的根，不是放 `change.patch` 的那個資料夾（`mkworktree.py` 建完會印出要傳的絕對路徑）。
- **交回**：agent 在私有樹改完，主用 `scripts/merge_back.py` 對快照算出改過的檔，確認主樹那些檔仍等於快照、片間零重疊後複製回主樹（不靠 agent 產 patch；`git apply` 從子目錄跑會靜默略過目錄外 hunk）。同波兩片打到同檔＝矩陣寫錯，回 Plan 修，不硬合。
- **共用資源——上限加在指令上，不加在 agent 上**：檔案互斥的片一波派完，不為 Docker 分波。任務包寫明：經 `gate.py`／`mutate.py`／`recv.py` 跑的測試自己拿 Docker 槽（預設同時 3 條、其餘排隊），**不要再包** `dockerslot.py`（包了只沿用外層那一槽；外層一槽、裡面要 `--all` 直接報錯）；主 session 的全量整合直接跑 `gate.py go --all`，它自己拿全部槽。其他吃 Docker 的指令（手打的 `go test -tags integration`、testcontainers、sqlc 容器）才包 `scripts/dockerslot.py --`（Bash 設 `timeout: 600000`；exit 75＝等太久，照訊息重試或回報）；sqlc 用 `--pool sqlc --slots 1`。前端片不吃 Docker，不排在後端片後面——派工同時由主 session 先在前端樹跑 `pnpm install`。前台整包閘全機一次一趟、`gate.py` 自己排隊（`references/project-deepweave.md`「前台測試排隊」）：片照樣一波派完，整包閘背景跑、用 `--await` 等，不要手打 `ng test` 跑整包。每波結束清殘留網路；測試容器不必自己清——`dockerslot.py` 拿到槽位後、指令結束後各清一次殘留的 testcontainers（`gate.py` 同樣），清到東西時 stderr 印一行數量；Python 共用 venv 只准唯讀掛載進一次性容器。為什麼：agent 九成時間在讀碼與推理、`go test` 約佔 4%，按 agent 分波等於讓不碰 Docker 的時間也排隊（age-gate-unify 第 7 階段：驗證員 3＋2 兩波多等約 17 分、前端修復片等後端那波約 39 分）。
- **第一波就整波派**，不先派一片試處方：「寫紅＋綠＋交 red-run.out」已經是固定做法。先派一片只留給全新的派工形狀（沒用過的 agent 定義、交付格式或環境做法）；資料層要先做的片照 PLAN 的 wave 排，不算探針。

## 等的時候先做
派出一波之後、走一趟與全閘在跑時，主 session 先把不必等結果的下一步做完才停。漏了的話 Stop hook（`scripts/stack_nudge.py`）每波提醒一次；下一步真的全看它們的結果，回一句就停。
- **實作片在跑**：PROGRESS 這一波的紀錄骨架（片號、範圍、閘指令先填，結果留空）；下一波每片的 brief（`mkbrief.py`，內容在 PLAN 就定了）與由主寫的紅。紅先放 `tmp/<slug>/`，這一波合回後才搬進主樹跑：先放進主樹會跟在跑的片撞檔（主樹不等於快照，收件被擋），也可能讓同一個套件編不過。已是最後一波，就寫走一趟的任務書、`env.sh` 與測試檢查員的派工單，最後一片一合回就能派。
- **走一趟與全閘在跑**（owner 11-10）：照 `phases/6-review.md` §1、§3、§4 先寫好 `numstat.py` 路數、共用任務書、各路派工單 `tmp/<slug>/review/tasks/<名>.md`、Workflow script 與外審指令。**只寫不派**：§2 凍結快照與派工照舊等 owner 說「繼續」，唯一先派的是測試檢查員（下一節）。走一趟帶出修片的，修完只補任務書受影響的段落（審查對象、新檔清單、已知既存紅）。走一趟本身仍擋第 6 階段：「全閘過就派全部審查」owner 11-10 聽完代價後不採（走一趟的修法少一層審查、與第 6 階段 UI lane 在同一個走查 DB 互踩）。
- **不做**：讀在跑的片正在寫的樹、重跑它們的測試、先寫要看它們結果才寫得出來的句子。
- 為什麼：11-20～12-21 開工的 44 個任務，第 5–7 階段有 21% 的時間（每任務 1.4 小時）是 agent 都停著、只有主 session 在做（`scripts/critpath.py`）；從「繼續」到第 6 階段派出中位 7.7 分，大半在寫任務書。

## 主 session 的驗收（不放寬）
- 偏離裁決：agent 自報的每條偏離逐條接受／否決，否決的寫成第二輪紅丟回同一 agent。
- **主親跑閘**：每片跑「受影響包」的 build／vet／單元＋該片具名整合；**不採信 subagent 自報**（已知失敗模式：只跑窄範圍 `-run` 就報綠，漏掉命名不同的連帶紅）。一律 `scripts/recv.py` 收件：交付檔、範圍、閘有沒有涵蓋改到的包、跑閘（`gate.py`）、閘跑的就是要合的、`merge_back.py`，任一步失敗就停、不合回；不帶 `--apply` 是預演，只驗交付檔、範圍、覆蓋、突變已還原，**不跑閘**；閘只在 `--apply` 跑一次、綠了才合回（12-02：預演＋`--apply` 同一組閘跑兩次）；前端整包是例外，片交件前跑過同一份內容就沿用（下面「前端片的受影響包」）。改到 `.go` 時它自動多跑全 repo 的 vet（含 `integration` 與該檔的 build tag），不能關；全域檔要對應的閘（`go.mod` 要 `./...`、SQL 要 `--integ`、前端全域設定兩個 project 都要）；改到 `angular-workspace/` 時自動先跑 `gate.py fe-checks`（`scripts/check-*.mjs` 守衛與 `scripts/*.test.mjs`，只擋快照上沒有的新紅）；測試檔新增 skip／only 的行會被拒；片自己往既存紅名單加列、或放寬既有規則的白名單（加列、調高 count）＝`REJECTED:floor`，主 session 判斷後修掉或 `--allow-floor "理由"`（理由進 PROGRESS）；主線 HEAD 比快照新要 `--allow-root-moved "理由"`（規則全表 `recv.py --help`）。它不做判斷：紅的原因、偏離裁決、抽突變（`mutate.py`）仍是主 session 的事。純文件片沒有閘可跑，直接 `merge_back.py`。
  - 前端片的「受影響包」＝片改到的 project 整包（`gate.py fe --project frontend`，約 23,000 支、單跑約 200 秒、全機一次一趟；`admin` 同理），不是只 `--include` 片自己改到的 spec。**整包由片的 agent 交件前跑，收件沿用那一次、不重跑**：`recv.py` 讀的是 `gate.py` 留在該樹 git 目錄的紀錄，不是 agent 的自報或 `green-run.out`；樹的內容一個位元組都沒變、那次是綠、同一份內容沒紅過，才沿用（閘那行開頭是「沿用 …」），其他情況收件自己跑，並在那行寫原因。懷疑結果不穩，加 `--fresh-gates` 重跑。片的 brief 照舊要求交件前跑整包，不要改成「主 session 收件時跑」：11-14～12-14 的 121 顆前端 tdd-guide 約一成在這一趟抓到自己沒開過、卻被自己弄壞的 spec（其中約 5 顆是掃原始碼的守衛，照 import 挑相關測試挑不到），留到收件才紅就要退回去再跑一趟。為什麼跑整包：`--include` 只是不跑其他 spec、仍會編譯它們，型別錯本來就會現形；漏掉的是沒跑到的 spec 在執行期紅，例如經 page／store 間接 import，或 spec 之間不隔離造成的全域汙染。以前這類要到階段末全閘才抓到（10-19 洞察報告：修片弄壞自己沒跑的 spec）。照 import 關係挑子集的工具試過，每片只省約 50 秒，又抓不到全域汙染，不採。
- diff 生產碼對快照，確認只動該片範圍；改完一律 `git status --porcelain`（不帶 pathspec）對帳。
- **改語義的片收件時，舊語義字樣全樹 grep**（改了欄位意義、狀態定義、推翻某個宣稱過的保證；第 7 階段修片同樣適用）：主 session 拿舊語義的關鍵字樣（舊欄名、舊狀態詞、「已關閉」「不送欄位」這類宣稱）對整棵樹 `git grep`，範圍含 migration 檔頭與 `COMMENT`、`db/queries` 註解、`ops/` 腳本、程式碼的 WHY／INVARIANT（含不帶 slug 的），命中逐條改掉或寫明為何保留；不只 grep 任務包列出的文件。為什麼：journey-revamp 第 6 階段審出十條跨層文字漂移（R10–R19），全落在文件片列出的範圍外；slug 閘只 grep 固定 slug，不帶 slug 的 `INVARIANT:` 看不到。
- **碰版面的片收件時，跑既有走一趟套件的極端資料情境**（改了樣式、模板結構或文字容器的片；第 7 階段修片同樣適用）：除了片報告的「主 session 要量的點」，收件量測要把套件裡既有的極端資料情境（超長名稱、空清單、最多筆）在片改到的每個寬度各跑一次，量整頁 `scrollWidth` 與列數；套件沒有這種情境就先補進套件。為什麼：只拿正式資料量，撐破版面要到收尾走一趟才被抓（website-uiux-refresh 首頁分類膠囊改兩列，超長名稱在 1024／1280 寬撐出橫捲；同一任務第二次出現同類問題）。
- 全閘（整合全包、lint、audit、前端整包＋production build、契約 lint）只在本階段末跑一次，判準是「對既存紅基線零新增」。
- 涉 UI 的包，階段末的真瀏覽器走一趟派 `ui-lane-reviewer`（步驟、樹與 dev server、證據目錄寫在任務包）；主 session 讀結論、開它點名的一兩張截圖。為什麼：瀏覽器輸出很大，留在主 session 會讓之後每一回合都重付（owner 10-05 定）。
  - **與全閘同時跑**：最後一片合回主樹後，立刻用 `mkpatch.py`＋`mkworktree.py` 建走一趟專用的快照樹並派出，主 session 同時在主樹跑全閘。全閘期間主樹又改了檔：`checktree.py --baseline <走一趟快照的 baseline.sha256> <主 checkout>` 列出變動，有走一趟碰得到的執行期檔（前端非 spec 檔、handler／service／SQL）就只重驗涉及的步驟（用套件）；只動測試、文件、lint 樣式的不必重驗。為什麼：走一趟不等全閘，每趟省約 15–20 分。
  - **拆兩顆同時走**：第一次走而任務書列的步驟 ≥10 步，或上一輪單顆跑了 ≥30 分，就拆成 A 版面與無障礙、B 流程與資料。兩顆要彼此碰不到：同一份 patch 建兩棵樹 `walk/wt-A`、`walk/wt-B`；套件與證據各放 `walk/A`、`walk/B`（各自的 `kit/`）；資料庫 `deepweave_walk_<slug>_a`、`_b`；port 相鄰（Redis index 由 port 算出、自動不同）；登入**不同帳號**（推播頻道只認使用者 id，兩站用同一個種子帳號會互收）。每一步只歸一顆；「做 → 重整 → 再看」整條歸 B，不切開。任務書寫明另一顆負責什麼：看到不歸自己的問題記一行、不追。重走只重走受影響的那一半。為什麼：走一趟的時間有 83% 只有它這一顆 agent 在跑，≥30 分的中位 44 分；home-scene 與 referral 拆開走，兩顆加起來 81、70 分，實際等 45、41 分，四份報告都沒寫到互相干擾。以前不拆是因為共用資料庫與帳號會互踩、會切斷「重整後狀態」，上面兩條就是在解這兩件事；代價是多付一份起環境與讀碼（每顆約 $9–14）。
  - **測試檢查員同時派**（有走一趟的包才提前，其他包照舊第 6 階段一起派）：走一趟那份 patch 再建一棵它專用的樹 `tmp/<slug>/review/wt-test`（唯一 writer，不跟走查共用），派工單寫在 `tmp/<slug>/review/tasks/test.md`（名字固定 `test`；共用任務書這時還沒有，環境規則、報告格式、PLAN 閘指令與維度表直接寫進這張單），用單顆 `Workflow` 派：`agentType: 'pr-test-analyzer'`、`label: 'lane-test'`、schema 同第 6 階段。交件後落檔：`python3 scripts/wf_reports.py --journal <那次 run 的 journal.jsonl> --out-dir tmp/<slug>/review --early-tree tmp/<slug>/review/wt-test`。它的發現不在第 5 階段修，留到第 6 階段一起合成；有 CRITICAL 才在 checkpoint 提。走一趟之後才改到的檔由第 6 階段補查（`phases/6-review.md` §2）。為什麼：它是審查波最慢的一路（中位 26.5 分），看的是測試守不守得住，不必等走一趟的結果。
  - **交件附走一趟套件**（`assets/walk-kit.md`，任務包寫明套件路徑與該檔路徑；步驟寫成 runner 相容）。修完重走、第 7 階段收尾那趟從套件起手，**主 session 派工前先用 `scripts/run_kit.mjs` 一次跑完套件**，沒有 `summary.json` 不派（`walk-kit.md`「重走怎麼用」第 0 步）：重走實測中位 30 分、比第一次 25 分還久，因為每次都從零摸環境與頁面（約四成呼叫在讀檔）。
  - 走一趟找到「中」以上的行為 bug：修片照 SKILL.md「修片進場門檻」，任務包用 `assets/fixplan.md`。
  - 有原型差異表的包：走一趟對照差異表的 P 編號報「像了／還差」。要擴大或縮小對齊範圍＝改 SPEC 差異表，先停 checkpoint 問 owner，不在修片裡順手改。

## 加速
- 同一層、各自預估 <20 分鐘的小片，或要讀的檔案大量重疊的片，合成一片、一個 agent、一次記錄。
- 不拿做完的 agent 接下一片：它的 context 已長到幾十萬 token，subagent 快取 5 分鐘就過期，回頭用要整段重寫；新開一顆反而便宜。重用只限同一片的立即後續（第二輪紅、被否決的偏離）。
- 小改動（1–3 檔、內容已定）主 session 直接做，不派。
- PROGRESS 每片五行（做了什麼／紅→綠證據／閘結果／殘留／下一步）；lane 與 agent 報告原文留在 `tmp/<slug>/`，不進任務文件。

→ Checkpoint。
