# herdr-team

Multi-agent software engineering workflow skill for **Antigravity CLI (`agy`) + Codex CLI** running inside **[Herdr](https://herdr.dev)**.

> **Gemini Commander** handles planning, alignment, backend/frontend routing, orchestration, and final reporting → **Backend** runs on **Codex `gpt-6.2-sol` (Medium)** and **Frontend** runs on **Antigravity Gemini 4 Neon (Medium)** (occupying two side-by-side top-right panes when running in parallel) → **Codex `gpt-6.3-astra` (High, read-only bottom-right pane)** and an independent **Gemini 4 Neon (High, read-only)** subagent perform dual-blind cross-review → up to **3 automatic fix rounds** upgrading affected track(s) in-place to **High** (`gpt-6.2-sol` High for backend / `gemini-4-neon-high` for frontend) → automatic temporary pane & temp-file cleanup before user sign-off.

## Architecture

### Full-Stack Parallel Layout (Backend + Frontend)

```text
┌───────────────────────────── Herdr Tab ─────────────────────────────────────────┐
│                                 │                      │                        │
│  Left: Main Pane (kept open)    │ Top-Right Left: BE   │ Top-Right Right: FE    │
│  Commander (agy / Gemini)       │ • Phase 2: sol-med   │ • Phase 2: fe-med      │
│  Gemini 4 Neon (High)           │   (gpt-6.2-sol Med)  │   (Gemini 4 Neon Med)  │
│  • Planning & 5-part alignment  │ • Phase 3 Fixes:     │ • Phase 3 Fixes:       │
│  • Track routing & contracts    │   in-place upgrade   │   in-place upgrade     │
│  • Orchestration & rulings      │   to sol (6.2 High)  │   to fe (Neon High)    │
│  • Never edits app code directly├──────────────────────┴────────────────────────┤
│                                 │ Bottom-Right: Temporary Reviewer Pane         │
│  Per-run /tmp contracts:        │ astra-<id> · gpt-6.3-astra (High)             │
│  • /tmp/herdr-task-<slug>-<id>  │ • read-only + approval_policy = never         │
│  • /tmp/herdr-diff-<slug>-<id>  │                                               │
└────────────────┬────────────────┴───────────────────────────────────────────────┘
                 │ Background read-only subagent (no extra pane)
                 ▼
      ┌────────────────────────────────────────┐
      │  neon-review (Antigravity research)    │
      │  Gemini 4 Neon (High), strictly R/O    │
      └────────────────────────────────────────┘
```

*(For Backend-only or Frontend-only tasks, only one executor pane is created in the top-right above `astra-<id>`.)*

## Roles & Permissions

| Role | Model / Effort | Profile / Command | Sandbox & Approval | Responsibility |
|---|---|---|---|---|
| **Commander** | Gemini 4 Neon (High) | Current `agy` session | Orchestration only; does not edit app code or approve sandbox prompts on user's behalf | Requirements alignment, track routing, API contracts, cross-review reconciliation, final report |
| **Backend Initial** | `gpt-6.2-sol` (Medium) | `codex -p sol-exec-med` | `workspace-write` + `on-request` + `auto_review` | Phase 2 backend implementation & tests |
| **Backend Fix Rounds** | `gpt-6.2-sol` (High) | `codex -p sol-exec` | `workspace-write` + `on-request` + `auto_review` | Phase 3 backend fixes (up to 3 rounds), replaces `sol-med` in-place on demand |
| **Frontend Initial** | Gemini 4 Neon (Medium) | `agy --model gemini-4-neon-medium --mode auto` | `auto` mode (OS sandbox + safe auto-eval) | Phase 2 frontend UI, styling, state & E2E/frontend tests |
| **Frontend Fix Rounds** | Gemini 4 Neon (High) | `agy --model gemini-4-neon-high --mode auto` | `auto` mode (OS sandbox + safe auto-eval) | Phase 3 frontend fixes (up to 3 rounds), replaces `fe-med` in-place on demand |
| **Reviewer A** | `gpt-6.3-astra` (High) | `codex -p astra-review` | `read-only` + `never` | Independent cumulative diff + full caller/callee/contract review |
| **Reviewer B** | Gemini 4 Neon (High) | `research` subagent | Read-only, no shell, no network | Parallel independent review against spec & cumulative diff |

## Key Workflow Highlights

1. **Phase 1 — Track Routing, Task-Sizing & 5-Part Alignment Gate**:
   - Routes Backend to Codex, Frontend to Gemini Neon, or both in parallel with **disjoint file-ownership boundaries** and a frozen API/type contract.
   - Clear small/medium tasks (≤ 3–5 files, low risk) proceed directly after a brief summary.
   - Large, high-risk, or ambiguous tasks pause for sign-off with a structured 5-part confirmation: **Goal & Problem Restatement**, **Scope & Track Boundaries**, **Design & Key Trade-offs**, **Acceptance Criteria**, and **Open Questions**.
2. **Phase 2 — Fast Initial Implementation (Medium Tier)**:
   - Backend runs on `gpt-6.2-sol` (Medium) with Guardian auto-review and optional STS Guard (`$stop-that-shit change -- ...`); Frontend runs on `gemini-4-neon-medium` (`--mode auto`).
   - Full-stack tasks place both executors side-by-side in the top-right above a reserved bottom-right slot for `astra-review`.
3. **Phase 3 — Dual-Blind Cross-Review & High-Tier Auto-Fix (Max 3 Rounds)**:
   - Generates a **cumulative diff** relative to the Phase 1 baseline commit, explicitly including **newly created untracked files** and latest test output.
   - Both reviewers inspect full surrounding context (callers, callees, types, frontend/backend contracts, tests) and tag findings by track.
   - Only track(s) with valid P0/P1 findings upgrade in-place to High; clean tracks stay untouched.
4. **Phase 4 — Safe Cleanup & Final Report**:
   - Per-run `run_id` isolates agent names and `/tmp` artifacts across parallel Herdr tabs.
   - Auto-closes only `created_panes` and removes only `created_tmp_files`, then presents a structured final report for user sign-off.

## Installation

### Prerequisites
- [Herdr](https://herdr.dev) (`HERDR_ENV=1`) with the `herdr` skill installed (`~/.gemini/config/skills/herdr/SKILL.md`)
- Antigravity CLI (`agy`) with `gemini-4-neon-medium` and `gemini-4-neon-high`
- Codex CLI (`codex`) with `gpt-6.2-sol` and `gpt-6.3-astra`
- *(Optional)* [`stop-that-shit`](https://github.com/lennney/stop-that-shit) Codex plugin for `ARMED` boundary enforcement (`$stop-that-shit change/review -- ...`)

### 1. Install the Skill

Using the Skills CLI:
```bash
npx skills add Yuhui-Q/herdr-team -g
```

Or install manually into Antigravity's global skills directory:
```bash
mkdir -p ~/.gemini/config/skills/herdr-team
cp skills/herdr-team/SKILL.md ~/.gemini/config/skills/herdr-team/SKILL.md
```

### 2. Install Codex Profiles

Copy the three profile files into `~/.codex/`:
```bash
cp codex-profiles/*.config.toml ~/.codex/
```

Verify Codex CLI loads them cleanly:
```bash
codex -p sol-exec-med mcp list >/dev/null && \
codex -p sol-exec mcp list >/dev/null && \
codex -p astra-review mcp list >/dev/null && \
echo "Profiles OK"
```

## Usage

Inside a Herdr-managed `agy` session:
```text
/herdr-team <describe your engineering task>
```

## License

[MIT](LICENSE)
