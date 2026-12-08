#!/usr/bin/env python3
"""Conservative Git worktree helper for LOOP task isolation.

All mutating operations are dry-run unless --apply is supplied. The helper
never force-removes a worktree, deletes branches, merges changes, or overwrites
an existing path.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


class WorktreeError(RuntimeError):
    pass


def _run_git(args: list[str], cwd: Path, *, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        ["git", *args], cwd=str(cwd), text=True, capture_output=True, check=False
    )
    if check and result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip() or f"git exited {result.returncode}"
        raise WorktreeError(detail)
    return result


def _validate_id(value: str, field: str) -> str:
    if not isinstance(value, str) or not ID_RE.fullmatch(value) or value in {".", ".."}:
        raise WorktreeError(f"{field} must be 1-64 letters, numbers, dots, underscores or hyphens")
    return value


def _validate_ref(value: str) -> str:
    if not isinstance(value, str) or not value or value.startswith("-") or any(c.isspace() for c in value):
        raise WorktreeError("base ref is empty or contains unsafe characters")
    if ".." in value or "@{" in value or "//" in value or value.endswith(("/", ".", ".lock")):
        raise WorktreeError("base ref is not a safe Git reference")
    return value


def _repo_root(repo: Path) -> Path:
    result = _run_git(["rev-parse", "--show-toplevel"], repo)
    root = Path(result.stdout.strip()).resolve()
    if not root.is_dir():
        raise WorktreeError("Git repository root does not exist")
    return root


def _git_common_dir(root: Path) -> Path:
    raw = _run_git(["rev-parse", "--git-common-dir"], root).stdout.strip()
    candidate = Path(raw)
    common = (root / candidate).resolve() if not candidate.is_absolute() else candidate.resolve()
    if not common.is_dir():
        raise WorktreeError("Git common directory does not exist")
    return common


def managed_worktree_path(root: Path, run_id: str, task_id: str) -> Path:
    run_id = _validate_id(run_id, "run_id")
    task_id = _validate_id(task_id, "task_id")
    base = _git_common_dir(root) / "loop-orchestrator" / "worktrees"
    path = base / run_id / task_id
    resolved = path.resolve(strict=False)
    if not resolved.is_relative_to(_git_common_dir(root)):
        raise WorktreeError("managed worktree path escapes the Git common directory")
    current = _git_common_dir(root)
    for part in ("loop-orchestrator", "worktrees", run_id, task_id):
        current = current / part
        if current.is_symlink():
            raise WorktreeError(f"refusing symlink in managed worktree path: {current}")
    return path


def _list_worktrees(root: Path) -> list[dict[str, Any]]:
    result = _run_git(["worktree", "list", "--porcelain"], root)
    records: list[dict[str, Any]] = []
    current: dict[str, Any] = {}
    for line in result.stdout.splitlines() + [""]:
        if not line:
            if current:
                if "path" in current:
                    records.append(current)
                current = {}
            continue
        key, _, value = line.partition(" ")
        if key == "worktree":
            current["path"] = str(Path(value).resolve())
        elif key == "HEAD":
            current["head"] = value
        elif key == "branch":
            current["branch"] = value.removeprefix("refs/heads/")
        elif key == "detached":
            current["detached"] = True
        elif key == "locked":
            current["locked"] = value or True
        elif key == "prunable":
            current["prunable"] = value or True
    return records


def add_worktree(repo: Path, run_id: str, task_id: str, base_ref: str = "HEAD", *, apply: bool = False) -> dict[str, Any]:
    root = _repo_root(repo)
    path = managed_worktree_path(root, run_id, task_id)
    run_id = _validate_id(run_id, "run_id")
    task_id = _validate_id(task_id, "task_id")
    base_ref = _validate_ref(base_ref)
    branch = f"loop/{run_id}/{task_id}"
    check_branch = _run_git(["check-ref-format", "--branch", branch], root, check=False)
    if check_branch.returncode != 0:
        raise WorktreeError("generated branch name is not valid")
    resolved_base = _run_git(["rev-parse", "--verify", "--end-of-options", f"{base_ref}^{{commit}}"], root).stdout.strip()
    if path.exists() or path.is_symlink():
        raise WorktreeError(f"target worktree path already exists: {path}")
    branch_check = _run_git(["show-ref", "--verify", "--quiet", f"refs/heads/{branch}"], root, check=False)
    if branch_check.returncode == 0:
        raise WorktreeError(f"branch already exists; refusing to reuse it: {branch}")
    command = ["git", "worktree", "add", "-b", branch, str(path), resolved_base]
    if not apply:
        return {"action": "add", "applied": False, "path": str(path), "branch": branch, "base_commit": resolved_base, "command": command}
    common_dir = _git_common_dir(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.parent.is_symlink() or not path.parent.resolve().is_relative_to(common_dir):
        raise WorktreeError("worktree parent escaped Git common directory after creation")
    _run_git(["worktree", "add", "-b", branch, str(path), resolved_base], root)
    return {"action": "add", "applied": True, "path": str(path), "branch": branch, "base_commit": resolved_base}


def inspect_worktrees(repo: Path, run_id: str | None = None) -> list[dict[str, Any]]:
    root = _repo_root(repo)
    base = (_git_common_dir(root) / "loop-orchestrator" / "worktrees").resolve()
    records = _list_worktrees(root)
    filtered = []
    for record in records:
        path = Path(record["path"])
        if not path.is_relative_to(base):
            continue
        if run_id is not None and path.parts[-2] != _validate_id(run_id, "run_id"):
            continue
        status = _run_git(["status", "--porcelain", "--untracked-files=all", "--ignored"], path)
        record["clean_including_ignored"] = status.stdout == ""
        record["has_changes"] = status.stdout != ""
        filtered.append(record)
    return filtered


def remove_worktree(repo: Path, run_id: str, task_id: str, *, apply: bool = False) -> dict[str, Any]:
    root = _repo_root(repo)
    path = managed_worktree_path(root, run_id, task_id).resolve(strict=False)
    managed_base = (_git_common_dir(root) / "loop-orchestrator" / "worktrees").resolve()
    if path == root or not path.is_relative_to(managed_base):
        raise WorktreeError("refusing to remove a path outside the managed worktree directory")
    registered = {record["path"]: record for record in _list_worktrees(root)}
    record = registered.get(str(path))
    if record is None:
        raise WorktreeError("target is not a registered Git worktree")
    expected_branch = f"loop/{_validate_id(run_id, 'run_id')}/{_validate_id(task_id, 'task_id')}"
    if record.get("branch") != expected_branch:
        raise WorktreeError(
            f"refusing to remove worktree on unexpected branch: "
            f"{record.get('branch')!r}; expected {expected_branch!r}"
        )
    status = _run_git(["status", "--porcelain", "--untracked-files=all", "--ignored"], path)
    if status.stdout:
        raise WorktreeError("worktree is not clean (including ignored files); preserve it and reconcile manually")
    command = ["git", "worktree", "remove", str(path)]
    if not apply:
        return {"action": "remove", "applied": False, "path": str(path), "command": command, "branch_preserved": True}
    _run_git(["worktree", "remove", str(path)], root)
    return {"action": "remove", "applied": True, "path": str(path), "branch_preserved": True}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("add", "list", "remove"))
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--run-id")
    parser.add_argument("--task-id")
    parser.add_argument("--base-ref", default="HEAD")
    parser.add_argument("--apply", action="store_true", help="perform the mutation; default is dry-run")
    args = parser.parse_args(argv)
    try:
        if args.action == "add":
            if not args.run_id or not args.task_id:
                raise WorktreeError("add requires --run-id and --task-id")
            result = add_worktree(args.repo, args.run_id, args.task_id, args.base_ref, apply=args.apply)
        elif args.action == "remove":
            if not args.run_id or not args.task_id:
                raise WorktreeError("remove requires --run-id and --task-id")
            result = remove_worktree(args.repo, args.run_id, args.task_id, apply=args.apply)
        else:
            result = {"worktrees": inspect_worktrees(args.repo, args.run_id)}
        print(json.dumps(result, indent=2))
        return 0
    except (OSError, WorktreeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())