#!/usr/bin/env python3
"""Opt-in, project-scoped memory with evidence references and expiry.

Memory is plain JSON on disk, is not encrypted, and must contain only facts the
user explicitly approved for this project. It is context, never authority.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import json
import os
import re
import subprocess
import sys
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
SECRET_PATTERNS = [
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----", re.IGNORECASE),
    re.compile(r"\b(?:sk-[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{20,})\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\b(?:api[_-]?key|password|secret)\s*[:=]\s*['\"]?[^\s'\"]{8,}", re.IGNORECASE),
]


class MemoryError(ValueError):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _parse_time(value: str) -> datetime:
    if not isinstance(value, str):
        raise MemoryError("timestamp must be a string")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise MemoryError(f"invalid ISO-8601 timestamp: {value}") from exc
    if parsed.tzinfo is None:
        raise MemoryError("timestamp must include a timezone")
    return parsed.astimezone(timezone.utc)


def _validate_id(value: str) -> str:
    if not isinstance(value, str) or not ID_RE.fullmatch(value) or value in {".", ".."}:
        raise MemoryError("project_id must be 1-64 safe letters, numbers, dots, underscores or hyphens")
    return value


def memory_path(project_root: Path, project_id: str) -> Path:
    root = project_root.resolve()
    project_id = _validate_id(project_id)
    result = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=str(root), text=True, capture_output=True, check=False)
    if result.returncode != 0:
        raise MemoryError("project memory currently requires a Git-backed project root")
    repo_root = Path(result.stdout.strip()).resolve()
    common_result = subprocess.run(["git", "rev-parse", "--git-common-dir"], cwd=str(repo_root), text=True, capture_output=True, check=False)
    if common_result.returncode != 0:
        raise MemoryError("could not locate Git common directory")
    common = Path(common_result.stdout.strip())
    common_dir = (repo_root / common).resolve() if not common.is_absolute() else common.resolve()
    if not common_dir.is_dir():
        raise MemoryError("Git common directory does not exist")
    target = common_dir / "loop-orchestrator" / "memory" / project_id / "entries.json"
    if target.is_symlink():
        raise MemoryError("refusing a symlinked memory file")
    if not target.resolve(strict=False).is_relative_to(common_dir):
        raise MemoryError("memory path escapes the Git common directory")
    for component in (common_dir / "loop-orchestrator", common_dir / "loop-orchestrator" / "memory", common_dir / "loop-orchestrator" / "memory" / project_id):
        if component.exists() and component.is_symlink():
            raise MemoryError(f"refusing symlink in memory path: {component}")
    return target


def _empty_store(project_id: str) -> dict[str, Any]:
    return {"schema_version": 1, "project_id": project_id, "entries": []}


def _read_store(path: Path, project_id: str) -> dict[str, Any]:
    if not path.exists():
        return _empty_store(project_id)
    try:
        store = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise MemoryError("memory file is unreadable or malformed; original was preserved") from exc
    if not isinstance(store, dict) or store.get("schema_version") != 1 or store.get("project_id") != project_id or not isinstance(store.get("entries"), list):
        raise MemoryError("memory file has an unsupported or mismatched structure; original was preserved")
    for entry in store["entries"]:
        if not isinstance(entry, dict) or not isinstance(entry.get("memory_id"), str) or not isinstance(entry.get("content"), str):
            raise MemoryError("memory entry is malformed; original was preserved")
    return store


@contextmanager
def _exclusive_lock(lock_path: Path):
    token = uuid.uuid4().hex
    try:
        fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError as exc:
        raise MemoryError("memory lock already exists; do not delete it until ownership is reconciled") from exc
    try:
        with os.fdopen(fd, "w", encoding="ascii") as stream:
            stream.write(token)
            stream.flush()
            os.fsync(stream.fileno())
        yield
    finally:
        try:
            if lock_path.read_text(encoding="ascii") == token:
                lock_path.unlink()
        except FileNotFoundError:
            pass


def _write_store(path: Path, store: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=".entries-", suffix=".tmp", dir=str(path.parent))
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(store, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.chmod(temp_path, 0o600)
        except OSError:
            pass
        os.replace(temp_path, path)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    finally:
        if temp_path.exists():
            temp_path.unlink()


def add_memory(
    project_root: Path,
    project_id: str,
    content: str,
    source_evidence_ids: list[str],
    expires_at: str,
    *,
    user_approved: bool,
    non_sensitive_confirmed: bool,
) -> dict[str, Any]:
    project_id = _validate_id(project_id)
    if not user_approved or not non_sensitive_confirmed:
        raise MemoryError("saving memory requires --user-approved and --non-sensitive-confirmed")
    if not isinstance(content, str) or not content.strip() or len(content) > 4000:
        raise MemoryError("content must contain 1-4000 characters")
    if any(pattern.search(content) for pattern in SECRET_PATTERNS):
        raise MemoryError("content resembles a credential; do not store secrets in project memory")
    if not isinstance(source_evidence_ids, list) or not source_evidence_ids or any(not isinstance(item, str) or not item.strip() for item in source_evidence_ids):
        raise MemoryError("at least one non-empty source_evidence_id is required")
    now = _now()
    expiry = _parse_time(expires_at)
    if expiry <= now:
        raise MemoryError("expires_at must be in the future")
    if expiry > now + timedelta(days=365):
        raise MemoryError("project memory expiry cannot be more than one year away; review it sooner")

    path = memory_path(project_root, project_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    with _exclusive_lock(path.with_suffix(".lock")):
        store = _read_store(path, project_id)
        entry = {
            "memory_id": "mem-" + uuid.uuid4().hex,
            "project_id": project_id,
            "scope": "project",
            "content": content.strip(),
            "source_evidence_ids": sorted(set(source_evidence_ids)),
            "created_at": now.isoformat().replace("+00:00", "Z"),
            "approved_at": now.isoformat().replace("+00:00", "Z"),
            "expires_at": expiry.isoformat().replace("+00:00", "Z"),
            "status": "active",
        }
        store["entries"].append(entry)
        _write_store(path, store)
    return {key: value for key, value in entry.items() if key != "content"} | {"content": entry["content"], "path": str(path)}


def search_memory(project_root: Path, project_id: str, query: str = "") -> list[dict[str, Any]]:
    project_id = _validate_id(project_id)
    path = memory_path(project_root, project_id)
    store = _read_store(path, project_id)
    terms = {term.casefold() for term in re.findall(r"[\w-]+", query) if term}
    now = _now()
    results = []
    for entry in store["entries"]:
        if entry.get("status") != "active":
            continue
        try:
            if _parse_time(entry.get("expires_at", "")) <= now:
                continue
        except MemoryError:
            continue
        content = entry.get("content", "")
        if terms and not terms.issubset({term.casefold() for term in re.findall(r"[\w-]+", content)}):
            continue
        results.append(entry)
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    add = sub.add_parser("add")
    add.add_argument("--project-root", type=Path, default=Path.cwd())
    add.add_argument("--project-id", required=True)
    add.add_argument("--content", required=True)
    add.add_argument("--source-evidence-id", action="append", required=True)
    add.add_argument("--expires-at", required=True)
    add.add_argument("--user-approved", action="store_true")
    add.add_argument("--non-sensitive-confirmed", action="store_true")
    search = sub.add_parser("search")
    search.add_argument("--project-root", type=Path, default=Path.cwd())
    search.add_argument("--project-id", required=True)
    search.add_argument("--query", default="")
    args = parser.parse_args(argv)
    try:
        if args.command == "add":
            result = add_memory(
                args.project_root, args.project_id, args.content, args.source_evidence_id, args.expires_at,
                user_approved=args.user_approved, non_sensitive_confirmed=args.non_sensitive_confirmed,
            )
            print(json.dumps(result, indent=2))
        else:
            print(json.dumps({"entries": search_memory(args.project_root, args.project_id, args.query)}, indent=2))
        return 0
    except (OSError, MemoryError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())