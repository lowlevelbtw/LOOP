#!/usr/bin/env python3
"""Create non-overwriting file snapshots and guarded restores for LOOP."""

import argparse
import hashlib
import json
import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

CHUNK_SIZE = 1024 * 1024
RESTORE_SUFFIX = ".loop-restore-tmp"


def sha256(path):
    """Return the SHA256 digest of a file without loading it all into memory."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as source:
        for chunk in iter(lambda: source.read(CHUNK_SIZE), b""):
            digest.update(chunk)
    return digest.hexdigest()


def reject_symlink_components(root, path, label):
    """Reject lexical traversal and symlinks in every component below root."""
    root = Path(root).resolve(strict=True)
    path = Path(path)
    try:
        relative = path.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"{label} must remain inside its permitted directory") from exc
    if not relative.parts or any(part in {"", ".", ".."} for part in relative.parts):
        raise ValueError(f"{label} contains an invalid path component")
    current = root
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError(f"{label} is a symlink or traverses symlinks")
    return current


def safe_source(workspace, source):
    """Resolve a regular source file and ensure it stays inside the workspace."""
    workspace_path = Path(workspace).resolve(strict=True)
    source_path = Path(source)
    if not source_path.is_absolute():
        source_path = workspace_path / source_path
    source_path = reject_symlink_components(workspace_path, source_path, "source")
    resolved_source = source_path.resolve(strict=True)
    if not resolved_source.is_file() or resolved_source.is_symlink():
        raise ValueError("source must be an existing regular file, not a symlink")

    try:
        relative_source = resolved_source.relative_to(workspace_path)
    except ValueError as exc:
        raise ValueError("source must be inside the workspace") from exc

    if ".loop" in relative_source.parts:
        raise ValueError("refusing to snapshot files inside .loop")

    return workspace_path, resolved_source, relative_source


def _safe_backup_root(workspace):
    """Create and resolve .loop/backups without following symlinked directories."""
    loop_dir = workspace / ".loop"
    backup_root = loop_dir / "backups"

    if loop_dir.is_symlink() or backup_root.is_symlink():
        raise ValueError(".loop and .loop/backups must not be symlinks")

    loop_dir.mkdir(exist_ok=True)
    backup_root.mkdir(exist_ok=True)

    if loop_dir.is_symlink() or backup_root.is_symlink():
        raise ValueError("backup directory became a symlink; refusing snapshot")

    try:
        resolved_root = backup_root.resolve(strict=True)
        resolved_root.relative_to(workspace)
    except (OSError, ValueError) as exc:
        raise ValueError("backup directory must remain inside the workspace") from exc

    return resolved_root


def backup(workspace, source):
    """Create a timestamped snapshot and return its integrity manifest."""
    workspace_path, source_path, relative_source = safe_source(workspace, source)
    backup_root = _safe_backup_root(workspace_path)

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    backup_dir = backup_root / timestamp
    backup_dir.mkdir()  # Refuse collisions; never reuse an existing backup folder.

    # Keep the payload name distinct from manifest.json, even when that is
    # the source file's original name.
    backup_path = backup_dir / "snapshot"
    shutil.copy2(source_path, backup_path)

    original_hash = sha256(source_path)
    backup_hash = sha256(backup_path)
    if original_hash != backup_hash:
        backup_path.unlink(missing_ok=True)
        raise OSError("backup checksum verification failed")

    manifest = {
        "workspace": str(workspace_path),
        "source": str(source_path),
        "relative_source": relative_source.as_posix(),
        "backup": str(backup_path),
        "original_sha256": original_hash,
        "backup_sha256": backup_hash,
        "created_utc": timestamp,
    }
    manifest_path = backup_dir / "manifest.json"
    with manifest_path.open("x", encoding="utf-8") as output:
        json.dump(manifest, output, indent=2)
        output.write("\n")

    return manifest


def _load_manifest(manifest_path):
    """Read a snapshot manifest and reject malformed or incomplete records."""
    manifest_file = Path(manifest_path).resolve(strict=True)
    try:
        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid backup manifest JSON: {exc}") from exc

    if not isinstance(manifest, dict):
        raise ValueError("backup manifest must be a JSON object")

    required = {
        "workspace",
        "source",
        "backup",
        "original_sha256",
        "backup_sha256",
    }
    missing = sorted(required - manifest.keys())
    if missing:
        raise ValueError(f"backup manifest is missing fields: {', '.join(missing)}")

    for field in ("original_sha256", "backup_sha256"):
        value = manifest[field]
        if (
            not isinstance(value, str)
            or len(value) != 64
            or any(char not in "0123456789abcdef" for char in value.lower())
        ):
            raise ValueError(
                f"backup manifest field {field} must be a SHA256 hex digest"
            )
        manifest[field] = value.lower()

    return manifest


def restore(manifest_path, expected_current_sha256):
    """Restore one file only if all paths and hashes still match the manifest."""
    if (
        not isinstance(expected_current_sha256, str)
        or len(expected_current_sha256) != 64
        or any(char not in "0123456789abcdef" for char in expected_current_sha256.lower())
    ):
        raise ValueError("expected current SHA256 must be a 64-character hexadecimal digest")
    expected_current_sha256 = expected_current_sha256.lower()
    manifest = _load_manifest(manifest_path)
    manifest_file = Path(manifest_path).resolve(strict=True)
    workspace = Path(manifest["workspace"]).resolve(strict=True)
    source = Path(manifest["source"])
    backup_path = Path(manifest["backup"])

    # A restore manifest must be stored inside one workspace-local backup
    # snapshot. This is a path/containment check, not cryptographic authentication.
    loop_dir = workspace / ".loop"
    backup_root_path = loop_dir / "backups"
    if loop_dir.is_symlink() or backup_root_path.is_symlink():
        raise ValueError(".loop or .loop/backups is a symlink; refusing restore")
    try:
        backup_root = backup_root_path.resolve(strict=True)
        backup_root.relative_to(workspace)
        relative_manifest = manifest_file.relative_to(backup_root)
    except (OSError, ValueError) as exc:
        raise ValueError(
            "manifest is missing or outside the recorded workspace backup directory; refusing restore"
        ) from exc
    if len(relative_manifest.parts) != 2 or relative_manifest.name != "manifest.json":
        raise ValueError(
            "manifest must be manifest.json inside a workspace-local backup snapshot; refusing restore"
        )

    # Manifest paths are untrusted; reject symlinks in every source component.
    try:
        source = reject_symlink_components(
            workspace, source if source.is_absolute() else workspace / source, "source"
        )
        resolved_source = source.resolve(strict=True)
        relative_source = resolved_source.relative_to(workspace)
    except ValueError as exc:
        if "symlink" in str(exc):
            raise
        raise ValueError(
            "source is missing or outside the recorded workspace; refusing restore"
        ) from exc
    except OSError as exc:
        raise ValueError(
            "source is missing or outside the recorded workspace; refusing restore"
        ) from exc

    if ".loop" in relative_source.parts:
        raise ValueError("refusing to restore a source inside .loop")
    if not resolved_source.is_file():
        raise ValueError("source must be a regular file")

    try:
        backup_path = reject_symlink_components(backup_root, backup_path, "backup")
        resolved_backup = backup_path.resolve(strict=True)
        resolved_backup.relative_to(backup_root)
    except ValueError as exc:
        if "symlink" in str(exc):
            raise
        raise ValueError(
            "backup is missing or outside the recorded workspace backup directory; "
            "refusing restore"
        ) from exc
    except OSError as exc:
        raise ValueError(
            "backup is missing or outside the recorded workspace backup directory; "
            "refusing restore"
        ) from exc

    if not resolved_backup.is_file():
        raise ValueError("backup must be a regular file")
    if resolved_backup.parent != manifest_file.parent:
        raise ValueError("backup must belong to the same snapshot directory as its manifest")
    if sha256(resolved_backup) != manifest["backup_sha256"]:
        raise ValueError("backup checksum mismatch; refusing restore")

    if sha256(resolved_source) != expected_current_sha256:
        raise ValueError(
            "current file checksum differs from --expected-current-sha256; "
            "possible concurrent edit, refusing restore"
        )

    temporary_path = resolved_source.with_name(
        resolved_source.name + RESTORE_SUFFIX
    )
    if temporary_path.exists() or temporary_path.is_symlink():
        raise FileExistsError(
            f"temporary restore path already exists: {temporary_path}"
        )

    # Exclusive creation prevents an existing file or symlink from being overwritten.
    try:
        with resolved_backup.open("rb") as source_file:
            with temporary_path.open("xb") as destination_file:
                shutil.copyfileobj(source_file, destination_file)
        shutil.copystat(resolved_backup, temporary_path)

        if sha256(temporary_path) != manifest["original_sha256"]:
            raise OSError("restored temporary file checksum mismatch")

        source_changed = (
            resolved_source.is_symlink()
            or sha256(resolved_source) != expected_current_sha256
        )
        if source_changed:
            raise ValueError(
                "source changed during restore; possible concurrent edit, "
                "refusing restore"
            )

        os.replace(temporary_path, resolved_source)
    except Exception:
        temporary_path.unlink(missing_ok=True)
        raise

    return {"restored": str(resolved_source), "sha256": sha256(resolved_source)}


def main():
    """Parse CLI arguments, run one operation, and print JSON results."""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    backup_parser = commands.add_parser(
        "backup", help="create a timestamped, non-overwriting snapshot"
    )
    backup_parser.add_argument(
        "source", help="file path, relative to the workspace unless absolute"
    )
    backup_parser.add_argument(
        "--workspace", default=".", help="workspace root (default: current directory)"
    )

    restore_parser = commands.add_parser(
        "restore", help="restore only when the current file hash matches"
    )
    restore_parser.add_argument("manifest", help="path to manifest.json")
    restore_parser.add_argument(
        "--expected-current-sha256",
        required=True,
        help="SHA256 of the current file; protects concurrent edits",
    )

    args = parser.parse_args()
    try:
        if args.command == "backup":
            result = backup(args.workspace, args.source)
        else:
            result = restore(args.manifest, args.expected_current_sha256)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2), file=sys.stderr)
        return 2

    print(json.dumps({"ok": True, **result}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
