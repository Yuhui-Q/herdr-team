# herdr-team

Multi-agent software engineering workflow skill for **Antigravity CLI (`agy`) + Codex CLI** running inside **[Herdr](https://herdr.dev)**.

> **Gemini Commander** handles planning, alignment, orchestration, and final reporting → **Codex `gpt-6.2-sol` (Medium)** implements fast in a temporary Herdr pane → **Codex `gpt-6.3-astra` (High, read-only)** and an independent **Gemini 4 Neon (High, read-only)** subagent perform dual-blind cross-review → up to **3 automatic fix rounds** upgraded to **Codex `gpt-6.2-sol` (High)** in-place → automatic temporary pane & temp-file cleanup before user sign-off.

## Architecture

```text
┌───────────────────────────── Herdr Tab ──────────────────────────────────┐
│                                 │                                        │
│  Left: Main Pane (kept open)    │  Top-Right: Temporary Executor Pane    │
│  Commander (agy / Gemini)       │  • Phase 2: sol-med-<id> (6.2 Medium)  │
│  Gemini 4 Neon (High)           │  • Phase 3 Fixes: replaced in-place by │
│  • Planning & 5-part alignment  │    sol-<id> (6.2 High), reused 1–3x    │
│  • Orchestration & rulings      │  • workspace-write + on-request        │
│  • Never edits app code directly│    + approvals_reviewer = auto_review  │
│                                 ├────────────────────────────────────────┤
│  Per-run /tmp contracts:        │  Bottom-Right: Temporary Reviewer Pane │
│  • /tmp/herdr-task-<slug>-<id>  │  astra-<id> · gpt-6.3-astra (High)     │
│  • /tmp/herdr-diff-<slug>-<id>  │  • read-only + approval_policy = never │
└────────────────┬────────────────┴────────────────────────────────────────┘
                 │ Background read-only subagent (no extra pane)
                 ▼
      ┌────────────────────────────────────────┐
      │  neon-review (Antigravity research)    │
      │  Gemini 4 Neon (High), strictly R/O    │
      └────────────────────────────────────────┘
```

## Roles & Permissions

| Role | Model / Effort | Profile / Carrier | Sandbox & Approval | Responsibility |
|---|---|---|---|---|
| **Commander** | Gemini 4 Neon (High) | Current `agy` session | Orchestration only; does not edit app code or approve sandbox prompts on user's behalf | Requirements alignment, design, dispatch, cross-review reconciliation, final report |
| **Initial Executor** | `gpt-6.2-sol` (Medium) | `sol-exec-med.config.toml` | `workspace-write` + `on-request` + `auto_review` | Phase 2 initial implementation & tests |
| **Fix-Round Executor** | `gpt-6.2-sol` (High) | `sol-exec.config.toml` | `workspace-write` + `on-request` + `auto_review` | Phase 3 fix rounds (up to 3), replaces `sol-exec-med` in-place on demand |
| **Reviewer A** | `gpt-6.3-astra` (High) | `astra-review.config.toml` | `read-only` + `never` | Independent diff + full caller/callee context review |
| **Reviewer B** | Gemini 4 Neon (High) | `research` subagent | Read-only, no shell, no network | Parallel independent review against spec & cumulative diff |

## Key Workflow Highlights

1. **Phase 1 — Task-Sizing & 5-Part Alignment Gate**:
   - Clear small/medium tasks (≤ 3–5 files, low risk) proceed directly after a brief summary.
   - Large, high-risk, or ambiguous tasks pause for sign-off with a structured 5-part confirmation: **Goal & Problem Restatement (in Commander's own words)**, **Scope Boundaries (in/out)**, **Design & Key Trade-offs**, **Acceptance Criteria**, and **Open Questions**.
2. **Phase 2 — Fast Initial Implementation (`sol-exec-med`)**:
   - Runs in a right-side temporary Herdr pane (`--no-focus`) with `gpt-6.2-sol` (Medium) and Guardian auto-review.
3. **Phase 3 — Dual-Blind Cross-Review & High-Effort Auto-Fix (Max 3 Rounds)**:
   - Always generates a **cumulative diff** relative to the Phase 1 baseline commit, explicitly including **newly created untracked files** and latest test output.
   - Both reviewers inspect full surrounding context (callers, callees, types, tests), not just isolated diff hunks.
   - Zero valid P0/P1 exits immediately without spinning up `high`; valid P0/P1 upgrades the top-right pane in-place to `gpt-6.2-sol` (High).
4. **Phase 4 — Safe Cleanup & Final Report**:
   - Per-run `run_id` scopes agent names and `/tmp` artifacts so parallel Herdr tabs never collide.
   - Auto-closes only `created_panes` and deletes only `created_tmp_files`, then presents a structured final report for user sign-off.

## Installation

### Prerequisites
- [Herdr](https://herdr.dev) (`HERDR_ENV=1`) with the `herdr` skill installed (`~/.gemini/config/skills/herdr/SKILL.md`)
- Antigravity CLI (`agy`)
- Codex CLI (`codex`) with `gpt-6.2-sol` and `gpt-6.3-astra` access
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
