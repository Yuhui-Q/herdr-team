# herdr-team

Multi-agent software engineering workflow skill for **Antigravity CLI (`agy`) + Codex CLI** running inside **[Herdr](https://herdr.dev)**.

> **Gemini Commander** handles planning, 5-part alignment, risk-based tiering, and orchestration → **Backend** runs on **Codex `gpt-6.3-astra`** (Medium for routine tasks, High for high-risk initial runs and fix rounds) and **Frontend** runs on **Antigravity Gemini 4 Neon** (Medium/High mirrored), occupying two side-by-side top-right panes when running in parallel → mandatory **Phase 2.5 Combined Integration Gate** → **Dual Independent Cross-Review** (**Codex `gpt-6.3-astra` High** continuity/correctness + fresh **Gemini 4 Neon High** intent/adversarial) with **`PASS / FAIL / INCOMPLETE`** verdicts and up to **3 automatic fix rounds** → verdict-aware cleanup before user sign-off.

## Architecture

### Full-Stack Parallel Layout (Backend + Frontend)

```text
┌───────────────────────────── Herdr Tab ─────────────────────────────────────────┐
│                                 │                      │                        │
│  Left: Main Pane (kept open)    │ Top-Right Left: BE   │ Top-Right Right: FE    │
│  Commander (agy / Gemini)       │ be[-med]-<id>        │ fe[-med]-<id>          │
│  Gemini 4 Neon (High)           │ Codex gpt-6.3-astra  │ agy Gemini 4 Neon      │
│  • 5-part alignment & baseline  │ • Med (routine) or   │ • Med (routine) or     │
│  • Track & resource routing     │   High (risky/fixes) │   High (risky/fixes)   │
│  • Combined integration gate    │ • workspace-write +  │ • --mode auto          │
│  • Cross-review reconciliation  │   auto_review + STS  │                        │
│  • Never edits app code directly├──────────────────────┴────────────────────────┤
│                                 │ Bottom-Right: Temporary Reviewer Pane         │
│  Per-run /tmp state & diff:     │ astra-<id> · gpt-6.3-astra (High)             │
│  • /tmp/herdr-task-<slug>-<id>  │ • read-only + never (continuity/correctness)  │
│  • /tmp/herdr-diff-<slug>-<id>  │                                               │
└────────────────┬────────────────┴───────────────────────────────────────────────┘
                 │ Background read-only subagent (fresh per round, no extra pane)
                 ▼
      ┌────────────────────────────────────────┐
      │  neon-review (Antigravity research)    │
      │  Gemini 4 Neon (High), strictly R/O    │
      │  (user intent / cross-end / adversarial)│
      └────────────────────────────────────────┘
```

*(For Backend-only or Frontend-only tasks, only one executor pane is created in the top-right above `astra-<id>`.)*

## Roles & Permissions

| Role | Model / Effort | Profile / Command | Sandbox & Approval | Responsibility |
|---|---|---|---|---|
| **Commander** | Gemini 4 Neon (High) | Current `agy` session | Orchestration only; never edits app code or approves sandbox prompts for user | Alignment, risk tiering, contracts, Phase 2.5 integration gate, rulings, final report |
| **Backend Medium** | `gpt-6.3-astra` (Medium) | `codex -p sol-exec-med -m gpt-6.3-astra` | `workspace-write` + `on-request` + `auto_review` + STS | Routine Phase 2 backend implementation & tests |
| **Backend High** | `gpt-6.3-astra` (High) | `codex -p sol-exec -m gpt-6.3-astra` | `workspace-write` + `on-request` + `auto_review` + STS | High-risk Phase 2 or Phase 3 backend fixes (safe start-before-close upgrade) |
| **Frontend Medium** | Gemini 4 Neon (Medium) | `agy --model gemini-4-neon-medium --mode auto` | `auto` mode (OS sandbox + safe auto-eval) | Routine Phase 2 frontend UI, styling, state & tests |
| **Frontend High** | Gemini 4 Neon (High) | `agy --model gemini-4-neon-high --mode auto` | `auto` mode (OS sandbox + safe auto-eval) | High-risk Phase 2 or Phase 3 frontend fixes (safe start-before-close upgrade) |
| **Reviewer A** | `gpt-6.3-astra` (High) | `codex -p astra-review` | `read-only` + `never` | Continuity-focused implementation, call-chain, data & regression review |
| **Reviewer B** | Gemini 4 Neon (High) | `research` subagent (fresh each round) | Read-only, no shell, no network | Raw user goal verification, cross-end contract semantics & adversarial edge cases |

## Key Workflow Highlights (vNext)

1. **Phase 1 — Risk-Based Tiering, Shared-Resource Routing & Honest Git Baseline**:
   - Routes Backend (Codex `gpt-6.3-astra`), Frontend (Gemini 4 Neon), or both in parallel; selects **Medium** for routine work or **High directly** for high-risk tasks (migrations, concurrency, auth, payments, major refactors).
   - Assigns single owners for shared non-source resources (lockfiles, codegen, test DBs, ports) and enforces one write workflow per checkout (use `herdr worktree` for parallel independent tasks).
   - Captures `base_commit` plus `git status --short -uall` (expanding untracked directories) and maintains a lightweight YAML run-state header + raw user request in `/tmp/herdr-task-<slug>-<run_id>.md`.
2. **Phase 2 — Parallel Implementation with Contract & Lifecycle Safety**:
   - Freezes the API/type contract upfront and forbids unilateral contract drift.
   - Safe Herdr lifecycle handling: never treats `timeout` as failure or blindly re-dispatches; falls back to `--source visible` on `agent_not_idle`; requires executors to report any silent STS/Guardian denials.
3. **Phase 2.5 — Mandatory Combined-State Integration Gate**:
   - After all writers stop, runs combined checks (build, typecheck, real API/integration/E2E tests) against the **final combined working tree** before review and after cross-track fixes.
4. **Phase 3 — Complementary Dual Cross-Review & Tri-State Verdicts (`PASS / FAIL / INCOMPLETE`)**:
   - Reviewers see both the **raw user request** and Commander's spec, plus cumulative full diff (`-uall`) and round deltas.
   - Strict evidence bar for blocking P0/P1 findings (file/line, trigger, concrete failure, violated guarantee, evidence); early escalation on stagnation; supports cross-track fixes even on originally single-track runs.
   - Safe High upgrades: extracts a 6-line engineering handoff summary and confirms the High agent is live **before** closing the old Medium pane.
5. **Phase 4 — Verdict-Aware Cleanup & Lightweight ROI Telemetry**:
   - Auto-closes only `created_panes` and deletes only `created_tmp_files` on clean `PASS`; preserves recovery evidence on `FAIL` / `INCOMPLETE` / abnormal stop.
   - Reports verdict (`PASS`/`FAIL`/`INCOMPLETE`), models/tiers used, fix rounds, and unique findings per reviewer. Never auto-commits or auto-merges.

## Installation

### Prerequisites
- [Herdr](https://herdr.dev) (`HERDR_ENV=1`) with the `herdr` skill installed (`~/.gemini/config/skills/herdr/SKILL.md`)
- Antigravity CLI (`agy`) with `gemini-4-neon-medium` and `gemini-4-neon-high`
- Codex CLI (`codex`) with `gpt-6.3-astra`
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
