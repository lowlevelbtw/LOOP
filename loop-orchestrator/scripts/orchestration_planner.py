#!/usr/bin/env python3
"""Deterministic, side-effect-free task scheduling and specialist-skill routing.

This module recommends work to a coordinator. It does not spawn agents, execute
skills, change canonical run state, or grant host permissions.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9._+-]*", re.IGNORECASE)
ACTIVE_WORKER_STATES = {
    "SPAWN_REQUESTED", "RUNNING", "TIMED_OUT", "CANCEL_REQUESTED",
    "UNKNOWN_WORKER_STATE",
}
KNOWN_WORKER_STATES = ACTIVE_WORKER_STATES | {
    "NOT_REQUESTED", "RESULT_RECEIVED", "SPAWN_REJECTED", "CANCELLED",
}
KNOWN_TASK_STATES = {
    "PLANNED", "READY", "RUNNING", "AWAITING_VERIFICATION", "VERIFIED",
    "STALE", "BLOCKED", "FAILED", "UNCERTAIN", "CANCELLED",
}
PRIORITY_ORDER = {"urgent": 0, "critical": 0, "high": 1, "normal": 2, "low": 3}


def _tokens(value: str) -> set[str]:
    return {token.casefold() for token in TOKEN_RE.findall(value)}


def recommend_skills(
    task: dict[str, Any],
    catalog: list[dict[str, Any]],
    *,
    max_results: int = 3,
    min_matches: int = 1,
) -> list[dict[str, Any]]:
    """Return transparent keyword matches; never auto-load or execute a skill."""
    if not isinstance(task, dict) or not isinstance(catalog, list):
        raise ValueError("task must be an object and catalog must be an array")
    if type(max_results) is not int or type(min_matches) is not int or max_results < 1 or min_matches < 1:
        raise ValueError("max_results and min_matches must be positive integers")

    task_text_parts = [task.get("title", ""), task.get("objective", "")]
    criteria = task.get("acceptance_criteria", [])
    if isinstance(criteria, list):
        task_text_parts.extend(item for item in criteria if isinstance(item, str))
    task_tokens = _tokens(" ".join(item for item in task_text_parts if isinstance(item, str)))
    if not task_tokens:
        return []

    ranked: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for skill in catalog:
        if not isinstance(skill, dict) or skill.get("available") is not True:
            continue
        skill_id = skill.get("skill_id")
        name = skill.get("name")
        triggers = skill.get("trigger_terms", [])
        if not isinstance(skill_id, str) or not skill_id.strip() or skill_id in seen_ids:
            continue
        if not isinstance(name, str) or not isinstance(triggers, list):
            continue
        seen_ids.add(skill_id)
        matched: list[str] = []
        for trigger in triggers:
            if not isinstance(trigger, str) or not trigger.strip():
                continue
            trigger_tokens = _tokens(trigger)
            if trigger_tokens and trigger_tokens.issubset(task_tokens):
                matched.append(trigger.strip())
        if len(matched) < min_matches:
            continue
        ranked.append({
            "skill_id": skill_id,
            "name": name,
            "score": len(matched),
            "matched_terms": matched,
            "reason": "Matched declared trigger terms in the task; coordinator review is still required.",
            "auto_load": False,
        })

    ranked.sort(key=lambda item: (-item["score"], item["name"].casefold(), item["skill_id"]))
    return ranked[:max_results]


def _is_active_worker(worker: dict[str, Any]) -> bool:
    status = worker.get("status")
    return isinstance(status, str) and status in ACTIVE_WORKER_STATES


def _is_write_capable(record: dict[str, Any]) -> bool:
    permission = record.get("permission_class")
    write_scope = record.get("write_scope", [])
    # Unknown/missing permission metadata is treated as write-capable.
    return not (permission == "A0" and isinstance(write_scope, list) and not write_scope)


def _resource_locks(record: dict[str, Any]) -> set[str]:
    values = record.get("resource_locks", [])
    if not isinstance(values, list) or any(not isinstance(value, str) or not value for value in values):
        raise ValueError("resource_locks must be an array of non-empty strings")
    return set(values)


def select_ready_tasks(
    state: dict[str, Any],
    *,
    host_parallelism: bool = False,
    write_isolation_verified: bool = False,
    max_dispatch: int | None = None,
) -> list[str]:
    """Choose a deterministic dispatch batch without modifying state.

    `host_parallelism` means a real host-native delegation mechanism was
    discovered in this session. `write_isolation_verified` must mean the host
    actually enforces separate workspaces, not merely that paths differ.
    """
    if not isinstance(state, dict):
        raise ValueError("state must be an object")
    if type(host_parallelism) is not bool or type(write_isolation_verified) is not bool:
        raise ValueError("host_parallelism and write_isolation_verified must be booleans")
    if max_dispatch is not None and (type(max_dispatch) is not int or max_dispatch < 1):
        raise ValueError("max_dispatch must be a positive integer")
    tasks = state.get("tasks", [])
    workers = state.get("workers", [])
    budgets = state.get("budget_profile", {})
    if not isinstance(tasks, list) or not isinstance(workers, list) or not isinstance(budgets, dict):
        raise ValueError("tasks, workers, and budget_profile have invalid types")
    for index, worker in enumerate(workers):
        if not isinstance(worker, dict):
            raise ValueError(f"worker record at index {index} is not an object; refusing to ignore possible live work")
        worker_status = worker.get("status")
        if not isinstance(worker_status, str) or worker_status not in KNOWN_WORKER_STATES:
            raise ValueError(f"worker record at index {index} has an unknown or missing status")
    task_by_id: dict[str, dict[str, Any]] = {}
    order: dict[str, int] = {}
    for index, task in enumerate(tasks):
        if not isinstance(task, dict) or not isinstance(task.get("task_id"), str) or not task["task_id"].strip():
            raise ValueError("each task must be an object with a non-empty task_id")
        task_status = task.get("status")
        if not isinstance(task_status, str) or task_status not in KNOWN_TASK_STATES:
            raise ValueError(f"task {task['task_id']} has an unknown or missing status")
        task_id = task["task_id"]
        if task_id in task_by_id:
            raise ValueError(f"duplicate task_id: {task_id}")
        task_by_id[task_id] = task
        order[task_id] = index

    status_by_id = {task_id: task.get("status") for task_id, task in task_by_id.items()}
    active = [worker for worker in workers if isinstance(worker, dict) and _is_active_worker(worker)]
    active_write = [worker for worker in active if _is_write_capable(worker)]
    active_read = [worker for worker in active if not _is_write_capable(worker)]

    write_freeze = state.get("write_freeze")
    freeze_status = write_freeze.get("status") if isinstance(write_freeze, dict) else None
    freeze_active = write_freeze is not None and freeze_status != "RELEASED"
    unknown_writer = any(
        worker.get("status") in {"TIMED_OUT", "CANCEL_REQUESTED", "UNKNOWN_WORKER_STATE"}
        and _is_write_capable(worker)
        for worker in active
    )

    read_limit = budgets.get("max_concurrent_read_workers", 1)
    write_limit = budgets.get("max_concurrent_write_workers", 1)
    if type(read_limit) is not int or read_limit < 0 or type(write_limit) is not int or write_limit < 0:
        raise ValueError("concurrency budgets must be non-negative integers")

    if not host_parallelism:
        total_limit = 1
    else:
        total_limit = read_limit + write_limit
    if max_dispatch is not None:
        total_limit = min(total_limit, max_dispatch)
    slots = max(0, total_limit - len(active))
    if slots == 0:
        return []

    ready: list[dict[str, Any]] = []
    for task in tasks:
        if task.get("status") != "READY":
            continue
        deps = task.get("required_dependencies", [])
        if not isinstance(deps, list) or any(not isinstance(dep, str) or not dep.strip() for dep in deps):
            raise ValueError(f"required_dependencies must contain non-empty task IDs: {task['task_id']}")
        missing = [dep for dep in deps if dep not in status_by_id]
        if missing:
            raise ValueError(f"unknown dependencies for {task['task_id']}: {missing}")
        if any(status_by_id[dep] != "VERIFIED" for dep in deps):
            continue
        priority = task.get("priority", "normal")
        if not isinstance(priority, str) or priority.casefold() not in PRIORITY_ORDER:
            raise ValueError(f"unsupported priority for {task['task_id']}: {priority!r}")
        ready.append(task)

    ready.sort(key=lambda task: (PRIORITY_ORDER[task.get("priority", "normal").casefold()], order[task["task_id"]]))

    selected: list[dict[str, Any]] = []
    selected_read = 0
    selected_write = 0
    locked = set().union(*(_resource_locks(worker) for worker in active)) if active else set()
    active_worktree_values = [
        worker.get("worktree_id") for worker in active_write
        if isinstance(worker.get("worktree_id"), str) and worker.get("worktree_id")
    ]
    active_worktree_ids = set(active_worktree_values)
    active_worktree_collision = len(active_worktree_values) != len(active_worktree_ids)

    for task in ready:
        if len(selected) >= slots:
            break
        task_id = task["task_id"]
        permission = task.get("permission_class", "A1")
        write_scope = task.get("write_scope", [])
        if not isinstance(permission, str) or permission not in {"A0", "A1", "A2", "A3"}:
            raise ValueError(f"unsupported permission_class for {task_id}: {permission!r}")
        if not isinstance(write_scope, list) or any(not isinstance(item, str) or not item.strip() for item in write_scope):
            raise ValueError(f"write_scope must contain non-empty strings: {task_id}")
        if permission == "A0" and write_scope:
            raise ValueError(f"A0 task has a write_scope: {task_id}")
        is_write = bool(write_scope) or permission in {"A1", "A2", "A3"}
        mode = task.get("execution_mode", "sequential")
        if not isinstance(mode, str) or mode not in {"sequential", "parallel_eligible"}:
            raise ValueError(f"unsupported execution_mode for {task_id}: {mode!r}")
        if permission in {"A2", "A3"} and mode != "sequential":
            raise ValueError(f"consequential task {task_id} must use sequential execution")
        locks = _resource_locks(task)
        if locked.intersection(locks):
            continue
        if mode == "sequential" and (active or selected):
            continue
        if permission in {"A2", "A3"} and (active or selected):
            continue
        if not host_parallelism and (active or selected):
            continue

        if is_write:
            if freeze_active or unknown_writer:
                continue
            if selected_write + len(active_write) >= write_limit:
                continue
            if not write_isolation_verified:
                # Without host-enforced isolation, do not overlap a writer with
                # any active/selected worker, including read-only observers.
                if active or selected:
                    continue
            else:
                if active_worktree_collision:
                    continue
                if any(not isinstance(worker.get("worktree_id"), str) or not worker.get("worktree_id") for worker in active_write):
                    continue
                worktree_id = task.get("worktree_id")
                if not isinstance(worktree_id, str) or not worktree_id or worktree_id in active_worktree_ids:
                    continue
                if any(item.get("worktree_id") == worktree_id for item in selected if _is_write_capable(item)):
                    continue
            selected_write += 1
        else:
            if selected_read + len(active_read) >= read_limit:
                continue
            if (active_write or selected_write) and not write_isolation_verified:
                continue
            selected_read += 1

        selected.append(task)
        locked.update(locks)
        if mode == "sequential" or permission in {"A2", "A3"}:
            break

    return [task["task_id"] for task in selected]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    schedule = sub.add_parser("schedule", help="select ready tasks from a persisted state file")
    schedule.add_argument("state", type=Path)
    schedule.add_argument("--host-parallelism", action="store_true")
    schedule.add_argument("--write-isolation-verified", action="store_true")
    schedule.add_argument("--max-dispatch", type=int)
    route = sub.add_parser("route-skills", help="rank available specialist skills from a JSON catalog")
    route.add_argument("task", type=Path)
    route.add_argument("catalog", type=Path)
    route.add_argument("--max-results", type=int, default=3)
    args = parser.parse_args(argv)
    try:
        if args.command == "schedule":
            state = json.loads(args.state.read_text(encoding="utf-8"))
            result = select_ready_tasks(
                state,
                host_parallelism=args.host_parallelism,
                write_isolation_verified=args.write_isolation_verified,
                max_dispatch=args.max_dispatch,
            )
            print(json.dumps({"selected_task_ids": result, "dispatch_performed": False}, indent=2))
        else:
            task = json.loads(args.task.read_text(encoding="utf-8"))
            catalog = json.loads(args.catalog.read_text(encoding="utf-8"))
            result = recommend_skills(task, catalog, max_results=args.max_results)
            print(json.dumps({"recommendations": result, "skills_loaded": False}, indent=2))
        return 0
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())