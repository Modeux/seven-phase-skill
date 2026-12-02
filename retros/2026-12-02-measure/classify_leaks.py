# -*- coding: utf-8 -*-
# Classification of the 139 escape-analysis rows. Manual judgments live in DATA (file order);
# this script joins them to the parsed rows, writes the CSV, and computes the summary tables.
import csv, re, sys, collections

SRC = sys.argv[1]
OUT_CSV = sys.argv[2]
OUT_TABLES = sys.argv[3]

rows = []
task = None
for ln in open(SRC, encoding='utf-8'):
    ln = ln.rstrip('\n')
    m = re.match(r'### (\S+) \((\w+)\.md\) rows=(\d+)', ln)
    if m:
        task = (m.group(1), m.group(2))
        continue
    if ln.startswith('|'):
        cells = [c.strip() for c in ln.strip().strip('|').split('|')]
        rows.append(dict(task=task[0], file=task[1], id=cells[0], drafter=cells[1],
                         gate=cells[2], why=cells[3], remedy_text=cells[4]))

G = dict(AW='async-window-missing', MC='matrix-cell-missing', EN='enumeration-incomplete',
         PO='positive-only-tests', TE='test-env-blind', WE='wrong-expectation-pinned',
         RD='rule-doc-drift', VB='vendor-behavior', DO='deploy-ops-path',
         AC='abuse-cost-surface', OT='other')
R = dict(MG='mechanical-gate', ST='skill-text', CT='claude-md-text', BL='backlog-only',
         CF='code-fix-only', OT='other')
O = dict(d='diff-under-review', p='pre-existing', u='unclear')
S4P, S4M = 'S4-plan', 'S4-test-matrix'

A11Y = '.claude/rules/frontend/a11y.md'
PC = 'provider-chain.md'
# (id-prefix, stage, gap, rule_yes, rule_cited, remedy, origin, precedent-type, mg-scope, families)
DATA = [
 # arc-stage-pacing
 ('R1', S4M, 'TE', 1, 'BACKLOG.md (prior occurrences: cameo nudge, search-term loss)', 'ST', 'd', 'precedent-only', '', 'async-nav test-double'),
 ('L9', S4M, 'AW', 1, 'adult-gender-settings.md; identity-portrait.md', 'CF', 'd', 'rule-covered', '', 'async-nav'),
 ('R4', S4M, 'AW', 1, 'backend-golang/internal/worker/CLAUDE.md §Tx 邊界與終局化', 'CF', 'd', 'rule-covered', '', 'backend-concurrency'),
 ('R10', S4M, 'PO', 1, 'conversation/CLAUDE.md §房間閘', 'BL', 'u', 'rule-covered', '', ''),
 ('L27', S4M, 'MC', 1, 'conversation/CLAUDE.md §相鄰陷阱', 'CF', 'd', 'rule-covered', '', ''),
 ('R11', S4M, 'AW', 1, '.claude/rules/gateway/migrations-sqlc.md (FOR KEY SHARE recipe applied, recipe wrong); conversation/CLAUDE.md (lock-cycle note)', 'CT', 'd', 'rule-covered', '', 'backend-concurrency'),
 # bond-diary-row-removal (lean)
 ('R2', 'lean-gate', 'TE', 0, '', 'OT', 'p', '', '', 'async-nav visual'),
 # bond-entry
 ('R1', S4M, 'AW', 1, 'features/chat-workspace/CLAUDE.md §conversation guard', 'MG', 'd', 'rule-covered', 'instance', 'async-nav'),
 ('R13', S4M, 'MC', 1, 'BACKLOG.md; BACKLOG-archive.md (4 prior)', 'MG', 'd', 'precedent-only', 'instance', 'visual'),
 ('R11', S4M, 'MC', 0, 'a11y-focus-handoff.md', 'MG', 'd', '', 'instance', 'focus'),
 # character-preview-seedream
 ('R1', S4P, 'EN', 0, '', 'ST', 'd', '', '', 'engine-swap'),
 ('R7', S4M, 'EN', 1, 'BACKLOG-archive.md; identityportrait/CLAUDE.md §已知殘留(b); prior-fix (Nudge)', 'MG', 'd', 'rule-covered', 'class', 'abuse'),
 ('R14', 'S1-research', 'EN', 1, 'BACKLOG.md (:112, :113)', 'MG', 'd', 'precedent-only', 'instance', 'engine-swap'),
 ('R4', 'unclear', 'VB', 0, '', 'OT', 'd', '', '', 'provider-error'),
 ('L16', 'outside-process', 'AW', 1, 'backend-golang/CLAUDE.md §DB Conventions', 'OT', 'p', 'rule-covered', '', 'backend-concurrency'),
 # character-wizard-p1 (lean)
 ('R1', 'lean-gate', 'RD', 1, 'seven-phase/phases/5-implement.md; seven-phase/phases/lean.md §2', 'ST', 'd', 'rule-covered', '', 'skill-drift'),
 # chat-image-webp
 ('R4', S4M, 'MC', 1, 'shared/media/CLAUDE.md §哪些面開階梯 (:55, :56, :66)', 'OT', 'd', 'rule-narrow', '', 'visual'),
 ('L7', 'S3-spec', 'AW', 1, 'prior-fix (store.ts expireConversationDetails)', 'MG', 'd', 'precedent-only', 'class', 'async-nav'),
 # chat-video-compressed
 ('R3', S4P, 'DO', 1, 'BACKLOG-archive.md (:611)', 'MG', 'd', 'precedent-only', 'class', 'deploy'),
 ('R7', S4P, 'DO', 0, '.claude/rules/worker/maintenance.md; avatar-video.md', 'OT', 'd', '', '', 'deploy'),
 ('R1', S4P, 'AW', 1, '.claude/rules/worker/derivative.md', 'OT', 'd', 'rule-covered', '', 'backend-concurrency'),
 ('R5', S4M, 'TE', 1, 'chat-video.md (取消不是失敗)', 'CF', 'd', 'rule-covered', '', 'test-double'),
 # email-signup-notice
 ('R2', S4M, 'AW', 1, '.claude/rules/frontend/auth-pages.md', 'MG', 'd', 'rule-covered', 'instance', 'async-nav'),
 ('R3', S4M, 'MC', 1, A11Y + ' INVARIANT[voice-focus-not-on-paid]; BACKLOG.md (5th in family)', 'MG', 'd', 'rule-narrow', 'instance', 'focus'),
 ('R1', S4P, 'RD', 1, 'angular-workspace/CLAUDE.md (cache rule)', 'OT', 'd', 'rule-covered', '', 'async-nav'),
 ('R3 修法第一版', 'S5-impl-test', 'TE', 0, A11Y + ' INVARIANT[voice-focus-not-on-paid] (remedy target)', 'CT', 'd', '', '', 'focus test-double'),
 # feed-chat-button (lean)
 ('原 bug', 'outside-process', 'TE', 1, '.claude/rules/frontend/dom-testing.md', 'OT', 'p', 'rule-covered', '', 'test-double'),
 ('R1', 'lean-gate', 'AW', 1, '.claude/rules/frontend/chat-resend.md', 'CF', 'd', 'rule-covered', '', 'async-nav'),
 ('R10', 'lean-gate', 'TE', 1, 'fixture-INVARIANT (CHECK name); same-task-原bug (precedent)', 'OT', 'd', 'precedent-only', '', 'test-double'),
 # intimacy-notes-chat
 ('R1', 'S2-discuss', 'PO', 0, '', 'MG', 'd', '', 'class', 'minor-gate'),
 ('R2', S4P, 'EN', 0, '', 'MG', 'd', '', 'class', 'minor-gate'),
 ('R8', 'S1-research', 'EN', 1, '.claude/rules/worker/prompt-assembly-trailing.md item 21', 'BL', 'd', 'rule-covered', '', 'minor-gate'),
 # journey-scene-voice
 ('R1', S4M, 'TE', 1, '.claude/rules/frontend/journey.md', 'MG', 'd', 'rule-covered', 'class', 'async-nav test-double'),
 ('L13', 'S5-impl-test', 'TE', 1, 'BACKLOG.md (3 same-class); app-page.css (per-surface overrides)', 'CF', 'd', 'precedent-only', '', 'visual'),
 # journey-second-door
 ('R1', S4M, 'MC', 1, A11Y + ' INVARIANT[voice-focus-not-on-paid] (narrowed in a comment)', 'MG', 'd', 'rule-covered', 'class', 'focus'),
 ('R2', S4M, 'AW', 1, 'worker/journey-invite.md', 'MG', 'd', 'rule-covered', 'class', 'backend-concurrency'),
 ('R3', S4M, 'AW', 1, 'prior-fix (invite-rejected reread, typing-rejected reread)', 'BL', 'd', 'precedent-only', '', 'async-nav'),
 ('R6', S4P, 'EN', 1, 'journey-scene.md (開層先停聽寫)', 'MG', 'd', 'rule-covered', 'class', 'entry-enum'),
 ('R8', S4P, 'RD', 1, 'backend-golang/CLAUDE.md (:execrows 0 meaning)', 'OT', 'd', 'rule-covered', '', 'comment-drift'),
 ('R29', S4M, 'MC', 1, 'backend-golang/CLAUDE.md (same error code != branch covered)', 'CF', 'd', 'rule-covered', '', ''),
 # journey-threshold
 ('R1', S4M, 'TE', 1, 'prior-occurrence (誰佔這 5 格)', 'MG', 'd', 'precedent-only', 'instance', 'test-double'),
 ('L24', S4M, 'MC', 1, 'prior-occurrence (focus falls to body)', 'MG', 'd', 'precedent-only', 'instance', 'focus'),
 ('R13', 'unclear', 'EN', 0, '', 'OT', 'd', '', '', ''),
 # life-thread (PROGRESS, lean)
 ('L5', 'lean-gate', 'DO', 1, 'BACKLOG-archive.md; ops/rollback.sh (header)', 'OT', 'd', 'precedent-only', '', 'deploy'),
 # life-thread (REVIEW)
 ('R2', S4M, 'EN', 1, 'schoolAgeRegister-WHY; BACKLOG.md (2 same-shape)', 'MG', 'd', 'rule-narrow', 'class', 'minor-gate'),
 # memory-saved-hint
 ('R5', S4M, 'AW', 1, '.claude/rules/worker/derivative.md; maintenance.md', 'CF', 'd', 'rule-covered', '', 'backend-concurrency'),
 ('R7', S4M, 'AW', 1, 'internal/derivative/CLAUDE.md (not loaded for worker/conversation)', 'MG', 'd', 'rule-covered', 'instance', 'backend-concurrency'),
 ('R4', S4P, 'EN', 1, 'memory-invalidation.md 掛點(a)', 'CT', 'd', 'rule-covered', '', 'backend-concurrency'),
 ('R13', S4M, 'PO', 1, 'features/chat-workspace/CLAUDE.md (首讀失敗不得長得像空的)', 'MG', 'd', 'rule-covered', 'class', ''),
 ('R14', S4M, 'EN', 0, '', 'MG', 'd', '', 'class', 'async-nav'),
 ('R15', S4M, 'EN', 1, 'prior-occurrence (chat-video confirm box, preview P19)', 'MG', 'd', 'precedent-only', 'class', 'async-nav'),
 ('R18', S4M, 'WE', 1, 'voice-playback-bar.ts (WHY, not in a loaded rules file)', 'MG', 'd', 'rule-covered', 'class', 'focus'),
 ('R19', S4M, 'MC', 1, A11Y + ' §Live Region; a11y-focus-handoff.md', 'OT', 'd', 'rule-covered', '', 'live-region'),
 # pm-bug-1125 (lean)
 ('第 2 項', 'outside-process', 'TE', 0, '', 'BL', 'p', '', '', 'visual'),
 ('3a', 'outside-process', 'RD', 1, 'angular-workspace/CLAUDE.md §Codemaps 與媒體', 'BL', 'p', 'rule-covered', '', ''),
 # portrait-prompt-revamp
 ('R1', S4P, 'EN', 1, 'backend-golang/internal/credit/CLAUDE.md §退款文案誠實閘', 'MG', 'd', 'rule-covered', 'class', 'copy-honesty'),
 ('R3', S4M, 'MC', 1, PC + ' (per-cell check before charge); derivative_video_slot_test.go (whitelist)', 'MG', 'd', 'rule-covered', 'instance', 'provider-error'),
 ('R4', 'S3-spec', 'AC', 0, '', 'OT', 'u', '', '', 'abuse'),
 ('R5', S4M, 'AC', 0, '', 'OT', 'd', '', '', 'abuse'),
 ('R9', S4M, 'MC', 1, PC + ' (half-open)', 'MG', 'd', 'rule-covered', 'instance', 'provider-error'),
 ('R10', 'S3-spec', 'EN', 1, 'character-portrait.md (history apply)', 'MG', 'd', 'rule-covered', 'class', 'minor-gate'),
 ('R11', S4P, 'AW', 1, 'angular-workspace/CLAUDE.md (cache reread clause)', 'BL', 'd', 'rule-covered', '', 'async-nav'),
 ('R14', S4P, 'AC', 1, PC + ' (Policy.BreakerExempt)', 'MG', 'd', 'rule-covered', 'instance', 'abuse provider-error'),
 ('R17', S4P, 'TE', 1, A11Y + ' §Live Region', 'MG', 'd', 'rule-covered', 'class', 'live-region test-double'),
 ('X1', S4M, 'RD', 1, 'db/CLAUDE.md (identity column rule)', 'MG', 'd', 'rule-covered', 'instance', ''),
 # q4-trailing-residue (lean)
 ('原 bug', 'outside-process', 'VB', 0, '', 'ST', 'p', '', '', 'provider-error'),
 # qwen38-max-retire
 ('R9', S4P, 'EN', 1, 'BACKLOG.md (:84)', 'MG', 'd', 'precedent-only', 'class', ''),
 ('R16', S4P, 'VB', 1, 'BACKLOG.md (:283)', 'ST', 'd', 'precedent-only', '', 'provider-error'),
 ('R8', S4P, 'VB', 1, 'BACKLOG.md (:368)', 'OT', 'p', 'precedent-only', '', 'provider-error'),
 ('L3', S4P, 'DO', 1, 'ops/rollback.sh (header :17-22); internal/cocreation/CLAUDE.md (:59)', 'OT', 'u', 'rule-covered', '', 'deploy'),
 # qwen4-max-chat-rollout
 ('R11', S4P, 'MC', 1, PC + ' (async FAILED has no HTTP status)', 'MG', 'd', 'rule-covered', 'class', 'provider-error'),
 ('R7', S4M, 'WE', 1, PC, 'MG', 'd', 'rule-covered', 'class', 'provider-error test-double'),
 ('R18', S4M, 'TE', 1, 'keepsake-video-director-log-rule (not required for chat text)', 'MG', 'd', 'rule-narrow', 'instance', 'test-double'),
 ('R10', 'S5-impl-test', 'VB', 1, 'prior-occurrence (BytePlus comment stated unmeasured vendor behavior)', 'OT', 'd', 'precedent-only', '', 'provider-error'),
 ('R14', S4P, 'RD', 1, 'prompt-assembly-memory.md; prompt-sanitizers.md', 'CT', 'd', 'rule-covered', '', ''),
 ('L13', 'S5-impl-test', 'EN', 0, '', 'BL', 'p', '', '', ''),
 ('R15', 'unclear', 'RD', 0, '', 'CF', 'd', '', '', 'comment-drift'),
 ('L23', 'unclear', 'EN', 1, 'prior-occurrence (other modules lack simplified/traditional folding)', 'CF', 'd', 'precedent-only', '', 'comment-drift'),
 # raw-persona-limits (lean)
 ('R1', 'lean-gate', 'AC', 0, '.claude/rules/gateway/character-create.md (remedy target)', 'CT', 'd', '', '', 'abuse'),
 # soul-forge-form-ux
 ('R1', S4P, 'MC', 1, A11Y + ':36; BACKLOG.md (6th in family)', 'MG', 'd', 'rule-covered', 'instance', 'focus'),
 ('R11', S4M, 'MC', 1, A11Y + ':36; BACKLOG.md (same family)', 'MG', 'd', 'rule-covered', 'instance', 'focus'),
 ('R2', S4P, 'MC', 1, 'BACKLOG.md (confirm box first-click)', 'CF', 'd', 'precedent-only', '', 'focus'),
 ('R3', S4P, 'MC', 1, A11Y + ':33', 'MG', 'd', 'rule-covered', 'instance', 'focus'),
 ('R19', S4P, 'RD', 1, A11Y + ':32', 'MG', 'd', 'rule-covered', 'instance', 'focus'),
 ('R13', 'S3-spec', 'WE', 1, A11Y + ':36', 'MG', 'd', 'rule-covered', 'class', 'focus'),
 ('R8', S4M, 'AW', 1, 'BACKLOG.md (帮我想 request stuck)', 'BL', 'd', 'precedent-only', '', 'async-nav'),
 ('R5–R7', S4M, 'EN', 0, '', 'CF', 'd', '', '', ''),
 # soul-forge-small-fixes (lean)
 ('R1', 'lean-gate', 'MC', 0, A11Y + '; a11y-focus-handoff.md', 'CT', 'd', '', '', 'focus'),
 ('第 1 項', 'outside-process', 'EN', 1, 'prior-fix (journey, gallery, explore, my-image each fixed IME Enter)', 'CT', 'p', 'precedent-only', '', 'ime'),
 ('第 4 項', 'outside-process', 'TE', 1, 'check-a11y-static.mjs (trap-only disabled rule)', 'OT', 'p', 'precedent-only', '', 'focus'),
 # template-heavy-users
 ('R1', 'outside-process', 'OT', 0, '', 'BL', 'p', '', '', ''),
 ('R4', S4M, 'EN', 1, 'character-portrait-pair.md (characterId 驗過才用)', 'ST', 'd', 'rule-covered', '', ''),
 ('R6', S4P, 'MC', 1, 'prior-fix (intro page back via ɵrouterPageId); BACKLOG.md (parent item)', 'MG', 'd', 'precedent-only', 'class', ''),
 ('R7', S4P, 'EN', 1, 'BACKLOG.md (2 × 按了沒反應)', 'MG', 'd', 'precedent-only', 'instance', ''),
 ('R8', S4M, 'MC', 1, A11Y + ' (self-removing press, focus to body)', 'OT', 'd', 'rule-covered', '', 'focus'),
 ('R10', S4M, 'AW', 1, 'BACKLOG-archive.md (:406)', 'MG', 'd', 'precedent-only', 'instance', 'async-nav'),
 ('R19', S4M, 'AW', 1, 'adult-gender-settings.md (switchMap drop)', 'CF', 'd', 'rule-covered', '', 'async-nav'),
 ('R20', S4M, 'AW', 1, 'character-portrait-pair.md (read/write order)', 'OT', 'd', 'rule-covered', '', 'async-nav'),
 ('R28', 'unclear', 'RD', 1, 'a11y-focus-handoff.md (paths: excluded the 5 files)', 'CT', 'd', 'rule-covered', '', 'focus'),
 ('R29', 'S5-impl-test', 'TE', 0, 'check-a11y-static.mjs (Rule 5 region-in-block)', 'MG', 'd', '', 'class', 'live-region'),
 ('R30', 'S5-impl-test', 'TE', 1, A11Y + ' (self-removing/disabled press)', 'CF', 'd', 'rule-covered', '', 'focus'),
 # unusable-reply-failover
 ('R3', 'S3-spec', 'AC', 1, PC + ' §Content rejection (threat model applied only to provider codes)', 'MG', 'd', 'rule-narrow', 'class', 'abuse provider-error'),
 ('R1', S4M, 'TE', 1, 'reaction-delivery.md INVARIANT[reaction-veto-gate]', 'MG', 'd', 'rule-covered', 'instance', 'test-double'),
 ('R2', S4M, 'WE', 1, 'BACKLOG.md; RESEARCH.md (:50)', 'OT', 'd', 'precedent-only', '', 'provider-error'),
 ('L15', S4P, 'EN', 1, 'BACKLOG.md (handleFailure stores raw text)', 'OT', 'd', 'precedent-only', '', 'copy-honesty'),
 # vibe-entry-revamp
 ('R1、R4、R19、R20、R23', S4P, 'PO', 1, 'internal/cocreation/CLAUDE.md (range exemption passed school-age sentences, 勿改回)', 'MG', 'd', 'rule-covered', 'class', 'minor-gate'),
 ('R2', S4M, 'MC', 0, '', 'MG', 'd', '', 'class', 'minor-gate'),
 ('R2 子機制', S4M, 'PO', 0, '', 'MG', 'd', '', 'class', 'minor-gate'),
 ('R3、R2 子機制', S4M, 'PO', 0, '', 'MG', 'd', '', 'class', 'minor-gate'),
 ('R5', 'S5-impl-test', 'PO', 0, '', 'MG', 'd', '', 'class', 'minor-gate'),
 ('R6、R7、R15', S4M, 'PO', 1, 'in-task-PLAN-review (×3, PLAN.md:434/436/457)', 'MG', 'd', 'precedent-only', 'class', 'minor-gate'),
 ('R11', S4M, 'MC', 0, '', 'MG', 'd', '', 'class', 'minor-gate'),
 ('R12、R10', S4M, 'PO', 0, '', 'MG', 'd', '', 'class', 'minor-gate'),
 ('R14', 'S5-impl-test', 'PO', 1, 'vibe-gate-INVARIANT (gate:32-34 規則改動＝加列, untested)', 'MG', 'd', 'rule-covered', 'class', 'minor-gate'),
 ('R17', S4M, 'AC', 0, '', 'MG', 'd', '', 'instance', 'abuse minor-gate'),
 ('R32', S4P, 'RD', 1, 'vibe-gate-INVARIANT (gate:113-114); TestReplyLanguageDiscriminatorTables (precedent)', 'MG', 'd', 'rule-covered', 'class', 'minor-gate'),
 # voice-byteplus-preset
 ('R20', S4M, 'RD', 1, 'backend-golang/internal/credit/CLAUDE.md §退款文案誠實閘 (loads only under internal/credit/)', 'MG', 'd', 'rule-covered', 'class', 'copy-honesty'),
 ('L11', S4M, 'AW', 0, '', 'MG', 'd', '', 'instance', 'backend-concurrency'),
 ('R3', S4M, 'DO', 0, '', 'OT', 'd', '', '', 'deploy'),
 ('R10', S4M, 'TE', 0, 'check-a11y-static.mjs (region-in-block); ' + A11Y + ' (remedy target)', 'CT', 'd', '', '', 'live-region'),
 # voice-byteplus
 ('R1', S4P, 'MC', 0, '', 'MG', 'd', '', 'instance', 'provider-error'),
 ('R2', S4P, 'WE', 1, 'BACKLOG.md (COMMIT 結果不明); derivative-chat-publish.md', 'MG', 'd', 'rule-covered', 'class', 'backend-concurrency'),
 ('R8', 'S3-spec', 'EN', 0, 'V/CLAUDE.md; prompt-sanitizers.md (remedy target)', 'CT', 'd', '', '', ''),
 ('R11', S4P, 'DO', 0, '', 'MG', 'd', '', 'instance', 'deploy'),
 ('R12', S4M, 'DO', 1, 'backend-golang/CLAUDE.md (零生產 caller)', 'MG', 'd', 'rule-covered', 'instance', 'deploy'),
 ('R13', S4P, 'EN', 1, 'prior-occurrence (NSFWFollowUpFailures)', 'MG', 'd', 'precedent-only', 'instance', ''),
 ('R14', S4M, 'MC', 0, '', 'MG', 'd', '', 'instance', ''),
 ('R32', 'S3-spec', 'AC', 0, '', 'CF', 'd', '', '', 'abuse'),
 ('R33', S4M, 'EN', 0, '', 'CF', 'd', '', '', 'abuse'),
 ('R48', S4M, 'AW', 0, 'CLAUDE.md(root) (time.Since rule, remedy target)', 'MG', 'd', '', 'instance', 'clock'),
 ('R50', S4M, 'PO', 1, 'BACKLOG.md (clock advances only on success path)', 'MG', 'd', 'precedent-only', 'instance', 'clock'),
 ('R55', S4M, 'MC', 1, 'prior-occurrence (4th); .claude/rules/frontend/chat-room-scroll.md (remedy target)', 'MG', 'd', 'precedent-only', 'instance', ''),
 ('R64', 'S5-walk', 'MC', 0, '', 'MG', 'd', '', 'instance', 'focus'),
 ('F7-2', 'unclear', 'MC', 0, A11Y + ' INVARIANT[voice-focus-not-on-paid] (remedy target)', 'MG', 'd', '', 'instance', 'focus'),
 ('F7-1', S4M, 'TE', 0, '', 'MG', 'd', '', 'instance', 'visual'),
 # voice-preset-timeout
 ('R1', 'S1-research', 'VB', 0, '', 'MG', 'd', '', 'instance', ''),
 # voice-tts3
 ('R1', S4M, 'MC', 1, PC + ' (classify at boundary when no HTTP status)', 'MG', 'd', 'rule-covered', 'class', 'provider-error'),
 ('L11', S4M, 'VB', 0, PC + ' (remedy: add new shapes to guard table)', 'OT', 'd', '', '', 'provider-error'),
 ('L14', S4M, 'MC', 0, '', 'OT', 'd', '', '', 'provider-error'),
]

assert len(DATA) == len(rows) == 139, (len(DATA), len(rows))
out = []
for r, d in zip(rows, DATA):
    assert r['id'].startswith(d[0]), (r['task'], r['id'], d[0])
    out.append(dict(task=r['task'], id=r['id'], stage=d[1], gap=G[d[2]], yes='yes' if d[3] else 'no',
                    cited=d[4], remedy=R[d[5]], origin=O[d[6]], prec=d[7], mgscope=d[8],
                    fams=d[9].split(), gate=r['gate'], why=r['why'], file=r['file'],
                    remedy_text=r['remedy_text']))

with open(OUT_CSV, 'w', encoding='utf-8', newline='') as f:
    w = csv.writer(f)
    w.writerow(['task', 'id', 'stage_should_catch', 'gap_type', 'rule_existed_not_applied',
                'rule_cited', 'remedy_kind', 'origin'])
    for o in out:
        w.writerow([o['task'], o['id'], o['stage'], o['gap'], o['yes'], o['cited'], o['remedy'], o['origin']])

C = collections.Counter
L = []
def p(s=''):
    L.append(s)
def ref(o):
    short = re.split(r'（|\(', o['id'])[0].strip()
    return f"{o['task']}:{short}"
def keys(c):
    ks = []
    for tok in [t.strip() for t in c.split(';') if t.strip()]:
        k = re.split(r' |§|\(|:', tok)[0]
        if 'CLAUDE.md' not in k and k.endswith(('.md', '.mjs', '.ts')):
            k = k.split('/')[-1]
        ks.append(k)
    return ks

stage_order = ['S1-research', 'S2-discuss', 'S3-spec', 'S4-plan', 'S4-test-matrix', 'S5-impl-test',
               'S5-walk', 'lean-gate', 'outside-process', 'unclear']
gap_order = list(G.values())
yes = [o for o in out if o['yes'] == 'yes']

p('## stage'); sc = C(o['stage'] for o in out)
for s in stage_order: p(f'{s}\t{sc[s]}')
p(f'total\t{sum(sc.values())}')
p('## gap'); gc = C(o['gap'] for o in out)
for g, n in gc.most_common(): p(f'{g}\t{n}')
p('## crosstab (n>=3)')
for (s, g), n in C((o['stage'], o['gap']) for o in out).most_common():
    if n >= 3: p(f'{s}\t{g}\t{n}')
p('## remedy')
for k, n in C(o['remedy'] for o in out).most_common(): p(f'{k}\t{n}')
p('## origin')
for k, n in C(o['origin'] for o in out).most_common(): p(f'{k}\t{n}')
p(f'## yes {len(yes)}')
p('## yes x remedy')
for k, n in C(o['remedy'] for o in yes).most_common(): p(f'{k}\t{n}')
p('## yes x prec')
for k, n in C(o['prec'] for o in yes).most_common(): p(f'{k}\t{n}')
p('## yes prec x remedy')
for k, n in sorted(C((o['prec'], o['remedy']) for o in yes).items()): p(f'{k[0]}\t{k[1]}\t{n}')
p('## yes text-remedy rows')
for o in yes:
    if o['remedy'] in ('claude-md-text', 'skill-text'):
        p(f"{ref(o)}\t{o['remedy']}\t{o['prec']}\t{o['cited']}")
p('## yes x stage')
for k, n in sorted(C(o['stage'] for o in yes).items()): p(f'{k}\t{n}')
p('## yes x gap')
for k, n in C(o['gap'] for o in yes).most_common(): p(f'{k}\t{n}')
p('## cited key counts (yes rows)')
for k, n in C(k for o in yes for k in set(keys(o['cited']))).most_common(): p(f'{k}\t{n}')
p('## cited key counts (all rows)')
for k, n in C(k for o in out for k in set(keys(o['cited']))).most_common(): p(f'{k}\t{n}')
p('## mg scope')
for k, n in C(o['mgscope'] for o in out if o['remedy'] == 'mechanical-gate').most_common(): p(f'{k}\t{n}')
p('## mg scope among yes')
for k, n in C(o['mgscope'] for o in yes if o['remedy'] == 'mechanical-gate').most_common(): p(f'{k}\t{n}')
p('## gap x remedy')
for k, n in sorted(C((o['gap'], o['remedy']) for o in out).items()): p(f'{k[0]}\t{k[1]}\t{n}')
p('## stage x origin')
for k, n in sorted(C((o['stage'], o['origin']) for o in out).items()): p(f'{k[0]}\t{k[1]}\t{n}')
p('## lean vs full')
for k, n in C(o['file'] for o in out).most_common(): p(f'{k}\t{n}')
p('## tasks distinct'); p(str(len(set(o['task'] for o in out))))
def flag(rx, o): return bool(re.search(rx, o['gate']))
mx = r'矩陣|整表|tests\.md|測試表|測試列|紅測試|測試清單|維度表|PLAN 測試|整合測試|PLAN-5-tests|FT |\bT\d|\bTC\d|\bTW\d|\bTF\d|\bFT\d|\bH13|\bF8|\bF7 列|\bS2-T9|\bS1-T3|\bF1-T|\bF2-T|\bF2 確認框|\bT-A1|\bG2 表|\bS2-[17]'
wk = r'走一趟|走查|\bW\d|walk'
l6 = r'第 6 階段|任務書|lane|三路'
p('## flags (gate column)')
p(f"names_matrix\t{sum(flag(mx, o) for o in out)}")
p(f"names_walk\t{sum(flag(wk, o) for o in out)}")
p(f"names_stage6\t{sum(flag(l6, o) for o in out)}")
p('walk rows: ' + ', '.join(ref(o) for o in out if flag(wk, o)))
p('stage6 rows: ' + ', '.join(ref(o) for o in out if flag(l6, o)))
p('## self-reported recurrence (why column)')
rec = []
for o in out:
    m = re.findall(r'(第[二三四五六七八九十]次|同類再現|同族[^，。；（]{0,4}|同類以前出現過|同形狀以前出現過|同形以前出現過|同根因已第[二三四五六]次|以前出現過)', o['why'])
    if m:
        rec.append(o); p(f"{ref(o)}\t{'/'.join(sorted(set(m)))}")
p(f'count\t{len(rec)}')
p('## remedy text mentions owner/process proposal')
ids = [ref(o) for o in out if re.search(r'交 owner|checkpoint|改 skill|流程', o['remedy_text'])]
p(f"{len(ids)}\t" + ', '.join(ids))
p('## authors wrote 機械閘 in 落點 but classified otherwise')
for o in out:
    if '機械閘' in o['remedy_text'] and o['remedy'] != 'mechanical-gate':
        p(f"{ref(o)}\t{o['remedy']}")
p('## families by distinct task')
fam = collections.defaultdict(list)
for o in out:
    for f_ in o['fams']: fam[f_].append(o)
for f_, os in sorted(fam.items(), key=lambda kv: (-len(set(x['task'] for x in kv[1])), -len(kv[1]))):
    gaps = C(x['gap'] for x in os).most_common()
    rems = C(x['remedy'] for x in os).most_common()
    p(f"{f_}\ttasks={len(set(x['task'] for x in os))}\trows={len(os)}\tyes={sum(x['yes']=='yes' for x in os)}\tgaps={gaps}\tremedy={rems}\n  " + ', '.join(ref(x) for x in os))
p('## gap list')
for g in gap_order:
    p(f"{g}: " + ', '.join(ref(o) for o in out if o['gap'] == g))
p('## remedy list')
for k in R.values():
    p(f"{k}: " + ', '.join(ref(o) for o in out if o['remedy'] == k))
p('## origin list')
for k in O.values():
    if k != 'diff-under-review':
        p(f"{k}: " + ', '.join(ref(o) for o in out if o['origin'] == k))
p('## stage list')
for s in stage_order:
    p(f"{s}: " + ', '.join(ref(o) for o in out if o['stage'] == s))
open(OUT_TABLES, 'w', encoding='utf-8').write('\n'.join(L) + '\n')
print('ok', len(out))
