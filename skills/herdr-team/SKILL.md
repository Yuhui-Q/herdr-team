---
name: herdr-team
description: >-
  Orchestrate the Gemini + Codex multi-agent engineering workflow inside Herdr:
  Gemini Commander plans, aligns, locks the checkout, runs the deterministic
  integration gate, and reconciles dual cross-review; Backend runs on Codex
  gpt-6.3-astra (Medium routine / High risky or design fixes) and Frontend runs
  on Antigravity Gemini 4 Neon (Medium/High mirrored) in side-by-side top-right
  panes; backed by a stateless helper CLI (herdr_team.py) for atomic locks,
  isolated tree-snapshot diffs, scope checks, and tree-hash-bound verification.
  Use when running inside Herdr (HERDR_ENV=1) and the user asks to delegate
  coding to Codex, run the Gemini+Codex workflow, or use the Herdr team flow.
---

# Herdr Team Workflow

Multi-agent engineering SOP inside Herdr. Mechanical Git/lock/verification guarantees are enforced by the stateless helper CLI:

```bash
HELPER="python3 ~/.gemini/config/skills/herdr-team/scripts/herdr_team.py"
```

## Roles & Models

| Role | Model / Command | Sandbox & Primary Responsibility |
| :--- | :--- | :--- |
| **Commander** | Gemini 4 Neon High (current `agy` session) | Planning, alignment, contracts, `herdr_team.py verify` integration gate, rulings, final report. **Never edits business/app code, installs deps, or approves prompts for user.** |
| **Backend (`be-med-<id>` / `be-<id>`)** | Codex `gpt-6.3-astra`: `-p sol-exec-med` (Med) / `-p sol-exec` (High) | `workspace-write` + `on-request` + `auto_review` + STS (`$stop-that-shit change -- ...`). Backend code & tests. |
| **Frontend (`fe-med-<id>` / `fe-<id>`)** | `agy`: `--model gemini-4-neon-medium` / `-high --mode auto --add-dir <mirror_dir>` | OS sandbox (`auto`). UI/pages/state/frontend tests. Reads `mirror_task_file`; must **not** invoke `/herdr-team`, spawn panes, mutate git state, or run repo-wide formatters. |
| **Reviewer A (`astra-<id>`)** | Codex `-p astra-review` (`gpt-6.3-astra` High) | `read-only` + `never` in bottom-right left pane. **Primary reviewer for Frontend**; continuity, correctness, call-chain & regression focus. |
| **Reviewer B (`neon-<id>`)** | `agy`: `--model gemini-4-neon-high --mode plan --sandbox --add-dir <mirror_dir> --settings ~/.gemini/config/skills/herdr-team/profiles/neon-review.settings.json` | Zero-prompt read-only plan mode + sandbox + hard `deny` rules in bottom-right right pane (beside `astra-<id>`). **Primary reviewer for Backend**; user-intent, cross-end contract & adversarial focus. Must **not** edit files, install deps, access network, invoke `/herdr-team`, or spawn panes. |

## Pre-Flight & Isolation

1. Verify Herdr environment: `test "${HERDR_ENV:-}" = 1` (stop and inform user otherwise).
2. Follow `~/.gemini/config/skills/herdr/SKILL.md` for `herdr` CLI flags, `--no-focus`, and lifecycle handling.
3. Choose a short lowercase `run_id` (`[a-z0-9]{2,8}`) and initialize the run + atomic checkout lock:
   ```bash
   $HELPER init --run-id <run_id>
   ```
   - Persistent run artifacts live in `<run_dir>` (`$(git rev-parse --git-path herdr)/<run_id>/`: `task.md`, `diff.patch`, `context.md`, `verify-r<n>.log`, `baseline.meta.json`) — safe across macOS reboots and compatible with linked `git worktree`s. `herdr_team.py` also maintains a `/tmp/herdr-team/` mirror (`mirror_dir`, returned by `init`; synced bidirectionally for `task.md` and one-way for logs/diff/context on `sync`, `verify`, `diff`, and cleaned on `PASS`). **All `agy` roles (Commander, `fe-*`, `neon-*`) MUST read/write ONLY `mirror_dir` paths (`mirror_task_file`, `mirror_diff_file`, `mirror_context_file`, `mirror_verify_logs`)** and never touch `.git/herdr/` with file tools so Antigravity CLI never triggers `.git/` approval popups. After writing or updating `mirror_task_file`, run `$HELPER sync --run-id <run_id>` so `<run_dir>/task.md` stays persisted for Codex (`be-*`, `astra-*`) and reboot recovery.
   - If `init` exits `2` (`checkout_locked`): verify whether the lock owner is still alive (`herdr agent get ...`). Release a stale lock with `$HELPER unlock --force`, or isolate a parallel task using `herdr worktree`.
4. Check panes in the **current tab (`$HERDR_TAB_ID`) only**: if orphaned non-`working` workflow panes exist from an interrupted run, ask the user before closing them. Never touch pre-existing panes or other tabs.

## Phase 1: Planning, Routing & Baseline (Commander)

1. Inspect relevant codebase files and clarify requirements.
2. **Route tracks, initial effort tier, boundaries & shared resources**:
   - **Tracks**: Backend-only, Frontend-only, or Full-Stack (parallel).
   - **Initial Tier**: **Medium** for routine CRUD/UI/well-scoped fixes; **High directly** for concurrency/state sync, DB migrations, auth/permissions, payments, backwards-compat invariants, or cross-module refactors.
   - **Risk-Gated Lite Mode (Optional, User-Confirmed Only)**:
     - **Hard Negative-Exclusion List (auto-disqualifies Lite regardless of line count)**: auth/permissions/tenant isolation/security/crypto; payments/billing/order state machines/idempotency/concurrency locks; DB schema/migrations/irreversible or bulk data mutations; public API contract changes/cross-track wiring/core infra or dependency upgrades.
     - **Eligibility**: Single-track, clearly low-risk functional scope (e.g., pure UI copy/styling, standalone read-only display component, logging/telemetry, unit tests, isolated non-critical local fix). Commander states the functional risk rationale and **must receive explicit user confirmation** before enabling Lite (never downgrade silently).
     - **Execution & Auto-Fallback**: Atomic lock, `scope` audit, Phase 2.5 `verify`, and final `snap` binding remain **mandatory**. Only Phase 3 narrows to **1 cross-vendor primary reviewer** (Astra for FE / Neon for BE) for 1 round. If the actual diff touches any excluded risk domain or the reviewer reports **any P0/P1**, immediately auto-escalate to the full dual-review workflow.
   - **Boundaries & Shared Resources**: Define strict disjoint path globs (`--allow` / `--deny`) per track, freeze the API/type contract (`contract_version: 1`), and assign a single owner (one line in `task.md`) for shared ports, test DBs, lockfiles, and codegen. If shared writes cannot be cleanly separated, run tracks serially.
   - **Lock `verify_cmds` upfront**: Define the exact read-only/test/build verification commands for Phase 2.5 (exclude auto-formatting or code-mutating commands).
3. **Alignment Gate**:
   - **Clear, low-risk small/medium task**: share a brief summary (tracks, tier, boundaries, `verify_cmds`) and proceed.
   - **Large, high-risk, or ambiguous task**: present a 5-part **Alignment & Plan Confirmation** and **wait for user approval**:
     1. Goal & problem restatement in your own words;
     2. In-scope / out-of-scope, tracks, initial tier, boundaries, shared-resource owners, frozen contract;
     3. Core design & trade-offs;
     4. Acceptance criteria & locked `verify_cmds`;
     5. Open questions with recommended defaults.
4. **Write `<mirror_task_file>`** (then immediately run `$HELPER sync --run-id <run_id>` to persist `<run_dir>/task.md`) containing:
   - Operational index (`run_id`, `base_commit`, `baseline_tree`, `contract_version`, `fix_round: 0`, `created_panes` — always verify live pane/agent state via `herdr agent get` / `herdr pane list`);
   - **Raw Original User Request** (verbatim);
   - **User Decisions / Approved Overrides** (append whenever the user narrows scope or approves trade-offs);
   - Spec, disjoint path globs, 1-line shared-resource ownership, frozen contract, locked `verify_cmds`;
   - **Issues Ledger** (`ID | Severity | Track | Status | File:Line | Summary`).

## Phase 2: Implementation

### Pane Placement (Keep It Minimal)

Always pass `--no-focus` and record every newly created pane ID in `created_panes`:
- **Executors** live in the **top-right** (split right from current pane; for full-stack, split down from the first right pane to reserve `<review-bottom-pane>` in bottom-right, then split top-right horizontally for `<fe-pane-id>`).
- **Reviewers** live side-by-side in the **bottom-right** (on Phase 3 round 0, reuse reserved bottom-right pane or split down from the single executor pane for `<astra-pane-id>`, then split `<astra-pane-id>` horizontally `--direction right --no-focus` for `<neon-pane-id>`; in Lite mode, open only the single required cross-vendor reviewer pane unless auto-escalated).

### Dispatching Executors

1. **Backend (`be-med-<run_id>` or `be-<run_id>`)**:
   ```bash
   herdr agent start be-med-<run_id> --kind codex --pane <be-pane-id> -- -p sol-exec-med -m gpt-6.3-astra
   # or High: -p sol-exec -m gpt-6.3-astra
   herdr agent prompt <be-agent> '$stop-that-shit change -- <scope, <run_dir>/task.md path, contract_version, allowed globs, forbidden git/global-format cmds, report requirements>' --wait --timeout 300000
   ```
   - Keep literal `$stop-that-shit change --` on the **first non-empty line** (single-quoted so the shell never expands `$stop`). Add `deps=allow` / `hash=allow` only when explicitly required by the approved spec.
2. **Frontend (`fe-med-<run_id>` or `fe-<run_id>`)**:
   ```bash
   herdr agent start fe-med-<run_id> --kind agy --pane <fe-pane-id> -- --model gemini-4-neon-medium --mode auto --add-dir <mirror_dir>
   # or High: --model gemini-4-neon-high --mode auto --add-dir <mirror_dir>
   herdr agent prompt <fe-agent> "<scope, <mirror_task_file> path, contract_version, allowed globs, do NOT invoke /herdr-team, spawn panes, alter git state, or run repo-wide formatters, report requirements>" --wait --timeout 300000
   ```
3. **Parallel full-stack**: launch both `herdr agent prompt ... --wait` calls in parallel.
4. **Required completion report fields**: every executor must echo (a) modified/created files, (b) applied `contract_version`, (c) local checks executed & results, (d) any STS/Guardian/sandbox denials, (e) handoff notes/dead ends.
5. **Contract discipline**: never allow unilateral contract changes. If a gap arises, Commander arbitrates (consulting the user if public API/semantics change), increments `contract_version` in `<mirror_task_file>` + runs `$HELPER sync --run-id <run_id>`, sends the exact version diff to affected track(s), and blocks Phase 2.5 until all active tracks echo the latest `contract_version`.
6. **Herdr lifecycle safety**:
   - Never treat `timeout`/`agent_prompt_stalled` as failure or blindly re-dispatch the same prompt.
   - Never treat `idle` alone as proof of completion (`agy` may keep background tasks running).
   - Inspect via `herdr agent get <name>` and `herdr agent read <name> --source recent-unwrapped --lines 100` (fall back immediately to `--source visible` on `agent_not_idle`).
   - On `blocked`: never approve on the user's behalf — notify the user to switch via `Cmd+b o` and approve.
7. **Mandatory Post-Execution Scope Check**: once active executor(s) stop writing, run:
   ```bash
   $HELPER scope --run-id <run_id> --allow <glob1> [--allow <glob2> ...] [--deny <lockfile-or-forbidden-glob> ...]
   ```
   - Exit `3` (any `out_of_scope` or `denied` file) is an immediate **P0**: block downstream phases, attribute/revert unauthorized changes, and remediate before proceeding.

## Phase 2.5: Commander-Owned Integration Gate (Mandatory)

Before Phase 3 review (and after any fix round touching cross-track code, contracts, migrations, or build config):

1. Confirm all executors and background tasks have stopped writing.
2. Commander executes the locked `verify_cmds` directly via `herdr_team.py verify` (do **not** delegate verification to a write-enabled executor; read only the JSON summary and failure tails from `mirror_log_file` to keep context lean and avoid `.git/` popups):
   ```bash
   $HELPER verify --run-id <run_id> --round <fix_round> --timeout 300 --cmd "<cmd1>" [--cmd "<cmd2>" ...]
   ```
3. **Bind verification to code state**:
   - `verify` records `pre_tree`, `post_tree`, raw logs (`verify-r<n>.log`), and true exit codes.
   - **Exit `5` (`tree_drifted: true`)**: verification mutated the working tree (e.g., codegen/formatting/snapshots) — invalidate the check, inspect `drifted_files`, and fix before review.
   - **Exit `4` (command failure)**: counts toward the **unified 3-round fix budget** (`fix_round` starts counting immediately after initial Phase 2 implementation ends). If a failure looks pre-existing, run targeted reproduction only for that test rather than fixing out-of-scope debt.
   - If verification cannot run due to an external env blocker (missing DB/credentials/service), mark `INCOMPLETE` — never treat `INCOMPLETE` as `PASS`.

## Phase 3: Cross-Model Dual Review & Convergent Fix Loop (Unified Max 3 Rounds)

1. **Refresh clean review artifacts**:
   ```bash
   $HELPER diff --run-id <run_id> [--since-tree <prev_round_tree>]
   ```
   - Produces pure `<run_dir>/diff.patch` (`baseline_tree -> current_tree`, automatically including untracked files and excluding pre-existing user dirty edits) plus `<run_dir>/context.md` (round delta, static caller/test hints, skipped files, verify log paths).
2. **Run both independent reviewers in parallel** (both in bottom-right panes, side-by-side; launch both `herdr agent prompt ... --wait --timeout 300000` calls in parallel and read results via `herdr agent read <name> --source recent-unwrapped --lines 120`, falling back to `--source visible` on `agent_not_idle`):
   - **Reviewer A (`astra-<run_id>`, FE Primary — bottom-right left)**: on round 0, start `herdr agent start astra-<run_id> --kind codex --pane <astra-pane-id> -- -p astra-review`; prompt with literal `'$stop-that-shit review -- ...'` on line 1, passing `<run_dir>/task.md`, `diff_file`, `context_file`, and latest `verify_logs`. Inspect direct callers, contracts, types, and tests.
   - **Reviewer B (`neon-<run_id>`, BE Primary — bottom-right right)**: on round 0, split `<astra-pane-id>` horizontally (`--direction right --no-focus`), record `<neon-pane-id>` in `created_panes`, and start `herdr agent start neon-<run_id> --kind agy --pane <neon-pane-id> -- --model gemini-4-neon-high --mode plan --sandbox --add-dir <mirror_dir> --settings ~/.gemini/config/skills/herdr-team/profiles/neon-review.settings.json`; prompt with `mirror_task_file`, `mirror_diff_file`, `mirror_context_file`, and latest `mirror_verify_logs`, explicitly forbidding any file edits, git mutations, dep installs, network calls, `/herdr-team` calls, or pane spawning.
   - Both reviewers judge against **Raw Original User Request + User Decisions**, and must **never** demand auto-fixes for unattributable pre-existing dirty user code.
3. **Evidence bar**: every **P0 / P1** blocking item must provide (1) file & line/symbol, (2) reachable trigger, (3) concrete erroneous behavior, (4) violated guarantee/decision/contract, and (5) verifiable evidence. Pure style/speculative wishes belong in **P2**.
4. **Reconcile & Fix Loop**:
   - **Governing rules**:
     1. Any single reviewer's reproducible P0/P1 blocks.
     2. Failed verify, `tree_drifted`, or missing evidence keeps verdict `FAIL` or `INCOMPLETE`.
     3. **Spec-vs-Intent Disputes**: if logged `User Decisions` explicitly settles it, Commander resolves directly; if unlogged / genuinely ambiguous against user intent, **Commander must NOT self-adjudicate — escalate to the user**.
     4. **`INCOMPLETE` Evidence Recovery**: if either reviewer returns `INCOMPLETE` due to missing files/context rather than an external blocker, supply the missing files/excerpts and re-run **only that reviewer once** without consuming `fix_round`. If still `INCOMPLETE`, exit and report exact gaps.
     5. **Convergence & `deferred-P1`**: track every blocking issue with a stable ID in `task.md`'s **Issues Ledger**. Starting at `fix_round >= 2`, **P0 always blocks** and any regression or task-causal issue stays **P1**; newly discovered unrelated issues on untouched lines are recorded as **`deferred-P1`** (never dropped — surfaced explicitly in the final report for user decision). Stop early on stagnation (same blocking issue making no progress across consecutive rounds).
   - **Fixing valid P0/P1 while `fix_round < 3`**:
     - **Smart escalation**: on round 1, if a P1 is a localized, single-file defect with clear evidence, keep the existing warm **Medium** executor (counts toward the unified 3-round budget). Escalate to **High** for design-level/cross-file defects or any repeat failure: write full evidence into `<mirror_task_file>` and run `$HELPER sync --run-id <run_id>` (no artificial line cap), **split & start the High agent first (with `--add-dir <mirror_dir>` for `fe-*`) and verify ready, then close the old Medium pane** (updating `created_panes`).
     - If a fix requires a track that has no pane yet, confirm scope impact, split top-right horizontally (`--direction right --no-focus`), and start that track's High executor directly.
     - Increment `fix_round`, re-run `scope`, re-run Phase 2.5 `verify`, refresh `diff --since-tree <prev_tree>`, and re-review.
5. **Pre-delivery State Check**: before declaring **`PASS`**, run `$HELPER snap --run-id <run_id>` and verify `tree_sha` equals the `post_tree` of the latest green `verify` and the `current_tree` reviewed in the passing round. Any mismatch invalidates `PASS` until re-verified.

## Phase 4: Safe Cleanup & Final Report

1. **Release lock & verdict-aware cleanup**:
   ```bash
   $HELPER cleanup --run-id <run_id> --verdict <PASS|FAIL|INCOMPLETE>
   ```
   - Always releases the checkout lock; deletes `<run_dir>` on `PASS`, and preserves `<run_dir>` intact on `FAIL`/`INCOMPLETE` for follow-up.
   - Close **only** panes in `created_panes` (all on `PASS`; on `FAIL`/`INCOMPLETE`, close finished reviewer panes and list any preserved executor panes/run files clearly).
2. **Deliver concise final report**:
   - **最终裁决状态**：`PASS` / `FAIL` / `INCOMPLETE` + 绑定的最终 `tree_sha` 与验证退出码；
   - **改动摘要与集成验收**：按后端 / 前端分列核心改动、范围审计结果、Phase 2.5 原始验证结果及任何 STS/Guardian 拒绝项；
   - **遗留与 `deferred-P1` 项**（如有）：明确列出未阻断的 `deferred-P1` 或值得关注的 P2 交用户决定；
   - **执行观测**：各轨模型/档位、统一返工轮次、两位 Reviewer 各自独有有效发现数；
   - **双盲交叉审核结论**：Astra（前端主审）与 Neon（后端主审）独立意见、共识与分歧；
   - **等待用户审核确认**（绝不自动 commit 或 merge）。
