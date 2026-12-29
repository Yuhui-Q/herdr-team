#!/usr/bin/env python3
"""Stateless deterministic helper CLI for the herdr-team workflow.

Handles only mechanical, error-prone Git/filesystem operations:
  - init    : acquire atomic checkout lock + capture baseline tree snapshot
  - snap    : compute current working-tree snapshot hash without touching real index
  - scope   : deterministic allow/deny glob audit against task-changed files
  - verify  : run locked verification commands with raw log, real exit code & tree-drift check
  - diff    : write clean unified diff.patch + companion context.md (with caller/test hints)
  - cleanup : release checkout lock and verdict-aware artifact cleanup
  - unlock  : inspect or release a stale checkout lock

Never modifies repository source files or the real Git index.
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

DEFAULT_MAX_UNTRACKED_BYTES = 2 * 1024 * 1024  # 2 MiB
SENSITIVE_NAME_PATTERNS = (
    ".env",
    ".env.*",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "*.jks",
    "id_rsa",
    "id_ed25519",
    "*secret*",
    "*credential*",
)
SENSITIVE_EXCEPTIONS = (
    ".env.example",
    ".env.sample",
    ".env.template",
)


def run_git(
    args: list[str],
    cwd: Path,
    env: dict[str, str] | None = None,
    input_bytes: bytes | None = None,
    check: bool = True,
) -> subprocess.CompletedProcess[bytes]:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        env=env,
        input=input_bytes,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if check and proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"git {' '.join(args)} failed ({proc.returncode}): {err}")
    return proc


def get_repo_paths(start_dir: Path | None = None) -> tuple[Path, Path]:
    cwd = (start_dir or Path.cwd()).resolve()
    top = run_git(["rev-parse", "--show-toplevel"], cwd).stdout.decode().strip()
    repo_root = Path(top).resolve()
    # --git-path resolves per-checkout (works for both normal repos and linked worktrees)
    herdr_rel = run_git(["rev-parse", "--git-path", "herdr"], repo_root).stdout.decode().strip()
    herdr_dir = Path(herdr_rel)
    if not herdr_dir.is_absolute():
        herdr_dir = (repo_root / herdr_dir).resolve()
    return repo_root, herdr_dir


def is_sensitive_untracked(rel_path: str) -> bool:
    name = Path(rel_path).name.lower()
    if any(fnmatch.fnmatch(name, exc) for exc in SENSITIVE_EXCEPTIONS):
        return False
    return any(fnmatch.fnmatch(name, pat) for pat in SENSITIVE_NAME_PATTERNS)


def match_glob(path: str, pattern: str) -> bool:
    """Match a POSIX relative path against a glob supporting '**' segments."""
    norm_path = path.replace("\\", "/").lstrip("./")
    norm_pat = pattern.replace("\\", "/").lstrip("./")
    if norm_pat.endswith("/**"):
        prefix = norm_pat[:-3]
        if norm_path == prefix or norm_path.startswith(prefix + "/"):
            return True
    # Translate glob to regex so '**' spans directory separators and '*' does not
    i, n = 0, len(norm_pat)
    regex_parts: list[str] = ["^"]
    while i < n:
        if norm_pat[i : i + 2] == "**":
            if i + 2 < n and norm_pat[i + 2] == "/":
                regex_parts.append("(?:.*/)?")
                i += 3
            else:
                regex_parts.append(".*")
                i += 2
        elif norm_pat[i] == "*":
            regex_parts.append("[^/]*")
            i += 1
        elif norm_pat[i] == "?":
            regex_parts.append("[^/]")
            i += 1
        else:
            regex_parts.append(re.escape(norm_pat[i]))
            i += 1
    regex_parts.append("$")
    return re.match("".join(regex_parts), norm_path) is not None


def snapshot_tree(
    repo_root: Path,
    max_untracked_bytes: int = DEFAULT_MAX_UNTRACKED_BYTES,
    include_ignored: Iterable[str] = (),
) -> tuple[str, list[dict[str, str]]]:
    """Build a Git tree SHA representing the current working tree via an isolated temp index.

    Never touches the repository's real index. Excludes sensitive or oversized untracked files
    and returns them in skipped_files for full transparency.
    """
    real_index_rel = run_git(["rev-parse", "--git-path", "index"], repo_root).stdout.decode().strip()
    real_index = Path(real_index_rel)
    if not real_index.is_absolute():
        real_index = (repo_root / real_index).resolve()

    fd, tmp_idx_str = tempfile.mkstemp(prefix="herdr-idx-")
    os.close(fd)
    tmp_idx = Path(tmp_idx_str)
    skipped: list[dict[str, str]] = []

    try:
        if real_index.exists():
            shutil.copy2(real_index, tmp_idx)
        else:
            tmp_idx.unlink(missing_ok=True)

        env = os.environ.copy()
        env["GIT_INDEX_FILE"] = str(tmp_idx)

        # 1) Sync tracked files (modifications & deletions) into temp index
        run_git(["add", "-u", "--", "."], repo_root, env=env)

        # 2) Stage safe untracked files into temp index
        untracked_raw = run_git(
            ["ls-files", "--others", "--exclude-standard", "-z"],
            repo_root,
            env=env,
        ).stdout
        untracked = [p.decode("utf-8", errors="surrogateescape") for p in untracked_raw.split(b"\0") if p]

        safe_to_add: list[str] = []
        for rel in untracked:
            full = repo_root / rel
            if not os.path.lexists(full):
                continue
            if is_sensitive_untracked(rel):
                skipped.append({"path": rel, "reason": "sensitive-untracked"})
                continue
            try:
                if not full.is_symlink() and full.is_file():
                    size = full.stat().st_size
                    if size > max_untracked_bytes:
                        skipped.append({"path": rel, "reason": f"oversized-untracked ({size} bytes)"})
                        continue
            except OSError as exc:
                skipped.append({"path": rel, "reason": f"stat-error: {exc}"})
                continue
            safe_to_add.append(rel)

        # 3) Explicitly include requested gitignored verification artifacts if safe & present
        for ign in include_ignored:
            rel = ign.replace("\\", "/").lstrip("./")
            full = repo_root / rel
            if os.path.lexists(full):
                safe_to_add.append(rel)

        if safe_to_add:
            payload = b"\0".join(p.encode("utf-8", errors="surrogateescape") for p in safe_to_add) + b"\0"
            run_git(
                ["add", "--force", "--pathspec-from-file=-", "--pathspec-file-nul"],
                repo_root,
                env=env,
                input_bytes=payload,
            )

        tree_sha = run_git(["write-tree"], repo_root, env=env).stdout.decode().strip()
        return tree_sha, skipped
    finally:
        tmp_idx.unlink(missing_ok=True)


def mirror_dir_for(repo_root: Path, run_id: str) -> Path:
    slug = re.sub(r"[^A-Za-z0-9_.-]+", "_", repo_root.name) or "repo"
    digest = hashlib.sha256(str(repo_root).encode("utf-8")).hexdigest()[:8]
    return Path("/tmp") / "herdr-team" / f"{slug}-{digest}-{run_id}"


def sync_mirror(run_dir: Path, mirror_dir: Path) -> list[str]:
    mirror_dir.parent.mkdir(parents=True, exist_ok=True)
    mirror_dir.mkdir(parents=True, exist_ok=True)
    copied: list[str] = []

    # Sync task.md bidirectionally (newer mtime wins) so agy Commander can edit
    # mirror_dir/task.md without touching .git/, while keeping run_dir/task.md
    # persisted across reboots and readable inside Codex's workspace.
    run_task = run_dir / "task.md"
    mirror_task = mirror_dir / "task.md"
    if mirror_task.is_file() and (
        not run_task.is_file() or mirror_task.stat().st_mtime_ns > run_task.stat().st_mtime_ns
    ):
        shutil.copy2(mirror_task, run_task)
    elif run_task.is_file() and (
        not mirror_task.is_file() or run_task.stat().st_mtime_ns > mirror_task.stat().st_mtime_ns
    ):
        shutil.copy2(run_task, mirror_task)
    if mirror_task.is_file():
        copied.append(str(mirror_task))

    candidates = [run_dir / "diff.patch", run_dir / "context.md", *sorted(run_dir.glob("verify-r*.log"))]
    for src in candidates:
        if src.is_file():
            dst = mirror_dir / src.name
            shutil.copy2(src, dst)
            copied.append(str(dst))
    return copied


def load_baseline_meta(herdr_dir: Path, run_id: str) -> tuple[Path, dict]:
    run_dir = herdr_dir / run_id
    meta_path = run_dir / "baseline.meta.json"
    if not meta_path.exists():
        raise FileNotFoundError(f"Run metadata not found: {meta_path}. Run `init` first.")
    return run_dir, json.loads(meta_path.read_text(encoding="utf-8"))


def diff_name_status(repo_root: Path, tree_a: str, tree_b: str) -> list[dict[str, str]]:
    if tree_a == tree_b:
        return []
    raw = run_git(["diff", "--name-status", "-z", tree_a, tree_b], repo_root).stdout
    tokens = [t.decode("utf-8", errors="replace") for t in raw.split(b"\0") if t]
    items: list[dict[str, str]] = []
    i = 0
    while i < len(tokens):
        status = tokens[i]
        if status.startswith(("R", "C")) and i + 2 < len(tokens):
            items.append({"status": status, "old_path": tokens[i + 1], "path": tokens[i + 2]})
            i += 3
        elif i + 1 < len(tokens):
            items.append({"status": status, "path": tokens[i + 1]})
            i += 2
        else:
            break
    return items


def diff_name_only(repo_root: Path, tree_a: str, tree_b: str) -> list[str]:
    if tree_a == tree_b:
        return []
    raw = run_git(["diff", "--name-only", "-z", tree_a, tree_b], repo_root).stdout
    return [t.decode("utf-8", errors="replace") for t in raw.split(b"\0") if t]


def collect_caller_hints(repo_root: Path, changed_files: list[str], max_lines: int = 60) -> list[str]:
    """Collect lightweight static references/tests for changed stems (helps shell-less Reviewer B)."""
    rg_bin = shutil.which("rg")
    if not rg_bin or not changed_files:
        return []

    stems: list[str] = []
    seen: set[str] = set()
    for path in changed_files[:12]:
        stem = Path(path).stem
        if len(stem) >= 4 and stem not in {"index", "main", "init", "types", "utils", "test", "spec"} and stem not in seen:
            seen.add(stem)
            stems.append(stem)

    if not stems:
        return []

    pattern = "|".join(re.escape(s) for s in stems[:8])
    proc = subprocess.run(
        [
            rg_bin,
            "-n",
            "--no-heading",
            "--max-count",
            "3",
            "--glob",
            "!.git/**",
            "--glob",
            "!node_modules/**",
            "--glob",
            "!dist/**",
            "--glob",
            "!build/**",
            pattern,
            ".",
        ],
        cwd=str(repo_root),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if proc.returncode not in (0, 1):
        return []
    changed_set = set(changed_files)
    lines: list[str] = []
    for raw_line in proc.stdout.decode("utf-8", errors="replace").splitlines():
        clean = raw_line.lstrip("./")
        file_part = clean.split(":", 1)[0]
        if file_part in changed_set:
            continue
        lines.append(clean[:180])
        if len(lines) >= max_lines:
            break
    return lines


def cmd_init(args: argparse.Namespace) -> int:
    repo_root, herdr_dir = get_repo_paths()
    herdr_dir.mkdir(parents=True, exist_ok=True)
    lock_dir = herdr_dir / "lock"
    owner_file = lock_dir / "owner.json"

    try:
        os.mkdir(lock_dir)
    except FileExistsError:
        owner = {}
        if owner_file.exists():
            try:
                owner = json.loads(owner_file.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                owner = {"raw": owner_file.read_text(encoding="utf-8", errors="replace")}
        result = {
            "ok": False,
            "error": "checkout_locked",
            "lock_dir": str(lock_dir),
            "owner": owner,
            "hint": (
                "Another write workflow holds this checkout lock. Verify whether it is still alive "
                "(`herdr agent get ...`), release a stale lock via `herdr_team.py unlock --force`, "
                "or isolate a parallel task using `herdr worktree`."
            ),
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 2

    now = datetime.now(timezone.utc).isoformat()
    owner_info = {
        "run_id": args.run_id,
        "pid": os.getpid(),
        "herdr_tab_id": os.environ.get("HERDR_TAB_ID", ""),
        "herdr_pane_id": os.environ.get("HERDR_PANE_ID", ""),
        "created_at": now,
    }
    try:
        owner_file.write_text(json.dumps(owner_info, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        head_proc = run_git(["rev-parse", "HEAD"], repo_root, check=False)
        base_commit = head_proc.stdout.decode().strip() if head_proc.returncode == 0 else "UNBORN"

        status_raw = run_git(["--no-optional-locks", "status", "--short", "-uall"], repo_root).stdout.decode(
            "utf-8", errors="replace"
        )
        preexisting_dirty = [line for line in status_raw.splitlines() if line.strip()]

        max_bytes = int(args.max_untracked_mb * 1024 * 1024)
        baseline_tree, skipped = snapshot_tree(
            repo_root,
            max_untracked_bytes=max_bytes,
            include_ignored=args.include_ignored,
        )

        run_dir = herdr_dir / args.run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        mirror_dir = mirror_dir_for(repo_root, args.run_id)
        mirror_dir.parent.mkdir(parents=True, exist_ok=True)
        mirror_dir.mkdir(parents=True, exist_ok=True)
        meta = {
            "run_id": args.run_id,
            "repo_root": str(repo_root),
            "run_dir": str(run_dir),
            "mirror_dir": str(mirror_dir),
            "created_at": now,
            "base_commit": base_commit,
            "baseline_tree": baseline_tree,
            "max_untracked_bytes": max_bytes,
            "include_ignored": list(args.include_ignored),
            "preexisting_dirty": preexisting_dirty,
            "skipped_files": skipped,
        }
        (run_dir / "baseline.meta.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    except Exception:
        shutil.rmtree(lock_dir, ignore_errors=True)
        raise

    out = {
        "ok": True,
        **meta,
        "task_file": str(run_dir / "task.md"),
        "diff_file": str(run_dir / "diff.patch"),
        "context_file": str(run_dir / "context.md"),
        "mirror_task_file": str(mirror_dir / "task.md"),
        "mirror_diff_file": str(mirror_dir / "diff.patch"),
        "mirror_context_file": str(mirror_dir / "context.md"),
        "lock_dir": str(lock_dir),
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def cmd_snap(args: argparse.Namespace) -> int:
    repo_root, herdr_dir = get_repo_paths()
    include_ignored = list(args.include_ignored)
    max_bytes = int(args.max_untracked_mb * 1024 * 1024)
    baseline_tree = None

    if args.run_id:
        _, meta = load_baseline_meta(herdr_dir, args.run_id)
        baseline_tree = meta["baseline_tree"]
        max_bytes = meta.get("max_untracked_bytes", max_bytes)
        if not include_ignored:
            include_ignored = meta.get("include_ignored", [])

    tree_sha, skipped = snapshot_tree(repo_root, max_untracked_bytes=max_bytes, include_ignored=include_ignored)
    out: dict = {
        "ok": True,
        "tree_sha": tree_sha,
        "skipped_files": skipped,
    }
    if baseline_tree:
        changed = diff_name_status(repo_root, baseline_tree, tree_sha)
        out["baseline_tree"] = baseline_tree
        out["changed_from_baseline"] = baseline_tree != tree_sha
        out["changed_files"] = changed
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def cmd_scope(args: argparse.Namespace) -> int:
    repo_root, herdr_dir = get_repo_paths()
    _, meta = load_baseline_meta(herdr_dir, args.run_id)
    ref_tree = args.since_tree or meta["baseline_tree"]
    current_tree, skipped = snapshot_tree(
        repo_root,
        max_untracked_bytes=meta.get("max_untracked_bytes", DEFAULT_MAX_UNTRACKED_BYTES),
        include_ignored=meta.get("include_ignored", []),
    )
    changed = diff_name_only(repo_root, ref_tree, current_tree)

    in_scope: list[str] = []
    out_of_scope: list[str] = []
    denied: list[str] = []

    for path in changed:
        if any(match_glob(path, pat) for pat in args.deny):
            denied.append(path)
        elif any(match_glob(path, pat) for pat in args.allow):
            in_scope.append(path)
        else:
            out_of_scope.append(path)

    ok = (not out_of_scope) and (not denied)
    out = {
        "ok": ok,
        "ref_tree": ref_tree,
        "current_tree": current_tree,
        "in_scope": in_scope,
        "out_of_scope": out_of_scope,
        "denied": denied,
        "skipped_files": skipped,
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if ok else 3


def cmd_verify(args: argparse.Namespace) -> int:
    repo_root, herdr_dir = get_repo_paths()
    run_dir, meta = load_baseline_meta(herdr_dir, args.run_id)
    max_bytes = meta.get("max_untracked_bytes", DEFAULT_MAX_UNTRACKED_BYTES)
    include_ignored = meta.get("include_ignored", [])

    pre_tree, pre_skipped = snapshot_tree(repo_root, max_untracked_bytes=max_bytes, include_ignored=include_ignored)
    log_path = run_dir / f"verify-r{args.round}.log"

    results: list[dict] = []
    all_passed = True

    with log_path.open("w", encoding="utf-8") as lf:
        lf.write(f"# herdr-team verify | run_id={args.run_id} | round={args.round}\n")
        lf.write(f"# pre_tree={pre_tree}\n")
        lf.write(f"# started_at={datetime.now(timezone.utc).isoformat()}\n\n")

        for idx, cmd in enumerate(args.cmd, start=1):
            lf.write(f"=== [{idx}/{len(args.cmd)}] $ {cmd} ===\n")
            lf.flush()
            t0 = time.monotonic()
            timed_out = False
            try:
                proc = subprocess.run(
                    cmd,
                    shell=True,
                    cwd=str(repo_root),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    timeout=args.timeout,
                )
                rc = proc.returncode
                output = proc.stdout.decode("utf-8", errors="replace")
            except subprocess.TimeoutExpired as exc:
                timed_out = True
                rc = 124
                raw_out = exc.stdout or b""
                if isinstance(raw_out, bytes):
                    output = raw_out.decode("utf-8", errors="replace")
                else:
                    output = str(raw_out)
                output += f"\n[herdr-team] COMMAND TIMED OUT after {args.timeout}s\n"

            elapsed = round(time.monotonic() - t0, 2)
            lf.write(output)
            if not output.endswith("\n"):
                lf.write("\n")
            lf.write(f"--- exit_code={rc} timed_out={timed_out} duration_s={elapsed} ---\n\n")
            lf.flush()

            results.append(
                {
                    "cmd": cmd,
                    "exit_code": rc,
                    "timed_out": timed_out,
                    "duration_s": elapsed,
                }
            )
            if rc != 0:
                all_passed = False
                if args.fail_fast:
                    break

        post_tree, post_skipped = snapshot_tree(
            repo_root,
            max_untracked_bytes=max_bytes,
            include_ignored=include_ignored,
        )
        drifted_files = diff_name_status(repo_root, pre_tree, post_tree)
        tree_drifted = pre_tree != post_tree

        lf.write(f"# post_tree={post_tree}\n")
        lf.write(f"# tree_drifted={tree_drifted}\n")
        if drifted_files:
            lf.write("# drifted_files=" + json.dumps(drifted_files, ensure_ascii=False) + "\n")

    mirror_dir = Path(meta.get("mirror_dir") or mirror_dir_for(repo_root, args.run_id))
    sync_mirror(run_dir, mirror_dir)

    out = {
        "ok": all_passed and (not tree_drifted),
        "passed": all_passed,
        "tree_drifted": tree_drifted,
        "pre_tree": pre_tree,
        "post_tree": post_tree,
        "drifted_files": drifted_files,
        "log_file": str(log_path),
        "mirror_log_file": str(mirror_dir / log_path.name),
        "commands": results,
        "skipped_files": post_skipped or pre_skipped,
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    if not all_passed:
        return 4
    if tree_drifted:
        return 5
    return 0


def cmd_diff(args: argparse.Namespace) -> int:
    repo_root, herdr_dir = get_repo_paths()
    run_dir, meta = load_baseline_meta(herdr_dir, args.run_id)
    baseline_tree = meta["baseline_tree"]
    max_bytes = meta.get("max_untracked_bytes", DEFAULT_MAX_UNTRACKED_BYTES)
    include_ignored = args.include_ignored or meta.get("include_ignored", [])

    current_tree, skipped = snapshot_tree(
        repo_root,
        max_untracked_bytes=max_bytes,
        include_ignored=include_ignored,
    )

    patch_bytes = run_git(["diff", "--binary", baseline_tree, current_tree], repo_root).stdout
    diff_path = run_dir / "diff.patch"
    diff_path.write_bytes(patch_bytes)

    changed_items = diff_name_status(repo_root, baseline_tree, current_tree)
    changed_paths = [item["path"] for item in changed_items]
    round_delta = diff_name_status(repo_root, args.since_tree, current_tree) if args.since_tree else []
    caller_hints = collect_caller_hints(repo_root, changed_paths)
    verify_logs = sorted(str(p) for p in run_dir.glob("verify-r*.log"))

    ctx_lines = [
        f"# Review Context Companion (run_id: {args.run_id})",
        "",
        f"- `base_commit`: `{meta['base_commit']}`",
        f"- `baseline_tree`: `{baseline_tree}`",
        f"- `current_tree`: `{current_tree}`",
        f"- `diff_file`: `{diff_path}` (pure unified task delta: `baseline_tree -> current_tree`, excluding pre-existing user dirty edits)",
        "",
        "## Task-Changed Files (`baseline_tree -> current_tree`)",
    ]
    if changed_items:
        for item in changed_items:
            if "old_path" in item:
                ctx_lines.append(f"- `{item['status']}` `{item['old_path']}` -> `{item['path']}`")
            else:
                ctx_lines.append(f"- `{item['status']}` `{item['path']}`")
    else:
        ctx_lines.append("- *(none)*")

    if args.since_tree:
        ctx_lines.extend(["", f"## Current-Round Delta (`{args.since_tree[:12]} -> {current_tree[:12]}`)"])
        if round_delta:
            for item in round_delta:
                ctx_lines.append(f"- `{item['status']}` `{item['path']}`")
        else:
            ctx_lines.append("- *(no file changes since previous round)*")

    if meta.get("preexisting_dirty"):
        ctx_lines.extend(["", "## Pre-existing User Dirty Files at Init (Excluded from Task Delta)"])
        for line in meta["preexisting_dirty"]:
            ctx_lines.append(f"- `{line}`")

    if skipped:
        ctx_lines.extend(["", "## Skipped Untracked Files (Sensitive or Oversized)"])
        for s in skipped:
            ctx_lines.append(f"- `{s['path']}` ({s['reason']})")

    if verify_logs:
        ctx_lines.extend(["", "## Verification Logs (Raw Exit Code & Output)"])
        for vp in verify_logs:
            ctx_lines.append(f"- `{vp}`")

    if caller_hints:
        ctx_lines.extend(["", "## Static Caller / Reference Hints"])
        for hint in caller_hints:
            ctx_lines.append(f"- `{hint}`")

    context_path = run_dir / "context.md"
    context_path.write_text("\n".join(ctx_lines) + "\n", encoding="utf-8")

    mirror_dir = Path(meta.get("mirror_dir") or mirror_dir_for(repo_root, args.run_id))
    sync_mirror(run_dir, mirror_dir)
    mirror_verify_logs = sorted(str(p) for p in mirror_dir.glob("verify-r*.log"))

    out = {
        "ok": True,
        "baseline_tree": baseline_tree,
        "current_tree": current_tree,
        "diff_file": str(diff_path),
        "context_file": str(context_path),
        "mirror_dir": str(mirror_dir),
        "mirror_diff_file": str(mirror_dir / "diff.patch"),
        "mirror_context_file": str(mirror_dir / "context.md"),
        "mirror_verify_logs": mirror_verify_logs,
        "changed_count": len(changed_items),
        "changed_files": changed_items,
        "round_delta_files": round_delta,
        "verify_logs": verify_logs,
        "skipped_files": skipped,
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def release_lock(herdr_dir: Path, run_id: str | None, force: bool) -> dict:
    lock_dir = herdr_dir / "lock"
    owner_file = lock_dir / "owner.json"
    if not lock_dir.exists():
        return {"lock_released": False, "reason": "not_locked"}

    owner = {}
    if owner_file.exists():
        try:
            owner = json.loads(owner_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            owner = {}

    owner_run = owner.get("run_id")
    if not force and run_id and owner_run and owner_run != run_id:
        return {
            "lock_released": False,
            "reason": "owned_by_different_run",
            "owner": owner,
        }

    shutil.rmtree(lock_dir, ignore_errors=True)
    return {"lock_released": True, "previous_owner": owner}


def cmd_sync(args: argparse.Namespace) -> int:
    repo_root, herdr_dir = get_repo_paths()
    run_dir, meta = load_baseline_meta(herdr_dir, args.run_id)
    mirror_dir = Path(meta.get("mirror_dir") or mirror_dir_for(repo_root, args.run_id))
    copied = sync_mirror(run_dir, mirror_dir)
    out = {
        "ok": True,
        "run_dir": str(run_dir),
        "mirror_dir": str(mirror_dir),
        "run_task_file": str(run_dir / "task.md"),
        "mirror_task_file": str(mirror_dir / "task.md"),
        "files": copied,
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def cmd_cleanup(args: argparse.Namespace) -> int:
    repo_root, herdr_dir = get_repo_paths()
    run_dir = herdr_dir / args.run_id
    mirror_dir = mirror_dir_for(repo_root, args.run_id)
    meta_path = run_dir / "baseline.meta.json"
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if meta.get("mirror_dir"):
                mirror_dir = Path(meta["mirror_dir"])
        except json.JSONDecodeError:
            pass
    lock_res = release_lock(herdr_dir, args.run_id, args.force_unlock)

    removed_run_dir = False
    removed_mirror_dir = False
    if args.verdict == "PASS" and run_dir.exists():
        shutil.rmtree(run_dir)
        removed_run_dir = True
    if args.verdict == "PASS" and mirror_dir.exists():
        shutil.rmtree(mirror_dir, ignore_errors=True)
        removed_mirror_dir = True

    out = {
        "ok": True,
        "run_id": args.run_id,
        "verdict": args.verdict,
        "removed_run_dir": removed_run_dir,
        "removed_mirror_dir": removed_mirror_dir,
        "preserved_run_dir": str(run_dir) if (not removed_run_dir and run_dir.exists()) else None,
        **lock_res,
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def cmd_unlock(args: argparse.Namespace) -> int:
    _, herdr_dir = get_repo_paths()
    res = release_lock(herdr_dir, args.run_id, args.force)
    ok = res.get("lock_released", False) or res.get("reason") == "not_locked"
    print(json.dumps({"ok": ok, **res}, ensure_ascii=False, indent=2))
    return 0 if ok else 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Stateless helper CLI for herdr-team.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Acquire checkout lock and capture baseline tree snapshot.")
    p_init.add_argument("--run-id", required=True)
    p_init.add_argument("--max-untracked-mb", type=float, default=2.0)
    p_init.add_argument("--include-ignored", action="append", default=[])
    p_init.set_defaults(func=cmd_init)

    p_snap = sub.add_parser("snap", help="Compute current working-tree snapshot SHA.")
    p_snap.add_argument("--run-id", default=None)
    p_snap.add_argument("--max-untracked-mb", type=float, default=2.0)
    p_snap.add_argument("--include-ignored", action="append", default=[])
    p_snap.set_defaults(func=cmd_snap)

    p_scope = sub.add_parser("scope", help="Check changed files against allow/deny globs.")
    p_scope.add_argument("--run-id", required=True)
    p_scope.add_argument("--allow", action="append", required=True)
    p_scope.add_argument("--deny", action="append", default=[])
    p_scope.add_argument("--since-tree", default=None)
    p_scope.set_defaults(func=cmd_scope)

    p_verify = sub.add_parser("verify", help="Run verification commands with raw log & tree-drift check.")
    p_verify.add_argument("--run-id", required=True)
    p_verify.add_argument("--round", type=int, default=0)
    p_verify.add_argument("--timeout", type=int, default=300)
    p_verify.add_argument("--fail-fast", action="store_true")
    p_verify.add_argument("--cmd", action="append", required=True)
    p_verify.set_defaults(func=cmd_verify)

    p_diff = sub.add_parser("diff", help="Write clean diff.patch and companion context.md.")
    p_diff.add_argument("--run-id", required=True)
    p_diff.add_argument("--since-tree", default=None)
    p_diff.add_argument("--include-ignored", action="append", default=[])
    p_diff.set_defaults(func=cmd_diff)

    p_sync = sub.add_parser("sync", help="Mirror task/diff/context/verify logs to /tmp for agy agents.")
    p_sync.add_argument("--run-id", required=True)
    p_sync.set_defaults(func=cmd_sync)

    p_clean = sub.add_parser("cleanup", help="Release lock and run verdict-aware cleanup.")
    p_clean.add_argument("--run-id", required=True)
    p_clean.add_argument("--verdict", choices=("PASS", "FAIL", "INCOMPLETE"), default="FAIL")
    p_clean.add_argument("--force-unlock", action="store_true")
    p_clean.set_defaults(func=cmd_cleanup)

    p_unlock = sub.add_parser("unlock", help="Release a stale checkout lock.")
    p_unlock.add_argument("--run-id", default=None)
    p_unlock.add_argument("--force", action="store_true")
    p_unlock.set_defaults(func=cmd_unlock)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        return args.func(args)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
