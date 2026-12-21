---
name: herdr-team
description: >-
  Orchestrate the Gemini + Codex multi-agent engineering workflow inside Herdr:
  Gemini (current agent) handles planning, alignment, routing, orchestration,
  and final reporting; backend runs on Codex gpt-6.3-astra (medium for routine
  tasks, high for high-risk initial runs and fix rounds) and frontend runs on
  Antigravity Gemini 4 Neon (medium/high mirrored) — occupying two side-by-side
  top-right panes when running in parallel; followed by a mandatory combined
  integration gate, dual independent cross-review (Codex gpt-6.3-astra High +
  Gemini 4 Neon High) with PASS/FAIL/INCOMPLETE verdicts and up to 3 automatic
  fix-and-recheck rounds, then safe cleanup before user sign-off. Use when
  running inside Herdr (HERDR_ENV=1) and the user asks to delegate coding to
  Codex, run the Gemini+Codex workflow, or use the Herdr team flow.
---

# Herdr Team Workflow vNext (Gemini Commander + BE Astra / FE Neon + Integration Gate + Dual Cross-Review)

This skill defines the standard multi-agent engineering SOP inside Herdr.

## Roles & Models

- **Commander & Aggregator (Current Agent)**: Gemini 4 Neon (High) in `agy`
  - Owns requirements analysis, risk-based tier selection, backend/frontend
    routing & contract boundaries, dispatching, combined-state verification
    coordination, reconciling cross-review reports against original user intent,
    and delivering the final report.
  - **Do not directly edit business/application source code** unless the user
    explicitly asks to bypass this workflow.
- **Backend Executor (Codex `gpt-6.3-astra`)**:
  - **Medium (`be-med-<run_id>`)**: Codex (`-p sol-exec-med -m gpt-6.3-astra`,
    `model_reasoning_effort = "medium"`, `sandbox_mode = "workspace-write"`,
    `approval_policy = "on-request"`, `approvals_reviewer = "auto_review"`) in a
    temporary top-right Herdr pane for routine/low-risk Phase 2 backend
    implementation (APIs, services, DB/migrations, CLI, backend tests, scripts).
  - **High (`be-<run_id>`)**: Codex (`-p sol-exec -m gpt-6.3-astra`,
    `model_reasoning_effort = "high"`, same sandbox/approval settings) — used
    directly on high-risk Phase 2 tasks, or replacing `be-med-<run_id>` in-place
    on demand for Phase 3 backend fixes (up to 3 rounds).
- **Frontend Executor (`agy` / Gemini 4 Neon)**:
  - **Medium (`fe-med-<run_id>`)**: Antigravity CLI (`--kind agy -- --model
    gemini-4-neon-medium --mode auto`) in a temporary top-right Herdr pane for
    routine/low-risk Phase 2 frontend implementation (UI components, pages,
    styling, state, client integration, frontend/E2E tests).
  - **High (`fe-<run_id>`)**: Antigravity CLI (`--kind agy -- --model
    gemini-4-neon-high --mode auto`) — used directly on high-risk Phase 2 tasks,
    or replacing `fe-med-<run_id>` in-place on demand for Phase 3 frontend fixes
    (up to 3 rounds).
- **Independent Reviewer A (`astra-<run_id>`)**: Codex profile `astra-review`
  (`gpt-6.3-astra`, `model_reasoning_effort = "high"`,
  `sandbox_mode = "read-only"`, `approval_policy = "never"`) in a temporary
  bottom-right Herdr pane. Continuity-focused reviewer across rounds.
- **Independent Reviewer B (`neon-review`)**: Fresh read-only Antigravity
  subagent (`invoke_subagent` with `TypeName: "research"`, `Model: "inherit"`,
  inheriting Gemini 4 Neon High) running in the background with no extra Herdr
  pane. Fresh-context adversarial reviewer each round.

## Prerequisites & Pre-Flight

1. Verify you are inside a Herdr-managed pane:
   ```bash
   test "${HERDR_ENV:-}" = 1
   ```
   If not inside Herdr, inform the user and stop.
2. Follow the bundled `herdr` skill
   (`~/.gemini/config/skills/herdr/SKILL.md`) for exact `herdr`
   CLI flags, JSON ID parsing, `--no-focus`, and lifecycle-state handling.
3. **Per-run isolation & checkout scope**:
   - Pick a short lowercase alphanumeric `run_id` (e.g., sanitized tab suffix or
     timestamp like `t2` / `0801`) and use unique live agent names matching
     `[a-z][a-z0-9_-]{0,31}`: `be-med-<run_id>`, `be-<run_id>`,
     `fe-med-<run_id>`, `fe-<run_id>`, and `astra-<run_id>`.
   - Scope all temporary files to this run:
     `/tmp/herdr-task-<slug>-<run_id>.md` (always created — holds lightweight
     YAML run-state header + spec/contract) and
     `/tmp/herdr-diff-<slug>-<run_id>.patch`.
   - **Single write workflow per checkout**: `run_id` isolates panes and `/tmp`
     files, NOT the shared Git working tree. Default to **one write workflow per
     Git checkout**; when running independent tasks in parallel tabs or testing
     competing approaches on the same module, use `herdr worktree` / `git
     worktree`.
   - Track `created_panes` and `created_tmp_files` in the run-state header so
     cleanup touches **only** resources created by this run (never
     wildcard-delete `/tmp/herdr-*` and never touch panes in other tabs).
4. **Safe stale-pane check (current tab only)**:
   - Before creating new panes, inspect panes/agents in the **current tab
     (`$HERDR_TAB_ID`) only**. If orphaned non-`working` workflow panes remain
     from a previously interrupted run in this same tab, notify the user and ask
     before closing them. Never auto-kill pre-existing panes or panes in other
     tabs.

## Phase 1: Planning, Routing & Baseline (Commander Gemini)

1. Inspect the relevant codebase files and clarify requirements.
2. **Classify execution track(s), initial effort tier, and shared resources**:
   - **Track routing**:
     - **Backend-only** → Backend executor only.
     - **Frontend-only** → Frontend executor only.
     - **Full-Stack (Backend + Frontend)** → run **both** in parallel in two
       side-by-side top-right panes.
   - **Risk-based initial effort tier**:
     - **Medium (`be-med` / `fe-med`)**: routine CRUD, single-page UI/styling,
       well-scoped bug fixes, or extensions following existing patterns.
     - **High directly (`be` / `fe`)**: complex concurrency/state sync, DB
       migrations, auth/permissions, payments/transactions, backwards-compat
       invariants, or cross-module refactors where Medium rework is likely.
   - **Disjoint ownership & shared resources** (mandatory for full-stack):
     - Define strict disjoint source file boundaries (e.g., `backend/**` vs
       `frontend/**`) and freeze the **shared API / type contract** upfront.
     - Assign a single owner or explicit sequential ordering for **shared
       non-source resources**: root dependency lockfiles, codegen outputs
       (OpenAPI/ORM/types), DB migrations & shared test databases, and local dev
       ports. Never let two parallel executors clear or mutate the same test DB
       simultaneously.
3. Produce a clear implementation plan and concrete acceptance criteria.
4. **Apply the Task-Sizing & Alignment Gate**:
   - **Small / Medium task with clear requirements** (clear scope, low risk,
     typically ≤ 3–5 files, no major architecture change, DB schema change,
     public API break, or core dependency upgrade): share a brief plan summary
     (track(s), initial tier, key checks) and proceed directly to Phase 2.
   - **Large / High-Risk task, or any task with material requirement ambiguity**
     (new feature module, cross-module refactor, DB schema/API changes, multiple
     competing design trade-offs, or underspecified behavior): present a
     structured **Alignment & Plan Confirmation** and **wait for user approval**
     before dispatching executors:
     1. **Goal & Problem Restatement**: Restate in your own words what you
        believe the user's goal is and what underlying problem they are trying
        to solve (do not simply parrot the prompt).
     2. **Scope & Track Boundaries**: Explicitly state **in scope**, **out of
        scope**, track routing, initial effort tier(s), shared-resource owners,
        and frozen API contract.
     3. **Design & Key Trade-offs**: Core approach, affected modules / schemas /
        APIs, and alternatives or trade-offs where applicable.
     4. **Acceptance Criteria & Verification**: Concrete behaviors, unit checks,
        and the **Phase 2.5 combined integration check**.
     5. **Open Questions & Sign-off**: Highlight unresolved decisions (with
        recommended defaults) and wait for confirmation.
5. **Capture Git baseline & write run-scoped spec/state file**:
   - Record `base_commit` (`git rev-parse HEAD`) and expand all pre-existing
     dirty/untracked files using `git status --short -uall` (so untracked
     directories are enumerated file-by-file).
   - If a pre-existing dirty file must also be modified by this task, save its
     pre-run diff/snapshot (or explicitly mark it `mixed-attribution` in the
     spec) so user edits are never silently overwritten or misattributed.
   - **Always** write `/tmp/herdr-task-<slug>-<run_id>.md` (concise for small
     tasks, full spec for non-trivial tasks) starting with a lightweight YAML
     run-state header (`run_id`, `workspace`, `base_commit`, `phase`,
     `contract_version`, `fix_round`, `created_panes`, `created_tmp_files`,
     active track agent/pane/model/tier/state, `integration_status`,
     `unresolved`) plus the **user's raw original request**, spec, contract, and
     acceptance criteria. Keep this header updated at phase transitions; on
     recovery, always verify live state via `herdr agent get` / `herdr pane
     list` rather than trusting the file blindly.

## Phase 2: Implementation (Risk-Selected Initial Tier)

### Pane Layout & Startup

Record every newly created pane ID in `created_panes` (always use `--no-focus`).

- **Single-track (Backend-only OR Frontend-only)**:
  ```bash
  herdr pane split --current --direction right --cwd "$PWD" --no-focus
  # -> <be-pane-id> (backend-only) or <fe-pane-id> (frontend-only)
  ```
- **Full-Stack (Backend + Frontend in parallel — both side-by-side in top-right)**:
  Split in this exact order so both executors occupy the top-right above a
  full-width bottom-right slot reserved for `astra-<run_id>` in Phase 3:
  ```bash
  # 1) Right half -> <be-pane-id>
  herdr pane split --current --direction right --cwd "$PWD" --no-focus
  # 2) Reserve bottom-right -> <astra-pane-id> (used in Phase 3)
  herdr pane split --pane <be-pane-id> --direction down --cwd "$PWD" --no-focus
  # 3) Split top-right horizontally -> <fe-pane-id> beside <be-pane-id>
  herdr pane split --pane <be-pane-id> --direction right --cwd "$PWD" --no-focus
  ```
  Resulting topology:
  ```text
  ┌───────────────┬──────────────────┬──────────────────┐
  │               │  be[-med]-<id>   │  fe[-med]-<id>   │
  │   Commander   │ (6.3-astra M/H)  │  (Neon Med/High) │
  │   (Gemini H)  ├──────────────────┴──────────────────┤
  │               │    <astra-pane-id> (Phase 3)        │
  └───────────────┴─────────────────────────────────────┘
  ```

### Starting & Dispatching Executors

1. **Backend Executor (Codex `gpt-6.3-astra`, Medium or High)**:
   - Medium:
     ```bash
     herdr agent start be-med-<run_id> --kind codex --pane <be-pane-id> -- -p sol-exec-med -m gpt-6.3-astra
     ```
   - High (if selected directly for high-risk Phase 2):
     ```bash
     herdr agent start be-<run_id> --kind codex --pane <be-pane-id> -- -p sol-exec -m gpt-6.3-astra
     ```
   Dispatch with the `stop-that-shit` (STS) contract on the **first non-empty
   line** (not wrapped in quotes/code blocks; use single quotes or escape
   `\$stop-that-shit` so the shell does not expand `$stop`):
   ```bash
   herdr agent prompt <be-agent> '$stop-that-shit change -- <backend scope, /tmp/herdr-task-<slug>-<run_id>.md, file/resource boundaries, expected tests, and completion report requirements>' --wait --timeout 300000
   ```
   - **STS flags**: If the approved plan explicitly requires adding a new
     dependency or legitimate hashing (e.g., auth/token/password digest or
     required checksum), include `deps=allow` and/or `hash=allow` before `--`.
     Avoid prematurely locking `files=` before the full caller/test impact is
     verified. If STS blocks an action legitimately required by the spec,
     re-dispatch with the minimal needed allow flag.

2. **Frontend Executor (`agy` Gemini 4 Neon, Medium or High)**:
   - Medium:
     ```bash
     herdr agent start fe-med-<run_id> --kind agy --pane <fe-pane-id> -- --model gemini-4-neon-medium --mode auto
     ```
   - High (if selected directly for high-risk Phase 2):
     ```bash
     herdr agent start fe-<run_id> --kind agy --pane <fe-pane-id> -- --model gemini-4-neon-high --mode auto
     ```
   Dispatch with explicit role/boundary instructions (tell it directly to
   implement the assigned frontend files and **not** to invoke `/herdr-team` or
   spawn Herdr panes; note that frontend uses `agy --mode auto` rather than STS
   hooks):
   ```bash
   herdr agent prompt <fe-agent> "<frontend scope, /tmp/herdr-task-<slug>-<run_id>.md, file/resource boundaries, expected typecheck/tests, do NOT invoke herdr-team or spawn panes, and completion report requirements>" --wait --timeout 300000
   ```

3. **Required executor completion report fields**:
   Instruct every executor to explicitly report:
   - Modified/created files and key behavior implemented;
   - Which required checks/tests **actually executed** and their exact results;
   - Any tool/command **rejected** by STS, Guardian, or sandbox (since silent
     denials may not trigger Herdr `blocked`), and whether that rejection leaves
     an unverified gap;
   - Any compatibility constraints, pre-existing failures, or dead-end attempts
     worth preserving if escalated to High.
4. **Parallel execution**: For full-stack tasks, launch both `herdr agent prompt
   ... --wait` calls **in parallel** so backend and frontend implement
   simultaneously, then wait for both to settle.
5. **API contract discipline (no unilateral drift)**:
   - Instruct both executors explicitly **never to unilaterally alter the frozen
     API/type contract** in `/tmp/herdr-task-<slug>-<run_id>.md` (endpoints,
     field names, types, nullability, status/error codes).
   - If either track discovers a contract gap or impossibility during
     implementation, it must report the exact issue back to Commander instead of
     silently diverging. Commander arbitrates (consulting the user if public API
     or business semantics change), increments `contract_version` in
     `/tmp/herdr-task-<slug>-<run_id>.md`, and dispatches aligned updates to
     affected track(s) before Phase 2.5.
6. **Herdr lifecycle, `blocked`, and `timeout` handling (CRITICAL)**:
   - **Never treat `timeout` or `agent_prompt_stalled` as failure, and never
     blindly re-dispatch the same prompt** (risks duplicate migrations/writes).
   - **Never treat `idle`/`done` alone as proof of task success** (especially
     for `agy`, which can report `idle` while background tasks keep running).
   - On `timeout`, `stalled`, `unknown`, or `blocked`:
     1. Run `herdr agent get <agent-name>` and read output via
        `herdr agent read <agent-name> --source recent-unwrapped --lines 80`.
     2. If `--source recent-unwrapped` fails with `agent_not_idle` (common while
        `blocked`/`working`/`unknown`), immediately fall back to
        `herdr agent read <agent-name> --source visible`.
     3. Branch by real state: still working → continue waiting (`herdr agent
        wait`); awaiting approval (`blocked`) → never approve on the user's
        behalf, briefly inform the user so they can switch with `Cmd+b` then `o`
        and approve; exited/crashed → inspect `git status` before deciding
        recovery; unclassifiable → pause dependent downstream phases.
7. Once active executor(s) settle and confirm completion, inspect each summary
   via `herdr agent read <agent-name> --source recent-unwrapped --lines 120`
   (falling back to `--source visible` if needed).

## Phase 2.5: Combined-State Integration Verification (Mandatory Gate)

Before entering Phase 3 review (and again after any fix round that touches
cross-track behavior, shared contracts, migrations, or build config):

1. Confirm all active executors and their background tasks have **stopped
   writing** to the workspace.
2. Assign one existing active executor (no extra QA pane needed) to verify the
   **final combined working tree** — not stale pre-edit or mock-only runs:
   - Run project-appropriate combined checks: typecheck, build, backend +
     frontend tests, real API/integration or E2E verification across the actual
     combined code.
3. Record exact verification commands and pass/fail outputs in the run state:
   - If combined checks fail → treat as an immediate defect and fix before
     wasting a full dual-review cycle (counts toward `fix_round` if already in
     Phase 3).
   - If required integration verification cannot run (missing test DB, server
     won't start, blocked permissions/env) → mark `integration_status:
     INCOMPLETE` and record the exact blocker. **Never treat `INCOMPLETE` as
     `PASS`.**

## Phase 3: Independent Dual Cross-Review & Auto-Fix Loop (Max 3 Rounds, High Tier)

Before each review round (round 0 and fix rounds 1–3), refresh the **cumulative
full diff** relative to `base_commit` into
`/tmp/herdr-diff-<slug>-<run_id>.patch` (recorded in `created_tmp_files`):
- Always capture the **cumulative** changes since Phase 1 (`git diff
  <base_commit>`), **not** an incremental diff of only the last fix round.
- Explicitly include `git status --short -uall` (expanding all untracked
  directories), the task's touched file list (explicitly flagging any
  `mixed-attribution` files that were dirty before Phase 2), **all newly created
  untracked files**, and the **Phase 2.5 combined integration verification
  output**.
- On follow-up fix rounds (`fix_round >= 1`), prepend a concise **Round Delta &
  Prior Rulings** block (what changed in this round, which prior P0/P1 items
  were fixed, and which prior design rulings remain unchanged) so reviewers can
  focus attention efficiently while still having the full cumulative diff for
  regression checks.

Run **two independent reviewers in parallel**:

1. **Independent Reviewer A (`astra-<run_id>`, Codex `gpt-6.3-astra` High — Continuity & Correctness Focus)**:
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
   - Send the review prompt with the literal STS read-only contract on the
     **first non-empty line** (`'$stop-that-shit review -- ...'`, avoiding shell
     expansion of `$stop`) along with `/tmp/herdr-task-<slug>-<run_id>.md`
     (containing both the **user's raw original request** and Commander's spec),
     `/tmp/herdr-diff-<slug>-<run_id>.patch`, and the changed/new file list.
   - **Primary lens** (free to report any severe issue): implementation
     correctness, call-chain & type integrity, data consistency, real test
     validity, and (on fix rounds) fix completeness & regressions. Require it to
     inspect surrounding full context (direct callers, callees, types,
     contracts, tests) within the change's impact radius.
2. **Independent Reviewer B (`neon-review`, Fresh Read-Only Gemini 4 Neon High Subagent — Intent & Adversarial Focus)**:
   - In parallel with `astra-<run_id>`, invoke a **fresh** read-only subagent
     each round via `invoke_subagent`:
     - `TypeName`: `"research"`
     - `Role`: `"Independent Code Reviewer"`
     - `Model`: `"inherit"` (Gemini 4 Neon High)
     - `Prompt`: Provide `/tmp/herdr-task-<slug>-<run_id>.md` (including the
       **user's raw original request**), `/tmp/herdr-diff-<slug>-<run_id>.patch`,
       the full list of changed & newly created files, and the Phase 2.5
       verification output.
   - **Primary lens** (free to report any severe issue): verify not only whether
     implementation matches Commander's spec, but also **whether the spec and
     implementation actually satisfy the user's original goal**; probe cross-end
     API/nullability semantics, frontend UX/state edge cases, and failure paths.
   - Note: `research` has no shell access. If `neon-review` reports missing
     files/diff/evidence preventing a complete review, classify its result as
     **`INCOMPLETE`**, never as "zero issues found".
3. **Strict Blocking Evidence Bar & Structured Output**:
   - Require both reviewers to group findings into **P0 / P1 (Blocking)** and
     **P2 (Non-blocking)**, tagged by track (`backend` / `frontend`).
   - Every **P0 / P1** blocking item **must** include:
     1. Exact file & line/symbol;
     2. Reachable trigger condition;
     3. Concrete erroneous behavior;
     4. Violated user goal, acceptance criterion, security/data guarantee, or
        contract;
     5. Repro steps or verifiable code evidence.
   - Speculative "add more tests" or stylistic preferences without a concrete
     unverified failure risk belong in **P2**.
4. **Reconcile, Decide Verdict (`PASS / FAIL / INCOMPLETE`), & Fix Loop (Max 3 Rounds)**:
   - Wait for both `astra-<run_id>` and `neon-review` to return.
   - Three governing rules:
     1. A single reviewer's reproducible P0/P1 finding is blocking even if the
        other reviewer missed it.
     2. Even if both reviewers report zero findings, a failed required check or
        missing verification keeps the verdict **`FAIL`** or **`INCOMPLETE`**.
     3. If Commander's own spec is challenged against the user's raw original
        request, do not auto-dismiss it — evaluate honestly or escalate to user.
   - Track `fix_round` (starting at `0`, max `3` budget cap):
     - If any valid **P0 / P1** blocking issues exist and `fix_round < 3`:
       - **Early stop on stagnation**: if the same blocking issue makes no
         substantive progress across consecutive fix rounds, stop early and
         escalate to the user instead of burning remaining rounds.
       - **Prepare or upgrade ONLY the affected track(s) to High**:
         - **Track already running at High** (`be-<run_id>` / `fe-<run_id>`) →
           reuse it directly.
         - **Track currently running at Medium** (`be-med` / `fe-med`) → first
           capture a **6-line engineering handoff summary** (completed files,
           compatibility constraints, tests run/results, pre-existing failures,
           dead-end attempts, contract version); then **split and start the High
           agent FIRST**, verify it is ready, and **only then close the old
           Medium pane** (updating `created_panes`):
           ```bash
           # Backend Medium -> High (in-place)
           herdr pane split --pane <be-med-pane-id> --direction right --cwd "$PWD" --no-focus
           herdr agent start be-<run_id> --kind codex --pane <be-high-pane-id> -- -p sol-exec -m gpt-6.3-astra
           herdr pane close <be-med-pane-id>

           # Frontend Medium -> High (in-place)
           herdr pane split --pane <fe-med-pane-id> --direction right --cwd "$PWD" --no-focus
           herdr agent start fe-<run_id> --kind agy --pane <fe-high-pane-id> -- --model gemini-4-neon-high --mode auto
           herdr pane close <fe-med-pane-id>
           ```
         - **Cross-track fix on an originally single-track run** (target track
           pane was never created): confirm scope impact, split a new top-right
           pane horizontally from the existing top-right executor pane
           (`--direction right --no-focus`), record it in `created_panes`, and
           start the target track's High executor (`be-<run_id>` or
           `fe-<run_id>`) directly.
       - Dispatch deduplicated fix lists (with handoff summary, spec path, and
         contract version) to affected track(s) — in parallel if both tracks have
         P0/P1 issues (preserving disjoint file & shared-resource ownership).
         Keep literal `'$stop-that-shit change ...'` on line 1 for Codex backend
         and explicit no-`/herdr-team` instruction for `agy` frontend.
       - Increment `fix_round`, re-run **Phase 2.5 combined integration
         verification** for all affected/consuming tracks, refresh the
         **cumulative full diff + round delta**, and re-run both reviewers.
     - Exit the loop when:
       - Verdict is **`PASS`** (combined verification green, complete evidence,
         0 valid P0/P1); OR
       - Verdict is **`INCOMPLETE`** due to an external/environmental blocker
         requiring user intervention; OR
       - `fix_round == 3` or stagnation is reached (`FAIL` — escalate remaining
         items/disagreements to the user).

## Phase 4: Safe Cleanup & Final Report

1. **Verdict-aware cleanup (never destroy needed recovery context prematurely)**:
   - **On clean `PASS`**: close **only** temporary panes still open in
     `created_panes` (`<astra-pane-id>`, active `<be-pane-id>`, active
     `<fe-pane-id>`) and remove **only** this run's `created_tmp_files` after
     extracting final report details (never wildcard-delete `/tmp/herdr-*`,
     never close the calling pane or pre-existing panes).
   - **On unresolved `FAIL` (max rounds / stagnation), `INCOMPLETE`, or abnormal
     stop**: keep `/tmp/herdr-task-<slug>-<run_id>.md` and
     `/tmp/herdr-diff-<slug>-<run_id>.patch` intact for seamless follow-up;
     close finished reviewer panes or keep active executor panes if the user is
     likely to continue fixing immediately (clearly list any kept panes/files
     and clean them up once the user confirms completion).
2. **Deliver a concise final report to the user**:
   - **最终裁决状态**：明确标出 **`PASS`** / **`FAIL`** / **`INCOMPLETE`** 及依据。
   - **改动摘要与集成验收**：按后端（Codex `gpt-6.3-astra`）/ 前端（Gemini 4 Neon）分列修改文件、核心变更、Phase 2.5 最终组合状态验证命令与结果（以及任何被 STS/Guardian 拒绝的动作）。
   - **执行与成本观测**：各轨实际模型与首发/返工档位、是否一次通过及返工轮次、两位 Reviewer 各自独有有效阻塞发现数量（用于持续评估模型路由 ROI）。
   - **双盲交叉审核结论**：
     - `GPT-6.3-Astra (High)`（实现/调用链/连续性视角）独立意见
     - `Gemini 4 Neon (High)`（原始目标/跨端语义/反例视角）独立意见
     - **共识项、分歧项与主指挥裁决**（若有分歧、值得关注的 P2 建议、或 `FAIL`/`INCOMPLETE` 项，明确列出各方证据请用户拍板）
   - **待你审核确认**：等待用户最终拍板（绝不自动 commit 或 merge）。
