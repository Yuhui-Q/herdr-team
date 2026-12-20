---
name: herdr-team
description: >-
  Orchestrate the Gemini + Codex multi-agent engineering workflow inside Herdr:
  Gemini (current agent) handles planning, design, orchestration, and final user
  reporting; backend code runs on Codex gpt-6.2-sol (medium initial, high on
  fix rounds) and frontend code runs on Antigravity Gemini 4 Neon (medium
  initial, high on fix rounds) — occupying two side-by-side top-right panes when
  running in parallel; Codex gpt-6.3-astra (high, read-only bottom-right pane)
  and an independent read-only Gemini 4 Neon (high) subagent perform dual-blind
  cross-review with up to 3 automatic fix-and-recheck rounds, then auto-close
  temporary panes before user sign-off. Use when running inside Herdr
  (HERDR_ENV=1) and the user asks to delegate coding to Codex, run the
  Gemini+Codex workflow, or use the Herdr team flow.
---

# Herdr Team Workflow (Gemini Commander + BE Codex / FE Gemini + Dual-Blind Cross-Review)

This skill defines the standard multi-agent engineering SOP inside Herdr.

## Roles & Models

- **Commander & Aggregator (Current Agent)**: Gemini 4 Neon (High) in `agy`
  - Owns requirements analysis, architecture/design, backend/frontend task
    routing & contract boundaries, dispatching, reconciling cross-review reports
    against original intent, and delivering the final report to the user.
  - **Do not directly edit business/application source code** unless the user
    explicitly asks to bypass this workflow.
- **Backend Executor (Codex)**:
  - **Initial (`sol-med-<run_id>`)**: Codex profile `sol-exec-med`
    (`gpt-6.2-sol`, `model_reasoning_effort = "medium"`,
    `sandbox_mode = "workspace-write"`, `approval_policy = "on-request"`,
    `approvals_reviewer = "auto_review"`) in a temporary top-right Herdr pane
    for Phase 2 backend implementation (APIs, services, DB/migrations, CLI,
    backend tests, infra/scripts).
  - **Fix Rounds (`sol-<run_id>`)**: Codex profile `sol-exec` (`gpt-6.2-sol`,
    `model_reasoning_effort = "high"`, same sandbox/approval settings),
    replacing the `sol-med-<run_id>` pane in-place on demand if Phase 3 requires
    backend fixes (up to 3 rounds).
- **Frontend Executor (`agy` / Gemini)**:
  - **Initial (`fe-med-<run_id>`)**: Antigravity CLI (`--kind agy -- --model
    gemini-4-neon-medium --mode auto`) in a temporary top-right Herdr pane for
    Phase 2 frontend implementation (UI components, pages, styling, state,
    client integration, frontend/E2E tests).
  - **Fix Rounds (`fe-<run_id>`)**: Antigravity CLI (`--kind agy -- --model
    gemini-4-neon-high --mode auto`), replacing the `fe-med-<run_id>` pane
    in-place on demand if Phase 3 requires frontend fixes (up to 3 rounds).
- **Independent Reviewer A (`astra-<run_id>`)**: Codex profile `astra-review`
  (`gpt-6.3-astra`, `model_reasoning_effort = "high"`,
  `sandbox_mode = "read-only"`, `approval_policy = "never"`) in a temporary
  bottom-right Herdr pane.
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
     `[a-z][a-z0-9_-]{0,31}`: `sol-med-<run_id>`, `sol-<run_id>`,
     `fe-med-<run_id>`, `fe-<run_id>`, and `astra-<run_id>`.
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

## Phase 1: Planning, Routing & Design (Commander Gemini)

1. Inspect the relevant codebase files and clarify requirements.
2. **Classify execution track(s)**:
   - **Backend-only** → `sol-med-<run_id>` (Codex) only.
   - **Frontend-only** → `fe-med-<run_id>` (`agy` Gemini Neon Medium) only.
   - **Full-Stack (Backend + Frontend)** → run **both** in parallel in two
     side-by-side top-right panes.
     - Define **strict disjoint file-ownership boundaries** (e.g., Backend owns
       `backend/**`, migrations, backend tests; Frontend owns `frontend/**`, UI
       assets, frontend tests) and freeze the **shared API / type contract** in
       the spec before dispatching so the two parallel executors never edit the
       same file.
     - If a shared contract/schema file must change before both tracks proceed,
       assign it to one owner first or sequence that brief dependency before
       parallelizing.
3. Produce a clear implementation plan and concrete acceptance criteria.
4. **Apply the Task-Sizing & Alignment Gate**:
   - **Small / Medium task with clear requirements** (clear scope, low risk,
     typically ≤ 3–5 files, no major architecture change, DB schema change,
     public API break, or core dependency upgrade): share a brief plan summary
     (including which track(s) will execute) and proceed directly to Phase 2.
   - **Large / High-Risk task, or any task with material requirement ambiguity**
     (new feature module, cross-module refactor, DB schema/API changes, multiple
     competing design trade-offs, or underspecified behavior): present a
     structured **Alignment & Plan Confirmation** and **wait for user approval**
     before dispatching executors:
     1. **Goal & Problem Restatement**: Restate in your own words what you
        believe the user's goal is and what underlying problem they are trying
        to solve (do not simply parrot the prompt).
     2. **Scope & Track Boundaries**: Explicitly state what is **in scope**,
        what is **out of scope**, and (for full-stack tasks) the exact
        backend/frontend file ownership and API contract.
     3. **Design & Key Trade-offs**: Core approach, key affected modules /
        files / schemas / APIs, and alternatives or trade-offs where applicable.
     4. **Acceptance Criteria & Verification**: Concrete behaviors and tests
        that define "done".
     5. **Open Questions & Sign-off**: Highlight any remaining decisions (with
        recommended defaults) and wait for the user's confirmation.
5. For non-trivial tasks, write the specification, track file boundaries, API
   contract, and acceptance criteria to a run-scoped temporary file outside Git
   tracking (`/tmp/herdr-task-<slug>-<run_id>.md`, recorded in
   `created_tmp_files`) so the repository stays clean, and pass that file path
   to all executors and reviewers.
6. **Capture Git baseline before Phase 2**: record `base_commit`
   (`git rev-parse HEAD`) and any pre-existing uncommitted/untracked files
   (`git status --short`) so Phase 3 can isolate this task's cumulative changes
   from unrelated pre-existing edits.

## Phase 2: Initial Implementation (Medium Tier)

### Pane Layout & Startup

Record every newly created pane ID in `created_panes` (always use `--no-focus`).

- **Single-track (Backend-only OR Frontend-only)**:
  ```bash
  herdr pane split --current --direction right --cwd "$PWD" --no-focus
  # -> <be-med-pane-id> (backend-only) or <fe-med-pane-id> (frontend-only)
  ```
- **Full-Stack (Backend + Frontend in parallel — both side-by-side in top-right)**:
  Split in this exact order so both executors occupy the top-right above a
  full-width bottom-right slot reserved for `astra-<run_id>` in Phase 3:
  ```bash
  # 1) Right half -> <be-med-pane-id>
  herdr pane split --current --direction right --cwd "$PWD" --no-focus
  # 2) Reserve bottom-right -> <astra-pane-id> (used in Phase 3)
  herdr pane split --pane <be-med-pane-id> --direction down --cwd "$PWD" --no-focus
  # 3) Split top-right horizontally -> <fe-med-pane-id> beside <be-med-pane-id>
  herdr pane split --pane <be-med-pane-id> --direction right --cwd "$PWD" --no-focus
  ```
  Resulting topology:
  ```text
  ┌───────────────┬──────────────────┬──────────────────┐
  │               │  sol-med-<id>    │  fe-med-<id>     │
  │   Commander   │  (6.2-sol Med)   │  (Neon Medium)   │
  │   (Gemini H)  ├──────────────────┴──────────────────┤
  │               │    <astra-pane-id> (Phase 3)        │
  └───────────────┴─────────────────────────────────────┘
  ```

### Starting & Dispatching Executors

1. **Backend Executor (`sol-med-<run_id>`, Codex `gpt-6.2-sol` Medium)**:
   ```bash
   herdr agent start sol-med-<run_id> --kind codex --pane <be-med-pane-id> -- -p sol-exec-med
   ```
   Dispatch with the `stop-that-shit` (STS) contract on the **first non-empty
   line** (not wrapped in quotes/code blocks; use single quotes or escape
   `\$stop-that-shit` so the shell does not expand `$stop`):
   ```bash
   herdr agent prompt sol-med-<run_id> '$stop-that-shit change -- <backend scope, spec file path, file ownership boundary, expected tests, and concise completion report instructions>' --wait --timeout 300000
   ```
   - **STS flags**: If the approved plan explicitly requires adding a new
     dependency or legitimate hashing (e.g., auth/token/password digest or
     required checksum), include `deps=allow` and/or `hash=allow` before `--`.
     Avoid prematurely locking `files=` before the full caller/test impact is
     verified. If STS blocks an action legitimately required by the spec,
     re-dispatch with the minimal needed allow flag.

2. **Frontend Executor (`fe-med-<run_id>`, `agy` Gemini 4 Neon Medium)**:
   ```bash
   herdr agent start fe-med-<run_id> --kind agy --pane <fe-med-pane-id> -- --model gemini-4-neon-medium --mode auto
   ```
   Dispatch with explicit role/boundary instructions (tell it directly to
   implement the assigned frontend files and **not** to invoke `/herdr-team` or
   spawn Herdr panes):
   ```bash
   herdr agent prompt fe-med-<run_id> "<frontend scope, spec file path, file ownership boundary, expected typecheck/tests, do NOT invoke herdr-team or spawn panes, and concise completion report instructions>" --wait --timeout 300000
   ```

3. **Parallel execution**: For full-stack tasks, launch both `herdr agent prompt ... --wait` calls **in parallel** so backend and frontend implement simultaneously, then wait for both to settle.
4. **API contract discipline (no unilateral drift)**:
   - Instruct both executors explicitly **never to unilaterally alter the frozen
     API/type contract** in `/tmp/herdr-task-<slug>-<run_id>.md` (endpoints,
     field names, types, nullability, status/error codes).
   - If either track discovers a contract gap or impossibility during
     implementation, it must report the exact issue back to Commander instead of
     silently diverging. Commander arbitrates (consulting the user if public API
     or business semantics change), updates `/tmp/herdr-task-<slug>-<run_id>.md`,
     and dispatches the aligned adjustment to the affected track(s) before
     Phase 3.
5. **If any executor returns `blocked`**:
   - Inspect the pane with
     `herdr agent read <agent-name> --source recent-unwrapped --lines 80`.
   - Do **not** approve security/sandbox prompts on the user's behalf. Briefly
     tell the user which executor is blocked and what it is asking to approve so
     they can jump over with `Cmd+b` then `o`, then resume waiting after they
     approve.
6. Once active executor(s) settle (`idle`/`done`), inspect each summary via
   `herdr agent read <agent-name> --source recent-unwrapped --lines 120`.

## Phase 3: Dual-Blind Cross-Review & Auto-Fix Loop (Max 3 Rounds, High Tier)

Before each review round (round 0 and fix rounds 1–3), refresh the **cumulative
full diff** relative to `base_commit` into
`/tmp/herdr-diff-<slug>-<run_id>.patch` (recorded in `created_tmp_files`):
- Always capture the **cumulative** changes since Phase 1 (`git diff <base_commit>`),
  **not** an incremental diff of only the last fix round, so reviewers can catch
  regressions against earlier fixes.
- Explicitly include `git status --short`, the task's touched file list
  (distinguished from any pre-existing dirty files captured in Phase 1), and
  **all newly created untracked files** (which `git diff` omits by default),
  along with the latest test output from all executed tracks.

Run **two independent, fresh-context reviewers in parallel** after execution:

1. **Launch Independent Reviewer A (`astra-<run_id>`, Codex pane)**:
   - On round 0:
     - If `<astra-pane-id>` was **already reserved** during a full-stack Phase 2,
       start `astra-<run_id>` directly inside `<astra-pane-id>`.
     - Otherwise (single-track), split a temporary pane below the active
       executor pane (`--direction down --no-focus`), record `<astra-pane-id>`
       in `created_panes`, and start `astra-<run_id>`:
       ```bash
       herdr pane split --pane <active-exec-pane-id> --direction down --cwd "$PWD" --no-focus
       herdr agent start astra-<run_id> --kind codex --pane <astra-pane-id> -- -p astra-review
       ```
   - Send the review prompt with the STS read-only contract on the **first
     non-empty line** (`'$stop-that-shit review -- ...'`, avoiding shell
     expansion of `$stop`) along with `/tmp/herdr-task-<slug>-<run_id>.md`, the
     cumulative diff path `/tmp/herdr-diff-<slug>-<run_id>.patch`, and the list
     of changed/new files. Explicitly require `astra-<run_id>` to read the spec,
     the cumulative diff and new untracked files, **and the full surrounding
     context of modified files plus their direct callers, callees, types,
     frontend/backend contract boundaries, and related tests** (staying focused
     on the change's impact radius rather than auditing unrelated legacy code).
     Return structured findings tagged with track (`backend` / `frontend`):
     - **P0 / P1 (Blocking)**: correctness bugs, security/data issues, missing
       requirements, API contract mismatches, broken edge cases, inadequate or
       failing tests.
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
       inspect both the cumulative diff and full source/caller/callee/contract
       context, returning an unbiased review strictly grouped into **P0 / P1
       (Blocking)** and **P2 (Non-blocking)** with file/line references and
       `backend` / `frontend` track labels.
   - Note: `research` runs read-only without shell commands, so every needed
     diff, untracked new-file content/path, and test summary must be provided
     explicitly.
3. **Reconcile & Fix-and-Recheck Loop (Maximum 3 Fix Rounds)**:
   - Wait for both `astra-<run_id>` and `neon-review` to return.
   - As Commander, cross-check both reports against the original design intent:
     filter out false positives caused by deliberate design choices (while
     noting if comments/docs should be clarified), and split all valid **P0 / P1**
     blocking findings by track (`backend` vs `frontend`).
   - Track `fix_round` (starting at `0`, max `3`):
     - If any valid **P0 / P1** blocking issues exist and `fix_round < 3`:
       - **Upgrade ONLY the track(s) that have valid P0 / P1 issues to High on
         their first fix round (in-place replacement)**:
         - **Backend fix upgrade** (first time backend needs a fix):
           ```bash
           herdr pane split --pane <be-med-pane-id> --direction right --cwd "$PWD" --no-focus
           herdr pane close <be-med-pane-id>
           herdr agent start sol-<run_id> --kind codex --pane <be-high-pane-id> -- -p sol-exec
           ```
           Update `created_panes` (`<be-med-pane-id>` → `<be-high-pane-id>`).
           Reuse `sol-<run_id>` (`high`) on subsequent backend fix rounds.
         - **Frontend fix upgrade** (first time frontend needs a fix):
           ```bash
           herdr pane split --pane <fe-med-pane-id> --direction right --cwd "$PWD" --no-focus
           herdr pane close <fe-med-pane-id>
           herdr agent start fe-<run_id> --kind agy --pane <fe-high-pane-id> -- --model gemini-4-neon-high --mode auto
           ```
           Update `created_panes` (`<fe-med-pane-id>` → `<fe-high-pane-id>`).
           Reuse `fe-<run_id>` (`high`) on subsequent frontend fix rounds.
       - Dispatch deduplicated fix lists to the affected track(s) — in parallel
         if both backend and frontend have P0/P1 issues (preserving disjoint
         file ownership):
         - Backend (`sol-<run_id>`): first non-empty line literal
           `'$stop-that-shit change [deps=allow] [hash=allow] -- ...'` (no shell
           expansion of `$stop`, allow flags only when required).
         - Frontend (`fe-<run_id>`): explicit frontend fix list, spec path, diff
           context, and instruction not to invoke `/herdr-team` or spawn panes.
         - Apply the same `blocked` handling rule as Phase 2.
       - Increment `fix_round`, verify tests pass across affected tracks,
         refresh the **cumulative full diff** (including untracked files), and
         re-run both reviewers (`astra-<run_id>` + fresh `neon-review`) to
         verify fixes and check for regressions.
     - Exit the loop once:
       - Both reviewers confirm **zero valid P0 / P1 blocking issues**, OR
       - `fix_round == 3` is reached (escalate remaining unresolved items or
         disagreements to the user).

## Phase 4: Cleanup & Final Report

1. **Auto-close temporary panes & clean up this run's temp files**:
   - After all review outputs have been collected and the loop has exited, close
     **only** the temporary panes still open in `created_panes`
     (`<astra-pane-id>`, active `<be-pane-id>` if any, active `<fe-pane-id>` if
     any):
     ```bash
     herdr pane close <pane-id>   # repeat for every remaining ID in created_panes
     ```
   - Remove **only** this run's temporary files recorded in `created_tmp_files`
     (never wildcard-delete `/tmp/herdr-*`).
   - Never close the calling pane or any pane not created by this workflow.
2. **Deliver a concise final report to the user**:
   - **改动摘要与验证**：按后端（Codex）/ 前端（Gemini Neon）分列修改的文件、核心变更点、测试与类型检查结果。
   - **执行与返工轮次**：例如「一次通过（全 Medium）」或「经过 2 轮交叉审核与 High 档修复（仅后端升级 High / 前后端均升级 High）」。
   - **双盲交叉审核结论**：
     - `GPT-6.3-Astra (High)` 独立审核意见
     - `Gemini 4 Neon (High)` 独立审核意见
     - **共识项、分歧项与主指挥裁决**（若有分歧、值得关注的 P2 建议，或满 3 轮仍未解决的问题，明确列出各方依据请用户拍板）
   - **待你审核确认**：等待用户最终拍板（确认后再决定是否 commit 或继续调整）。
