# 流出分析 classification: 139 rows, 31 sections, 30 tasks (11-11～12-02)

- Per-row data: `/private/tmp/claude-501/-Users-huntwu-Desktop-deepweave-deepweave/78bd4b4e-911e-46ef-896a-4ae29806d757/scratchpad/leaks-classified.csv`
- Script that holds the per-row judgments and recomputes every table below: `/private/tmp/claude-501/-Users-huntwu-Desktop-deepweave-deepweave/78bd4b4e-911e-46ef-896a-4ae29806d757/scratchpad/classify_leaks.py` (raw tables: `.../scratchpad/leaks-tables.txt`)
- Source: only the text of `leaks-rows.md`, plus `7-converge.md` §3 for the meaning of 落點 1–4.
- Every row is classified. All counts sum to 139. Six rows have stage `unclear` and three have origin `unclear` (listed in §10).
- `life-thread` has two sections (PROGRESS L5 on the lean path, REVIEW R2), so there are 31 sections but 30 distinct task names. 13 rows come from PROGRESS.md (lean path or bug notes after launch) and 126 from REVIEW.md.
- One table row counts as one unit even when it bundles several finding ids (for example vibe-entry `R6、R7、R15、R16、R26（前半）、R30`).

## 1. gap_type definitions (closed set: 10 slugs + `other`)

| slug | definition (why the named gate did not fire) |
|---|---|
| `matrix-cell-missing` | The test matrix, decision, or state table had the right dimension but lacked one value, combination, or consequence cell. Examples: the landing node's next Enter, "both at once", a code-only error shape, a lookalike bracket, the call-end state, a NULL meaning. |
| `enumeration-incomplete` | A set that should have been listed item by item was not fully listed, so one member had no test. Covers writers, readers, callers, entry points, fields, delete paths, downstream consumers of a swapped engine, SPEC promises or decisions mapped to test rows, and budget terms. |
| `async-window-missing` | A timing, lifecycle, or concurrency window had no cell. Examples: a request in flight when the route or room changes, a stale or superseded response, ctx cancel or exhaustion, lock order or deadlock, a double run under at-least-once delivery, a request that never returns, the fast direction of clock skew. |
| `test-env-blind` | The harness, fake, mock, fixture, jsdom, walk tool, or static check (including its allowlist) structurally could not reproduce or measure the real behavior, so the test could not go red. Examples: sync `of()` fakes, a new TestBed per test, `page.goto` used as an "SPA back", `requestSubmit()` without a submitter, a fixture constant fixed at 0, a hand-built dispatcher, `color-mix`/layout that only a real engine shows. |
| `positive-only-tests` | Tests covered only one polarity: happy path or well-formed input only, should-pass or should-exempt cases only, inputs taken only from the implementation's own word list, or mutations that only make the gate stricter. The opposite-direction counterexample was missing. |
| `rule-doc-drift` | An existing rule, comment, or doc did not reach the work or no longer matched the code. Covers a rule not loaded because of its `paths:` scope, a rule read only halfway, two copies of a list that diverged, the lean doc lagging the full-path doc, a comment or doc count left behind after a change, and a text rule with nothing enforcing it. |
| `vendor-behavior` | Behavior outside our code was assumed instead of observed, or probed in a form unlike prod. Covers provider response shapes, model output length, Go transport/body-deadline behavior, and a probe that took a different route than prod. |
| `deploy-ops-path` | Deploy order, backfill timing, mixed versions or binary rollback, alert delivery, or a manual ops-SQL path was not reasoned through or tested. |
| `abuse-cost-surface` | A cost, abuse, or threat-model face was missing from the matrix or lane brief. Examples: an attacker-controlled input that trips a breaker, worst-case cost of a free pre-charge path, per-user occupancy, a guessable URL, adversarial prompt input. |
| `wrong-expectation-pinned` | The SPEC, matrix, or test wrote the defect itself as the expected result, or the expectation contradicted the plan's own decision. |
| `other` | Fits none of the above (one row: template-heavy-users R1, where the backend invariant is missing and the frontend clear is the only defense). |

## 2. Mapping rules used (so the counts can be re-derived)

- **stage_should_catch**: the earliest gate named in the 本該攔的閘 column. Order: S1 < S2 < S3 < S4-plan < S4-test-matrix < S5-impl-test < S5-walk.
  - PLAN decisions (D*/P*), risk and failure tables, deploy sections, state diagrams, PLAN review, and the PLAN rule cross-check (`plan-appendix/rules.md`) map to S4-plan.
  - Matrix, tests.md, and named test rows map to S4-test-matrix.
  - tdd red, existing pins or static checks, stage-5 residue, and stage-5 fix trigger tables map to S5-impl-test.
  - Stage-5 walk steps (W*/K*/走一趟) map to S5-walk.
  - Stage-6 lanes are not an option. When a row names one, the earliest other gate it names is used. Stage-6 lanes are tracked as a separate flag.
  - A row that names only a rules file maps to S4-plan (3 rows: chat-video-compressed R7, journey-second-door R6, vibe-entry-revamp R32).
  - `outside-process` is used when the gate belongs to an earlier task or none exists and the defect is pre-existing or found in prod.
  - `unclear` is used when the gate column is "—", "無遺漏", or "不是漏攔", or when the named gate is not a seven-phase stage.
- **rule_existed_not_applied = yes** when the row says either of these:
  - a rule or guidance existed (rules file, CLAUDE.md, INVARIANT, WHY, skill text) and was not applied, loaded, or fully read;
  - the same class had occurred before (同類/同族/同形 以前出現過, 第 N 次, 同類再現, BACKLOG/archive precedent, a prior fix).

  Each yes row is also tagged with a precedent type, used in §6 and §7:
  - `rule-covered`: rule text covered the case.
  - `rule-narrow`: a rule existed, its wording did not literally cover the case, and the row also notes a recurrence.
  - `precedent-only`: the only precedent is BACKLOG, archive, a prior fix, or a prior occurrence.

  A row that only cites a rule which did not cover the case and claims no recurrence counts as `no` (examples: bond-entry R11, chat-video R7, soul-forge-small R1).
- **remedy_kind** takes the strongest remedy the 落點 commits to, in this precedence:
  1. `mechanical-gate`: a red-going test, pin, static check, or code guard lands in this task.
  2. `claude-md-text`: CLAUDE.md, `.claude/rules/`, or durable-conclusion text lands.
  3. `skill-text`: the main session sends a skill or process change to the owner.
  4. `backlog-only`: the class remedy becomes a new or extended BACKLOG entry or a separate task.
  5. `code-fix-only`: 接受, with only this instance's fix or regression test.
  6. `other`: 接受 with nothing named, a pending owner decision, a non-blocking dev warning or printed hint, or reliance on an existing BACKLOG item unchanged.

  A verifier's side suggestion under a 接受 decision is not counted as skill-text.
- **origin**: `pre-existing` only when the row says so (HEAD 既存, a prod bug since August, a launch bug, BACKLOG open before the plan, HEAD already over budget). Everything else introduced or exposed by the task's diff is `diff-under-review`.

## 3. Counts by stage_should_catch (sum 139)

| stage | rows |
|---|---|
| S1-research | 3 |
| S2-discuss | 1 |
| S3-spec | 7 |
| S4-plan | 32 |
| S4-test-matrix | 66 |
| S5-impl-test | 8 |
| S5-walk | 1 |
| lean-gate | 7 |
| outside-process | 8 |
| unclear | 6 |
| **total** | **139** |

Secondary flags, taken from a regex over the 本該攔的閘 column. A row can carry several flags, so these do not sum to 139.
- Names the test matrix or test rows anywhere: **90 / 139**.
- Names a stage-5 walk step: 15. These are bond-entry R13, journey-scene-voice L13, portrait R4, soul-forge-form-ux R1/R11/R2/R3/R19/R13, template-heavy-users R6, vibe-entry R5, voice-byteplus R14/R55/R64/F7-1.
- Names a stage-6 lane or lane brief: 15.

## 4. Counts by gap_type (sum 139)

| gap_type | rows |
|---|---|
| matrix-cell-missing | 28 |
| enumeration-incomplete | 24 |
| async-window-missing | 20 |
| test-env-blind | 18 |
| positive-only-tests | 11 |
| rule-doc-drift | 11 |
| vendor-behavior | 7 |
| deploy-ops-path | 7 |
| abuse-cost-surface | 7 |
| wrong-expectation-pinned | 5 |
| other | 1 |
| **total** | **139** |

## 5. Crosstab stage × gap

Columns: S4p = S4-plan, S4m = S4-test-matrix, S5t = S5-impl-test, S5w = S5-walk, out = outside-process, unc = unclear.

| gap_type | S1 | S2 | S3 | S4p | S4m | S5t | S5w | lean | out | unc | total |
|---|---|---|---|---|---|---|---|---|---|---|---|
| matrix-cell-missing | · | · | · | 6 | 19 | · | 1 | 1 | · | 1 | 28 |
| enumeration-incomplete | 2 | · | 2 | 9 | 7 | 1 | · | · | 1 | 2 | 24 |
| async-window-missing | · | · | 1 | 2 | 15 | · | · | 1 | 1 | · | 20 |
| test-env-blind | · | · | · | 1 | 8 | 4 | · | 2 | 3 | · | 18 |
| positive-only-tests | · | 1 | · | 1 | 7 | 2 | · | · | · | · | 11 |
| rule-doc-drift | · | · | · | 5 | 2 | · | · | 1 | 1 | 2 | 11 |
| vendor-behavior | 1 | · | · | 2 | 1 | 1 | · | · | 1 | 1 | 7 |
| deploy-ops-path | · | · | · | 4 | 2 | · | · | 1 | · | · | 7 |
| abuse-cost-surface | · | · | 3 | 1 | 2 | · | · | 1 | · | · | 7 |
| wrong-expectation-pinned | · | · | 1 | 1 | 3 | · | · | · | · | · | 5 |
| other | · | · | · | · | · | · | · | · | 1 | · | 1 |
| total | 3 | 1 | 7 | 32 | 66 | 8 | 1 | 7 | 8 | 6 | 139 |

Top cells:
- S4-test-matrix × matrix-cell-missing: 19
- S4-test-matrix × async-window-missing: 15
- S4-plan × enumeration-incomplete: 9
- S4-test-matrix × test-env-blind: 8
- S4-test-matrix × positive-only-tests: 7
- S4-test-matrix × enumeration-incomplete: 7
- S4-plan × matrix-cell-missing: 6
- S4-plan × rule-doc-drift: 5
- S4-plan × deploy-ops-path: 4
- S5-impl-test × test-env-blind: 4

The 7 positive-only-tests rows at S4-test-matrix are all vibe-entry-revamp except arc-stage-pacing R10, memory-saved-hint R13, and voice-byteplus R50 (the vibe rows split across S4-plan, S4m, and S5t).

## 6. rule_existed_not_applied

- **yes: 95. no: 44.**
- Yes rows by precedent type: rule-covered 60, precedent-only 30, rule-narrow 5.
- Yes rows by gap: matrix-cell-missing 19, async-window-missing 18, enumeration-incomplete 16, test-env-blind 12, rule-doc-drift 10, positive-only-tests 6, wrong-expectation-pinned 5, deploy-ops-path 4, vendor-behavior 3, abuse-cost-surface 2.
- Yes rows by stage: S4-test-matrix 47, S4-plan 27, outside-process 5, S3-spec 4, S5-impl-test 4, lean-gate 4, S1-research 2, unclear 2.
- 34 rows use explicit recurrence wording in the 為什麼沒攔 column (第 N 次, 同類再現, 同族…, 以前出現過). voice-preset-timeout R1's "同類以前出現過：無" is excluded. Counts stated in rows:
  - soul-forge-form-ux R1: 6th in family
  - email-signup-notice R3: 5th
  - journey-second-door R1: 4th
  - voice-byteplus R55: 4th
  - arc-stage-pacing R1: 3rd
  - journey-scene-voice R1: 3rd
  - voice-byteplus R2: 3rd
  - qwen38 L3: 2nd

**Rules and precedents cited by yes rows** (number of rows citing each; one row can cite several):

| cited | rows |
|---|---|
| BACKLOG.md (same-class entry) | 19 |
| `.claude/rules/frontend/a11y.md` (incl. INVARIANT[voice-focus-not-on-paid], :32/:33/:36, §Live Region) | 11 |
| `provider-chain.md` | 7 |
| prior occurrence, no file named | 7 |
| BACKLOG-archive.md | 5 |
| prior fix in code (Nudge, ɵrouterPageId, IME helpers, store.ts expire, reread fixes) | 5 |
| `backend-golang/CLAUDE.md` (§DB Conventions, :execrows, branch-coverage, zero-prod-caller) | 4 |
| `conversation/CLAUDE.md` (§房間閘, §相鄰陷阱, lock-cycle note) | 3 |
| `angular-workspace/CLAUDE.md` (cache rule ×2, §Codemaps 與媒體) | 3 |
| `adult-gender-settings.md` | 2 |
| `features/chat-workspace/CLAUDE.md` (§conversation guard; 首讀失敗) | 2 |
| `.claude/rules/worker/derivative.md` | 2 |
| `a11y-focus-handoff.md` | 2 |
| `backend-golang/internal/credit/CLAUDE.md` §退款文案誠實閘 | 2 |
| `internal/cocreation/CLAUDE.md` | 2 |
| `character-portrait-pair.md` | 2 |
| vibe gate in-code INVARIANTs (gate:32-34, gate:113-114) | 2 |
| `ops/rollback.sh` header prose | 2 |

Cited once each:
- Rules files: `identity-portrait.md`, `backend-golang/internal/worker/CLAUDE.md` §Tx 邊界, `.claude/rules/gateway/migrations-sqlc.md`, `identityportrait/CLAUDE.md`, seven-phase `5-implement.md`/`lean.md`, `shared/media/CLAUDE.md`, `chat-video.md`, `auth-pages.md`, `dom-testing.md`, `chat-resend.md`, `prompt-assembly-trailing.md`, `journey.md`, `journey-invite.md`, `journey-scene.md`, `maintenance.md`, `internal/derivative/CLAUDE.md`, `memory-invalidation.md`, `character-portrait.md`, `db/CLAUDE.md`, `prompt-assembly-memory.md`, `prompt-sanitizers.md`, `reaction-delivery.md`, `derivative-chat-publish.md`, `chat-room-scroll.md`.
- Code and other precedents: `voice-playback-bar.ts` WHY, schoolAgeRegister WHY, `check-a11y-static.mjs`, `app-page.css`, keepsake-video/director log rule, `derivative_video_slot_test.go`, RESEARCH.md, fixture INVARIANT, `TestReplyLanguageDiscriminatorTables`.
- Precedents inside the same task: vibe-entry PLAN review ×3, feed-chat-button's own original bug.

Rules files that rows say were **not loaded** at the point of work:
- `internal/derivative/CLAUDE.md` (memory-saved-hint R7)
- `credit/CLAUDE.md` §退款文案誠實閘 (voice-byteplus-preset R20)
- `a11y-focus-handoff.md` `paths:` (template-heavy-users R28)
- `voice-playback-bar.ts` WHY, which is not in a rules file (memory-saved-hint R18)

Rules **narrowed or half-read**:
- a11y INVARIANT narrowed in a comment (journey-second-door R1)
- a11y.md read only partly (soul-forge-form-ux R1, R19)
- cache rule read narrowly (email-signup-notice R1)

One row (arc-stage-pacing R11) has a rules-file recipe that was **followed and was itself wrong**. The rule was corrected in the same package.

## 7. remedy_kind (sum 139)

| remedy_kind | all rows | yes rows (95) | no rows (44) |
|---|---|---|---|
| mechanical-gate | 72 | 51 | 21 |
| other | 26 | 17 | 9 |
| code-fix-only | 16 | 12 | 4 |
| claude-md-text | 10 | 5 | 5 |
| backlog-only | 9 | 6 | 3 |
| skill-text | 6 | 4 | 2 |

**Text-on-text vs mechanical, among rule_existed_not_applied = yes (95 rows):**
- 51 yes rows got a **mechanical gate**. By scope, 27 are class-scoped (source scan, registry or count pin, compile-time exhaustiveness, generator from a truth table, static rule) and 24 are instance-scoped (fixed cases for the reported surface).
- 9 yes rows got a **text remedy again** (5 claude-md-text + 4 skill-text). Of the 60 rule-covered yes rows, 6 got text (4 claude-md-text, 2 skill-text) and 32 got a mechanical gate.
  - Rule-covered rows that got text:
    - arc-stage-pacing R11 (CT)
    - memory-saved-hint R4／L3／L4 (CT)
    - qwen4-max-chat-rollout R14 (CT)
    - template-heavy-users R28 (CT)
    - character-wizard-p1 R1 (ST)
    - template-heavy-users R4 (ST)
  - Precedent-only rows that got text:
    - soul-forge-small-fixes 第 1 項 (CT; recurring IME-Enter launch bug)
    - arc-stage-pacing R1 (ST)
    - qwen38-max-retire R16 (ST)
  - The skill change proposed in arc-stage-pacing R1 is itself a red-going check in skill tooling (`walk.go` throws without `{reload:true}`). Counted strictly, text-on-text is therefore 8.
- The other 35 yes rows: other 17, code-fix-only 12, backlog-only 6.
- Context, as a fact from the source: `7-converge.md:26` limits recurring-class rows (同類再現) to 落點 1 (mechanical gate) or 4 (accept).

Mechanical-gate scope over all 72 rows: class 37, instance 35.

Authors labelled the remedy 機械閘 but it is classified otherwise:
- Non-blocking, so `other`: chat-image-webp R4 (dev-mode `console.warn`), qwen38-max-retire L3 (prints a hint when auto-rollback fires).
- Deferred to BACKLOG or another task, so `backlog-only`: arc-stage-pacing R10, intimacy-notes-chat R8, journey-second-door R3, pm-bug-1125 第 2 項 and 3a, soul-forge-form-ux R8, template-heavy-users R1.
- voice-byteplus-preset R10 is `claude-md-text`: a sentence was added to a11y.md now and the gate was deferred.
- Conditional on an owner decision, so `other`: journey-threshold R13, voice-byteplus-preset R3.

16 rows mention a process or skill proposal to the owner somewhere in 落點. This includes side proposals on rows whose primary remedy is mechanical: soul-forge-form-ux R3, unusable-reply-failover R3, vibe-entry R17, voice-byteplus R2/R64/F7-2/F7-1, raw-persona-limits R1. It also includes verifier suggestions under 接受: life-thread L5, qwen4 R10.

## 8. origin (sum 139)

| origin | rows |
|---|---|
| diff-under-review | 125 |
| pre-existing | 11 |
| unclear | 3 |

- **Pre-existing (11)**:
  - bond-diary-row-removal R2
  - character-preview-seedream L16
  - feed-chat-button 原 bug
  - pm-bug-1125 第 2 項, 3a
  - q4-trailing-residue 原 bug
  - qwen38-max-retire R8
  - qwen4-max-chat-rollout L13
  - soul-forge-small-fixes 第 1 項, 第 4 項
  - template-heavy-users R1

  8 of these are the outside-process rows. Their remedies: other 5, backlog-only 4, skill-text 1, claude-md-text 1.
- **Unclear (3)**: arc-stage-pacing R10, portrait-prompt-revamp R4, qwen38-max-retire L3.
- Three diff-under-review rows carry over an older defect shape into new code. They were counted as diff because the new instance is in the diff: template-heavy-users R10 (copied the gallery-browse defect), R30 (copied the wizard step-3 pattern), and journey-second-door R6 (HEAD card already bypassed the rule).

## 9. Five most recurring patterns across tasks

Families are domain tags I added per row; they are not a CSV column. A row can carry 0–2 tags, and 20 rows carry none. Ranked by number of distinct tasks.

1. **Async staleness across navigation, room switch, or a superseding read (frontend)**: 12 tasks, 17 rows, 15 yes.
   - Rows: arc-stage-pacing R1, L9 · bond-diary-row-removal R2 · bond-entry R1 · chat-image-webp L7 · email-signup-notice R1, R2 · feed-chat-button R1 · journey-scene-voice R1 · journey-second-door R3 · memory-saved-hint R14, R15 · portrait-prompt-revamp R11 · soul-forge-form-ux R8 · template-heavy-users R10, R19, R20.
   - Gaps: async-window-missing 11, test-env-blind 3, enumeration-incomplete 2, rule-doc-drift 1.
   - Remedies: mechanical 7, code-fix-only 3, other 3, backlog-only 3, skill-text 1.
   - Rows saying "3rd time": arc-stage-pacing R1, journey-scene-voice R1.
2. **Keyboard focus handoff: what the landing node does on the next, held, or repeated press, including double-click under the pointer and focus falling to body**: 9 tasks, 19 rows, 14 yes.
   - Rows: bond-entry R11 · email-signup-notice R3, R3 修法第一版 · journey-second-door R1 · journey-threshold L24 · memory-saved-hint R18 · soul-forge-form-ux R1, R11, R2, R3, R19, R13 · soul-forge-small-fixes R1, 第 4 項 · template-heavy-users R8, R28, R30 · voice-byteplus R64, F7-2.
   - Gaps: matrix-cell-missing 12, test-env-blind 3, wrong-expectation-pinned 2, rule-doc-drift 2.
   - Remedies: mechanical 12 (mostly instance-scoped), claude-md-text 3, code-fix-only 2, other 2.
   - Self-reported counts: 4th (journey-second-door R1), 5th (email-signup-notice R3), 6th (soul-forge-form-ux R1).
3. **Test-double fidelity: the fake, mock, fixture, or harness cannot express the real failure**: 9 tasks, 11 rows, 10 yes.
   - Rows: arc-stage-pacing R1 (new TestBed per test; walk `page.goto`) · chat-video-compressed R5 (fake checker) · email-signup-notice R3 修法第一版 (jsdom `requestSubmit()`) · feed-chat-button 原 bug, R10 (mock and fixture drift from DB CHECK) · journey-scene-voice R1 (sync `getBalance`) · journey-threshold R1 (hand-built `Input.Recent`) · portrait-prompt-revamp R17 (sync `of(owner())`) · qwen4-max-chat-rollout R7 (hand-built dispatcher), R18 (compares assembled prompt, not dispatched bytes) · unusable-reply-failover R1 (fixture writebacks always 0).
   - Gaps: test-env-blind 10, wrong-expectation-pinned 1.
   - Remedies: mechanical 6, other 2, skill-text 1, code-fix-only 1, claude-md-text 1.
4. **Provider or vendor error classification and breaker policy (status-less errors, code-only shapes, half-open, user-triggerable breaker, unobserved shapes, probe route ≠ prod)**: 8 tasks, 16 rows, 11 yes.
   - Rows: character-preview-seedream R4 · portrait-prompt-revamp R3, R9, R14 · q4-trailing-residue 原 bug · qwen38-max-retire R8, R16 · qwen4-max-chat-rollout R7, R10, R11 · unusable-reply-failover R2, R3 · voice-byteplus R1 · voice-tts3 R1, L11, L14.
   - Gaps: vendor-behavior 6, matrix-cell-missing 6, abuse-cost-surface 2, wrong-expectation-pinned 2.
   - Remedies: mechanical 8, other 6, skill-text 2.
   - `provider-chain.md` is cited in 7 of these rows.
5. **Backend concurrency, tx, ctx, and lock order (ctx exhaustion or cancel, lock-order cycles, interleaved writers, at-least-once double chains, check-then-act, unknown outcome of an irreversible external call)**: 7 tasks, 10 rows, 9 yes.
   - Rows: arc-stage-pacing R4, R11 · character-preview-seedream L16 · chat-video-compressed R1 · journey-second-door R2 · memory-saved-hint R4／L3／L4, R5, R7 · voice-byteplus-preset L11 · voice-byteplus R2.
   - Gaps: async-window-missing 8, enumeration-incomplete 1, wrong-expectation-pinned 1.
   - Remedies: mechanical 4, code-fix-only 2, claude-md-text 2, other 2.

Runners-up:
- Abuse or cost surface: 6 tasks, 9 rows. character-preview R7, portrait R4/R5/R14, raw-persona R1, unusable R3, vibe R17, voice-byteplus R32/R33.
- Visual measurement (contrast, focus ring, layout, on-screen position): 6 tasks, 6 rows. bond-diary R2, bond-entry R13, chat-image-webp R4, journey-scene-voice L13, pm-bug 第 2 項, voice-byteplus F7-1.
- Deploy, rollback, and ops: 5 tasks, 7 rows. chat-video R3／R14 and R7, life-thread L5, qwen38 L3, voice-byteplus-preset R3, voice-byteplus R11/R12.
- School-age or minor-content gate: 4 tasks but 16 rows, 11 of them from vibe-entry-revamp. intimacy R1/R2/R8, life-thread R2, portrait R10, plus the vibe rows. Mostly positive-only-tests (8); 15 of the 16 got a mechanical gate.

## 10. Low-confidence calls and unclear rows

- **stage = unclear (6)**:
  - character-preview-seedream R4 (gate column: 無遺漏)
  - journey-threshold R13 (不是漏攔)
  - qwen4-max-chat-rollout R15 and L23 (gate column "—")
  - template-heavy-users R28 (the named gate, 偏離裁決 ⑥, has no stage stated)
  - voice-byteplus F7-2 (the named gates are stage-6/7 fix trigger tables)
- **Stage judgment calls**:
  - character-preview-seedream R14 → S1-research. The gate is "check BACKLOG premises on an engine swap", and the row's why-column says RESEARCH was back-filled.
  - arc-stage-pacing R4 → S4-test-matrix. "PLAN 測試矩陣 T2-5、P2" was read as matrix items.
  - vibe-entry R5 → S5-impl-test. The gate is the trigger table of a stage-5 fix.
  - The 3 rule-only rows → S4-plan.
- **Gap judgment calls, where two slugs fit**:
  - journey-second-door R2: async-window vs enumeration.
  - character-preview-seedream R1: enumeration vs an unverified SPEC premise.
  - soul-forge-form-ux R1 vs R19: matrix-cell vs rule-doc-drift, chosen by which cause the row states first.
  - voice-byteplus R11/R12: deploy-ops vs test-env.
  - voice-preset-timeout R1: placed in vendor-behavior (transport/body-deadline experiment generalized). It is the only "unverified premise" row whose subject is not a provider.
- **origin = unclear (3)**: arc-stage-pacing R10 (cross-route 404 shape; owner said no code change), portrait-prompt-revamp R4 (storage key scheme), qwen38-max-retire L3 (rollback trap lives in pre-existing deploy tooling but this task exposed it).
- **Unclassifiable rows: none.**
