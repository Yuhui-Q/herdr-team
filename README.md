# herdr-team

Multi-agent software engineering workflow skill for **Antigravity CLI (`agy`) + Codex CLI** running inside **[Herdr](https://herdr.dev)**.

> **Gemini Commander** plans, aligns, acquires an atomic checkout lock, runs the deterministic integration gate, and reconciles dual cross-review → **Backend** runs on **Codex `gpt-6.3-astra`** and **Frontend** runs on **Antigravity Gemini 4 Neon** (Medium for routine runs, High for risky tasks or design/repeat fixes) → stateless helper CLI **`scripts/herdr_team.py`** enforces isolated `GIT_INDEX_FILE` baseline/diff snapshots, dual-track scope audits, and tree-hash-bound verification → **Cross-Model Dual Review** in two side-by-side bottom-right panes (Astra primary for FE, Neon High plan+sandbox primary for BE) with **`PASS / FAIL / INCOMPLETE`** verdicts and a unified **3-round** fix budget → verdict-aware cleanup before user sign-off.

## Architecture

### Full-Stack Parallel Layout (Backend + Frontend)

```text
┌───────────────────────────── Herdr Tab ─────────────────────────────────────────┐
│                                 │                      │                        │
│  Left: Main Pane (kept open)    │ Top-Right Left: BE   │ Top-Right Right: FE    │
│  Commander (agy / Gemini)       │ be[-med]-<id>        │ fe[-med]-<id>          │
│  Gemini 4 Neon (High)           │ Codex gpt-6.3-astra  │ agy Gemini 4 Neon      │
│  • Alignment & contracts        │ • Med (routine) or   │ • Med (routine) or     │
│  • herdr_team.py (lock/diff/    │   High (risky/fixes) │   High (risky/fixes)   │
│    scope/verify/cleanup)        │ • workspace-write +  │ • --mode auto          │
│  • Never edits app code directly│   auto_review + STS  │                        │
│                                 ├──────────────────────┼────────────────────────┤
│  Per-run checkout storage:      │ Bottom-Right Left:   │ Bottom-Right Right:    │
│  $(git rev-parse --git-path     │ astra-<id>           │ neon-<id>              │
│    herdr)/<run_id>/             │ gpt-6.3-astra (High) │ agy Neon (High)        │
│                                 │ • read-only + never  │ • --mode plan --sandbox│
│                                 │ • FE primary         │ • BE primary           │
└─────────────────────────────────┴──────────────────────┴────────────────────────┘
```

*(For Backend-only or Frontend-only tasks, one executor pane sits in the top-right above the side-by-side `astra-<id>` / `neon-<id>` reviewer panes; in Lite mode, only the single cross-vendor reviewer pane opens in the bottom-right unless auto-escalated.)*

## Roles & Permissions

| Role | Model / Effort | Profile / Command | Sandbox & Approval | Responsibility |
|---|---|---|---|---|
| **Commander** | Gemini 4 Neon (High) | Current `agy` session | Never edits app code, installs deps, or approves prompts for user; runs locked `verify_cmds` via `herdr_team.py verify` | Alignment, risk tiering, contracts, deterministic integration gate, rulings, final report |
| **Backend Executor** | `gpt-6.3-astra` (Med / High) | `codex -p sol-exec-med` / `-p sol-exec` | `workspace-write` + `on-request` + `auto_review` + STS | Backend implementation & unit tests |
| **Frontend Executor** | Gemini 4 Neon (Med / High) | `agy --model gemini-4-neon-medium` / `-high --mode auto` | `auto` mode (OS sandbox) + post-run deterministic `scope` audit | Frontend UI, styling, state & tests |
| **Reviewer A** | `gpt-6.3-astra` (High) | `codex -p astra-review` | `read-only` + `never` (bottom-right left pane) | **Primary for Frontend**; continuity, call-chain, data & regression review |
| **Reviewer B** | Gemini 4 Neon (High) | `agy --model gemini-4-neon-high --mode plan --sandbox --settings ~/.gemini/config/skills/herdr-team/profiles/neon-review.settings.json` | Zero-prompt read-only plan mode + sandbox + hard `deny` rules (bottom-right right pane) | **Primary for Backend**; raw user intent + User Decisions, cross-end semantics & adversarial cases |

## Hard Engineering Guarantees (`scripts/herdr_team.py`)

Zero-dependency Python 3 stateless helper CLI bundled with the skill (`skills/herdr-team/scripts/herdr_team.py`):

- **`init`**: Acquires an atomic per-checkout lock (`mkdir` inside `$(git rev-parse --git-path herdr)/lock`, fully compatible with linked `git worktree`s) and snapshots the initial working tree via an isolated `GIT_INDEX_FILE` + `git write-tree` (never touches `.git/index`, skips sensitive untracked files like `.env` and oversized binaries).
- **`snap`**: Computes the current working-tree SHA without mutating the real Git index, used before final `PASS` to ensure delivered code matches the verified and reviewed state.
- **`scope`**: Deterministically checks task-changed files (`baseline_tree -> current_tree`) against per-track `--allow` / `--deny` globs (immediate P0 on boundary or lockfile violations).
- **`verify`**: Executes Commander's locked `verify_cmds` with timeout, raw log capture (`verify-r<n>.log`), true exit code preservation, and pre/post `tree_sha` drift detection (catches codegen/formatter side-effects automatically).
- **`diff`**: Outputs a clean unified `diff.patch` (`baseline_tree -> current_tree`, excluding pre-existing user dirty edits while capturing all newly created files) plus a separate `context.md` companion (round delta, static caller/test hints, skipped files, verify log paths).
- **`sync`**: Maintains a `/tmp/herdr-team/` mirror (`mirror_dir`) synced bidirectionally for `task.md` and one-way for `diff.patch` / `context.md` / `verify-r*.log`, so all `agy` roles (Commander, Frontend, Reviewer B, launched with `--add-dir <mirror_dir>`) never trigger `.git/` file-access approval popups while keeping reboot-safe persistence in `.git/herdr/`.
- **`cleanup` / `unlock`**: Releases the checkout lock and performs verdict-aware cleanup (removes run directory on `PASS`, preserves full evidence on `FAIL` / `INCOMPLETE`).

## Workflow Highlights

1. **Phase 1 — Planning, Routing & Baseline**: Risk-based tiering (plus an optional user-confirmed **Risk-Gated Lite Mode** gated by a hard functional-risk exclusion list, retaining all lock/scope/verify guarantees and auto-escalating to full dual-review on any P0/P1 or excluded-domain hit), disjoint path globs, 1-line shared-resource ownership (ports/DB/lockfiles/codegen), locked `verify_cmds`, 5-part alignment gate, and `task.md` containing the raw user request, **User Decisions** log, contract (`contract_version`), and **Issues Ledger**.
2. **Phase 2 — Parallel Implementation & Scope Audit**: Strict contract discipline (completion reports must echo `contract_version`), safe Herdr lifecycle handling, and mandatory deterministic `scope` verification on both tracks.
3. **Phase 2.5 — Commander-Owned Integration Gate**: Commander runs `herdr_team.py verify` directly; reviewers rely on raw logs, real exit codes, and `pre_tree == post_tree` proof rather than executor self-certification.
4. **Phase 3 — Cross-Model Dual Review & Convergent Fix Loop**: Unified 3-round budget (including Phase 2.5 failures), 1-shot `INCOMPLETE` evidence-completion retry, smart warm-Medium retention for localized round-1 P1s, `deferred-P1` convergence guard from round 2 onward (P0 & regressions always block), and user escalation for unlogged spec-vs-intent disputes.
5. **Phase 4 — Safe Cleanup & Final Report**: Final `snap` state-binding check, verdict-aware cleanup, and concise report awaiting user sign-off (never auto-commits or auto-merges).

## Installation

### Prerequisites
- [Herdr](https://herdr.dev) (`HERDR_ENV=1`) with the `herdr` skill installed (`~/.gemini/config/skills/herdr/SKILL.md`)
- Python 3.9+ (stdlib only)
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
mkdir -p ~/.gemini/config/skills/herdr-team/scripts ~/.gemini/config/skills/herdr-team/profiles
cp skills/herdr-team/SKILL.md ~/.gemini/config/skills/herdr-team/SKILL.md
cp skills/herdr-team/scripts/herdr_team.py ~/.gemini/config/skills/herdr-team/scripts/herdr_team.py
cp skills/herdr-team/profiles/neon-review.settings.json ~/.gemini/config/skills/herdr-team/profiles/neon-review.settings.json
chmod +x ~/.gemini/config/skills/herdr-team/scripts/herdr_team.py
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
