#!/usr/bin/env python3
"""Validate persisted LOOP run state using Python's standard library only.

This is a consistency checker, not a security boundary or proof of external truth.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any, Iterable

SCHEMA_VERSION = 1
SAFE_INTEGER = 9_007_199_254_740_991
TASK_STATUSES = {
    "PLANNED", "READY", "RUNNING", "AWAITING_VERIFICATION", "VERIFIED",
    "STALE", "BLOCKED", "FAILED", "UNCERTAIN", "CANCELLED",
}
RUN_TRANSITIONS = {
    "INITIALIZING": {"ACTIVE", "NEEDS_USER", "BLOCKED", "FAILED", "CANCELLED"},
    "ACTIVE": {"PAUSED", "NEEDS_USER", "BLOCKED", "COMPLETED", "PARTIAL", "FAILED", "UNCERTAIN", "CANCELLED"},
    "PAUSED": {"ACTIVE", "CANCELLED"},
    "NEEDS_USER": {"ACTIVE", "PAUSED", "BLOCKED", "COMPLETED", "PARTIAL", "FAILED", "UNCERTAIN", "CANCELLED"},
    "BLOCKED": {"ACTIVE", "PARTIAL", "FAILED", "UNCERTAIN", "CANCELLED"},
    "COMPLETED": set(),
    "PARTIAL": {"ACTIVE"},
    "FAILED": set(),
    "UNCERTAIN": {"ACTIVE", "BLOCKED", "PARTIAL", "FAILED", "CANCELLED"},
    "CANCELLED": set(),
}
TASK_TRANSITIONS = {
    "PLANNED": {"READY", "BLOCKED", "CANCELLED"},
    "READY": {"RUNNING", "BLOCKED", "CANCELLED"},
    "RUNNING": {"AWAITING_VERIFICATION", "BLOCKED", "FAILED", "UNCERTAIN", "CANCELLED"},
    "AWAITING_VERIFICATION": {"VERIFIED", "READY", "BLOCKED", "FAILED", "UNCERTAIN"},
    "VERIFIED": {"STALE"},
    "STALE": {"READY", "AWAITING_VERIFICATION", "BLOCKED", "UNCERTAIN", "CANCELLED"},
    "BLOCKED": {"READY", "CANCELLED"},
    "FAILED": {"READY"},
    "UNCERTAIN": {"READY", "BLOCKED", "CANCELLED"},
    "CANCELLED": set(),
}
BUDGET_MAP = {
    "tasks_created": "max_tasks",
    "tool_invocations": "max_tool_invocations",
    "worker_invocations": "max_worker_invocations",
    "perfect_cycles": "max_perfect_cycles",
    "unproductive_cycles": "max_unproductive_cycles",
    "peak_concurrent_write_workers": "max_concurrent_write_workers",
    "peak_concurrent_read_workers": "max_concurrent_read_workers",
    "max_delegation_depth_observed": "max_delegation_depth",
}
ACTION_STATES = {
    "INTENT_RECORDED", "APPROVAL_PENDING", "APPROVED", "REJECTED",
    "DISPATCH_REQUESTED", "DISPATCH_RECEIPT_RECORDED", "OUTCOME_UNKNOWN",
    "READBACK_CONFIRMED", "READBACK_ABSENT", "READBACK_INCONCLUSIVE", "RECONCILED",
}
ACTION_TRANSITIONS = {
    "INTENT_RECORDED": {"APPROVAL_PENDING", "APPROVED", "REJECTED", "DISPATCH_REQUESTED"},
    "APPROVAL_PENDING": {"APPROVED", "REJECTED"},
    "APPROVED": {"DISPATCH_REQUESTED", "REJECTED"},
    "REJECTED": set(),
    "DISPATCH_REQUESTED": {"DISPATCH_RECEIPT_RECORDED", "OUTCOME_UNKNOWN", "READBACK_CONFIRMED", "READBACK_ABSENT", "READBACK_INCONCLUSIVE"},
    "DISPATCH_RECEIPT_RECORDED": {"OUTCOME_UNKNOWN", "READBACK_CONFIRMED", "READBACK_ABSENT", "READBACK_INCONCLUSIVE"},
    "OUTCOME_UNKNOWN": {"READBACK_CONFIRMED", "READBACK_ABSENT", "READBACK_INCONCLUSIVE", "RECONCILED"},
    "READBACK_CONFIRMED": {"RECONCILED"},
    "READBACK_ABSENT": {"RECONCILED"},
    "READBACK_INCONCLUSIVE": {"OUTCOME_UNKNOWN", "READBACK_CONFIRMED", "READBACK_ABSENT", "RECONCILED"},
    "RECONCILED": set(),
}
ACTION_TERMINAL_STATES = {"REJECTED", "RECONCILED"}
IMMUTABLE_TASK_FIELDS = (
    "title", "objective", "required_dependencies", "optional_dependencies", "owner",
    "execution_mode", "read_scope", "write_scope", "required_capabilities", "deliverables",
    "acceptance_criteria", "max_attempts", "permission_class", "verification_plan", "source_revisions",
)
UNRESOLVED_NONISOLATED_WORKER_STATES = {"UNKNOWN_WORKER_STATE", "TIMED_OUT", "CANCEL_REQUESTED"}
WORKER_TRANSITIONS = {
    "NOT_REQUESTED": {"SPAWN_REQUESTED", "SPAWN_REJECTED"},
    "SPAWN_REQUESTED": {"RUNNING", "SPAWN_REJECTED", "UNKNOWN_WORKER_STATE"},
    "RUNNING": {"RESULT_RECEIVED", "TIMED_OUT", "CANCEL_REQUESTED", "UNKNOWN_WORKER_STATE"},
    "RESULT_RECEIVED": set(),
    "SPAWN_REJECTED": set(),
    "TIMED_OUT": {"CANCEL_REQUESTED", "CANCELLED", "UNKNOWN_WORKER_STATE"},
    "CANCEL_REQUESTED": {"CANCELLED", "UNKNOWN_WORKER_STATE", "TIMED_OUT"},
    "CANCELLED": set(),
    "UNKNOWN_WORKER_STATE": {"RESULT_RECEIVED", "CANCELLED"},
}
WORKER_STATES = {
    "NOT_REQUESTED", "SPAWN_REQUESTED", "RUNNING", "RESULT_RECEIVED",
    "SPAWN_REJECTED", "TIMED_OUT", "CANCEL_REQUESTED", "CANCELLED", "UNKNOWN_WORKER_STATE",
}
EDIT_TRANSITIONS = {
    "PREPARED": {"WRITE_APPLIED", "CONFLICT", "UNKNOWN"},
    "WRITE_APPLIED": {"VERIFIED", "ROLLBACK_REQUESTED", "CONFLICT", "UNKNOWN"},
    "VERIFIED": set(),
    "ROLLBACK_REQUESTED": {"ROLLED_BACK", "CONFLICT", "UNKNOWN"},
    "ROLLED_BACK": set(),
    "CONFLICT": {"ROLLBACK_REQUESTED", "UNKNOWN"},
    "UNKNOWN": {"WRITE_APPLIED", "VERIFIED", "ROLLBACK_REQUESTED", "ROLLED_BACK", "CONFLICT"},
}
EDIT_TERMINAL_STATES = {"VERIFIED", "ROLLED_BACK"}
EDIT_IMMUTABLE_FIELDS = (
    "edit_id", "run_id", "task_id", "attempt_id", "target", "target_existed",
    "pre_edit_hash", "preimage_ref", "created_at", "intended_change",
    "intended_patch_ref", "repository_id", "base_revision",
)
NON_WORKER_REPORTED_TRUST_LEVELS = {"coordinator_observed", "authoritative"}


class DuplicateKeyError(ValueError):
    pass


def _object_pairs_no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise DuplicateKeyError(f"duplicate JSON object key: {key!r}")
        result[key] = value
    return result


def load_json_strict(path: Path) -> Any:
    """Load UTF-8 JSON while rejecting duplicate keys and non-standard constants."""
    def bad_constant(value: str) -> None:
        raise ValueError(f"non-standard JSON constant is forbidden: {value}")

    with path.open("r", encoding="utf-8") as handle:
        return json.load(
            handle,
            object_pairs_hook=_object_pairs_no_duplicates,
            parse_constant=bad_constant,
        )


def _quote_string(value: str) -> str:
    # Reject lone surrogates; canonical manifests must be valid Unicode scalar strings.
    try:
        value.encode("utf-8", errors="strict")
    except UnicodeEncodeError as exc:
        raise ValueError("unpaired Unicode surrogate in canonical manifest") from exc
    out = ['"']
    for char in value:
        code = ord(char)
        if char == '"':
            out.append('\\"')
        elif char == "\\":
            out.append("\\\\")
        elif code <= 0x1F:
            out.append(f"\\u{code:04x}")
        else:
            out.append(char)
    out.append('"')
    return "".join(out)


def canonical_json(value: Any) -> str:
    """LOOP V1 canonical JSON serialization as specified in §6.1."""
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, int) and not isinstance(value, bool):
        if not -SAFE_INTEGER <= value <= SAFE_INTEGER:
            raise ValueError(f"integer outside interoperable safe range: {value}")
        return str(value)
    if isinstance(value, float):
        raise ValueError("floating-point values are forbidden in canonical manifests")
    if isinstance(value, str):
        return _quote_string(value)
    if isinstance(value, list):
        return "[" + ",".join(canonical_json(item) for item in value) + "]"
    if isinstance(value, dict):
        for key in value:
            if not isinstance(key, str):
                raise ValueError("canonical JSON object keys must be strings")
            key.encode("utf-8", errors="strict")
        keys = sorted(value, key=lambda item: item.encode("utf-8"))
        return "{" + ",".join(_quote_string(key) + ":" + canonical_json(value[key]) for key in keys) + "}"
    raise ValueError(f"unsupported canonical manifest value type: {type(value).__name__}")


def canonical_json_bytes(value: Any) -> bytes:
    return canonical_json(value).encode("utf-8")


def manifest_sha256(value: Any) -> str:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def _is_type(value: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "null":
        return value is None
    return True


def _valid_datetime(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    candidate = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = _dt.datetime.fromisoformat(candidate)
    except ValueError:
        return False
    # fromisoformat normalizes overflowing timezone minutes (e.g. +01:60).
    # Require the offset's written hour and minute components to be valid.
    if not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])",
        value,
    ):
        return False
    return parsed.tzinfo is not None and parsed.utcoffset() is not None


def _resolve_ref(root: dict[str, Any], ref: str) -> Any:
    if not ref.startswith("#/"):
        raise ValueError(f"only local JSON Schema references are supported: {ref}")
    current: Any = root
    for part in ref[2:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        current = current[part]
    return current


def validate_against_schema(instance: Any, schema: dict[str, Any]) -> list[str]:
    """Small Draft 2020-12 subset used by the shipped descriptive schemas."""
    errors: list[str] = []
    root = schema

    def walk(value: Any, rule: dict[str, Any], path: str) -> None:
        if "$ref" in rule:
            walk(value, _resolve_ref(root, rule["$ref"]), path)
        if "type" in rule:
            types = rule["type"] if isinstance(rule["type"], list) else [rule["type"]]
            if not any(_is_type(value, typ) for typ in types):
                errors.append(f"{path}: expected type {' or '.join(types)}, got {type(value).__name__}")
                return
        if "const" in rule and value != rule["const"]:
            errors.append(f"{path}: value must equal {rule['const']!r}")
        if "enum" in rule and value not in rule["enum"]:
            errors.append(f"{path}: value {value!r} is not in enum")
        if isinstance(value, str):
            if len(value) < rule.get("minLength", 0):
                errors.append(f"{path}: string shorter than minLength")
            if rule.get("format") == "date-time" and not _valid_datetime(value):
                errors.append(f"{path}: expected ISO 8601 date-time with timezone")
        if isinstance(value, int) and not isinstance(value, bool):
            if value < rule.get("minimum", value):
                errors.append(f"{path}: integer below minimum")
            if value > rule.get("maximum", value):
                errors.append(f"{path}: integer above maximum")
        if isinstance(value, dict):
            for required in rule.get("required", []):
                if required not in value:
                    errors.append(f"{path}: missing required property {required!r}")
            props = rule.get("properties", {})
            for key, child in value.items():
                if key in props:
                    walk(child, props[key], f"{path}.{key}")
                elif rule.get("additionalProperties") is False:
                    errors.append(f"{path}: unexpected property {key!r}")
                elif isinstance(rule.get("additionalProperties"), dict):
                    walk(child, rule["additionalProperties"], f"{path}.{key}")
        if isinstance(value, list) and "items" in rule:
            for index, child in enumerate(value):
                walk(child, rule["items"], f"{path}[{index}]")

    walk(instance, root, "$")
    return errors


def _index(records: Iterable[dict[str, Any]], key: str, label: str, errors: list[str]) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for idx, record in enumerate(records):
        value = record.get(key)
        if not isinstance(value, str) or not value:
            errors.append(f"{label}[{idx}].{key}: must be a non-empty string")
            continue
        if value in result:
            errors.append(f"{label}: duplicate {key} {value!r}")
        else:
            result[value] = record
    return result


def _check_refs(refs: Any, valid: set[str], where: str, errors: list[str]) -> None:
    if not isinstance(refs, list):
        return
    for ref in refs:
        if ref not in valid:
            errors.append(f"{where}: dangling reference {ref!r}")


def _detect_secret_material(value: Any, where: str, errors: list[str], parent_key: str = "") -> None:
    secret_key = re.compile(r"(password|passwd|access[_-]?token|api[_-]?key|private[_-]?key|secret|credential|authorization_header|cookie_value)", re.I)
    secret_patterns = [
        re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
        re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{12,}", re.I),
        re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
        re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    ]
    if isinstance(value, dict):
        for key, child in value.items():
            # Secret-reference field names are allowed, but their values are still
            # untrusted persisted data and must be scanned for embedded credentials.
            is_secret_reference_field = key == "secret_reference_ids" or key.startswith("secret_reference_")
            if not is_secret_reference_field and secret_key.search(key) and isinstance(child, (str, int)) and child not in ("", 0):
                errors.append(f"{where}.{key}: raw secret-like field must not be persisted")
            _detect_secret_material(child, f"{where}.{key}", errors, key)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            _detect_secret_material(child, f"{where}[{index}]", errors, parent_key)
    elif isinstance(value, str):
        for pattern in secret_patterns:
            if pattern.search(value):
                errors.append(f"{where}: value matches a forbidden credential pattern")
                break


def _check_acyclic(tasks: dict[str, dict[str, Any]], errors: list[str]) -> None:
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(task_id: str, trail: list[str]) -> None:
        if task_id in visiting:
            cycle = " -> ".join(trail + [task_id])
            errors.append(f"tasks: dependency cycle detected: {cycle}")
            return
        if task_id in visited:
            return
        visiting.add(task_id)
        task = tasks[task_id]
        for dep in task.get("required_dependencies", []) + task.get("optional_dependencies", []):
            if dep in tasks:
                visit(dep, trail + [task_id])
        visiting.remove(task_id)
        visited.add(task_id)

    for task_id in tasks:
        visit(task_id, [])


def _check_canonical_manifest(action: dict[str, Any], approvals: dict[str, dict[str, Any]], errors: list[str]) -> None:
    aid = action.get("action_id", "<unknown>")
    manifest = action.get("canonical_manifest")
    if not isinstance(manifest, dict):
        return
    for field in ("operation", "target", "environment", "effect", "scope", "action_class", "secret_reference_ids"):
        if field in action and action[field] != manifest.get(field):
            errors.append(f"actions[{aid}]: root {field} differs from canonical_manifest.{field}")
    try:
        digest = manifest_sha256(manifest)
    except (TypeError, ValueError, UnicodeEncodeError) as exc:
        errors.append(f"actions[{aid}].canonical_manifest: {exc}")
        return
    if action.get("manifest_digest") != digest:
        errors.append(f"actions[{aid}]: manifest_digest mismatch (computed {digest})")
    approval_id = action.get("approval_id")
    if approval_id:
        approval = approvals.get(approval_id)
        if approval:
            if approval.get("action_id") != aid:
                errors.append(f"approval {approval_id}: action_id does not match action {aid}")
            if approval.get("manifest_digest") != digest:
                errors.append(f"approval {approval_id}: manifest_digest does not match canonical manifest")
            if approval.get("bound_target") != manifest.get("target"):
                errors.append(f"approval {approval_id}: bound_target mismatch")
            if approval.get("bound_environment") != manifest.get("environment"):
                errors.append(f"approval {approval_id}: bound_environment mismatch")
            if approval.get("bound_limits") != manifest.get("limits"):
                errors.append(f"approval {approval_id}: bound_limits mismatch")


def _scope_segments(pattern: str) -> tuple[str, ...]:
    """Parse the deliberately small path-scope language used by LOOP.

    Supported segments are literals, `*` (one segment), and `**` (zero or
    more segments). A trailing slash denotes a recursive directory scope.
    A bare `*` is treated as all paths for freeze purposes.
    """
    if not isinstance(pattern, str) or not pattern or pattern.startswith("/") or "\\" in pattern:
        raise ValueError("scope must be a non-empty relative POSIX path pattern")
    if pattern == "*":
        return ("**",)
    raw = pattern[:-1] + "/**" if pattern.endswith("/") else pattern
    parts = tuple(raw.split("/"))
    if any(part in {"", ".", ".."} for part in parts):
        raise ValueError(f"scope contains an empty, '.' or '..' path segment: {pattern!r}")
    for part in parts:
        if part in {"*", "**"}:
            continue
        if any(char in part for char in "*?[]"):
            raise ValueError(f"scope uses unsupported wildcard syntax: {pattern!r}")
        if any(ord(char) < 0x20 for char in part):
            raise ValueError(f"scope contains a control character: {pattern!r}")
    return parts


def _epsilon_closure(pattern: tuple[str, ...], states: set[int]) -> frozenset[int]:
    result = set(states)
    changed = True
    while changed:
        changed = False
        for pos in tuple(result):
            if pos < len(pattern) and pattern[pos] == "**" and pos + 1 not in result:
                result.add(pos + 1)
                changed = True
    return frozenset(result)


def _scope_step(pattern: tuple[str, ...], states: frozenset[int], symbol: str) -> frozenset[int]:
    nxt: set[int] = set()
    for pos in states:
        if pos >= len(pattern):
            continue
        part = pattern[pos]
        if part == "**":
            nxt.add(pos)  # recursive wildcard consumes any one segment
        elif part == "*" or part == symbol:
            nxt.add(pos + 1)
    return _epsilon_closure(pattern, nxt)


def scope_pattern_is_subset(child_pattern: str, parent_pattern: str) -> bool:
    """Return True only when every path matched by child is matched by parent.

    This uses a finite product-automaton check over the literal alphabet plus
    one OTHER symbol. It avoids fnmatch's slash-crossing wildcard behavior.
    """
    child = _scope_segments(child_pattern)
    parent = _scope_segments(parent_pattern)
    literals = {part for part in child + parent if part not in {"*", "**"}}
    alphabet = sorted(literals) + ["\x00OTHER"]
    start_child = _epsilon_closure(child, {0})
    start_parent = _epsilon_closure(parent, {0})
    pending = [(start_child, start_parent)]
    seen = set(pending)
    while pending:
        child_states, parent_states = pending.pop()
        child_accepts = len(child) in child_states
        parent_accepts = len(parent) in parent_states
        if child_accepts and not parent_accepts:
            return False
        for symbol in alphabet:
            next_child = _scope_step(child, child_states, symbol)
            if not next_child:
                continue
            next_parent = _scope_step(parent, parent_states, symbol)
            pair = (next_child, next_parent)
            if pair not in seen:
                seen.add(pair)
                pending.append(pair)
    return True


def scope_list_is_subset(child_scopes: Any, parent_scopes: Any) -> bool:
    if not isinstance(child_scopes, list) or not isinstance(parent_scopes, list):
        return False
    for child in child_scopes:
        if not any(scope_pattern_is_subset(child, parent) for parent in parent_scopes):
            return False
    return True


def _evidence_types_for_refs(refs: Any, evidence: dict[str, dict[str, Any]]) -> set[str]:
    if not isinstance(refs, list):
        return set()
    return {evidence[ref].get("evidence_type") for ref in refs if ref in evidence}


def _validate_resume_transition(current: dict[str, Any], previous: dict[str, Any], errors: list[str]) -> None:
    """Enforce append-only histories and immutable authorization contracts."""
    if previous.get("run_id") != current.get("run_id"):
        errors.append("resume state run_id must match previous state")
    if previous.get("created_at") != current.get("created_at"):
        errors.append("run created_at is immutable across state revisions")
    if previous.get("objective_contract") != current.get("objective_contract"):
        errors.append("objective_contract is immutable within a run; create a new owner-approved run for scope/criterion changes")
    if previous.get("budget_profile") != current.get("budget_profile"):
        errors.append("budget_profile is immutable within a run; budget increases require a new owner-approved run")

    prev_revision = previous.get("state_revision")
    curr_revision = current.get("state_revision")
    if current != previous and isinstance(prev_revision, int) and isinstance(curr_revision, int) and curr_revision <= prev_revision:
        errors.append("state_revision must increase whenever persisted state changes")
    if _valid_datetime(previous.get("updated_at")) and _valid_datetime(current.get("updated_at")):
        old_time = _dt.datetime.fromisoformat(previous["updated_at"].replace("Z", "+00:00"))
        new_time = _dt.datetime.fromisoformat(current["updated_at"].replace("Z", "+00:00"))
        if new_time < old_time:
            errors.append("updated_at cannot move backwards across state revisions")

    prev_usage = previous.get("budget_usage", {})
    curr_usage = current.get("budget_usage", {})
    for counter in BUDGET_MAP:
        old_value, new_value = prev_usage.get(counter), curr_usage.get(counter)
        if isinstance(old_value, int) and isinstance(new_value, int) and new_value < old_value:
            errors.append(f"budget_usage.{counter} cannot decrease across resume")

    prev_tasks = {item.get("task_id"): item for item in previous.get("tasks", []) if isinstance(item, dict)}
    curr_tasks = {item.get("task_id"): item for item in current.get("tasks", []) if isinstance(item, dict)}
    removed_tasks = sorted(set(prev_tasks) - set(curr_tasks))
    if removed_tasks:
        errors.append(f"tasks cannot be silently removed from a run: {removed_tasks}")
    for task_id in set(prev_tasks) & set(curr_tasks):
        old_task, new_task = prev_tasks[task_id], curr_tasks[task_id]
        for field in IMMUTABLE_TASK_FIELDS:
            if old_task.get(field) != new_task.get(field):
                errors.append(f"task {task_id}: {field} is immutable within a run")
        for field in ("attempt_ids", "evidence_ids"):
            old_refs = set(old_task.get(field, []))
            new_refs = set(new_task.get(field, []))
            if not old_refs.issubset(new_refs):
                errors.append(f"task {task_id}: {field} cannot lose persisted references")
        if old_task.get("status") != new_task.get("status"):
            old_status, new_status = old_task.get("status"), new_task.get("status")
            if new_status not in TASK_TRANSITIONS.get(old_status, set()):
                errors.append(f"task {task_id}: illegal transition {old_status} -> {new_status}")
            if old_status == "STALE" and new_status == "AWAITING_VERIFICATION":
                for field in ("reverification_reason", "artifact_identity_check", "source_revision_check"):
                    if not new_task.get(field):
                        errors.append(f"task {task_id}: STALE -> AWAITING_VERIFICATION requires {field}")
                if not (set(new_task.get("attempt_ids", [])) - set(old_task.get("attempt_ids", []))):
                    errors.append(f"task {task_id}: verification-only stale transition requires a new attempt")

    old_run_status, new_run_status = previous.get("run_status"), current.get("run_status")
    if old_run_status != new_run_status and new_run_status not in RUN_TRANSITIONS.get(old_run_status, set()):
        errors.append(f"run: illegal transition {old_run_status} -> {new_run_status}")

    # Persisted evidence is immutable and append-only; references are added elsewhere.
    prev_evidence = {item.get("evidence_id"): item for item in previous.get("evidence", []) if isinstance(item, dict)}
    curr_evidence = {item.get("evidence_id"): item for item in current.get("evidence", []) if isinstance(item, dict)}
    if set(prev_evidence) - set(curr_evidence):
        errors.append("evidence records cannot be silently removed during resume")
    for evidence_id in set(prev_evidence) & set(curr_evidence):
        if prev_evidence[evidence_id] != curr_evidence[evidence_id]:
            errors.append(f"evidence {evidence_id}: persisted evidence records are immutable")

    # Attempts are append-only; immutable identity/inputs cannot be rewritten.
    prev_attempts = {item.get("attempt_id"): item for item in previous.get("attempts", []) if isinstance(item, dict)}
    curr_attempts = {item.get("attempt_id"): item for item in current.get("attempts", []) if isinstance(item, dict)}
    if set(prev_attempts) - set(curr_attempts):
        errors.append("attempt records cannot be silently removed during resume")
    for attempt_id in set(prev_attempts) & set(curr_attempts):
        old, new = prev_attempts[attempt_id], curr_attempts[attempt_id]
        for field in ("task_id", "ordinal", "started_at", "actor_tool"):
            if old.get(field) != new.get(field):
                errors.append(f"attempt {attempt_id}: {field} is immutable")
        if old.get("status") != "STARTED" and old != new:
            errors.append(f"attempt {attempt_id}: terminal attempt records are immutable")
        elif old.get("status") == "STARTED" and new.get("status") not in {"STARTED", "SUCCEEDED", "FAILED", "TIMED_OUT", "INTERRUPTED", "UNKNOWN"}:
            errors.append(f"attempt {attempt_id}: illegal attempt status transition")
        if not set(old.get("evidence_ids", [])).issubset(set(new.get("evidence_ids", []))):
            errors.append(f"attempt {attempt_id}: evidence_ids cannot lose persisted references")

    # Action journal is append-only. Reconciled/rejected identities are terminal.
    prev_actions = {item.get("action_id"): item for item in previous.get("actions", []) if isinstance(item, dict)}
    curr_actions = {item.get("action_id"): item for item in current.get("actions", []) if isinstance(item, dict)}
    if set(prev_actions) - set(curr_actions):
        errors.append("action journal records cannot be silently removed during resume")
    for action_id in set(prev_actions) & set(curr_actions):
        old, new = prev_actions[action_id], curr_actions[action_id]
        if old == new:
            continue
        if old.get("status") in ACTION_TERMINAL_STATES:
            errors.append(f"action {action_id}: terminal {old.get('status')} action cannot be mutated or revived")
            continue
        old_revision, new_revision = old.get("journal_revision"), new.get("journal_revision")
        if not isinstance(old_revision, int) or not isinstance(new_revision, int) or new_revision <= old_revision:
            errors.append(f"action {action_id}: journal_revision must increase for every journal mutation")
        old_status, new_status = old.get("status"), new.get("status")
        if old_status != new_status and new_status not in ACTION_TRANSITIONS.get(old_status, set()):
            errors.append(f"action {action_id}: illegal journal transition {old_status} -> {new_status}")

    prev_approvals = {item.get("approval_id"): item for item in previous.get("approvals", []) if isinstance(item, dict)}
    curr_approvals = {item.get("approval_id"): item for item in current.get("approvals", []) if isinstance(item, dict)}
    if set(prev_approvals) - set(curr_approvals):
        errors.append("approval records cannot be silently removed during resume")
    for approval_id in set(prev_approvals) & set(curr_approvals):
        old, new = prev_approvals[approval_id], curr_approvals[approval_id]
        if old == new:
            continue
        stable = ("action_id", "manifest_digest", "bound_target", "bound_environment", "bound_limits", "expires_at")
        for field in stable:
            if old.get(field) != new.get(field):
                errors.append(f"approval {approval_id}: {field} is immutable")
        if old.get("status") != "PENDING":
            errors.append(f"approval {approval_id}: terminal approval cannot be mutated")
        elif new.get("status") not in {"APPROVED", "REJECTED", "EXPIRED", "REVOKED"}:
            errors.append(f"approval {approval_id}: illegal approval status transition")

    # Workspace edit journals preserve the exact pre-write baseline across resume.
    prev_edits = {item.get("edit_id"): item for item in previous.get("edits", []) if isinstance(item, dict)}
    curr_edits = {item.get("edit_id"): item for item in current.get("edits", []) if isinstance(item, dict)}
    if set(prev_edits) - set(curr_edits):
        errors.append("edit journal records cannot be silently removed during resume")
    for edit_id in set(prev_edits) & set(curr_edits):
        old, new = prev_edits[edit_id], curr_edits[edit_id]
        if old == new:
            continue
        for field in EDIT_IMMUTABLE_FIELDS:
            if old.get(field) != new.get(field):
                errors.append(f"edit {edit_id}: {field} is immutable across resume")
        if old.get("post_edit_hash") is not None and new.get("post_edit_hash") != old.get("post_edit_hash"):
            errors.append(f"edit {edit_id}: post_edit_hash cannot be rewritten or cleared once recorded")
        old_status, new_status = old.get("status"), new.get("status")
        if old_status in EDIT_TERMINAL_STATES:
            errors.append(f"edit {edit_id}: terminal {old_status} edit cannot be mutated")
            continue
        if old_status != new_status and new_status not in EDIT_TRANSITIONS.get(old_status, set()):
            errors.append(f"edit {edit_id}: illegal edit transition {old_status} -> {new_status}")
        old_evidence_ids = set(old.get("evidence_ids", []))
        new_evidence_ids = set(new.get("evidence_ids", []))
        if not old_evidence_ids.issubset(new_evidence_ids):
            errors.append(f"edit {edit_id}: evidence_ids cannot lose persisted references")
        if old_status in {"CONFLICT", "UNKNOWN"} and old_status != new_status:
            added_evidence = new_evidence_ids - old_evidence_ids
            matching_evidence = [
                curr_evidence[evidence_id]
                for evidence_id in added_evidence
                if evidence_id in curr_evidence
                and curr_evidence[evidence_id].get("task_id") == old.get("task_id")
                and curr_evidence[evidence_id].get("attempt_id") == old.get("attempt_id")
            ]
            if not matching_evidence:
                errors.append(f"edit {edit_id}: resolving {old_status} requires new evidence bound to the same task and attempt")

    prev_workers = {item.get("worker_invocation_id"): item for item in previous.get("workers", []) if isinstance(item, dict)}
    curr_workers = {item.get("worker_invocation_id"): item for item in current.get("workers", []) if isinstance(item, dict)}
    if set(prev_workers) - set(curr_workers):
        errors.append("worker invocation records cannot be silently removed during resume")
    for worker_id in set(prev_workers) & set(curr_workers):
        old, new = prev_workers[worker_id], curr_workers[worker_id]
        for field in ("task_id", "write_scope", "isolated_workspace", "isolation_evidence_ref", "spawned_at"):
            if old.get(field) != new.get(field):
                errors.append(f"worker {worker_id}: {field} is immutable after invocation")
        old_status, new_status = old.get("status"), new.get("status")
        if old_status != new_status and new_status not in WORKER_TRANSITIONS.get(old_status, set()):
            errors.append(f"worker {worker_id}: illegal worker transition {old_status} -> {new_status}")
        if old.get("result_ref") and old.get("result_ref") != new.get("result_ref"):
            errors.append(f"worker {worker_id}: result_ref cannot be rewritten after receipt")
        if old.get("late_result") is True and new.get("late_result") is not True:
            errors.append(f"worker {worker_id}: late_result cannot be cleared")


def validate_state(state: Any, schema: dict[str, Any], previous_state: Any = None) -> list[str]:
    errors = validate_against_schema(state, schema)
    if errors or not isinstance(state, dict):
        return errors

    if state.get("schema_version") != SCHEMA_VERSION:
        errors.append(f"schema_version {state.get('schema_version')!r} is unsupported; expected {SCHEMA_VERSION}")

    contract = state["objective_contract"]
    required_criteria = contract.get("required_criteria", [])
    optional_criteria = contract.get("optional_criteria", [])
    all_criteria = required_criteria + optional_criteria
    criterion_defs = _index(all_criteria, "criterion_id", "objective_contract.criteria", errors)
    for criterion in required_criteria:
        if criterion.get("required") is not True:
            errors.append(f"required_criteria[{criterion.get('criterion_id')}]: required must be true")
    for criterion in optional_criteria:
        if criterion.get("required") is not False:
            errors.append(f"optional_criteria[{criterion.get('criterion_id')}]: required must be false")
    result_index = _index(state["criterion_results"], "criterion_id", "criterion_results", errors)
    if set(result_index) != set(criterion_defs):
        missing = sorted(set(criterion_defs) - set(result_index))
        orphan = sorted(set(result_index) - set(criterion_defs))
        if missing:
            errors.append(f"criterion_results: missing results for {missing}")
        if orphan:
            errors.append(f"criterion_results: orphan results for {orphan}")

    tasks = _index(state["tasks"], "task_id", "tasks", errors)
    attempts = _index(state["attempts"], "attempt_id", "attempts", errors)
    workers = _index(state["workers"], "worker_invocation_id", "workers", errors)
    actions = _index(state["actions"], "action_id", "actions", errors)
    edits = _index(state["edits"], "edit_id", "edits", errors)
    approvals = _index(state["approvals"], "approval_id", "approvals", errors)
    evidence = _index(state["evidence"], "evidence_id", "evidence", errors)
    capabilities = _index(state["capability_snapshot"], "capability_id", "capability_snapshot", errors)

    task_ids, attempt_ids = set(tasks), set(attempts)
    evidence_ids, approval_ids = set(evidence), set(approvals)
    capability_ids, worker_ids = set(capabilities), set(workers)

    _check_acyclic(tasks, errors)
    for scope in contract.get("scope_in", []) + contract.get("scope_out", []):
        try:
            _scope_segments(scope)
        except ValueError as exc:
            errors.append(f"objective_contract scope pattern is invalid: {exc}")

    # Task references, dependency readiness, permission and attempt ownership.
    for task_id, task in tasks.items():
        required_deps = task.get("required_dependencies", [])
        optional_deps = task.get("optional_dependencies", [])
        if len(required_deps) != len(set(required_deps)) or len(optional_deps) != len(set(optional_deps)):
            errors.append(f"task {task_id}: duplicate dependency entries are invalid")
        overlap = set(required_deps) & set(optional_deps)
        if overlap:
            errors.append(f"task {task_id}: dependencies cannot be both required and optional: {sorted(overlap)}")
        for dep in required_deps + optional_deps:
            if dep == task_id:
                errors.append(f"task {task_id}: self-dependency is invalid")
            elif dep not in task_ids:
                errors.append(f"task {task_id}: dependency {dep!r} does not exist")
        _check_refs(task.get("required_capabilities", []), capability_ids, f"task {task_id}.required_capabilities", errors)
        _check_refs(task.get("attempt_ids", []), attempt_ids, f"task {task_id}.attempt_ids", errors)
        _check_refs(task.get("evidence_ids", []), evidence_ids, f"task {task_id}.evidence_ids", errors)
        owner = task.get("owner", {})
        if owner.get("type") == "worker" and owner.get("id") not in worker_ids:
            errors.append(f"task {task_id}: worker owner {owner.get('id')!r} was not actually invoked/recorded")
        for dep in task.get("required_dependencies", []):
            if dep in tasks and task.get("status") in {"READY", "RUNNING", "AWAITING_VERIFICATION", "VERIFIED"} and tasks[dep].get("status") != "VERIFIED":
                errors.append(f"task {task_id}: {task.get('status')} while required dependency {dep} is not VERIFIED; invalidate/recompute descendants")
        for scope_field in ("read_scope", "write_scope"):
            scopes = task.get(scope_field, [])
            try:
                if scopes and not scope_list_is_subset(scopes, contract.get("scope_in", [])):
                    errors.append(f"task {task_id}: {scope_field} exceeds objective_contract.scope_in")
            except ValueError as exc:
                errors.append(f"task {task_id}: invalid {scope_field}: {exc}")
        if task.get("status") == "READY":
            owner = task.get("owner", {})
            if not owner.get("id"):
                errors.append(f"task {task_id}: READY requires an assigned owner")
            for cap in task.get("required_capabilities", []):
                if cap in capabilities and not capabilities[cap].get("available"):
                    errors.append(f"task {task_id}: READY requires unavailable capability {cap}")
        task_attempts = [a for a in state["attempts"] if a.get("task_id") == task_id]
        max_allowed = min(task.get("max_attempts", 1), state["budget_profile"].get("max_attempts_per_task", 1))
        if len(task_attempts) > max_allowed:
            errors.append(f"task {task_id}: {len(task_attempts)} attempts exceed limit {max_allowed}")
        ordinals = [a.get("ordinal") for a in task_attempts]
        if len(ordinals) != len(set(ordinals)):
            errors.append(f"task {task_id}: attempt ordinals must be unique")
        active_attempts = [a for a in task_attempts if a.get("status") in {"STARTED", "UNKNOWN"}]
        if len(active_attempts) > 1:
            errors.append(f"task {task_id}: multiple active attempts are not permitted")
        ordered_attempts = sorted(task_attempts, key=lambda item: item.get("ordinal", -1))
        latest_attempt = ordered_attempts[-1] if ordered_attempts else None
        if task.get("status") == "RUNNING" and (not latest_attempt or latest_attempt.get("status") != "STARTED"):
            errors.append(f"task {task_id}: RUNNING requires the latest attempt to be STARTED")
        if task.get("status") == "AWAITING_VERIFICATION" and (not latest_attempt or latest_attempt.get("status") != "SUCCEEDED"):
            errors.append(f"task {task_id}: AWAITING_VERIFICATION requires the latest attempt to be SUCCEEDED")
        if task.get("status") == "VERIFIED":
            if not latest_attempt or latest_attempt.get("status") != "SUCCEEDED":
                errors.append(f"task {task_id}: VERIFIED requires the latest attempt to be SUCCEEDED; a later failed/active attempt invalidates verification")
            if active_attempts:
                errors.append(f"task {task_id}: VERIFIED cannot coexist with an unresolved STARTED/UNKNOWN attempt")
            task_evidence = [evidence[eid] for eid in task.get("evidence_ids", []) if eid in evidence]
            required_types = set(task.get("verification_plan", {}).get("required_evidence_types", []))
            actual_types = {item.get("evidence_type") for item in task_evidence}
            if not task_evidence:
                errors.append(f"task {task_id}: VERIFIED requires persisted evidence_ids")
            if not any(item.get("trust_level") in NON_WORKER_REPORTED_TRUST_LEVELS for item in task_evidence):
                errors.append(f"task {task_id}: VERIFIED requires coordinator-observed or authoritative evidence; worker reports alone are insufficient")
            if required_types and not required_types.issubset(actual_types):
                errors.append(f"task {task_id}: VERIFIED lacks required evidence types {sorted(required_types - actual_types)}")
            if latest_attempt:
                latest_evidence = [item for item in task_evidence if item.get("attempt_id") == latest_attempt.get("attempt_id")]
                if not latest_evidence:
                    errors.append(f"task {task_id}: VERIFIED requires evidence from latest successful attempt {latest_attempt.get('attempt_id')}")
                elif not any(item.get("trust_level") in NON_WORKER_REPORTED_TRUST_LEVELS for item in latest_evidence):
                    errors.append(f"task {task_id}: latest successful attempt requires coordinator-observed or authoritative verification evidence")
            if task.get("deliverables") and task.get("verification_plan", {}).get("persisted_artifact_readback"):
                if not (actual_types & {"artifact_inspection", "external_state_readback"}):
                    errors.append(f"task {task_id}: VERIFIED requires artifact/external-state read-back evidence")
        listed = set(task.get("attempt_ids", []))
        actual = {a.get("attempt_id") for a in task_attempts}
        if listed != actual:
            errors.append(f"task {task_id}: attempt_ids do not exactly match attempts owned by task")

    for attempt_id, attempt in attempts.items():
        task_id = attempt.get("task_id")
        if task_id not in task_ids:
            errors.append(f"attempt {attempt_id}: task_id {task_id!r} does not exist")
        _check_refs(attempt.get("evidence_ids", []), evidence_ids, f"attempt {attempt_id}.evidence_ids", errors)
        for evidence_id in attempt.get("evidence_ids", []):
            if evidence_id in evidence and evidence[evidence_id].get("attempt_id") != attempt_id:
                errors.append(f"attempt {attempt_id}: evidence {evidence_id} is not bound to this exact attempt")
        status = attempt.get("status")
        ended_at = attempt.get("ended_at")
        if status == "STARTED" and ended_at is not None:
            errors.append(f"attempt {attempt_id}: STARTED attempt must not have ended_at")
        if status in {"SUCCEEDED", "FAILED", "TIMED_OUT", "INTERRUPTED"} and ended_at is None:
            errors.append(f"attempt {attempt_id}: terminal attempt status {status} requires ended_at")

    for worker_id, worker in workers.items():
        task_id = worker.get("task_id")
        if task_id not in task_ids:
            errors.append(f"worker {worker_id}: task_id does not exist")
        status = worker.get("status")
        spawned_at = worker.get("spawned_at")
        if status in {"NOT_REQUESTED", "SPAWN_REQUESTED", "SPAWN_REJECTED"} and spawned_at is not None:
            errors.append(f"worker {worker_id}: spawned_at must be null until the host confirms spawn ({status})")
        if status in {"RUNNING", "RESULT_RECEIVED", "TIMED_OUT", "CANCEL_REQUESTED", "CANCELLED", "UNKNOWN_WORKER_STATE"} and spawned_at is None:
            errors.append(f"worker {worker_id}: spawned_at required after a confirmed spawn")
        if worker.get("isolated_workspace") is True:
            isolation_ref = worker.get("isolation_evidence_ref")
            if not isolation_ref:
                errors.append(f"worker {worker_id}: isolated_workspace=true requires isolation_evidence_ref")
            elif isolation_ref not in evidence_ids:
                errors.append(f"worker {worker_id}: isolation_evidence_ref {isolation_ref!r} does not exist in evidence")
            elif task_id in tasks and evidence[isolation_ref].get("task_id") not in {None, task_id}:
                errors.append(f"worker {worker_id}: isolation evidence belongs to a different task")
            elif evidence[isolation_ref].get("worker_invocation_id") != worker_id:
                errors.append(f"worker {worker_id}: isolation evidence must be bound to this exact worker invocation")
            elif evidence[isolation_ref].get("evidence_type") not in {"integrity_evidence", "invocation_receipt"}:
                errors.append(f"worker {worker_id}: isolation evidence must be integrity_evidence or invocation_receipt")
        worker_scope = worker.get("write_scope", [])
        if task_id in tasks and worker_scope:
            try:
                if not scope_list_is_subset(worker_scope, tasks[task_id].get("write_scope", [])):
                    errors.append(f"worker {worker_id}: write_scope exceeds owning task {task_id} write_scope")
            except ValueError as exc:
                errors.append(f"worker {worker_id}: invalid write_scope: {exc}")
        elif status in UNRESOLVED_NONISOLATED_WORKER_STATES and not worker.get("isolated_workspace", False) and not worker_scope:
            # An unresolved worker with no declared scope is unbounded, not read-only.
            pass
        if status == "CANCELLED":
            termination_ref = worker.get("termination_evidence_ref")
            if not termination_ref or termination_ref not in evidence_ids:
                errors.append(f"worker {worker_id}: CANCELLED requires persisted termination_evidence_ref")
            elif evidence[termination_ref].get("worker_invocation_id") != worker_id:
                errors.append(f"worker {worker_id}: termination evidence must be bound to this exact worker invocation")
            elif evidence[termination_ref].get("evidence_type") not in {"execution_result", "integrity_evidence", "invocation_receipt"}:
                errors.append(f"worker {worker_id}: termination_evidence_ref must identify execution/integrity/receipt evidence")

    freeze = state.get("write_freeze")
    unresolved_nonisolated = {
        worker_id: worker for worker_id, worker in workers.items()
        if worker.get("status") in UNRESOLVED_NONISOLATED_WORKER_STATES and not worker.get("isolated_workspace", False)
    }
    for worker_id, worker in unresolved_nonisolated.items():
        if not isinstance(freeze, dict) or freeze.get("status") not in {"ACTIVE", "QUARANTINED"}:
            errors.append(f"worker {worker_id}: unresolved non-isolated writer requires ACTIVE/QUARANTINED write_freeze")
            continue
        if worker_id not in freeze.get("worker_invocation_ids", []):
            errors.append(f"worker {worker_id}: write_freeze does not identify this worker")
            continue
        worker_scope = worker.get("write_scope", [])
        freeze_scope = freeze.get("scope", [])
        if not worker_scope:
            if "*" not in freeze_scope:
                errors.append(f"worker {worker_id}: unknown/unbounded write scope requires write_freeze scope ['*']")
        else:
            try:
                if not scope_list_is_subset(worker_scope, freeze_scope):
                    errors.append(f"worker {worker_id}: write_freeze scope does not cover the worker's entire write_scope")
            except ValueError as exc:
                errors.append(f"worker {worker_id}: invalid scope coverage: {exc}")

    if isinstance(freeze, dict):
        if freeze.get("status") in {"ACTIVE", "QUARANTINED"} and (freeze.get("reconciled_at") is not None or freeze.get("decision") is not None):
            errors.append("active/quarantined write_freeze must not have reconciled_at or decision")
        if freeze.get("status") == "RELEASED" and (not freeze.get("reconciled_at") or not freeze.get("decision") or not freeze.get("evidence_ids")):
            errors.append("RELEASED write_freeze requires reconciled_at, decision, and evidence_ids")
        _check_refs(freeze.get("worker_invocation_ids", []), worker_ids, "write_freeze.worker_invocation_ids", errors)
        _check_refs(freeze.get("evidence_ids", []), evidence_ids, "write_freeze.evidence_ids", errors)
        for scope in freeze.get("scope", []):
            try:
                _scope_segments(scope)
            except ValueError as exc:
                errors.append(f"write_freeze scope pattern is invalid: {exc}")
        if freeze.get("status") in {"ACTIVE", "QUARANTINED"}:
            missing = sorted(set(unresolved_nonisolated) - set(freeze.get("worker_invocation_ids", [])))
            if missing:
                errors.append(f"write_freeze must include every unresolved non-isolated writer: {missing}")

    action_ranks = {"A0": 0, "A1": 1, "A2": 2, "A3": 3}
    for action_id, action in actions.items():
        _check_refs(action.get("evidence_ids", []), evidence_ids, f"action {action_id}.evidence_ids", errors)
        if not isinstance(action.get("journal_revision"), int) or action.get("journal_revision", 0) < 1:
            errors.append(f"action {action_id}: journal_revision must start at 1 or greater")
        _check_canonical_manifest(action, approvals, errors)
        task_id = action.get("task_id")
        if task_id not in tasks:
            errors.append(f"action {action_id}: task_id {task_id!r} does not exist")
        else:
            task_ceiling = tasks[task_id].get("permission_class")
            action_class = action.get("action_class")
            if action_class in action_ranks and task_ceiling in action_ranks and action_ranks[action_class] > action_ranks[task_ceiling]:
                errors.append(f"action {action_id}: action class {action_class} exceeds task {task_id} permission ceiling {task_ceiling}")
        operation_text = " ".join(str(action.get(field, "")) for field in ("operation", "effect"))
        operation_text += " " + json.dumps(action.get("canonical_manifest", {}), ensure_ascii=False)
        blocked_patterns = ("git reset --hard", "git clean -fdx", "git checkout -- .", "git restore --source", "rm -rf")
        if any(pattern in operation_text.lower() for pattern in blocked_patterns):
            errors.append(f"action {action_id}: blanket/destructive workspace command is prohibited by edit-safety policy")
        if action.get("approval_id") and action.get("approval_id") not in approval_ids:
            errors.append(f"action {action_id}: approval_id does not exist")
        if action.get("action_class") in {"A2", "A3"} and action.get("status") in {
            "DISPATCH_REQUESTED", "DISPATCH_RECEIPT_RECORDED", "OUTCOME_UNKNOWN",
            "READBACK_CONFIRMED", "READBACK_ABSENT", "READBACK_INCONCLUSIVE", "RECONCILED",
        }:
            approval = approvals.get(action.get("approval_id"))
            if not approval or approval.get("status") != "APPROVED":
                errors.append(f"action {action_id}: A2/A3 dispatch state lacks matching APPROVED record")
        dispatch_states = {
            "DISPATCH_REQUESTED", "DISPATCH_RECEIPT_RECORDED", "OUTCOME_UNKNOWN",
            "READBACK_CONFIRMED", "READBACK_ABSENT", "READBACK_INCONCLUSIVE", "RECONCILED",
        }
        dispatch_requested_at = action.get("dispatch_requested_at")
        if action.get("status") in dispatch_states:
            if not _valid_datetime(dispatch_requested_at):
                errors.append(f"action {action_id}: dispatch states require dispatch_requested_at")
            else:
                dispatch_time = _dt.datetime.fromisoformat(dispatch_requested_at.replace("Z", "+00:00"))
                created_at = action.get("created_at")
                state_updated_at = state.get("updated_at")
                if _valid_datetime(created_at):
                    created_time = _dt.datetime.fromisoformat(created_at.replace("Z", "+00:00"))
                    if dispatch_time < created_time:
                        errors.append(f"action {action_id}: dispatch_requested_at cannot precede created_at")
                if _valid_datetime(state_updated_at):
                    updated_time = _dt.datetime.fromisoformat(state_updated_at.replace("Z", "+00:00"))
                    if dispatch_time > updated_time:
                        errors.append(f"action {action_id}: dispatch_requested_at cannot be later than state.updated_at")
                approval = approvals.get(action.get("approval_id"))
                if approval and approval.get("status") == "APPROVED":
                    approved_at = approval.get("approved_at")
                    expires_at = approval.get("expires_at")
                    if _valid_datetime(approved_at):
                        approved_time = _dt.datetime.fromisoformat(approved_at.replace("Z", "+00:00"))
                        if dispatch_time < approved_time:
                            errors.append(f"action {action_id}: dispatch_requested_at precedes approval.approved_at")
                    if expires_at is not None:
                        if not _valid_datetime(expires_at):
                            errors.append(f"approval {approval.get('approval_id')}: expires_at must be a valid timezone-aware date-time or null")
                        else:
                            expiry_time = _dt.datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
                            if dispatch_time >= expiry_time:
                                errors.append(f"action {action_id}: approval expired before dispatch_requested_at")
                            # DISPATCH_REQUESTED is persisted immediately before host invocation.
                            # If still pending dispatch, expiry must also be later than updated_at.
                            if action.get("status") == "DISPATCH_REQUESTED" and _valid_datetime(state_updated_at):
                                if updated_time >= expiry_time:
                                    errors.append(f"action {action_id}: approval expired by state.updated_at while dispatch remains pending")
        elif dispatch_requested_at is not None:
            errors.append(f"action {action_id}: dispatch_requested_at must be null before dispatch is requested")
        status = action.get("status")
        approval_id = action.get("approval_id")
        approval = approvals.get(approval_id) if approval_id else None
        if status == "APPROVAL_PENDING" and (not approval or approval.get("status") != "PENDING"):
            errors.append(f"action {action_id}: APPROVAL_PENDING requires a linked PENDING approval record")
        if status == "APPROVED" and (not approval or approval.get("status") != "APPROVED"):
            errors.append(f"action {action_id}: APPROVED requires a linked APPROVED approval record")
        if status == "REJECTED" and approval and approval.get("status") not in {"REJECTED", "REVOKED", "EXPIRED"}:
            errors.append(f"action {action_id}: REJECTED requires a rejected/revoked/expired linked approval")
        action_evidence_types = _evidence_types_for_refs(action.get("evidence_ids", []), evidence)
        if status == "DISPATCH_RECEIPT_RECORDED" and not action.get("receipt_ref"):
            errors.append(f"action {action_id}: DISPATCH_RECEIPT_RECORDED requires receipt_ref")
        if status == "READBACK_CONFIRMED":
            if not action.get("receipt_ref"):
                errors.append(f"action {action_id}: READBACK_CONFIRMED requires receipt_ref")
            if "external_state_readback" not in action_evidence_types:
                errors.append(f"action {action_id}: READBACK_CONFIRMED requires external_state_readback evidence")
        if status == "READBACK_ABSENT" and "external_state_readback" not in action_evidence_types:
            errors.append(f"action {action_id}: READBACK_ABSENT requires external_state_readback evidence")
        if status == "READBACK_INCONCLUSIVE":
            if not action.get("evidence_ids") or not action.get("reconciliation_decision"):
                errors.append(f"action {action_id}: READBACK_INCONCLUSIVE requires evidence_ids and an explanatory reconciliation_decision")
        if status == "RECONCILED":
            if not action.get("reconciliation_decision"):
                errors.append(f"action {action_id}: RECONCILED requires reconciliation_decision")
            if not (action_evidence_types & {"external_state_readback", "integrity_evidence", "execution_result"}):
                errors.append(f"action {action_id}: RECONCILED requires authoritative read-back/reconciliation evidence")

    for approval_id, approval in approvals.items():
        if approval.get("action_id") not in actions:
            errors.append(f"approval {approval_id}: action_id does not exist")
        if approval.get("status") == "APPROVED" and approval.get("approved_at") is None:
            errors.append(f"approval {approval_id}: APPROVED requires approved_at")

    for edit_id, edit in edits.items():
        if edit.get("task_id") not in task_ids:
            errors.append(f"edit {edit_id}: task_id does not exist")
        if edit.get("attempt_id") not in attempts:
            errors.append(f"edit {edit_id}: attempt_id does not exist")
        if edit.get("run_id") != state.get("run_id"):
            errors.append(f"edit {edit_id}: run_id does not match parent run")
        if edit.get("target_existed") and (not edit.get("pre_edit_hash") or not edit.get("preimage_ref")):
            errors.append(f"edit {edit_id}: pre-existing target requires pre_edit_hash and preimage_ref")
        if not edit.get("target_existed") and (edit.get("preimage_ref") is not None or edit.get("pre_edit_hash") is not None):
            errors.append(f"edit {edit_id}: newly created target must have null preimage_ref and pre_edit_hash")
        if edit.get("status") in {"WRITE_APPLIED", "VERIFIED", "ROLLBACK_REQUESTED", "ROLLED_BACK"} and not edit.get("post_edit_hash"):            errors.append(f"edit {edit_id}: {edit.get('status')} requires post_edit_hash")
        if edit.get("status") == "PREPARED" and edit.get("post_edit_hash") is not None:
            errors.append(f"edit {edit_id}: PREPARED must not have post_edit_hash yet")
        _check_refs(edit.get("evidence_ids", []), evidence_ids, f"edit {edit_id}.evidence_ids", errors)

    for evidence_id, item in evidence.items():
        task_id = item.get("task_id")
        if task_id is not None and task_id not in task_ids:
            errors.append(f"evidence {evidence_id}: task_id does not exist")
        claim_id = item.get("claim_id")
        if claim_id is not None and claim_id not in criterion_defs:
            errors.append(f"evidence {evidence_id}: claim_id {claim_id!r} does not identify a criterion")
        attempt_id = item.get("attempt_id")
        if attempt_id is not None:
            if attempt_id not in attempts:
                errors.append(f"evidence {evidence_id}: attempt_id does not exist")
            elif task_id != attempts[attempt_id].get("task_id"):
                errors.append(f"evidence {evidence_id}: task_id does not match its attempt's task")
            elif evidence_id not in attempts[attempt_id].get("evidence_ids", []):
                errors.append(f"evidence {evidence_id}: attempt_id association is not recorded by the attempt")
        action_id = item.get("action_id")
        if action_id is not None:
            if action_id not in actions:
                errors.append(f"evidence {evidence_id}: action_id does not exist")
            elif task_id != actions[action_id].get("task_id"):
                errors.append(f"evidence {evidence_id}: task_id does not match its action's task")
            elif evidence_id not in actions[action_id].get("evidence_ids", []):
                errors.append(f"evidence {evidence_id}: action_id association is not recorded by the action")
        worker_id = item.get("worker_invocation_id")
        if worker_id is not None:
            if worker_id not in workers:
                errors.append(f"evidence {evidence_id}: worker_invocation_id does not exist")
            elif task_id != workers[worker_id].get("task_id"):
                errors.append(f"evidence {evidence_id}: task_id does not match its worker's task")

    for task_id, task in tasks.items():
        for evidence_id in task.get("evidence_ids", []):
            if evidence_id in evidence and evidence[evidence_id].get("task_id") != task_id:
                errors.append(f"task {task_id}: evidence {evidence_id} is not explicitly bound to this task")
    for attempt_id, attempt in attempts.items():
        for evidence_id in attempt.get("evidence_ids", []):
            if evidence_id in evidence and evidence[evidence_id].get("attempt_id") != attempt_id:
                errors.append(f"attempt {attempt_id}: evidence {evidence_id} is not explicitly bound to this attempt")
    for action_id, action in actions.items():
        for evidence_id in action.get("evidence_ids", []):
            if evidence_id in evidence and evidence[evidence_id].get("action_id") != action_id:
                errors.append(f"action {action_id}: evidence {evidence_id} is not explicitly bound to this action")

    for criterion_id, result in result_index.items():
        _check_refs(result.get("evidence_ids", []), evidence_ids, f"criterion_result {criterion_id}.evidence_ids", errors)
        definition = criterion_defs.get(criterion_id, {})
        if result.get("status") in {"PASS", "FAIL"} and not result.get("evidence_ids"):
            errors.append(f"criterion_result {criterion_id}: PASS/FAIL requires evidence_ids")
        for evidence_id in result.get("evidence_ids", []):
            if evidence_id in evidence and evidence[evidence_id].get("claim_id") != criterion_id:
                errors.append(f"criterion_result {criterion_id}: evidence {evidence_id} is not explicitly bound to this criterion claim")
        required_types = set(definition.get("required_evidence_types", []))
        actual_types = {evidence[eid].get("evidence_type") for eid in result.get("evidence_ids", []) if eid in evidence}
        if result.get("status") == "PASS" and required_types and not required_types.issubset(actual_types):
            errors.append(f"criterion_result {criterion_id}: PASS lacks required evidence types {sorted(required_types - actual_types)}")
        if result.get("status") == "PASS" and not any(
            evidence[eid].get("trust_level") in NON_WORKER_REPORTED_TRUST_LEVELS
            for eid in result.get("evidence_ids", []) if eid in evidence
        ):
            errors.append(f"criterion_result {criterion_id}: PASS requires coordinator-observed or authoritative evidence; worker reports alone are insufficient")

    # Canonical finite budget counters and per-resource mapping.
    usage = state["budget_usage"]
    if set(usage) != set(BUDGET_MAP):
        errors.append(f"budget_usage keys must be exactly {sorted(BUDGET_MAP)}")
    profile = state["budget_profile"]
    if contract.get("budget_profile") != profile:
        errors.append("objective_contract.budget_profile must exactly match top-level budget_profile")
    for counter, limit_name in BUDGET_MAP.items():
        value, limit = usage.get(counter), profile.get(limit_name)
        if isinstance(value, int) and not isinstance(value, bool) and isinstance(limit, int) and value > limit:
            errors.append(f"budget_usage.{counter}={value} exceeds budget_profile.{limit_name}={limit}")
    if isinstance(usage.get("tasks_created"), int) and usage["tasks_created"] < len(tasks):
        errors.append("budget_usage.tasks_created is lower than the number of persisted task records")
    counted_workers = sum(1 for worker in workers.values() if worker.get("status") != "NOT_REQUESTED")
    if isinstance(usage.get("worker_invocations"), int) and usage["worker_invocations"] < counted_workers:
        errors.append("budget_usage.worker_invocations is lower than the number of attempted worker invocations")

    if state.get("run_status") == "NEEDS_USER":
        pending = state.get("pending_user_input")
        if not isinstance(pending, dict) or not pending.get("question"):
            errors.append("NEEDS_USER run requires a concrete pending_user_input.question")

    # COMPLETED is a claim that must be supported by current required acceptance and reconciliation.
    if state.get("run_status") == "COMPLETED":
        for criterion in required_criteria:
            rid = criterion.get("criterion_id")
            result = result_index.get(rid)
            if not result or result.get("status") != "PASS":
                errors.append(f"COMPLETED run requires required criterion {rid} to PASS")
        for task_id, task in tasks.items():
            if task.get("status") != "VERIFIED":
                errors.append(f"COMPLETED run requires task {task_id} VERIFIED")
        completed_worker_states = {"NOT_REQUESTED", "RESULT_RECEIVED", "SPAWN_REJECTED", "CANCELLED"}
        unsafe_workers = [wid for wid, w in workers.items() if w.get("status") not in completed_worker_states]
        if unsafe_workers:
            errors.append(f"COMPLETED run has unresolved workers: {unsafe_workers}")
        unresolved_actions = [aid for aid, a in actions.items() if a.get("status") in {
            "APPROVAL_PENDING", "APPROVED", "DISPATCH_REQUESTED", "DISPATCH_RECEIPT_RECORDED",
            "OUTCOME_UNKNOWN", "READBACK_INCONCLUSIVE",
        }]
        if unresolved_actions:
            errors.append(f"COMPLETED run has unresolved actions: {unresolved_actions}")
        unresolved_edits = [eid for eid, e in edits.items() if e.get("status") in {
            "PREPARED", "WRITE_APPLIED", "CONFLICT", "UNKNOWN", "ROLLBACK_REQUESTED",
        }]
        if unresolved_edits:
            errors.append(f"COMPLETED run has unresolved edits: {unresolved_edits}")
        if isinstance(freeze, dict) and freeze.get("status") in {"ACTIVE", "QUARANTINED"}:
            errors.append("COMPLETED run cannot retain an active/quarantined write freeze")
        if state.get("pending_user_input") is not None:
            errors.append("COMPLETED run cannot retain pending_user_input")
        open_approvals = []
        for approval_id, approval in approvals.items():
            related_action = actions.get(approval.get("action_id"), {})
            if approval.get("status") == "PENDING" or (
                approval.get("status") == "APPROVED" and related_action.get("status") in {"APPROVAL_PENDING", "APPROVED"}
            ):
                open_approvals.append(approval_id)
        if open_approvals:
            errors.append(f"COMPLETED run cannot have open approvals: {open_approvals}")

    # Prior-state transition check is opt-in; absence never implies transition integrity.
    if previous_state is not None:
        if not isinstance(previous_state, dict):
            errors.append("previous state must be a JSON object")
        else:
            previous_errors = validate_state(previous_state, schema, None)
            if previous_errors:
                errors.extend(f"previous_state invalid: {message}" for message in previous_errors)
            else:
                _validate_resume_transition(state, previous_state, errors)

    _detect_secret_material(state, "state", errors)
    return errors


def validate_task_result(result: Any, schema: dict[str, Any]) -> list[str]:
    return validate_against_schema(result, schema)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate a persisted LOOP run-state JSON file.")
    parser.add_argument("state", type=Path, help="path to state.json")
    parser.add_argument("--previous-state", type=Path, help="previous state.json; enables transition checks")
    parser.add_argument("--kind", choices=("run-state", "task-result"), default="run-state", help="record contract to validate")
    parser.add_argument("--schema", type=Path, help="override schema path")
    parser.add_argument("--json", action="store_true", help="emit machine-readable result")
    args = parser.parse_args(argv)

    script_root = Path(__file__).resolve().parents[1]
    schema_name = "run-state.schema.json" if args.kind == "run-state" else "task-result.schema.json"
    schema_path = args.schema or script_root / "schemas" / schema_name
    try:
        state = load_json_strict(args.state)
        schema = load_json_strict(schema_path)
        previous = load_json_strict(args.previous_state) if args.previous_state else None
        if args.kind == "task-result":
            if previous is not None:
                raise ValueError("--previous-state is only valid with --kind run-state")
            errors = validate_task_result(state, schema)
        else:
            errors = validate_state(state, schema, previous)
    except (OSError, UnicodeError, json.JSONDecodeError, DuplicateKeyError, ValueError, KeyError, TypeError) as exc:
        errors = [f"input error: {exc}"]

    if args.json:
        print(json.dumps({"valid": not errors, "errors": errors}, ensure_ascii=False, indent=2))
    elif errors:
        print(f"FAIL: {len(errors)} validation error(s)")
        for error in errors:
            print(f"- {error}")
    else:
        suffix = " with previous-state transition checks" if args.previous_state else " (current-state checks only; transition integrity not assessed)"
        label = "LOOP run state" if args.kind == "run-state" else "LOOP worker task result"
        print(f"PASS: {label} matches its schema contract" + (suffix if args.kind == "run-state" else ""))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())