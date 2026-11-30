#!/usr/bin/env python3
"""Bounded, persistent execution controller for the LOOP Agent Skill.

The model/host remains the planner and tool adapter. This controller owns the
local task registry, command execution receipts, evidence checks and recovery.
It never spawns agents or silently grants permission to execute commands.
"""

import argparse
import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

STATE_VERSION = 1
MAX_TASKS = 100
MAX_ATTEMPTS = 3
MAX_ITERATIONS = 12
MAX_TIMEOUT = 900
MAX_FILES = 20000
MAX_HASH_BYTES = 8 * 1024 * 1024
MAX_OUTPUT_BYTES = 65536
SKIP_DIRS = {".git", ".loop", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache", ".mypy_cache"}
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def digest_bytes(value):
    return hashlib.sha256(value).hexdigest()


def argv_fingerprint(argv):
    """Bind an approval receipt to the exact argv array, not just a task ID."""
    return digest_bytes(json.dumps(argv, separators=(",", ":")).encode())


def valid_argv(argv):
    return (
        isinstance(argv, list) and bool(argv)
        and all(isinstance(item, str) and "\x00" not in item for item in argv)
        and bool(argv[0].strip())
    )


def digest_file(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def drain_tail(stream, buffer, limit=MAX_OUTPUT_BYTES):
    """Drain a child pipe continuously while retaining only its final bounded bytes."""
    try:
        while True:
            chunk = stream.read(8192)
            if not chunk:
                break
            buffer.extend(chunk)
            if len(buffer) > limit:
                del buffer[:-limit]
    finally:
        stream.close()


def terminate_process(process):
    """Stop the task process group without invoking a shell."""
    if process.poll() is not None:
        return
    try:
        if os.name == "posix":
            os.killpg(process.pid, signal.SIGTERM)
        else:
            process.terminate()
    except ProcessLookupError:
        pass
    try:
        process.wait(timeout=2)
    except subprocess.TimeoutExpired:
        try:
            if os.name == "posix":
                os.killpg(process.pid, signal.SIGKILL)
            else:
                process.kill()
        except ProcessLookupError:
            pass
        process.wait()


def safe_workspace(value):
    root = Path(value).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("workspace must be an existing directory")
    return root


def loop_dir(root, create=False):
    path = root / ".loop"
    if path.is_symlink():
        raise ValueError(".loop must not be a symlink")
    if create:
        path.mkdir(exist_ok=True)
    if path.exists() and not path.is_dir():
        raise ValueError(".loop must be a directory")
    return path


@contextmanager
def state_lock(root):
    """Fail closed on concurrent writers; stale locks require human inspection."""
    folder = loop_dir(root, create=True)
    lock = folder / "engine.lock"
    try:
        fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError as exc:
        raise RuntimeError("LOOP state is locked; inspect .loop/engine.lock before continuing") from exc
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"pid": os.getpid(), "created_utc": utc_now()}, f)
            f.flush()
            os.fsync(f.fileno())
        yield
    finally:
        try:
            lock.unlink()
        except FileNotFoundError:
            pass


def atomic_json(path, value):
    path = Path(path)
    if path.is_symlink():
        raise ValueError("refusing to replace a symlinked state file")
    temp = path.with_name(path.name + ".tmp-" + uuid.uuid4().hex)
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
    fd = os.open(str(temp), flags, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(value, f, ensure_ascii=False, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, path)
    except Exception:
        try:
            temp.unlink()
        except FileNotFoundError:
            pass
        raise


def inventory(root):
    """Hash a bounded workspace inventory without following symlinks."""
    found, errors = {}, []
    count = 0

    def record_walk_error(exc):
        filename = getattr(exc, "filename", None)
        try:
            label = Path(filename).relative_to(root).as_posix() if filename else "."
        except (TypeError, ValueError):
            label = str(filename) if filename else "."
        errors.append(f"{label}: {type(exc).__name__}")

    for current, dirs, files in os.walk(
        root, topdown=True, followlinks=False, onerror=record_walk_error
    ):
        current_path = Path(current)
        traversable_dirs = []
        for name in sorted(dirs):
            if name in SKIP_DIRS:
                continue
            path = current_path / name
            if path.is_symlink():
                rel = path.relative_to(root).as_posix()
                count += 1
                if count > MAX_FILES:
                    errors.append("workspace inventory limit exceeded")
                    return found, errors
                try:
                    found[rel] = {"kind": "symlink", "target": os.readlink(path)}
                except OSError as exc:
                    errors.append(f"{rel}: {type(exc).__name__}")
                continue
            traversable_dirs.append(name)
        dirs[:] = traversable_dirs
        for name in sorted(files):
            path = current_path / name
            rel = path.relative_to(root).as_posix()
            count += 1
            if count > MAX_FILES:
                errors.append("workspace inventory limit exceeded")
                return found, errors
            try:
                if path.is_symlink():
                    found[rel] = {"kind": "symlink", "target": os.readlink(path)}
                    continue
                stat = path.stat()
                if not path.is_file():
                    continue
                if stat.st_size <= MAX_HASH_BYTES:
                    found[rel] = {"kind": "file", "size": stat.st_size, "sha256": digest_file(path)}
                else:
                    found[rel] = {"kind": "large", "size": stat.st_size, "mtime_ns": stat.st_mtime_ns}
            except OSError as exc:
                errors.append(f"{rel}: {type(exc).__name__}")
    return found, errors


def validate_state_shape(state):
    """Fail closed on malformed state before lifecycle code accesses nested fields."""
    mapping_fields = ("tasks", "baseline")
    list_fields = (
        "acceptance_criteria", "baseline_errors", "agent_executions",
        "checkpoints", "iterations", "defects", "evidence", "approvals",
        "blockers", "executions",
    )
    for field in mapping_fields:
        if not isinstance(state.get(field), dict):
            raise ValueError(f"malformed LOOP state: {field} must be an object")
    for field in list_fields:
        if not isinstance(state.get(field), list):
            raise ValueError(f"malformed LOOP state: {field} must be an array")
    revision = state.get("revision")
    if isinstance(revision, bool) or not isinstance(revision, int) or revision < 0:
        raise ValueError("malformed LOOP state: revision must be a non-negative integer")
    if not isinstance(state.get("objective"), str) or not state["objective"].strip():
        raise ValueError("malformed LOOP state: objective must be a non-empty string")
    if not isinstance(state.get("execution_id"), str) or not state["execution_id"]:
        raise ValueError("malformed LOOP state: execution_id is required")
    continuation_values = {"READY", "BLOCKED", "CANCELLED", "STAGNATED", "CYCLE_LIMIT_REACHED",
                           "RECONCILED", "RECONCILED_WITH_UNCERTAINTY"}
    if not isinstance(state.get("continuation"), str) or state["continuation"] not in continuation_values:
        raise ValueError("malformed LOOP state: continuation is invalid")
    if "continuation_before_blocked" in state and (
        not isinstance(state["continuation_before_blocked"], str)
        or state["continuation_before_blocked"] not in continuation_values
    ):
        raise ValueError("malformed LOOP state: continuation_before_blocked is invalid")
    identity = state.get("workspace_identity", {})
    if not isinstance(identity, dict):
        raise ValueError("malformed LOOP state: workspace_identity must be an object")
    for field in ("device", "inode"):
        value = identity.get(field)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"malformed LOOP state: workspace_identity.{field} is invalid")
    if len(state["tasks"]) > MAX_TASKS:
        raise ValueError("malformed LOOP state: task limit exceeded")
    if not state["acceptance_criteria"]:
        raise ValueError("malformed LOOP state: global acceptance criteria cannot be empty")
    if any(not isinstance(item, str) or not item.strip() for item in state["baseline_errors"]):
        raise ValueError("malformed LOOP state: baseline_errors must contain non-empty strings")
    latest_inventory_errors = state.get("last_inventory_errors", state["baseline_errors"])
    if not isinstance(latest_inventory_errors, list) or any(
        not isinstance(item, str) or not item.strip() for item in latest_inventory_errors
    ):
        raise ValueError("malformed LOOP state: last_inventory_errors must contain non-empty strings")

    task_statuses = {
        "PENDING", "READY", "RUNNING", "SUCCEEDED", "FAILED", "RUN_UNCERTAIN",
        "CANCELLED", "AWAITING_VERIFICATION", "VERIFICATION_FAILED", "VERIFIED",
        "COMPLETED",
    }
    criterion_statuses = {"NOT RUN", "PASSED", "FAILED", "INCONCLUSIVE"}

    def valid_file_evidence(record):
        return (
            isinstance(record, dict)
            and isinstance(record.get("description"), str) and bool(record["description"].strip())
            and isinstance(record.get("path"), str) and bool(record["path"].strip())
            and isinstance(record.get("sha256"), str)
            and re.fullmatch(r"[0-9a-f]{64}", record["sha256"]) is not None
        )

    for task_id, task in state["tasks"].items():
        if not isinstance(task_id, str) or not ID_RE.fullmatch(task_id) or not isinstance(task, dict):
            raise ValueError("malformed LOOP state: task registry entry is invalid")
        if task.get("id") != task_id or not isinstance(task.get("objective"), str) or not task["objective"].strip():
            raise ValueError(f"malformed LOOP state: task {task_id} identity/objective is invalid")
        if not isinstance(task.get("depends_on"), list) or any(
            not isinstance(dep, str) for dep in task["depends_on"]
        ):
            raise ValueError(f"malformed LOOP state: task {task_id} dependencies are invalid")
        if not isinstance(task.get("acceptance"), list) or not task["acceptance"]:
            raise ValueError(f"malformed LOOP state: task {task_id} acceptance criteria are invalid")
        if not isinstance(task.get("status"), str) or task.get("status") not in task_statuses:
            raise ValueError(f"malformed LOOP state: task {task_id} status is invalid")
        attempts = task.get("attempts")
        if isinstance(attempts, bool) or not isinstance(attempts, int) or attempts < 0:
            raise ValueError(f"malformed LOOP state: task {task_id} attempts are invalid")
        reconciliation = task.get("uncertain_reconciliation")
        if reconciliation is not None:
            proof = reconciliation.get("evidence") if isinstance(reconciliation, dict) else None
            if (
                not isinstance(reconciliation, dict)
                or not isinstance(reconciliation.get("outcome"), str)
                or reconciliation.get("outcome") not in {"APPLIED", "NOT_APPLIED"}
                or not isinstance(reconciliation.get("reason"), str)
                or not reconciliation["reason"].strip()
                or not isinstance(proof, dict)
                or not all(isinstance(proof.get(key), str) and proof[key].strip()
                           for key in ("description", "path", "sha256"))
                or not re.fullmatch(r"[0-9a-f]{64}", proof["sha256"])
            ):
                raise ValueError(f"malformed LOOP state: task {task_id} reconciliation record is invalid")
        criterion_ids = set()
        for criterion in task["acceptance"]:
            if (
                not isinstance(criterion, dict)
                or not isinstance(criterion.get("id"), str)
                or not ID_RE.fullmatch(criterion.get("id", ""))
                or not isinstance(criterion.get("criterion"), str)
                or not criterion.get("criterion", "").strip()
                or not isinstance(criterion.get("status"), str)
                or criterion.get("status") not in criterion_statuses
            ):
                raise ValueError(f"malformed LOOP state: task {task_id} has an invalid acceptance record")
            if criterion["id"] in criterion_ids:
                raise ValueError(f"malformed LOOP state: task {task_id} has duplicate acceptance IDs")
            criterion_ids.add(criterion["id"])
            if criterion["status"] == "PASSED" and not valid_file_evidence(criterion.get("evidence")):
                raise ValueError(
                    f"malformed LOOP state: task {task_id} PASSED acceptance requires hash-bound file evidence"
                )
        work_evidence = task.get("work_evidence")
        if work_evidence is not None and not valid_file_evidence(work_evidence):
            raise ValueError(f"malformed LOOP state: task {task_id} work evidence is invalid")
        if task["status"] in {"VERIFIED", "COMPLETED"}:
            if not valid_file_evidence(work_evidence):
                raise ValueError(
                    f"malformed LOOP state: task {task_id} {task['status']} requires hash-bound work evidence"
                )
            if any(item["status"] != "PASSED" for item in task["acceptance"]):
                raise ValueError(
                    f"malformed LOOP state: task {task_id} {task['status']} requires every acceptance criterion to be PASSED"
                )
    objective_criterion_ids = set()
    for criterion in state["acceptance_criteria"]:
        if (
            not isinstance(criterion, dict)
            or not isinstance(criterion.get("id"), str)
            or not ID_RE.fullmatch(criterion.get("id", ""))
            or not isinstance(criterion.get("criterion"), str)
            or not criterion.get("criterion", "").strip()
            or not isinstance(criterion.get("status"), str)
            or criterion.get("status") not in criterion_statuses
        ):
            raise ValueError("malformed LOOP state: global acceptance record is invalid")
        if criterion["id"] in objective_criterion_ids:
            raise ValueError("malformed LOOP state: global acceptance IDs are duplicated")
        objective_criterion_ids.add(criterion["id"])
        if criterion["status"] == "PASSED" and not valid_file_evidence(criterion.get("evidence")):
            raise ValueError(
                "malformed LOOP state: PASSED global acceptance requires hash-bound file evidence"
            )
    for field in ("executions", "agent_executions", "checkpoints", "defects", "approvals", "blockers", "evidence", "iterations"):
        if any(not isinstance(item, dict) for item in state[field]):
            raise ValueError(f"malformed LOOP state: {field} entries must be objects")

    execution_statuses = {"RUNNING", "SUCCEEDED", "FAILED", "RUN_UNCERTAIN", "CANCELLED"}
    for execution in state["executions"]:
        attempt = execution.get("attempt")
        if (
            not isinstance(execution.get("id"), str) or not execution["id"]
            or not isinstance(execution.get("task_id"), str)
            or execution.get("task_id") not in state["tasks"]
            or not isinstance(execution.get("status"), str)
            or execution.get("status") not in execution_statuses
            or not isinstance(execution.get("argv"), list) or not execution["argv"]
            or any(not isinstance(arg, str) for arg in execution["argv"])
            or isinstance(attempt, bool) or not isinstance(attempt, int) or attempt < 1
            or not isinstance(execution.get("idempotency_key"), str) or not execution["idempotency_key"]
        ):
            raise ValueError("malformed LOOP state: execution receipt is invalid")
    for task_id, task in state["tasks"].items():
        if task["status"] in {"RUNNING", "RUN_UNCERTAIN"} and not any(
            item.get("task_id") == task_id and item.get("status") == task["status"]
            for item in state["executions"]
        ):
            raise ValueError(
                f"malformed LOOP state: task {task_id} has no matching {task['status']} execution receipt"
            )
        task_executions = [item for item in state["executions"] if item.get("task_id") == task_id]
        if task["attempts"] != len(task_executions):
            raise ValueError(f"malformed LOOP state: task {task_id} attempt count does not match its execution receipts")

    blocker_statuses = {"OPEN", "RESOLVED"}
    for blocker in state["blockers"]:
        if (
            not isinstance(blocker.get("id"), str) or not ID_RE.fullmatch(blocker["id"])
            or not isinstance(blocker.get("reason"), str) or not blocker["reason"].strip()
            or not isinstance(blocker.get("next_safe_step"), str) or not blocker["next_safe_step"].strip()
            or not isinstance(blocker.get("status"), str)
            or blocker.get("status") not in blocker_statuses
        ):
            raise ValueError("malformed LOOP state: blocker record is invalid")
        if blocker["status"] == "RESOLVED":
            proof = blocker.get("resolution")
            if not isinstance(proof, dict) or not all(
                isinstance(proof.get(key), str) and proof[key].strip()
                for key in ("description", "path", "sha256")
            ) or not re.fullmatch(r"[0-9a-f]{64}", proof["sha256"]):
                raise ValueError("malformed LOOP state: resolved blocker proof is invalid")
    has_open_blocker = any(item["status"] == "OPEN" for item in state["blockers"])
    if has_open_blocker and not (
        state["continuation"] == "BLOCKED"
        or (
            state["continuation"] == "CANCELLED"
            and state.get("continuation_before_blocked") == "CANCELLED"
        )
    ):
        raise ValueError(
            "malformed LOOP state: an open blocker requires BLOCKED continuation "
            "or a preserved whole-execution cancellation"
        )
    if not has_open_blocker and state["continuation"] == "BLOCKED":
        raise ValueError(
            "malformed LOOP state: BLOCKED continuation requires an open blocker"
        )

    defect_statuses = {"OPEN", "RESOLVED_VERIFIED"}
    for defect in state["defects"]:
        if (
            not isinstance(defect.get("id"), str) or not ID_RE.fullmatch(defect["id"])
            or not isinstance(defect.get("severity"), str)
            or defect.get("severity") not in {"Critical", "High", "Medium", "Low"}
            or not isinstance(defect.get("description"), str) or not defect["description"].strip()
            or not isinstance(defect.get("evidence"), str) or not defect["evidence"].strip()
            or not isinstance(defect.get("status"), str)
            or defect.get("status") not in defect_statuses
        ):
            raise ValueError("malformed LOOP state: defect record is invalid")
        if defect["status"] == "RESOLVED_VERIFIED":
            proof = defect.get("verification")
            if not isinstance(proof, dict) or not all(
                isinstance(proof.get(key), str) and proof[key].strip()
                for key in ("description", "path", "sha256")
            ) or not re.fullmatch(r"[0-9a-f]{64}", proof["sha256"]):
                raise ValueError("malformed LOOP state: verified defect proof is invalid")

    for approval in state["approvals"]:
        if not all(
            isinstance(approval.get(key), str) and approval[key].strip()
            for key in ("action", "scope", "approval_reference")
        ):
            raise ValueError("malformed LOOP state: approval record is invalid")
        if approval["action"] == "EXECUTE_LOCAL_COMMAND" and (
            not isinstance(approval.get("command_fingerprint"), str)
            or not re.fullmatch(r"[0-9a-f]{64}", approval["command_fingerprint"])
        ):
            raise ValueError("malformed LOOP state: local command approval is not bound to an argv fingerprint")
        if "command_fingerprint" in approval and (
            not isinstance(approval["command_fingerprint"], str)
            or not re.fullmatch(r"[0-9a-f]{64}", approval["command_fingerprint"])
        ):
            raise ValueError("malformed LOOP state: approval command fingerprint is invalid")

    order = topological(state["tasks"])
    if "task_order" in state and (
        not isinstance(state["task_order"], list) or state["task_order"] != order
    ):
        raise ValueError("malformed LOOP state: task_order does not match the dependency graph")


def load_state(root):
    path = loop_dir(root) / "state.json"
    if path.is_symlink() or not path.is_file():
        raise ValueError("no valid .loop/state.json; initialise LOOP first")
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read LOOP state: {exc}") from exc
    if not isinstance(state, dict) or state.get("schema_version") != STATE_VERSION:
        raise ValueError("unsupported or malformed LOOP state schema")
    if state.get("workspace") != str(root):
        raise ValueError("saved state belongs to a different workspace")
    identity = state.get("workspace_identity", {})
    stat = root.stat()
    if identity and (identity.get("device"), identity.get("inode")) != (stat.st_dev, stat.st_ino):
        raise ValueError("workspace identity changed; refusing automatic resume")
    validate_state_shape(state)
    return state


def mutate(root, change):
    with state_lock(root):
        state = load_state(root)
        change(state)
        validate_state_shape(state)
        state["revision"] += 1
        state["updated_utc"] = utc_now()
        atomic_json(loop_dir(root) / "state.json", state)
    return state


def topological(tasks):
    indegree = {key: 0 for key in tasks}
    children = {key: [] for key in tasks}
    for key, task in tasks.items():
        if len(task["depends_on"]) != len(set(task["depends_on"])):
            raise ValueError(f"task {key} has duplicate dependencies")
        for parent in task["depends_on"]:
            if parent not in tasks:
                raise ValueError(f"task {key} depends on unknown task {parent}")
            if parent == key:
                raise ValueError(f"task {key} cannot depend on itself")
            indegree[key] += 1
            children[parent].append(key)
    ready = sorted(key for key, degree in indegree.items() if degree == 0)
    order = []
    while ready:
        node = ready.pop(0)
        order.append(node)
        for child in sorted(children[node]):
            indegree[child] -= 1
            if indegree[child] == 0:
                ready.append(child)
                ready.sort()
    if len(order) != len(tasks):
        raise ValueError("task dependency graph contains a cycle")
    return order


def refresh_ready(state):
    for task in state["tasks"].values():
        if task["status"] in {"PENDING", "READY"}:
            deps = [state["tasks"][key]["status"] for key in task["depends_on"]]
            task["status"] = "READY" if all(x == "COMPLETED" for x in deps) else "PENDING"


def init(root, objective, criteria):
    if not isinstance(objective, str) or not objective.strip() or not isinstance(criteria, list) or not criteria or any(not isinstance(x, str) or not x.strip() for x in criteria):
        raise ValueError("objective and at least one non-empty acceptance criterion are required")
    folder = loop_dir(root, create=True)
    with state_lock(root):
        state_path = folder / "state.json"
        if state_path.exists() or state_path.is_symlink():
            raise FileExistsError(".loop/state.json already exists; refusing to overwrite saved work")
        baseline, errors = inventory(root)
        state = {
            "schema_version": STATE_VERSION,
            "execution_id": str(uuid.uuid4()),
            "workspace": str(root),
            "workspace_identity": {"device": root.stat().st_dev, "inode": root.stat().st_ino},
            "created_utc": utc_now(),
            "updated_utc": utc_now(),
            "revision": 0,
            "objective": objective,
            "acceptance_criteria": [
                {"id": f"OBJ-A{i+1}", "criterion": x, "status": "NOT RUN", "evidence": None}
                for i, x in enumerate(criteria)
            ],
            "terminal_status": "INCOMPLETE",
            "continuation": "READY",
            "baseline": baseline,
            "last_inventory_sha256": digest_bytes(json.dumps(baseline, sort_keys=True, separators=(",", ":")).encode()),
            "no_progress_cycles": 0,
            "baseline_errors": errors,
            "last_inventory_errors": errors,
            "tasks": {},
            "agent_executions": [],
            "checkpoints": [{"at": utc_now(), "event": "INITIALIZED", "revision": 0}],
            "iterations": [],
            "defects": [],
            "evidence": [],
            "approvals": [],
            "blockers": [],
            "executions": []
        }
        atomic_json(state_path, state)
    return state


def safe_plan_path(root, value):
    """Resolve a plan file inside the selected workspace, allowing .loop/plan.json."""
    if not isinstance(value, (str, os.PathLike)):
        raise ValueError("plan path must be a workspace-relative or in-workspace absolute path")
    raw = os.fspath(value)
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("plan path is required")
    candidate = Path(raw)
    if not candidate.parts or any(part == ".." for part in candidate.parts):
        raise ValueError("plan path cannot escape the workspace")
    relative = candidate.relative_to(root) if candidate.is_absolute() else candidate
    if not relative.parts:
        raise ValueError("plan path must identify a file")
    current = root
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("plan path cannot traverse symlinks")
    resolved = current.resolve(strict=True)
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError("plan path escapes the workspace") from exc
    if not resolved.is_file():
        raise ValueError("plan path must be an existing regular file")
    return resolved


def add_plan(root, plan_path):
    plan_file = safe_plan_path(root, plan_path)
    data = json.loads(plan_file.read_text(encoding="utf-8"))
    specs = data.get("tasks") if isinstance(data, dict) else None
    if not isinstance(specs, list) or not specs or len(specs) > MAX_TASKS:
        raise ValueError(f"plan must contain 1..{MAX_TASKS} tasks in a 'tasks' array")
    planned = {}
    for item in specs:
        if not isinstance(item, dict):
            raise ValueError("each task must be a JSON object")
        task_id = item.get("id")
        title = item.get("objective") or item.get("title")
        owner = item.get("owner", "orchestrator")
        deps = item.get("depends_on", [])
        criteria = item.get("acceptance", [])
        if not isinstance(task_id, str) or not ID_RE.fullmatch(task_id):
            raise ValueError(f"invalid task id: {task_id!r}")
        if task_id in planned:
            raise ValueError(f"duplicate task id: {task_id}")
        if not isinstance(title, str) or not title.strip():
            raise ValueError(f"task {task_id} requires an objective")
        if not isinstance(owner, str) or not owner.strip():
            raise ValueError(f"task {task_id} owner must be a non-empty string")
        if not isinstance(deps, list) or any(not isinstance(x, str) for x in deps):
            raise ValueError(f"task {task_id} depends_on must be an array of IDs")
        if not isinstance(criteria, list) or not criteria or any(not isinstance(x, str) or not x.strip() for x in criteria):
            raise ValueError(f"task {task_id} requires non-empty acceptance strings")
        if any(not ID_RE.fullmatch(f"{task_id}-A{i+1}") for i in range(len(criteria))):
            raise ValueError(
                f"task {task_id} is too long to generate valid acceptance criterion IDs"
            )
        planned[task_id] = {
            "id": task_id, "objective": title.strip(), "owner": owner.strip(),
            "depends_on": list(deps), "criteria_text": [x.strip() for x in criteria]
        }

    def change(state):
        tasks = state["tasks"]
        added, updated = [], []
        for task_id, spec in planned.items():
            if task_id not in tasks:
                tasks[task_id] = {
                    "id": task_id, "objective": spec["objective"], "owner": spec["owner"],
                    "depends_on": spec["depends_on"], "acceptance": [
                        {"id": f"{task_id}-A{i+1}", "criterion": criterion,
                         "status": "NOT RUN", "evidence": None}
                        for i, criterion in enumerate(spec["criteria_text"])
                    ],
                    "status": "PENDING", "attempts": 0, "command_fingerprint": None,
                    "created_utc": utc_now(), "updated_utc": utc_now()
                }
                added.append(task_id)
                continue

            task = tasks[task_id]
            existing_criteria = [item.get("criterion") for item in task["acceptance"]]
            changed = (
                task["objective"] != spec["objective"]
                or task.get("owner", "orchestrator") != spec["owner"]
                or task["depends_on"] != spec["depends_on"]
                or existing_criteria != spec["criteria_text"]
            )
            if changed:
                started = (
                    task["status"] not in {"PENDING", "READY"}
                    or task.get("attempts", 0) > 0
                    or task.get("work_evidence") is not None
                    or any(item.get("evidence") is not None or item.get("status") != "NOT RUN"
                           for item in task["acceptance"])
                )
                if started:
                    raise ValueError(
                        f"task {task_id} has started; objective and acceptance are immutable, "
                        "and dependencies cannot change until a new task ID is created"
                    )
                task["objective"] = spec["objective"]
                task["owner"] = spec["owner"]
                task["depends_on"] = spec["depends_on"]
                task["acceptance"] = [
                    {"id": f"{task_id}-A{i+1}", "criterion": criterion,
                     "status": "NOT RUN", "evidence": None}
                    for i, criterion in enumerate(spec["criteria_text"])
                ]
                task["updated_utc"] = utc_now()
                updated.append(task_id)

        if len(tasks) > MAX_TASKS:
            raise ValueError(f"merged plan exceeds the {MAX_TASKS}-task limit")
        order = topological(tasks)
        state["task_order"] = order
        refresh_ready(state)
        if added or updated or not state.get("task_order"):
            state["checkpoints"].append({
                "at": utc_now(),
                "event": "PLAN_MERGED" if len(tasks) > len(added) else "PLAN_RECORDED",
                "added_task_ids": added,
                "updated_task_ids": updated,
                "task_count": len(tasks)
            })
    return mutate(root, change)

def safe_relative(root, value, must_exist=False):
    candidate = Path(value)
    if candidate.is_absolute() or not candidate.parts:
        raise ValueError("evidence paths must be non-empty and workspace-relative")
    if any(part in {"..", ".loop"} for part in candidate.parts):
        raise ValueError("evidence path cannot escape the workspace or point inside .loop")
    path = root / candidate
    current = root
    for part in candidate.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("evidence path cannot traverse symlinks")
    resolved = path.resolve(strict=must_exist)
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError("evidence path escapes the workspace") from exc
    if must_exist and not resolved.is_file():
        raise ValueError("evidence path must be an existing regular file")
    return path


def safe_run_log(root, value):
    """Resolve controller-owned output logs beneath .loop/runs only."""
    candidate = Path(value)
    if candidate.is_absolute() or len(candidate.parts) != 3 or candidate.parts[:2] != (".loop", "runs") or ".." in candidate.parts:
        raise ValueError("execution log path is outside .loop/runs")
    folder = loop_dir(root) / "runs"
    if folder.is_symlink():
        raise ValueError(".loop/runs must not be a symlink")
    path = folder / candidate.name
    if path.is_symlink():
        raise ValueError("execution log cannot be a symlink")
    resolved = path.resolve(strict=True)
    resolved.relative_to(folder.resolve(strict=True))
    if not resolved.is_file():
        raise ValueError("execution log must be a regular file")
    return resolved


def run_task(root, task_id, argv, allow_execution, timeout, idempotency_key, retry=False, confirm_safe_retry=False, approval_reference=None):
    if not allow_execution:
        raise PermissionError("command execution requires the explicit --allow-execution flag")
    if not isinstance(approval_reference, str) or not approval_reference.strip():
        raise PermissionError("command execution requires a recorded task-scoped approval reference")
    if not valid_argv(argv):
        raise ValueError("provide a non-empty argv array of NUL-free strings after --; shell strings are not accepted")
    if not isinstance(idempotency_key, str) or not idempotency_key.strip() or len(idempotency_key) > 128:
        raise ValueError("a non-empty idempotency key of at most 128 characters is required")
    if timeout < 1 or timeout > MAX_TIMEOUT:
        raise ValueError(f"timeout must be between 1 and {MAX_TIMEOUT} seconds")
    if retry and not confirm_safe_retry:
        raise PermissionError("retry requires --confirm-safe-retry after inspecting the previous attempt for side effects")
    fingerprint = argv_fingerprint(argv)
    evidence_dir = loop_dir(root) / "runs"
    if evidence_dir.is_symlink():
        raise ValueError(".loop/runs must not be a symlink")
    evidence_dir.mkdir(exist_ok=True)
    holder = {}
    def start(state):
        reconcile_completed_tasks(root, state)
        refresh_ready(state)
        if state.get("continuation") in {"CANCELLED", "BLOCKED", "STAGNATED", "CYCLE_LIMIT_REACHED"}:
            raise RuntimeError(f"execution stopped because continuation is {state['continuation']}")
        if any(t["status"] == "RUNNING" for t in state["tasks"].values()):
            raise RuntimeError("execution concurrency limit is 1; another task is RUNNING")
        if task_id not in state["tasks"]:
            raise ValueError(f"unknown task: {task_id}")
        task = state["tasks"][task_id]
        approved = any(
            item.get("action") == "EXECUTE_LOCAL_COMMAND"
            and item.get("scope") == f"task:{task_id}"
            and item.get("approval_reference") == approval_reference
            and item.get("command_fingerprint") == fingerprint
            for item in state["approvals"]
        )
        if not approved:
            raise PermissionError("no caller-attested approval receipt matches this task, exact argv fingerprint, and reference; the host must authenticate user consent")
        if not reconciliation_evidence_valid(root, task):
            raise ValueError("uncertain-execution reconciliation proof changed; task requires manual reconciliation again")
        if any(x.get("idempotency_key") == idempotency_key for x in state["executions"]):
            raise ValueError("idempotency key has already been used")
        if task["status"] == "RUN_UNCERTAIN":
            raise ValueError("previous execution is uncertain; reconcile actual side effects before retrying")
        if retry and task["status"] != "FAILED":
            raise ValueError("--retry is valid only for a task whose command execution failed")
        refresh_ready(state)
        if task["status"] != "READY" and not (retry and task["status"] == "FAILED"):
            raise ValueError(f"task {task_id} is {task['status']}, not READY; dependencies must be complete")
        if task["attempts"] >= MAX_ATTEMPTS:
            raise ValueError(f"task {task_id} reached the {MAX_ATTEMPTS}-attempt limit")
        if task["status"] == "FAILED" and not retry:
            raise ValueError("retrying a failed task requires --retry after inspecting its previous result")
        if task["status"] == "FAILED":
            previous = next((x for x in reversed(state["executions"]) if x["task_id"] == task_id), None)
            if not previous or previous.get("status") != "FAILED":
                raise ValueError("the last command did not fail; use reopen only after diagnosing a verification failure")
        if task["status"] == "FAILED" and task.get("command_fingerprint") != fingerprint:
            raise ValueError("retry command differs from failed attempt; create a new task instead")
        run_id = str(uuid.uuid4())
        task["attempts"] += 1
        task["command_fingerprint"] = fingerprint
        task["status"] = "RUNNING"
        task["updated_utc"] = utc_now()
        execution = {"id": run_id, "task_id": task_id, "attempt": task["attempts"], "argv": argv,
                     "command_fingerprint": fingerprint, "idempotency_key": idempotency_key,
                     "started_utc": utc_now(), "status": "RUNNING", "timeout_seconds": timeout}
        state["executions"].append(execution)
        state["checkpoints"].append({"at": utc_now(), "event": "TASK_STARTED", "task_id": task_id, "execution_id": run_id})
        holder["execution"] = execution
        refresh_ready(state)
    mutate(root, start)
    execution = holder["execution"]
    stdout_path = evidence_dir / (execution["id"] + ".stdout.log")
    stderr_path = evidence_dir / (execution["id"] + ".stderr.log")
    started = time.monotonic()
    status, code = "FAILED", None
    process = None
    stdout_buffer, stderr_buffer = bytearray(), bytearray()
    stdout_thread = stderr_thread = None
    try:
        process = subprocess.Popen(
            argv, cwd=str(root), shell=False, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            start_new_session=(os.name == "posix"),
        )
        stdout_thread = threading.Thread(target=drain_tail, args=(process.stdout, stdout_buffer), daemon=True)
        stderr_thread = threading.Thread(target=drain_tail, args=(process.stderr, stderr_buffer), daemon=True)
        stdout_thread.start()
        stderr_thread.start()
        try:
            code = process.wait(timeout=timeout)
            status = "SUCCEEDED" if code == 0 else "FAILED"
        except subprocess.TimeoutExpired:
            terminate_process(process)
            code, status = process.returncode, "RUN_UNCERTAIN"
            stderr_buffer.extend(b"\nLOOP stopped the timed-out process. Reconcile partial side effects before any retry.\n")
    except KeyboardInterrupt:
        if process is not None:
            terminate_process(process)
        status, code = "CANCELLED", None
        stderr_buffer.extend(b"\nLOOP cancelled the local process. Inspect any partial effects before resuming.\n")
    except OSError as exc:
        status, code = "FAILED", None
        stderr_buffer.extend(("LOOP could not start the command: " + str(exc) + "\n").encode("utf-8", errors="replace"))
    finally:
        if process is not None and process.poll() is None:
            terminate_process(process)
        for thread in (stdout_thread, stderr_thread):
            if thread is not None:
                thread.join(timeout=2)
        if any(thread is not None and thread.is_alive() for thread in (stdout_thread, stderr_thread)):
            # A child retaining the pipe after its parent exits is an untracked side effect.
            if os.name == "posix" and process is not None:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            for pipe in ((process.stdout, process.stderr) if process is not None else ()):
                try:
                    pipe.close()
                except OSError:
                    pass
            for thread in (stdout_thread, stderr_thread):
                if thread is not None:
                    thread.join(timeout=1)
            if status == "SUCCEEDED":
                status = "RUN_UNCERTAIN"
                stderr_buffer.extend(b"\nLOOP detected a child process retaining output pipes; inspect for leftover side effects.\n")
        with stdout_path.open("xb") as output_file:
            output_file.write(stdout_buffer[-MAX_OUTPUT_BYTES:])
            output_file.flush()
            os.fsync(output_file.fileno())
        with stderr_path.open("xb") as error_file:
            error_file.write(stderr_buffer[-MAX_OUTPUT_BYTES:])
            error_file.flush()
            os.fsync(error_file.fileno())
    finished = time.monotonic()
    stdout_hash = digest_file(stdout_path)
    stderr_hash = digest_file(stderr_path)
    def finish(state):
        ex = next(x for x in state["executions"] if x["id"] == execution["id"])
        task = state["tasks"][task_id]
        ex.update({"status": status, "returncode": code, "duration_seconds": round(finished-started, 3),
                   "finished_utc": utc_now(), "stdout_path": stdout_path.relative_to(root).as_posix(),
                   "stdout_sha256": stdout_hash, "stderr_path": stderr_path.relative_to(root).as_posix(),
                   "stderr_sha256": stderr_hash})
        task["status"] = status
        task["updated_utc"] = utc_now()
        if status == "CANCELLED":
            state["continuation"] = "CANCELLED"
        state["checkpoints"].append({"at": utc_now(), "event": "TASK_EXECUTION_FINISHED", "task_id": task_id, "status": status})
        refresh_ready(state)
    mutate(root, finish)
    return {"execution_id": execution["id"], "task_id": task_id, "status": status, "returncode": code,
            "stdout": stdout_path.relative_to(root).as_posix(), "stderr": stderr_path.relative_to(root).as_posix()}


def mark_work(root, task_id, summary, output_path):
    """Record a persisted deliverable produced by a host tool or local command."""
    if not isinstance(summary, str) or not summary.strip():
        raise ValueError("work summary is required")
    path = safe_relative(root, output_path, must_exist=True)
    evidence = {"description": summary.strip(), "path": Path(output_path).as_posix(),
                "sha256": digest_file(path), "recorded_utc": utc_now(), "source": "HOST_TOOL_OR_MANUAL"}
    def change(state):
        reconcile_completed_tasks(root, state)
        refresh_ready(state)
        task = state["tasks"].get(task_id)
        if not task:
            raise ValueError(f"unknown task: {task_id}")
        if not reconciliation_evidence_valid(root, task):
            raise ValueError("uncertain-execution reconciliation proof changed; task requires manual reconciliation again")
        if task["status"] not in {"READY", "SUCCEEDED"}:
            raise ValueError("work can be registered only for a READY host task or a SUCCEEDED local task")
        if any(state["tasks"][dep]["status"] != "COMPLETED" for dep in task["depends_on"]):
            raise ValueError("task dependencies are not completed")
        task["status"] = "AWAITING_VERIFICATION"
        task["work_evidence"] = evidence
        task["updated_utc"] = utc_now()
        state["evidence"].append({"task_id": task_id, "kind": "WORK_OUTPUT", **evidence})
        state["checkpoints"].append({"at": utc_now(), "event": "WORK_OUTPUT_RECORDED", "task_id": task_id})
    return mutate(root, change)


def evidence_matches(root, evidence):
    """Return whether a persisted evidence file still matches its recorded hash."""
    try:
        path = safe_relative(root, evidence.get("path", ""), must_exist=True)
        return bool(evidence.get("sha256")) and digest_file(path) == evidence["sha256"]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False


def reconciliation_evidence_valid(root, task):
    proof = task.get("uncertain_reconciliation")
    return not proof or evidence_matches(root, proof.get("evidence") or {})


def clear_task_verification(task):
    task["work_evidence"] = None
    for criterion in task["acceptance"]:
        criterion["status"] = "NOT RUN"
        criterion["evidence"] = None


def reconcile_completed_tasks(root, state):
    """Invalidate stale work and reconciliation proof before downstream operations."""
    changed = []
    for task_id in topological(state["tasks"]):
        task = state["tasks"][task_id]
        if task.get("uncertain_reconciliation") and not reconciliation_evidence_valid(root, task):
            latest = next(
                (item for item in reversed(state["executions"]) if item.get("task_id") == task_id),
                None,
            )
            if latest and latest.get("status") in {"SUCCEEDED", "FAILED"}:
                latest["status"] = "RUN_UNCERTAIN"
                latest["reconciliation"] = "Prior human reconciliation proof changed; a fresh reconciliation is required."
            if task["status"] != "RUN_UNCERTAIN":
                task["status"] = "RUN_UNCERTAIN"
                clear_task_verification(task)
                task["updated_utc"] = utc_now()
                changed.append(task_id)
            continue
        if task["status"] != "COMPLETED":
            continue
        dependencies_valid = all(
            state["tasks"][dependency]["status"] == "COMPLETED"
            for dependency in task["depends_on"]
        )
        work_valid = evidence_matches(root, task.get("work_evidence") or {})
        criteria_valid = True
        for criterion in task["acceptance"]:
            if criterion.get("status") != "PASSED":
                criteria_valid = False
                continue
            if not evidence_matches(root, criterion.get("evidence") or {}):
                criterion["status"] = "INCONCLUSIVE"
                criterion["evidence"] = None
                criteria_valid = False
        if not dependencies_valid or not work_valid or not criteria_valid:
            task["status"] = "AWAITING_VERIFICATION"
            task["updated_utc"] = utc_now()
            changed.append(task_id)
    invalidated = invalidate_incomplete_dependents(state)
    all_changed = changed + [task_id for task_id in invalidated if task_id not in changed]
    if all_changed:
        state["checkpoints"].append({
            "at": utc_now(),
            "event": "STALE_TASK_EVIDENCE_INVALIDATED",
            "task_ids": all_changed,
        })
    return all_changed


def record_check(root, task_id, criterion_id, status, evidence_text, evidence_path=None):
    if status not in {"PASSED", "FAILED", "NOT RUN", "INCONCLUSIVE"}:
        raise ValueError("invalid evidence status")
    if not isinstance(evidence_text, str) or not evidence_text.strip():
        raise ValueError("every check requires a concrete evidence description")
    evidence = {"description": evidence_text.strip(), "recorded_utc": utc_now(), "status": status}
    if evidence_path:
        path = safe_relative(root, evidence_path, must_exist=True)
        evidence.update({"path": Path(evidence_path).as_posix(), "sha256": digest_file(path)})
    if status == "PASSED" and not evidence_path:
        raise ValueError("PASSED requires a persisted, workspace-relative evidence file")
    def change(state):
        reconcile_completed_tasks(root, state)
        refresh_ready(state)
        task = state["tasks"].get(task_id) if task_id != "objective" else None
        target_criteria = task["acceptance"] if task else (state["acceptance_criteria"] if task_id == "objective" else None)
        if target_criteria is None:
            raise ValueError(f"unknown task: {task_id}")
        if task and task["status"] != "AWAITING_VERIFICATION":
            raise ValueError("task must register a persisted work product with mark-work before verification")
        if task and any(state["tasks"][dep]["status"] != "COMPLETED" for dep in task["depends_on"]):
            raise ValueError("task dependencies must be completed before verification")
        criterion = next((x for x in target_criteria if x["id"] == criterion_id), None)
        if not criterion:
            raise ValueError(f"unknown acceptance criterion: {criterion_id}")
        criterion["status"] = status
        criterion["evidence"] = evidence
        if task:
            task["updated_utc"] = utc_now()
        if task:
            if any(x["status"] == "FAILED" for x in task["acceptance"]):
                task["status"] = "VERIFICATION_FAILED"
            elif any(x["status"] in {"INCONCLUSIVE", "NOT RUN"} for x in task["acceptance"]):
                task["status"] = "AWAITING_VERIFICATION"
            elif all(x["status"] == "PASSED" for x in task["acceptance"]):
                task["status"] = "VERIFIED"
        state["evidence"].append({"task_id": task_id, "criterion_id": criterion_id, **evidence})
        refresh_ready(state)
    return mutate(root, change)


def complete_task(root, task_id):
    stale = {"criterion": None}
    def change(state):
        reconcile_completed_tasks(root, state)
        refresh_ready(state)
        task = state["tasks"].get(task_id)
        if not task:
            raise ValueError(f"unknown task: {task_id}")
        if task["status"] != "VERIFIED":
            raise ValueError("task cannot complete until all acceptance criteria have PASSED")
        work_ev = task.get("work_evidence")
        if not evidence_matches(root, work_ev or {}):
            if work_ev:
                task["status"] = "AWAITING_VERIFICATION"
                stale["criterion"] = "WORK_OUTPUT"
            else:
                raise ValueError("task requires an explicitly registered persisted work product; run mark-work first")
        for criterion in task["acceptance"]:
            ev = criterion.get("evidence") or {}
            try:
                path = safe_relative(root, ev.get("path", ""), must_exist=True)
                matches = digest_file(path) == ev.get("sha256")
            except (OSError, ValueError):
                matches = False
            if not matches:
                criterion["status"] = "INCONCLUSIVE"
                criterion["evidence"] = None
                task["status"] = "AWAITING_VERIFICATION"
                stale["criterion"] = criterion["id"]
                return
        if stale["criterion"] == "WORK_OUTPUT":
            return
        if any(state["tasks"][dep]["status"] != "COMPLETED" for dep in task["depends_on"]):
            raise ValueError("task dependencies are not completed")
        task["status"] = "COMPLETED"
        task["updated_utc"] = utc_now()
        refresh_ready(state)
        state["checkpoints"].append({"at": utc_now(), "event": "TASK_COMPLETED", "task_id": task_id})
    result = mutate(root, change)
    if stale["criterion"]:
        raise ValueError(f"persisted evidence changed for {stale['criterion']}; re-verify")
    return result


def observe(root):
    current, errors = inventory(root)
    holder = {}
    def change(state):
        state["last_inventory_errors"] = errors
        if len(state["iterations"]) >= MAX_ITERATIONS:
            if state.get("continuation") == "BLOCKED":
                if state.get("continuation_before_blocked") != "CANCELLED":
                    state["continuation_before_blocked"] = "CYCLE_LIMIT_REACHED"
            elif state.get("continuation") != "CANCELLED":
                state["continuation"] = "CYCLE_LIMIT_REACHED"
            state["checkpoints"].append({"at": utc_now(), "event": "CYCLE_LIMIT_REACHED", "limit": MAX_ITERATIONS})
            holder["observation"] = {"cycle_limit_reached": True, "limit": MAX_ITERATIONS}
            return
        base = state["baseline"]
        added = sorted(set(current) - set(base))
        removed = sorted(set(base) - set(current))
        changed = sorted(key for key in set(base) & set(current) if base[key] != current[key])
        current_hash = digest_bytes(json.dumps(current, sort_keys=True, separators=(",", ":")).encode())
        if current_hash == state.get("last_inventory_sha256"):
            state["no_progress_cycles"] += 1
        else:
            state["no_progress_cycles"] = 0
        state["last_inventory_sha256"] = current_hash
        observation = {"at": utc_now(), "added": added, "removed": removed, "changed": changed,
                       "inventory_errors": errors, "no_progress_cycles": state["no_progress_cycles"]}
        state["iterations"].append(observation)
        if state["no_progress_cycles"] >= 3:
            if state.get("continuation") == "BLOCKED":
                if state.get("continuation_before_blocked") != "CANCELLED":
                    state["continuation_before_blocked"] = "STAGNATED"
            elif state.get("continuation") != "CANCELLED":
                state["continuation"] = "STAGNATED"
            state["checkpoints"].append({"at": observation["at"], "event": "STAGNATION_DETECTED", "cycles": 3})
        state["checkpoints"].append({"at": observation["at"], "event": "OBSERVED", "revision_before": state["revision"]})
        holder["observation"] = observation
    mutate(root, change)
    return holder["observation"]


def invalidate_incomplete_dependents(state):
    """Reset completed descendants whose prerequisite is no longer complete."""
    invalidated = []
    for task_id in topological(state["tasks"]):
        task = state["tasks"][task_id]
        if any(state["tasks"][dep]["status"] != "COMPLETED" for dep in task["depends_on"]):
            if task["status"] in {"COMPLETED", "VERIFIED", "AWAITING_VERIFICATION", "VERIFICATION_FAILED", "FAILED", "SUCCEEDED"}:
                task["status"] = "PENDING"
                task["work_evidence"] = None
                for criterion in task["acceptance"]:
                    criterion["status"] = "NOT RUN"
                    criterion["evidence"] = None
                task["updated_utc"] = utc_now()
                invalidated.append(task_id)
    return invalidated


def resume(root):
    current, errors = inventory(root)
    holder = {}
    def change(state):
        uncertain = []
        state["last_inventory_errors"] = errors
        for task in state["tasks"].values():
            if task["status"] == "RUNNING":
                task["status"] = "RUN_UNCERTAIN"
                task["updated_utc"] = utc_now()
                uncertain.append(task["id"])
                active = next((x for x in reversed(state["executions"])
                               if x.get("task_id") == task["id"] and x.get("status") == "RUNNING"), None)
                if active:
                    active.update({"status": "RUN_UNCERTAIN", "reconciled_utc": utc_now(),
                                   "reconciliation": "Process state cannot be assumed after interruption."})
        for task in state["tasks"].values():
            proof_record = task.get("uncertain_reconciliation")
            if proof_record and not reconciliation_evidence_valid(root, task):
                latest = next(
                    (item for item in reversed(state["executions"]) if item.get("task_id") == task["id"]),
                    None,
                )
                if latest and latest.get("status") in {"SUCCEEDED", "FAILED"}:
                    latest["status"] = "RUN_UNCERTAIN"
                    latest["reconciliation"] = "Prior human reconciliation proof changed; a fresh reconciliation is required."
                if task["status"] != "RUN_UNCERTAIN":
                    task["status"] = "RUN_UNCERTAIN"
                    clear_task_verification(task)
                    task["updated_utc"] = utc_now()
            for criterion in task["acceptance"]:
                ev = criterion.get("evidence") or {}
                if criterion["status"] == "PASSED" and not evidence_matches(root, ev):
                    criterion["status"] = "INCONCLUSIVE"
                    criterion["evidence"] = None
                    if task["status"] in {"VERIFIED", "COMPLETED"}:
                        task["status"] = "AWAITING_VERIFICATION"
            work_ev = task.get("work_evidence")
            if task["status"] == "COMPLETED" and not evidence_matches(root, work_ev or {}):
                task["status"] = "AWAITING_VERIFICATION"
        for criterion in state["acceptance_criteria"]:
            if criterion["status"] == "PASSED" and not evidence_matches(root, criterion.get("evidence") or {}):
                criterion["status"] = "INCONCLUSIVE"
                criterion["evidence"] = None
        for blocker in state["blockers"]:
            proof = blocker.get("resolution") or {}
            if blocker.get("status") == "RESOLVED":
                try:
                    path = safe_relative(root, proof["path"], must_exist=True)
                    valid = digest_file(path) == proof["sha256"]
                except (OSError, ValueError, KeyError):
                    valid = False
                if not valid:
                    blocker["status"] = "OPEN"
                    blocker["reopened_reason"] = "resolution evidence changed or disappeared during resume"
        if any(x.get("status") == "OPEN" for x in state["blockers"]):
            if state.get("continuation") == "CANCELLED":
                # A whole-execution cancellation remains the terminal user decision.
                state["continuation_before_blocked"] = "CANCELLED"
            elif state.get("continuation") != "BLOCKED":
                state["continuation_before_blocked"] = state.get("continuation", "READY")
                state["continuation"] = "BLOCKED"
        elif state.get("continuation") == "BLOCKED":
            previous = state.pop("continuation_before_blocked", "RECONCILED")
            state["continuation"] = previous if previous in {"CANCELLED", "STAGNATED", "CYCLE_LIMIT_REACHED", "RECONCILED_WITH_UNCERTAINTY"} else "RECONCILED"
        for defect in state["defects"]:
            verification = defect.get("verification") or {}
            if defect["status"] == "RESOLVED_VERIFIED":
                try:
                    path = safe_relative(root, verification["path"], must_exist=True)
                    valid = digest_file(path) == verification["sha256"]
                except (OSError, ValueError, KeyError):
                    valid = False
                if not valid:
                    defect["status"] = "OPEN"
                    defect["reopened_reason"] = "resolution evidence changed or disappeared during resume"
        invalidated = invalidate_incomplete_dependents(state)

        uncertain = sorted(
            task["id"] for task in state["tasks"].values()
            if task["status"] == "RUN_UNCERTAIN"
        )
        base = state["baseline"]
        holder["reconciliation"] = {
            "uncertain_tasks": uncertain,
            "invalidated_dependent_tasks": invalidated,
            "added": sorted(set(current)-set(base)),
            "removed": sorted(set(base)-set(current)),
            "changed": sorted(k for k in set(base)&set(current) if base[k] != current[k]),
            "inventory_errors": errors
        }
        if state["continuation"] not in {"CANCELLED", "BLOCKED", "STAGNATED", "CYCLE_LIMIT_REACHED"}:
            state["continuation"] = "RECONCILED_WITH_UNCERTAINTY" if uncertain else "RECONCILED"
        state["checkpoints"].append({"at": utc_now(), "event": "RESUMED_AND_RECONCILED", **holder["reconciliation"]})
        refresh_ready(state)
    mutate(root, change)
    return holder["reconciliation"]


def reconcile_uncertain_task(root, task_id, outcome, reason, evidence_path):
    """Record a reviewed outcome for a task whose process side effects were uncertain."""
    if not isinstance(outcome, str) or outcome not in {"APPLIED", "NOT_APPLIED"}:
        raise ValueError("outcome must be APPLIED or NOT_APPLIED")
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("reconciliation requires a concrete reason")
    try:
        path = safe_relative(root, evidence_path, must_exist=True)
    except (OSError, ValueError) as exc:
        raise ValueError(f"reconciliation evidence is not a safe existing workspace file: {exc}") from exc
    proof = {
        "description": reason.strip(),
        "path": Path(evidence_path).as_posix(),
        "sha256": digest_file(path),
        "recorded_utc": utc_now(),
    }
    def change(state):
        reconcile_completed_tasks(root, state)
        task = state["tasks"].get(task_id)
        if not task:
            raise ValueError(f"unknown task: {task_id}")
        if task["status"] != "RUN_UNCERTAIN":
            raise ValueError("only RUN_UNCERTAIN tasks can be reconciled")
        execution = next(
            (item for item in reversed(state["executions"])
             if item.get("task_id") == task_id and item.get("status") == "RUN_UNCERTAIN"),
            None,
        )
        if not execution:
            raise ValueError("no uncertain execution receipt exists for this task")
        execution["status"] = "SUCCEEDED" if outcome == "APPLIED" else "FAILED"
        execution["reconciled_utc"] = utc_now()
        execution["reconciliation"] = "Human-reviewed outcome: " + outcome + ". " + reason.strip()
        task["uncertain_reconciliation"] = {
            "outcome": outcome, "reason": reason.strip(), "evidence": proof,
            "recorded_utc": utc_now(),
        }
        task["status"] = "SUCCEEDED" if outcome == "APPLIED" else "FAILED"
        task["updated_utc"] = utc_now()
        remaining = any(
            item["id"] != task_id and item["status"] == "RUN_UNCERTAIN"
            for item in state["tasks"].values()
        )
        if not remaining:
            if state.get("continuation") == "RECONCILED_WITH_UNCERTAINTY":
                state["continuation"] = "RECONCILED"
            if state.get("continuation_before_blocked") == "RECONCILED_WITH_UNCERTAINTY":
                state["continuation_before_blocked"] = "RECONCILED"
        state["checkpoints"].append({
            "at": utc_now(), "event": "UNCERTAIN_EXECUTION_RECONCILED",
            "task_id": task_id, "outcome": outcome,
            "evidence_path": proof["path"], "evidence_sha256": proof["sha256"],
        })
    return mutate(root, change)


def record_agent(root, task_id, agent_name, invocation_ref, result_path):
    if not isinstance(task_id, str) or not ID_RE.fullmatch(task_id):
        raise ValueError("agent result requires a valid task ID")
    if not isinstance(agent_name, str) or not agent_name.strip():
        raise ValueError("agent name is required")
    if not isinstance(invocation_ref, str) or not invocation_ref.strip():
        raise ValueError("agent invocation reference is required; do not record planned or imaginary delegation")
    if not isinstance(result_path, str) or not result_path.strip():
        raise ValueError("agent result requires a workspace-relative result file")
    path = safe_relative(root, result_path, must_exist=True)
    record = {"task_id": task_id, "agent": agent_name.strip(), "invocation_ref": invocation_ref.strip(),
              "result_path": Path(result_path).as_posix(), "result_sha256": digest_file(path),
              "received_utc": utc_now(), "trust": "UNVERIFIED"}
    def change(state):
        task = state["tasks"].get(task_id)
        if not task:
            raise ValueError(f"unknown task: {task_id}")
        if task["status"] in {"COMPLETED", "CANCELLED"}:
            raise ValueError(f"cannot attach an agent result to a {task['status']} task")
        if any(item["task_id"] == task_id and item["invocation_ref"] == record["invocation_ref"]
               for item in state["agent_executions"]):
            raise ValueError("agent invocation reference has already been recorded for this task")
        state["agent_executions"].append(record)
        state["checkpoints"].append({"at": utc_now(), "event": "AGENT_RESULT_RECORDED", "task_id": task_id})
    mutate(root, change)
    return record


def cancel(root, task_id=None):
    def change(state):
        if task_id is not None and task_id not in state["tasks"]:
            raise ValueError(f"unknown task: {task_id}")
        targets = [state["tasks"][task_id]] if task_id else list(state["tasks"].values())
        for task in targets:
            if task["status"] == "RUNNING":
                raise RuntimeError("task is running; interrupt its owning execution with Ctrl-C, then run resume")
            if task["status"] in {"COMPLETED", "CANCELLED"}:
                continue
            task["status"] = "CANCELLED"
            task["updated_utc"] = utc_now()
        if task_id is None:
            state["continuation"] = "CANCELLED"
            if "continuation_before_blocked" in state:
                state["continuation_before_blocked"] = "CANCELLED"
        refresh_ready(state)
        state["checkpoints"].append({"at": utc_now(), "event": "TASK_CANCELLED" if task_id else "CANCELLATION_RECORDED", "task_id": task_id})
    return mutate(root, change)


def reopen_task(root, task_id, reason, evidence):
    """Reopen a diagnosed failed or stale task without replaying an uncertain process."""
    if not all(isinstance(x, str) and x.strip() for x in (reason, evidence)):
        raise ValueError("reopening requires a diagnosis and evidence")
    def change(state):
        reconcile_completed_tasks(root, state)
        refresh_ready(state)
        task = state["tasks"].get(task_id)
        allowed = {"FAILED", "VERIFICATION_FAILED", "AWAITING_VERIFICATION", "VERIFIED", "COMPLETED"}
        if not task or task["status"] not in allowed:
            raise ValueError("only FAILED, VERIFICATION_FAILED, AWAITING_VERIFICATION, VERIFIED, or COMPLETED tasks can be reopened; RUN_UNCERTAIN requires manual reconciliation")
        ready = all(state["tasks"][dep]["status"] == "COMPLETED" for dep in task["depends_on"])
        task["status"] = "READY" if ready else "PENDING"
        task["reopened_reason"] = {"reason": reason.strip(), "evidence": evidence.strip(), "at": utc_now()}
        task["work_evidence"] = None
        for criterion in task["acceptance"]:
            criterion["status"] = "NOT RUN"
            criterion["evidence"] = None
        task["updated_utc"] = utc_now()
        invalidated = invalidate_incomplete_dependents(state)
        state["checkpoints"].append({"at": utc_now(), "event": "TASK_REOPENED", "task_id": task_id,
                                     "reason": reason.strip(), "evidence": evidence.strip(),
                                     "invalidated_dependent_tasks": invalidated})
    return mutate(root, change)


def note_defect(root, defect_id, severity, description, evidence):
    if not isinstance(defect_id, str) or not ID_RE.fullmatch(defect_id) or not isinstance(severity, str) or severity not in {"Critical", "High", "Medium", "Low"}:
        raise ValueError("defect requires a valid ID and severity")
    if not all(isinstance(x, str) and x.strip() for x in (description, evidence)):
        raise ValueError("defect description and evidence are required")
    record = {"id": defect_id, "severity": severity, "description": description.strip(),
              "evidence": evidence.strip(), "status": "OPEN", "recorded_utc": utc_now()}
    def change(state):
        if any(x["id"] == defect_id for x in state["defects"]):
            raise ValueError(f"duplicate defect ID: {defect_id}")
        state["defects"].append(record)
    return mutate(root, change)


def resolve_defect(root, defect_id, root_cause, resolution, evidence, evidence_path=None):
    if not all(isinstance(x, str) and x.strip() for x in (root_cause, resolution, evidence)):
        raise ValueError("root cause, resolution and verification evidence are required")
    if not evidence_path:
        raise ValueError("verified resolution requires a persisted evidence file")
    path = safe_relative(root, evidence_path, must_exist=True)
    verification = {"description": evidence.strip(), "recorded_utc": utc_now(),
                    "path": Path(evidence_path).as_posix(), "sha256": digest_file(path)}
    def change(state):
        item = next((x for x in state["defects"] if x["id"] == defect_id), None)
        if not item:
            raise ValueError(f"unknown defect: {defect_id}")
        if item["status"] != "OPEN":
            raise ValueError("only OPEN defects can be resolved")
        item.update({"status": "RESOLVED_VERIFIED", "root_cause": root_cause.strip(),
                     "resolution": resolution.strip(), "verification": verification})
    return mutate(root, change)


def record_approval(root, action, scope, approval_reference, command_fingerprint=None):
    if not all(isinstance(x, str) and x.strip() for x in (action, scope, approval_reference)):
        raise ValueError("approval requires the approved action, scope and user approval reference")
    if action.strip() == "EXECUTE_LOCAL_COMMAND" and (
        not isinstance(command_fingerprint, str)
        or not re.fullmatch(r"[0-9a-f]{64}", command_fingerprint)
    ):
        raise ValueError("local command approval must include the exact 64-character argv fingerprint")
    record = {"action": action.strip(), "scope": scope.strip(),
              "approval_reference": approval_reference.strip(), "recorded_utc": utc_now()}
    if command_fingerprint is not None:
        if not isinstance(command_fingerprint, str) or not re.fullmatch(r"[0-9a-f]{64}", command_fingerprint):
            raise ValueError("command fingerprint must be a 64-character lowercase SHA256 digest")
        record["command_fingerprint"] = command_fingerprint
    def change(state):
        state["approvals"].append(record)
    return mutate(root, change)


def record_blocker(root, reason, next_safe_step):
    if not all(isinstance(x, str) and x.strip() for x in (reason, next_safe_step)):
        raise ValueError("blocker reason and next safe step are required")
    record = {"id": "BLK-" + uuid.uuid4().hex[:8], "reason": reason.strip(),
              "next_safe_step": next_safe_step.strip(), "recorded_utc": utc_now(), "status": "OPEN"}
    def change(state):
        state["blockers"].append(record)
        if state.get("continuation") != "BLOCKED":
            state["continuation_before_blocked"] = state.get("continuation", "READY")
            state["continuation"] = "BLOCKED"
    result = mutate(root, change)
    return {"record": record, "revision": result["revision"]}


def resolve_blocker(root, blocker_id, resolution, evidence_path):
    """Close a blocker only with a recorded, persisted resolution artifact."""
    if not isinstance(resolution, str) or not resolution.strip():
        raise ValueError("blocker resolution description is required")
    path = safe_relative(root, evidence_path, must_exist=True)
    proof = {"description": resolution.strip(), "path": Path(evidence_path).as_posix(),
             "sha256": digest_file(path), "recorded_utc": utc_now()}
    def change(state):
        item = next((x for x in state["blockers"] if x["id"] == blocker_id), None)
        if not item:
            raise ValueError(f"unknown blocker: {blocker_id}")
        if item.get("status") != "OPEN":
            raise ValueError("only OPEN blockers can be resolved")
        item.update({"status": "RESOLVED", "resolution": proof})
        if not any(x.get("status") == "OPEN" for x in state["blockers"]):
            previous = state.get("continuation", "READY")
            if previous == "BLOCKED":
                previous = state.pop("continuation_before_blocked", "READY")
            state["continuation"] = previous if previous in {"CANCELLED", "STAGNATED", "CYCLE_LIMIT_REACHED", "RECONCILED_WITH_UNCERTAINTY"} else "READY"
        state["checkpoints"].append({"at": utc_now(), "event": "BLOCKER_RESOLVED", "blocker_id": blocker_id})
    return mutate(root, change)


def task_completion_evidence_valid(root, task):
    if not evidence_matches(root, task.get("work_evidence") or {}):
        return False
    criteria = task.get("acceptance", [])
    return bool(criteria) and all(
        item.get("status") == "PASSED"
        and evidence_matches(root, item.get("evidence") or {})
        for item in criteria
    )


def status(root):
    """Report live evidence validity without mutating the persisted execution record."""
    state = load_state(root)
    tasks = state["tasks"]
    task_statuses = {key: value["status"] for key, value in tasks.items()}
    for task_id in topological(tasks):
        task = tasks[task_id]
        if task.get("uncertain_reconciliation") and not reconciliation_evidence_valid(root, task):
            task_statuses[task_id] = "RUN_UNCERTAIN"
        deps_valid = all(task_statuses[dep] == "COMPLETED" for dep in task["depends_on"])
        if task_statuses[task_id] == "COMPLETED":
            if not deps_valid:
                task_statuses[task_id] = "PENDING"
            elif not task_completion_evidence_valid(root, task):
                task_statuses[task_id] = "AWAITING_VERIFICATION"
        elif task_statuses[task_id] in {"PENDING", "READY", "SUCCEEDED", "VERIFIED",
                                        "AWAITING_VERIFICATION", "VERIFICATION_FAILED", "FAILED"}:
            if not deps_valid:
                task_statuses[task_id] = "PENDING"
            elif task_statuses[task_id] == "PENDING":
                task_statuses[task_id] = "READY"

    all_criteria = (
        all(task_statuses[key] == "COMPLETED" for key in tasks)
        and all(c.get("status") == "PASSED" and evidence_matches(root, c.get("evidence") or {})
                for c in state["acceptance_criteria"])
    )
    all_done = bool(tasks) and all(value == "COMPLETED" for value in task_statuses.values())
    no_open_defects = all(
        item.get("status") == "RESOLVED_VERIFIED"
        and evidence_matches(root, item.get("verification") or {})
        for item in state["defects"]
    )
    open_blockers = []
    for item in state["blockers"]:
        if item.get("status") == "OPEN":
            open_blockers.append(item)
        elif item.get("status") == "RESOLVED" and not evidence_matches(root, item.get("resolution") or {}):
            reopened = dict(item)
            reopened["status"] = "OPEN"
            reopened["reopened_reason"] = "resolution evidence changed or disappeared"
            open_blockers.append(reopened)

    inventory_errors = state.get("last_inventory_errors", state["baseline_errors"])
    terminal = "COMPLETED" if (
        all_done and all_criteria and no_open_defects and not open_blockers
        and not state["baseline_errors"] and not inventory_errors
    ) else "INCOMPLETE"
    if state.get("continuation") == "CANCELLED":
        terminal = "CANCELLED"
    elif open_blockers or state.get("continuation") == "BLOCKED":
        terminal = "BLOCKED"
    elif state.get("continuation") in {"STAGNATED", "CYCLE_LIMIT_REACHED"}:
        terminal = "INCOMPLETE"
    return {"execution_id": state["execution_id"], "revision": state["revision"], "status": terminal,
            "continuation": state.get("continuation"), "objective": state["objective"],
            "tasks": task_statuses, "blockers": open_blockers,
            "open_or_unverified_defects": [
                item["id"] for item in state["defects"]
                if item.get("status") != "RESOLVED_VERIFIED"
                or not evidence_matches(root, item.get("verification") or {})
            ],
            "baseline_errors": state["baseline_errors"], "inventory_errors": inventory_errors}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", default=".", help="workspace root (default: current directory)")
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser("init"); p.add_argument("--objective", required=True); p.add_argument("--criterion", action="append", required=True)
    p = commands.add_parser("plan"); p.add_argument("file")
    commands.add_parser("status")
    commands.add_parser("observe")
    commands.add_parser("resume")
    p = commands.add_parser("run"); p.add_argument("--allow-execution", action="store_true"); p.add_argument("--timeout", type=int, default=120); p.add_argument("--idempotency-key", required=True); p.add_argument("--approval-reference", required=True); p.add_argument("--retry", action="store_true"); p.add_argument("--confirm-safe-retry", action="store_true"); p.add_argument("task_id"); p.add_argument("argv", nargs=argparse.REMAINDER)
    p = commands.add_parser("fingerprint"); p.add_argument("argv", nargs=argparse.REMAINDER)
    p = commands.add_parser("mark-work"); p.add_argument("task_id"); p.add_argument("--summary", required=True); p.add_argument("--path", required=True)
    p = commands.add_parser("check"); p.add_argument("task_id"); p.add_argument("criterion_id"); p.add_argument("--status", required=True); p.add_argument("--evidence", required=True); p.add_argument("--path")
    p = commands.add_parser("complete"); p.add_argument("task_id")
    p = commands.add_parser("reopen"); p.add_argument("task_id"); p.add_argument("--reason", required=True); p.add_argument("--evidence", required=True)
    p = commands.add_parser("reconcile-uncertain"); p.add_argument("task_id"); p.add_argument("--outcome", choices=("APPLIED", "NOT_APPLIED"), required=True); p.add_argument("--reason", required=True); p.add_argument("--evidence-path", required=True)
    p = commands.add_parser("agent-result"); p.add_argument("task_id"); p.add_argument("--agent", required=True); p.add_argument("--invocation-ref", required=True); p.add_argument("--result-file", required=True)
    p = commands.add_parser("cancel"); p.add_argument("task_id", nargs="?")
    p = commands.add_parser("defect"); p.add_argument("defect_id"); p.add_argument("--severity", required=True); p.add_argument("--description", required=True); p.add_argument("--evidence", required=True)
    p = commands.add_parser("resolve-defect"); p.add_argument("defect_id"); p.add_argument("--root-cause", required=True); p.add_argument("--resolution", required=True); p.add_argument("--evidence", required=True); p.add_argument("--path")
    p = commands.add_parser("approve"); p.add_argument("--action", required=True); p.add_argument("--scope", required=True); p.add_argument("--approval-reference", required=True); p.add_argument("--command-fingerprint")
    p = commands.add_parser("block"); p.add_argument("--reason", required=True); p.add_argument("--next-safe-step", required=True)
    p = commands.add_parser("resolve-blocker"); p.add_argument("blocker_id"); p.add_argument("--resolution", required=True); p.add_argument("--path", required=True)
    args = parser.parse_args(argv)
    try:
        root = safe_workspace(args.workspace)
        if args.command == "init":
            result = init(root, args.objective, args.criterion)
            output = {"execution_id": result["execution_id"], "status": result["terminal_status"], "state": ".loop/state.json", "baseline_files": len(result["baseline"])}
        elif args.command == "plan":
            result = add_plan(root, args.file); output = {"task_order": result["task_order"], "tasks": {k:v["status"] for k,v in result["tasks"].items()}, "revision": result["revision"]}
        elif args.command == "status": output = status(root)
        elif args.command == "observe": output = observe(root)
        elif args.command == "resume": output = resume(root)
        elif args.command == "run":
            raw = args.argv
            cmd = raw[1:] if raw and raw[0] == "--" else raw
            output = run_task(root, args.task_id, cmd, args.allow_execution, args.timeout, args.idempotency_key, args.retry, args.confirm_safe_retry, args.approval_reference)
        elif args.command == "fingerprint":
            raw = args.argv
            cmd = raw[1:] if raw and raw[0] == "--" else raw
            if not valid_argv(cmd):
                raise ValueError("provide a non-empty argv array of NUL-free strings after --")
            output = {"command_fingerprint": argv_fingerprint(cmd)}
        elif args.command == "mark-work":
            result = mark_work(root,args.task_id,args.summary,args.path); output = {"revision":result["revision"],"task_status":result["tasks"][args.task_id]["status"]}
        elif args.command == "check":
            result = record_check(root,args.task_id,args.criterion_id,args.status,args.evidence,args.path)
            task_status = result["tasks"][args.task_id]["status"] if args.task_id in result["tasks"] else "OBJECTIVE_CRITERIA_UPDATED"
            output = {"revision":result["revision"],"task_status":task_status}
        elif args.command == "complete":
            result = complete_task(root,args.task_id); output = {"revision":result["revision"],"task_status":result["tasks"][args.task_id]["status"]}
        elif args.command == "reopen":
            result = reopen_task(root,args.task_id,args.reason,args.evidence); output = {"revision":result["revision"],"task_status":result["tasks"][args.task_id]["status"]}
        elif args.command == "reconcile-uncertain":
            result = reconcile_uncertain_task(root,args.task_id,args.outcome,args.reason,args.evidence_path)
            output = {"revision":result["revision"],"task_status":result["tasks"][args.task_id]["status"]}
        elif args.command == "agent-result": output = record_agent(root,args.task_id,args.agent,args.invocation_ref,args.result_file)
        elif args.command == "cancel":
            result = cancel(root,args.task_id); output = {"revision":result["revision"],"continuation":result["continuation"]}
        elif args.command == "defect":
            result = note_defect(root,args.defect_id,args.severity,args.description,args.evidence); output = {"revision":result["revision"],"defects":len(result["defects"])}
        elif args.command == "resolve-defect":
            result = resolve_defect(root,args.defect_id,args.root_cause,args.resolution,args.evidence,args.path); output = {"revision":result["revision"]}
        elif args.command == "approve":
            result = record_approval(root,args.action,args.scope,args.approval_reference,args.command_fingerprint); output = {"revision":result["revision"]}
        elif args.command == "resolve-blocker":
            result = resolve_blocker(root,args.blocker_id,args.resolution,args.path); output = {"revision":result["revision"]}
        else:
            output = record_blocker(root,args.reason,args.next_safe_step)
        print(json.dumps({"ok": True, "result": output}, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, PermissionError, subprocess.SubprocessError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
