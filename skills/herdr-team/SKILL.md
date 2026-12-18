---
name: herdr-team
description: >-
  Orchestrate the Gemini + Codex multi-agent engineering workflow inside Herdr:
  Gemini (current agent) handles planning, design, orchestration, and final user
  reporting; Codex gpt-6.2-sol (medium) executes initial implementation in a
  temporary sibling pane; Codex gpt-6.3-astra (high, read-only pane) and an
  independent read-only Gemini 4 Neon (high) subagent perform dual-blind
  cross-review with up to 3 automatic fix-and-recheck rounds using Codex
  gpt-6.2-sol (high), then auto-close temporary panes before user sign-off.
  Use when running inside Herdr (HERDR_ENV=1) and the user asks to delegate
  coding to Codex, run the Gemini+Codex workflow, or use the Herdr team flow.
---

# Herdr Team Workflow (Gemini Commander + Codex Sol Exec + Dual-Blind Cross-Review)

This skill defines the standard multi-agent engineering SOP inside Herdr.

## Roles & Models

- **Commander & Aggregator (Current Agent)**: Gemini 4 Neon (High) in `agy`
  - Owns requirements analysis, architecture/design, task breakdown, dispatching,
    reconciling cross-review reports against original intent, and delivering the
    final report to the user.
  - **Do not directly edit business/application source code** unless the user
    explicitly asks to bypass this workflow.
- **Initial Executor (`sol-exec-med`)**: Codex profile `sol-exec-med`
  (`gpt-6.2-sol`, `model_reasoning_effort = "medium"`,
  `sandbox_mode = "workspace-write"`, `approval_policy = "on-request"`,
  `approvals_reviewer = "auto_review"`) in a temporary Herdr pane for Phase 2
  initial implementation.
- **Fix-Round Executor (`sol-exec`)**: Codex profile `sol-exec` (`gpt-6.2-sol`,
  `model_reasoning_effort = "high"`, `sandbox_mode = "workspace-write"`,
  `approval_policy = "on-request"`, `approvals_reviewer = "auto_review"`) in a
  temporary Herdr pane, launched on demand if Phase 3 requires fix rounds (up to
  3 rounds).
- **Independent Reviewer A (`astra-review`)**: Codex profile `astra-review`
  (`gpt-6.3-astra`, `model_reasoning_effort = "high"`,
  `sandbox_mode = "read-only"`, `approval_policy = "never"`) in a temporary
  Herdr pane.
- **Independent Reviewer B (`neon-review`)**: Fresh read-only Antigravity
  subagent (`invoke_subagent` with `TypeName: "research"`, `Model: "inherit"`,
  inheriting Gemini 4 Neon High) running in the background with no extra Herdr
  pane.

## Prerequisites & Pre-Flight

1. Verify you are inside a Herdr-managed pane:
   ```bash
   test "${HERDR_ENV:-}" = 1
   ```
   If not inside Herdr, inform the user and stop.
2. Follow the bundled `herdr` skill
   (`~/.gemini/config/skills/herdr/SKILL.md`) for exact `herdr`
   CLI flags, JSON ID parsing, `--no-focus`, and blocked-state handling.
3. **Per-run isolation (safe for parallel tabs)**:
   - Pick a short lowercase alphanumeric `run_id` (e.g., sanitized tab suffix or
     timestamp like `t2` / `0801`) and use unique live agent names matching
     `[a-z][a-z0-9_-]{0,31}`: `sol-med-<run_id>`, `sol-<run_id>`, and
     `astra-<run_id>`.
   - Scope all temporary files to this run:
     `/tmp/herdr-task-<slug>-<run_id>.md` and
     `/tmp/herdr-diff-<slug>-<run_id>.patch`.
   - Track `created_panes` and `created_tmp_files` so Phase 4 cleans up **only**
     panes and temporary files created by this run (never wildcard-delete
     `/tmp/herdr-*` and never touch panes in other tabs/workspaces).
4. **Safe stale-pane check (current tab only)**:
   - Before creating new panes, inspect panes/agents in the **current tab
     (`$HERDR_TAB_ID`) only**. If orphaned non-`working` workflow panes remain
     from a previously interrupted run in this same tab, notify the user and ask
     before closing them. Never auto-kill pre-existing panes or panes in other
     tabs.

## Phase 1: Planning & Design (Commander Gemini)

1. Inspect the relevant codebase files and clarify requirements.
2. Produce a clear implementation plan and concrete acceptance criteria.
3. **Apply the Task-Sizing & Alignment Gate**:
   - **Small / Medium task with clear requirements** (clear scope, low risk,
     typically ≤ 3–5 files, no major architecture change, DB schema change,
     public API break, or core dependency upgrade): share a brief plan summary
     and proceed directly to Phase 2.
   - **Large / High-Risk task, or any task with material requirement ambiguity**
     (new feature module, cross-module refactor, DB schema/API changes, multiple
     competing design trade-offs, or underspecified behavior): present a
     structured **Alignment & Plan Confirmation** and **wait for user approval**
     before dispatching `sol-exec-med`:
     1. **Goal & Problem Restatement**: Restate in your own words what you
        believe the user's goal is and what underlying problem they are trying
        to solve (do not simply parrot the prompt).
     2. **Scope Boundaries**: Explicitly state what is **in scope** and what is
        **out of scope**.
     3. **Design & Key Trade-offs**: Core approach, key affected modules /
        files / schemas / APIs, and alternatives or trade-offs where applicable.
     4. **Acceptance Criteria & Verification**: Concrete behaviors and tests
        that define "done".
     5. **Open Questions & Sign-off**: Highlight any remaining decisions (with
        recommended defaults) and wait for the user's confirmation.
4. For non-trivial tasks, write the specification and acceptance criteria to a
   run-scoped temporary file outside Git tracking
   (`/tmp/herdr-task-<slug>-<run_id>.md`, recorded in `created_tmp_files`) so
   the repository stays clean, and pass that file path to both executor and
   reviewers.
5. **Capture Git baseline before Phase 2**: record `base_commit`
   (`git rev-parse HEAD`) and any pre-existing uncommitted/untracked files
   (`git status --short`) so Phase 3 can isolate this task's cumulative changes
   from unrelated pre-existing edits.

## Phase 2: Initial Implementation (`sol-exec-med`, Medium)

1. Split a temporary sibling pane on the right without stealing focus, record
   `<sol-med-pane-id>` in `created_panes`, and start `sol-med-<run_id>`:
   ```bash
   herdr pane split --current --direction right --cwd "$PWD" --no-focus
   herdr agent start sol-med-<run_id> --kind codex --pane <sol-med-pane-id> -- -p sol-exec-med
   ```
2. Dispatch the task with the `stop-that-shit` (STS) contract on the **first
   non-empty line** (not wrapped in quotes/code blocks) so Codex's STS Guard
   enters `ARMED` mode, and wait for completion (use single quotes or escape
   `\$stop-that-shit` so the shell does not expand `$stop`):
   ```bash
   herdr agent prompt sol-med-<run_id> '$stop-that-shit change -- <task prompt or spec file path, expected tests, and concise completion report instructions>' --wait --timeout 300000
   ```
   - **STS flags**: If the approved plan explicitly requires adding a new
     dependency or legitimate hashing (e.g., auth/token/password digest or
     required checksum), include `deps=allow` and/or `hash=allow` before `--`
     (for example, `$stop-that-shit change deps=allow hash=allow -- ...`). Avoid
     prematurely locking `files=` before the full caller/test impact is verified.
   - If STS blocks an action that is legitimately required by the approved spec,
     re-dispatch with the minimal needed allow flag.
3. **If `sol-med-<run_id>` returns `blocked`**:
   - Inspect the pane with
     `herdr agent read sol-med-<run_id> --source recent-unwrapped --lines 80`.
   - Do **not** approve security/sandbox prompts on the user's behalf. Briefly
     tell the user what `sol-med-<run_id>` is asking to approve so they can jump
     over with `Cmd+b` then `o`, then resume waiting after they approve.
4. Once `sol-med-<run_id>` settles (`idle`/`done`), inspect its summary via
   `herdr agent read sol-med-<run_id> --source recent-unwrapped --lines 120`.

## Phase 3: Dual-Blind Cross-Review & Auto-Fix Loop (Max 3 Rounds, High)

Before each review round (round 0 and fix rounds 1–3), refresh the **cumulative
full diff** relative to `base_commit` into
`/tmp/herdr-diff-<slug>-<run_id>.patch` (recorded in `created_tmp_files`):
- Always capture the **cumulative** changes since Phase 1 (`git diff <base_commit>`),
  **not** an incremental diff of only the last fix round, so reviewers can catch
  regressions against earlier fixes.
- Explicitly include `git status --short`, the task's touched file list
  (distinguished from any pre-existing dirty files captured in Phase 1), and
  **all newly created untracked files** (which `git diff` omits by default),
  along with the latest test output.

Run **two independent, fresh-context reviewers in parallel** after execution:

1. **Launch Independent Reviewer A (`astra-<run_id>`, Codex pane)**:
   - On round 0, split a temporary pane below `<sol-med-pane-id>` (`--no-focus`),
     record `<astra-pane-id>` in `created_panes`, and start `astra-<run_id>`:
     ```bash
     herdr pane split --pane <sol-med-pane-id> --direction down --cwd "$PWD" --no-focus
     herdr agent start astra-<run_id> --kind codex --pane <astra-pane-id> -- -p astra-review
     ```
   - Send the review prompt with the STS read-only contract on the **first
     non-empty line** (`$stop-that-shit review -- ...`) along with
     `/tmp/herdr-task-<slug>-<run_id>.md`, the cumulative diff path
     `/tmp/herdr-diff-<slug>-<run_id>.patch`, and the list of changed/new files.
     Explicitly require `astra-<run_id>` to read the spec, the cumulative diff
     and new untracked files, **and the full surrounding context of modified
     files plus their direct callers, callees, types, and related tests**
     (staying focused on the change's impact radius rather than auditing
     unrelated legacy code). Return structured findings:
     - **P0 / P1 (Blocking)**: correctness bugs, security/data issues, missing
       requirements, broken edge cases, inadequate or failing tests.
     - **P2 (Non-blocking)**: optional improvements or minor style suggestions.
   - On follow-up fix rounds (`fix_round >= 1`), pass both the refreshed
     cumulative diff and a brief list of fixes applied in this round so it
     verifies the fixes and checks for regressions without re-flagging already
     dismissed design choices.
2. **Launch Independent Reviewer B (`neon-review`, Read-Only Subagent)**:
   - In parallel with `astra-<run_id>`, invoke a fresh read-only subagent via
     `invoke_subagent`:
     - `TypeName`: `"research"`
     - `Role`: `"Independent Code Reviewer"`
     - `Model`: `"inherit"` (Gemini 4 Neon High)
     - `Prompt`: Provide `/tmp/herdr-task-<slug>-<run_id>.md`, the refreshed
       cumulative diff `/tmp/herdr-diff-<slug>-<run_id>.patch`, the full list of
       changed and newly created files, and the latest test output. Ask it to
       inspect both the cumulative diff and full source/caller/callee context,
       returning an unbiased review strictly grouped into **P0 / P1 (Blocking)**
       and **P2 (Non-blocking)** with file/line references.
   - Note: `research` runs read-only without shell commands, so every needed
     diff, untracked new-file content/path, and test summary must be provided
     explicitly.
3. **Reconcile & Fix-and-Recheck Loop (Maximum 3 Fix Rounds)**:
   - Wait for both `astra-<run_id>` and `neon-review` to return.
   - As Commander, cross-check both reports against the original design intent:
     filter out false positives caused by deliberate design choices (while
     noting if comments/docs should be clarified), and collect all valid
     **P0 / P1** blocking findings.
   - Track `fix_round` (starting at `0`, max `3`):
     - If any valid **P0 / P1** blocking issues exist and `fix_round < 3`:
       - **Upgrade executor to `sol-<run_id>` (`high`) on the first fix round
         (`fix_round == 0`)**: split a replacement pane from
         `<sol-med-pane-id>` (`--no-focus`), close `<sol-med-pane-id>` (updating
         `created_panes` to track `<sol-high-pane-id>` instead), and start
         `sol-<run_id>` (`high`):
         ```bash
         herdr pane split --pane <sol-med-pane-id> --direction right --cwd "$PWD" --no-focus
         herdr pane close <sol-med-pane-id>
         herdr agent start sol-<run_id> --kind codex --pane <sol-high-pane-id> -- -p sol-exec
         ```
         On subsequent fix rounds (`fix_round == 1, 2`), reuse the running
         `sol-<run_id>` (`high`) pane.
       - Synthesize a clear, deduplicated fix list (including the original spec
         file path and changed files/diff context on the first fix round) and
         send it to `sol-<run_id>` via
         `herdr agent prompt sol-<run_id> '$stop-that-shit change [deps=allow] [hash=allow] -- ...' --wait`
         (keep the literal `$stop-that-shit` directive on the first non-empty
         line without shell variable expansion, include allow flags only when
         required by the approved fix, and apply the same `blocked` handling
         rule as Phase 2).
       - Increment `fix_round`, verify tests pass, refresh the **cumulative full
         diff** (including untracked files), and re-run both reviewers
         (`astra-<run_id>` + fresh `neon-review`) to verify fixes and check for
         regressions.
     - Exit the loop once:
       - Both reviewers confirm **zero valid P0 / P1 blocking issues**, OR
       - `fix_round == 3` is reached (escalate remaining unresolved items or
         disagreements to the user).

## Phase 4: Cleanup & Final Report

1. **Auto-close temporary panes & clean up this run's temp files**:
   - After all review outputs have been collected and the loop has exited, close
     **only** the temporary panes still open in `created_panes`
     (`<astra-pane-id>` and the active executor pane `<sol-med-pane-id>` or
     `<sol-high-pane-id>`):
     ```bash
     herdr pane close <astra-pane-id>
     herdr pane close <active-sol-pane-id>
     ```
   - Remove **only** this run's temporary files recorded in `created_tmp_files`
     (never wildcard-delete `/tmp/herdr-*`).
   - Never close the calling pane or any pane not created by this workflow.
2. **Deliver a concise final report to the user**:
   - **改动摘要与验证**：修改了哪些文件、核心变更点、测试运行结果。
   - **执行与返工轮次**：例如「一次通过」或「经过 2 轮交叉审核与修复」。
   - **双盲交叉审核结论**：
     - `GPT-6.3-Astra (High)` 独立审核意见
     - `Gemini 4 Neon (High)` 独立审核意见
     - **共识项、分歧项与主指挥裁决**（若有分歧、值得关注的 P2 建议，或满 3 轮仍未解决的问题，明确列出各方依据请用户拍板）
   - **待你审核确认**：等待用户最终拍板（确认后再决定是否 commit 或继续调整）。
