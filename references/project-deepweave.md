# deepweave 專案配方（repo：`~/Desktop/deepweave/deepweave`）

專案的權威規則在根 `CLAUDE.md` 與各子目錄 `CLAUDE.md`；這裡只放七階段流程裡反覆要用、容易打錯的指令與基線。

**寫任務包前先讀專案 skill**：子 agent 沒有 Skill 工具，檢查清單由主 session 讀完、把用得到的項目摘進那一片的 brief。欄位跨兩層以上（migration、Go handler、`api.types.ts`、元件）→ `.claude/skills/schema-consistency/SKILL.md`；開或改 pgx 交易、隔離級別、`40001`／`40P01` 重試、新增收 `DBTX` 的函式 → `.claude/skills/pgx-transactions/SKILL.md`；這片要寫測試 → `.claude/skills/meaningful-test-design/SKILL.md`。

## 測試與閘
**跑測試一律走 `gate.py`，不要手打 `go test`／`ng test`／`docker run`**（它處理 GOROOT、`-tags integration`、Docker 槽位、逾時、ai 的一次性容器與掛載點，輸出判定一行就讀完）：
```
python3 ~/.claude/skills/seven-phase/scripts/gate.py go --tree T --pkg ./internal/x [--pkg ...] [--run NAME ...] [--integ] [--race] [--build|--vet [--tags T]] [--overlay F] [--timeout D]
gate.py go --tree T --all [--no-shard]                         # 全量整合：拿全部 Docker 槽位，背景跑（約 380 秒；見「Go 整合分片」）
gate.py fe --tree T --project frontend|admin [--include PATH]  # 片收件不帶 --include，跑整包（frontend 約 22,900 支、單跑約 200 秒；全機一次一趟，見「前台測試排隊」）
gate.py fe-build --tree T --project frontend|admin
gate.py ai --tree T --repo <主 checkout> [--kind pytest|ruff|mypy] [PATH ...]
gate.py clean-docker [--apply]                                 # 列／清殘留 testcontainers（平常不必手動跑，見下面「測試容器自動清」）
gate.py lint --tree T [--pkg ./internal/x/...] [--clean-docker] # Go golangci 整包：OOM 自動分批到跑完，沒跑完＝INCOMPLETE
共用：--out FILE、--expect red、--known-red FILE、--no-known-red、--label
gate.py --await OUT [--await-max 秒]                           # 等背景跑的那一次結束，印它的報告與 exit（124＝還在跑，再叫一次）
```
- 第一行 `GATE <mode> <verdict> pass=N fail=N skip=N <秒>s out=<路徑>`，機器讀 `<out>.summary.json`。
- verdict：`GREEN`；`RED`（斷言失敗）；`RED-KNOWN`（全部落在既存紅名單，算過）；`BUILD-FAIL`；`NO-TESTS`；`INCOMPLETE`（panic、逾時、被殺、有測試沒跑完、名單外的 unhandled）；`SLOT-TIMEOUT`。後四種都不是綠。
- exit：0 符合預期；1 不符；2 工具錯誤；3 NO-TESTS；4 INCOMPLETE；75 槽位等太久（Docker 或前台測試）。
- **紅跑存檔**：`gate.py ... --expect red --out <片號>-red-run.out`。編譯失敗不算紅。
- **既存紅名單**隨程式碼版控，`fe` 自動讀 `angular-workspace/known-red-<project>.txt`，`go --integ／--all` 自動讀 `backend-golang/known-red-integration.txt`。不要自己比對名單；紅修好就刪那行。樹太舊、裡面還沒有名單時，`fe` 全專案會判 INCOMPLETE：同步 dev，或帶 `--known-red <主 checkout>/angular-workspace/known-red-<project>.txt`。
- **名單語法**：一行是一支測試的完整全名。列父測試不吸收子測試，要吸收才寫 `TestX/*`（TestX 本身與底下所有子測試，只有 go 認）。`unhandled <N> <spec> :: <訊息>` 要恰 N 個、訊息與該行完全相等。父測試本體有自己的 `*.go:N:` 輸出也算一筆失敗。`--known-red` 與 `--no-known-red` 同時給是工具錯誤。
- **`--run`** 可重複；同一個 `--run` 裡有 `|` 是工具錯誤，改寫成 `--run A --run B`。只命中被略過的測試、或點名的那支被略過，都是 NO-TESTS；整包閘的部分 skip 仍可綠，只看第一行 `skip=N`。
- **`--tags`**：`--vet --tags smoke`、`--build --tags smoke` 編譯其他 tag 後面的檔案；其他組合是工具錯誤（`--integ` 有自己的 tag）。
- 樹上有沒還原的 mutate 時 gate 直接工具錯誤，訊息印 `mutate.py --tree T --recover`。
- **Go 整合分片**（名單＝`gate.py` 的 `GO_SHARDS`：`./cmd/server`、`./internal/worker`、`./internal/dwelling`；`--no-shard` 關掉）：
  - 全量 `go --all`（不帶 `--pkg`／`--run`）：名單上的切 4／3／3 片，各用一顆 `go test -c` 的執行檔跑，其餘套件一條 `go test -p <CPU 數-10>`、長的先跑。實測約 380 秒對不分片約 860 秒，記憶體高點相同（8.4 GiB）。
  - 單跑 `--integ --pkg <名單上的一個>`（不帶 `--run`）：照舊排 1 個槽，拿到後再借最多 2 個**空著而且沒人在排**的槽，拿到幾個切幾片，每片跑完就還。有 3 個空槽時 `cmd/server` 約 230–270 秒（不分片約 645）、`internal/dwelling` 約 275 秒（不分片約 770）。多個 `--pkg`、帶 `--run`、包在 `dockerslot.py` 裡、`mutate.py` 跑的一律不分片。
  - 每片都要跑完、列出來的測試每支都要有片跑到、每個套件都要有回報，少一個就是 INCOMPLETE；一片超過 `-timeout` 再加 60 秒還沒結束會被停掉，也是 INCOMPLETE。輸出 `sliced: …`（summary 的 `shards`；`cmd` 仍是不分片的那條）；不只一段時多一行 `time: queued／ran／last alone`（最後一段獨跑很久＝切得不勻，或有套件該切）。列不出套件或測試名時照跑、不分片，並印 `not sliced: …`／`<套件> ran as one slice: …` 說原因。中途死掉（panic、`os.Exit`、逾時）的趟次，分片與不分片都是 INCOMPLETE，但 pass／fail 數不能互比。
  - **加新套件進名單**：輸出點名「該切而還沒切」（單一套件 ≥300 秒）時，先在 skill 的副本把它加進 `GO_SHARDS`，用副本的 `gate.py` 對沒人動的一棵樹跑一趟 `--no-shard`、三趟分片（各帶一個固定種子：`--shuffle 11`、`222`、`3333`），`gocmp.py` 全同才加進正式的。靠前一支測試鋪資料的套件分片會紅，或反過來把紅藏住。
  - 懷疑分片造成的紅或綠：同一棵樹加 `--no-shard` 重跑，兩份 `--out` 給 `gocmp.py`。有差先分清是分片造成還是那支本來就時好時壞：`tx.py list --days 60 --all-worktrees --result-grep '<測試名>'` 看它不分片時紅過沒有，再用出事那一片的測試名單（`--out` 檔那一段的 `=== RUN`）單獨重播 3 次。重播會紅、或不分片從沒紅過＝把那個套件移出名單；否則記下來，再補跑一趟對照。
- Go 整合測試的 Docker 槽由 `gate.py` 自己拿（全機 6 個；單跑最多等 600 秒：兩個人同時分片就佔滿，到第一片結束約 4.5 分）：`seconds` 與 `-timeout` 從拿到槽起算，等過槽多一行 `docker slot: waited Ns`（summary 的 `slot_wait`）。
- **測試容器自動清**：`gate.py go --integ／--all` 跑前、跑後各清一次殘留的 testcontainers（輸出一行 `docker: cleaned N leftover testcontainers`；被中斷、紅、等不到槽位也照清），自己這次起的在 `go test` 結束的當下就算殘留，不等 Ryuk。`gate.py ai`／`lint` 被逾時或訊號停掉時，回收自己起的那顆容器（`docker run --rm` 的 client 被殺，容器會繼續跑）。`dockerslot.py --` 手包的指令同樣跑前跑後清。
  - 殘留的判法（`scripts/_dockerclean.py`）：已 dead／exited；或容器標籤上的 session id 對不回任何活著的行程（起它的 `go test` 已結束）；判不了擁有者的才看年齡，超過 50 分鐘算。**對得回活著的 `go test` 就不動，不管多老**——別的 session 正在跑的整合測試不會被清掉。沒標 `org.testcontainers=true` 的容器（dev stack、compose）從不列入。
  - 擁有者判法只認驗過的 testcontainers-go 版本（`VERIFIED_GO`，目前 0.41.0）與 macOS。repo 升版後 `gate.py clean-docker` 會印 `note: testcontainers-go <版本> is not in VERIFIED_GO`、退回只看年齡；驗法：整合測試正在跑的時候另開一條跑 `gate.py clean-docker`，那次的容器算在 `kept=`（不在 `found=`）才把新版號加進去。
- **前台測試排隊**（`gate.py` 自己排，不必手包；`recv.py`、`mutate.py` 經它跑的也算）：整包 `fe`（不帶 `--include`）全機一次一趟，後到的排隊，最久等 `--max-wait` 1800 秒；帶 `--include` 的窄跑與 `fe-build` 另有 3 個槽（`--max-wait` 300 秒），不排在整包後面，窄跑限 4 顆 vitest worker。`--timeout` 與第一行的秒數從拿到槽才起算；等了 1 秒以上輸出多一行 `fe slot: waited Ns`。等不到＝`SLOT-TIMEOUT`、exit 75、什麼都沒跑：重跑，不是紅。整包閘與帶整包閘的 `recv.py --apply` 可能排很久：背景跑，`gate.py` 用 `--out`＋`--await` 等。誰佔著：`dockerslot.py --pool fe --slots 1 --status`（窄跑池 `--pool fe-narrow --slots 3`）。不經 `gate.py` 手打的 `ng test` 不排隊，別這樣跑整包。為什麼：一趟整包開 17 顆 worker、約 6 GB；12-11 五趟同時跑，每趟 650–800 秒（單跑約 200 秒）、10–109 支死在 5 秒逾時，五份結果全部作廢。
- worktree 要先 `pnpm install`（缺 node_modules 時工具會印該跑的指令）。

**突變一律走 `mutate.py`，不要手改檔再還原**：
```
python3 ~/.claude/skills/seven-phase/scripts/mutate.py --tree T --manifest M.txt --out <片號>-mutation-run.out [--only NAME] [--jobs N] [--recover]
python3 ~/.claude/skills/seven-phase/scripts/mutate.py --await <片號>-mutation-run.out   # 背景跑的那一次結束才回，印它的報告與 exit
```
- **背景跑就用 `--await` 等**：`--out` 寫絕對路徑，沒事可做時 `--await` 一次；270 秒內沒完印 `MUTATE AWAIT-RUNNING …N/M`（exit 124），再叫一次；被殺的印 `AWAIT-ENDED`（exit 2），半途的列不是結果。不要用 `ls`／`tail`／`date` 查 `.out.d`。
manifest 是純文字（`test:` 可放檔頭當預設），同一突變可有多個 `file:`：
```
test: go --pkg ./internal/x
=== M-a 描述
narrow: --run ^TestA --run ^TestB
file: backend-golang/internal/x/a.go
<<<<<<< old
原文（在檔中必須恰好出現 1 次）
=======
新文
>>>>>>> new
```
- 結果：`RED`＝KILLED；`GREEN`／`RED-KNOWN`＝SURVIVED；其餘（沒編譯過、old 不唯一、基線不綠）＝INVALID。exit：0 全 KILLED；1 有 SURVIVED；2 有 INVALID 或工具錯誤。
- `narrow:`（選填，寫在單一突變底下，只寫篩選、旗標寫全名：go `--run`（不准空值與 `|`）、fe `--include`、ai 的 pytest 路徑）：加在沒有同類篩選的 `test:` 後面，其他旗標一個都不准變，而且只能點名 `test:` 自己會收的東西（fe：`projects/<project>/src/` 底下的 `.spec.ts` 檔，不准 glob；ai：`tests/` 底下的目錄或 `test_*.py`／`*_test.py`；都不准經過 `..`、隱藏目錄、`node_modules`、pytest 略過的目錄（`build`、`dist`、`venv`、`*.egg`）或符號連結；angular.json 或 pytest 設定改了收集範圍時整份拒跑），否則工具錯誤。突變名稱不准帶斜線、以點開頭、`.narrow`／`.confirm` 結尾或叫 `baseline-N`（輸出檔會互蓋）。子集先自己跑一次未突變（同一組子集只跑一次），再跑突變：抓到＝KILLED，但每條 `test:` 的第一個子集殺死會再用 `test:` 跑一次、以它的結果定案（INVALID 也算；只有 KILLED／SURVIVED 算對照過）；`test:` 沒抓到子集抓到的，那條 `test:` 之後的突變不再跑子集；Go 的殺死全來自既存紅子測試的上層測試時交給 `test:`（整包把沒印東西的上層失敗當成子測試的彙總）。子集沒抓到、沒跑到測試（NO-TESTS）、等不到槽、被 `gate.py` 拒跑，或子集未突變就不綠，自動改跑 `test:` 判；突變讓子集跑不起來（沒編譯、沒載入、卡住、名單外的前端 unhandled、檔案被別人改、journal 寫不進去）＝INVALID、不再跑第二次；`test:` 判定前被中斷也是 INVALID。報告第二行在有 `narrow:`、或有沒篩選的 `test:` 卻沒寫 `narrow:` 時印：`NARROW tried=N killed=N fell_back=N disagreed=N invalid=N checked=N skipped=N unnarrowed=N; decided by test: …`（tried＝killed＋fell_back＋disagreed＋invalid；`--only` 補跑印 `NARROW (--only)`）。什麼時候用見 `phases/6-review.md`「突變先跑相關測試」。
- Go 檔走 `-overlay`，不碰樹，可在快照上跑、可並行。其他寫進樹→跑→還原，主 checkout 拒跑（`--allow-main` 才放行）。
- `WARN overlay-blind`：受測套件裡有測試在執行期讀磁碟上的 `.go` 原始碼，而且點名被突變的檔或會掃目錄（`internal/worker`、`cmd/server` 各有十幾到二十支）。overlay 不改磁碟，這些守衛看不到突變：瞄準它們的 SURVIVED 可能是假的，KILLED 也不是它們殺的。警告不改結果與 exit；要證明這種守衛，另起一棵實檔副本改檔跑 `gate.py`。
- 樹鎖不等待：寫進樹的獨占，overlay 共享；衝突就是工具錯誤（`another mutate.py is running`），兩個 overlay 可並行。
- **Go 突變一次跑 2 個**（`--jobs`，預設 2）：基線與「第一個子集殺死用 `test:` 對照」仍共用、仍先跑，結果與依序跑相同；寫進樹的突變照舊一個一個跑，排在 Go 前面。別的行程在排 Docker 槽時不開第 2 個；包在只拿一槽的 `dockerslot.py` 裡自動退回 1 個。不要調成 3：只快 4%，卻佔滿全機的槽。
- **等不到 Docker 槽**：最多等 30 分鐘（`test:` 自己寫了 `--max-wait` 就照它）；還是沒有＝那個突變 INVALID，理由 `not run: no slot in Ns`，不是結果，之後用 `--only` 補跑。基線沒拿到槽不算基線不綠，下一個突變會再試。
- **只有整包抓到的要再紅一次**：沒有篩選的 `test:` 自己抓到、而子集沒抓到（或沒有子集）的突變，自動只跑那幾支失敗的測試再驗一次；沒再紅＝INVALID，理由 `killed only in the whole run, by …`（那支測試不穩，或要靠別的測試先跑）。前端看 spec 檔、Python 看測試函式、Go 看最上層測試名。
- **前端紅燈裡有測試逾時（`Test timed out in 5000ms`）也要再紅一次**：帶 `--include` 的、子集的都算。整條再跑一次，兩次都紅的測試才列進 `killed by`；一支都沒有＝INVALID，理由 `killed only in a run where tests timed out, by …`，不是結果，用 `--only` 補跑。機器忙的時候，跟突變無關的測試也會超過 5 秒。
- `test:` 不收 `--help`／`-h`、`go --build|--vet`、`ai --kind ruff|mypy`（都不跑測試，lint 紅會被讀成殺死）。
- pytest 紅的訊息含 SyntaxError、IndentationError、ImportError、ModuleNotFoundError 判 INVALID（突變沒載入，不算殺死）。
- 計畫後檔案被改過＝INVALID，不寫、不還原，保留別人的編輯。
- 進程被 kill -9 後，下次會拒跑並提示 `--recover`（還原原檔、驗 sha）。`--recover` 拒絕別棵樹的 journal。journal 不見或讀不了：照訊息先 `git -C T status` 查，再 `--recover --force`；這只解開死結、不還原任何檔案，輸出第一行是 `MUTATE RECOVER CLEARED`，不是 `RECOVER OK`。

**收件一律走 `recv.py`**（完整規則 `recv.py --help`）：
```
python3 ~/.claude/skills/seven-phase/scripts/recv.py --slice S1 --tree T --snapshot SNAP --root MAIN --gate "go --pkg ./internal/x" [--gate ...] --scope PATH [--require F] [--allow-narrow "理由"] [--allow-root-moved "理由"] [--allow-revert S1:path] [--out-dir D] [--progress PROGRESS.md] [--fresh-gates] [--apply]
```
- 第一行 `RECV <片> <DRY-RUN-OK|APPLIED|REJECTED:<步驟>|TOOL-ERROR|MERGED-BUT-FAILED:<步驟>> files=N gates=N out=<路徑>`。不帶 `--apply` 只預演；`--apply` 要 `--progress`，檔要已存在。
- **一開始就拒收**（`REJECTED:preflight`）：片的樹有沒還原的 mutate、有 skip-worktree／assume-unchanged 旗標（`git status` 看不到那檔）、`--root` 與 `--snapshot` 的 HEAD 不同。HEAD 不同要重開快照重跑，或帶 `--allow-root-moved "理由"`（理由進 PROGRESS）。只比 HEAD：同波其他片合回造成的工作樹差異是預期內的，組合靠階段末全閘。
- **自動閘**：改到 `.go` 就先跑 `go --vet --pkg ./...`、`go --vet --tags integration --pkg ./...`；該檔另有 `//go:build` 標籤時再跑那個標籤（`a && b` 另跑 `--tags a,b`）。不能關、算進 `gates=N`、不算覆蓋。
- **前端整包沿用交件那次**：`--gate "fe --project P"`（不帶 `--include`）先看該樹 git 目錄裡的 `gate-fe-P.json`（`gate.py` 每次跑完整包自己寫）。樹的內容（HEAD＋所有未 commit 的檔，`tmp/` 與 `.claude/PRPs/plans/` 除外）跟那次一模一樣、那次是 `GREEN`／`RED-KNOWN`、同一份內容沒紅過 → 不重跑，閘那行印 `沿用 <時間> 跑過的同一份內容: GATE fe …`，不算進 `gates=N`。其他情況照舊自己跑，那行印 `收件自己跑（原因）: …`。測試跑的時候有檔被寫過（改了又還原也算；`*.generated.*` 不算，有一支 spec 每次都會重新產生它們）、有沒還原的 mutate、帶了 `--known-red`／`--no-known-red`，`gate.py` 都不留紀錄（前兩種與「同一份內容先紅過」會印一行 `收件不能沿用這次整包: <原因>`）；片改了 known-red 名單也一律重跑。`--fresh-gates` 強制重跑。
- **`live_llm` 標籤本來就編不過**（`internal/worker` 的 `temperature_live_smoke_test.go`、`inline_tag_live_test.go`）：只有改到這兩支的片會被擋，順手修好再收，不開例外。
- **覆蓋**（沒涵蓋就 `REJECTED:coverage`）：`go.mod`／`go.sum` 要 `go --pkg ./...` 或 `--all`；`db/migrations`、`db/queries` 要至少一條 `go --integ` 或 `--all`；`package.json`、`pnpm-lock.yaml`、`angular.json`、`tsconfig*.json` 要 frontend 與 admin 兩個 `fe`；`ai-service/**` 要 `ai`；`backend-golang` 其他非 `.go` 檔要該目錄的包。`*.md`、`docs/**`、`.claude/**`、`tmp/**` 不要求；其他只列在「無閘規則的改動」。build、vet、lint、窄閘不算覆蓋。
- **新增略過**：測試檔比快照新增 `t.Skip` 類、`.skip(`、`.skipIf(`、`.only(`、`xit(`、`xdescribe(`、`pytest.mark.skip`、`pytest.skip(`、`xfail` 的行 → `REJECTED:coverage`。`--allow-narrow` 才放行，放行的項目逐一印出（`.go`、前端原始碼、`ai-service` 的 `.py` 沒涵蓋時它也放不了）。
- **提示不是拒絕，但一定在 stdout**：改到的測試檔、`這包沒有測試跑到：X`、無閘規則的改動。`--scope` 涵蓋某個深度或副檔名全部路徑（`**/*.go`、`*/*/*/*`）是工具錯誤。

- **ai-service（Python）**：**禁在 host 跑 `uv`／`just test-ai`／host pytest**（會把共用 venv 重建成 macOS 版，容器跑不起來；`gate.py ai` 會擋下並提示）。重建：一次性容器內 `uv sync --frozen`。
- **Docker 槽位**：`gate.py`（含經它跑的 `mutate.py`、`recv.py`）之外吃 Docker 的指令才自己包 `python3 ~/.claude/skills/seven-phase/scripts/dockerslot.py --`（如 `just sqlc` 用 `--pool sqlc --slots 1`）。預設池的指令跑前跑後會自動清殘留測試容器（上面「測試容器自動清」）。
- **契約**：`npx --yes @redocly/cli lint docs/api-contracts/openapi.yaml`。
- **lint／audit**：Go lint 一律 `gate.py lint --tree <T> --clean-docker`（不再手打 `just lint-gateway`：Docker VM 7.7GB 下整包常被 OOM 砍，過去每個任務都手寫縮範圍腳本、三個任務以「整包沒跑過」結案；工具 OOM 就分批到跑完，整包 GREEN／RED-KNOWN 才算跑過；`backend-golang/tmp/` 的探針碼自動歸 `ignored=`、不算紅；既存紅名單 `backend-golang/known-red-golint.txt`，11-07 實跑整包 88 秒、正式碼零 issue，所以名單目前不存在＝空；每批掛全機共用的快取 volume `deepweave-golangci-cache`，重跑只重查改到的 package 與依賴它的，開跑前量一次體積、超過 `--cache-cap-mb`（預設讀 `justfile` 的 `golangci_cache_cap_mb`）且沒有別的容器掛著才整顆重建，stdout 只在超過時多一行 `cache: …`）；`bash scripts/audit-pgx-tx-patterns.sh`（既存 (b)×2、(e)×4）；`just fix-go-changed`（**零輸出**才過：這次改到的 Go 行都已是新語法；`--apply` 只套這些 hunk、併進本包；全庫 `just fix-go-check` 在存量清掉前 exit 1 是常態，不當閘）。
- **Go 探針**：`backend-golang/tmp/` 下的 `.go` 探針會被 `go vet ./...`／`go build ./...` 掃到：探針檔存成 `.go.src`，用 `go test -overlay <json>` 掛進目標套件跑。
- 判「這條紅是不是我弄的」：`git archive HEAD | tar -x -C <tmp>` 匯出乾淨副本跑同一條；比 stash 安全（stash stack 與所有 worktree 共用）。

## 收尾清理（`scripts/cleanup.py`，任務交付前的硬閘）
```
python3 ~/.claude/skills/seven-phase/scripts/cleanup.py --slug S --root <樹>           # 只列：這包還開著、留著什麼
cleanup.py --slug S --root <樹> --apply                        # 清：程序 → 走查 DB → tmp/<slug>/ 下的樹 → gateway 執行檔與過期 pid 檔 → 殘留測試容器 → go 的暫存夾
cleanup.py --slug S --root <樹> --only procs --apply           # 只收某幾類：procs／dbs／trees／files／containers／gotmp
cleanup.py --all --root <樹>                                   # 只列：<樹>/tmp/ 底下每個任務；不能 --apply（別的 session 可能正在做）
```
- 第一行 `CLEANUP <slug> OK|LEFT found=N removed=N left=N`，之後每項一行、行尾方括號是處置。exit：0 沒有殘留；1 還有（只列而有東西，或清不掉）；2 工具錯誤。
- 只認這包自己記下的：`tmp/<slug>/**/pids/*.pid` 裡還活著的程序和它的子程序（程序比 pid 檔新＝pid 被重用，不動）；`run/env.log` 記的 port 上、而且是從那份 log 記的樹在跑的 listener；`env.log`／`kit/walk.config.json` 記的 `deepweave_walk_*` 資料庫（還有連線就留著並報幾條）。共用的 `deepweave`、dev stack、別的任務的東西都碰不到。
- 樹移除前先存：`tmp/<slug>/cleanup-trees.txt` 每行 `<樹> head=<sha> tree=<sha>`；`git diff <head> <tree>` 看那棵樹改過什麼，`git archive <tree> | tar -x -C <目錄>` 整棵拿回來（git gc 約兩週後回收）。存不了就不刪、列成 `left`。
- 不分任務、全機一起收的有兩類：殘留測試容器，和 `gotmp`＝被停掉的 go 指令留在 `$TMPDIR` 的 `go-build<數字>` 資料夾（超過 6 小時沒動、而且沒有程式開著或指令列提到它；全部合成一行）。查不出誰在用（`lsof` 失敗）就一個都不刪、列成 `left: not checked`。
- Go 編譯快取不歸它管，`gate.py` 跑完 Go 自己在背景清（`references/scripts.md` 的 `_goclean.py`）；不要手動 `go clean -cache`，別的 session 正在編的會全部重來。
- 不歸它管：`dbq.py --clone` 建的資料庫（誰建誰 `dbq.py --drop`）、Docker 網路與 volume（要 owner 決定，別的專案可能在用）、樹上的探針檔（`checktree.py` 的「清單外」）。

## 本機 DB（`scripts/dbq.py`，不要再手打 `docker exec … psql`）
預設 `deepweave-postgres`／`deepweave`、**唯讀**（Postgres session 設定擋寫入，exit 3），每個結果上限 50 列，超過會寫明總數與完整檔路徑。工具只連本機 Docker，沒有 host 參數。
```
python3 ~/.claude/skills/seven-phase/scripts/dbq.py "SELECT ..."
dbq.py --db NAME --file checks.sql [--raw] [--limit N] [--out FILE]     # --limit 0＝不截斷
dbq.py --schema TABLE                  # 欄位、型別、約束、FK、trigger；欄位不確定先查，不要猜
dbq.py --tables PATTERN
dbq.py --clone deepweave_x [--tree PATH]   # 建庫＋migrate＋dev seed，約 4 秒；--tree 預設 cwd 的 git toplevel
dbq.py --fixture all --db deepweave_x      # 或 creator,minor；對 deepweave 一律拒絕
dbq.py --write --db deepweave_x --file seed.sql
dbq.py --drop deepweave_x | --list-dbs | --list-fixtures   # --drop 只刪 dbq 建的；walk_env 建的用它自己的 dropdb
```
exit：0 成功；1 SQL 錯、欄位不存在、fixture 核對不符；2 參數錯、Docker 或 DB 不在；3 被安全規則拒絕。fixture 帳號密碼 `deepweave-demo-123`，點數一律走 `point_transactions`。限制：角色資料只驗過詳情 API，首頁不會出現；fixture 用 SQL 寫 `adult_status`，走查中途要改得走 `PUT /me/community/settings/adult-status`。

## 環境坑
- repo 各層有二十多份同名的 `CLAUDE.md`：確認工作樹狀態用不帶 pathspec 的 `git status --porcelain`。
- go-fix hook 只 `gofmt` 剛改的檔，並把該檔「改到的行」上的 go fix 改寫塞進 context（不寫檔）；看到 `[go-fix hook]` 就在同一片裡改掉，別留到收尾。
- worktree 守衛會擋 shell 變數與命令替換：CLI 橋接／材料包組裝改寫成 `python3 <script>.py`；改既有檔一律 Edit／Write（`.claude/hooks/py-edit-guard.py` 會擋 Python 改檔，Edit 做不到時加 `# allow-py-edit: <理由>`）。該 hook 指令尾的 `; exit 0` 是刻意的：找不到檔時 `python3` exit 2，PreToolUse exit 2＝擋下所有 Bash。`.claude/settings.json` 舊有的 `$TOOL_INPUT` 密鑰 hook 是 owner 10-07 刻意刪的（變數不存在、從未生效；照原 pattern 修好 30 天會擋約 1,035 個正常指令，真正整檔印出密鑰檔只 2 次），別修回來。
- `rm -rf` 會被權限系統擋：清樹用 `git worktree remove --force`，暫存檔換新名字而不是刪。
- 改完 `db/queries` 立刻起 sqlc 容器會讀到截斷檔：腳本內 `sync`＋`sleep 3`。

## prod
- **查 prod 前先用 AskUserQuestion 問 owner**（SKILL.md 的 prod 規則）。
- DB：JetBrains 的 prod 連線設定 readOnly=false，**只下 SELECT**。
- Langfuse：`.env` 的金鑰就是 prod 專案；Metrics API 額度 100、與 prod 警報輪詢器共用，能少打就少打，subagent 禁打。查詢配方見記憶 `reference_prod_langfuse_and_db_query_recipe`。
- 換模型／改 prompt 前：tmp 探針走真實 service＋subagent 隨機 A/B 盲評（judge prompt 寫明位置每對隨機）。
