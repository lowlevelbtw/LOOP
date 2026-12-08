from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from scripts.orchestration_planner import recommend_skills, select_ready_tasks
from scripts.project_memory import MemoryError, add_memory, remove_memory, search_memory, memory_path
from scripts.worktree_manager import WorktreeError, add_worktree, inspect_worktrees, remove_worktree


PACKAGE_ROOT = Path(__file__).resolve().parents[1]


def _run_cli(script: str, *args: object) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(PACKAGE_ROOT / "scripts" / script), *(str(arg) for arg in args)],
        text=True,
        capture_output=True,
        check=False,
    )


class SkillRoutingTests(unittest.TestCase):
    def test_routes_only_available_skills_and_explains_matches(self):
        task = {"title": "Fix Python test failures", "objective": "Debug failing unit tests", "acceptance_criteria": ["Python tests pass"]}
        catalog = [
            {"skill_id": "python-debug", "name": "Python Debugging", "available": True, "trigger_terms": ["python", "unit tests", "debug"]},
            {"skill_id": "design", "name": "Visual Design", "available": True, "trigger_terms": ["branding", "layout"]},
            {"skill_id": "not-installed", "name": "Unavailable", "available": False, "trigger_terms": ["python"]},
        ]
        result = recommend_skills(task, catalog)
        self.assertEqual([item["skill_id"] for item in result], ["python-debug"])
        self.assertEqual(result[0]["score"], 3)
        self.assertFalse(result[0]["auto_load"])

    def test_skill_ranking_is_deterministic(self):
        task = {"title": "Python automation"}
        catalog = [
            {"skill_id": "b", "name": "B", "available": True, "trigger_terms": ["python"]},
            {"skill_id": "a", "name": "A", "available": True, "trigger_terms": ["python"]},
        ]
        self.assertEqual([x["skill_id"] for x in recommend_skills(task, catalog)], ["a", "b"])


    def test_skill_router_requires_integer_limits(self):
        task = {"title": "Python tests"}
        catalog = [{"skill_id": "test", "name": "Testing", "available": True, "trigger_terms": ["python"]}]
        with self.assertRaisesRegex(ValueError, "positive integers"):
            recommend_skills(task, catalog, max_results=1.5)
        with self.assertRaisesRegex(ValueError, "positive integers"):
            recommend_skills(task, catalog, min_matches=True)

    def test_route_skills_cli_reports_recommendations_without_loading(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            task = root / "task.json"
            catalog = root / "catalog.json"
            task.write_text(json.dumps({"title": "Python unit tests"}), encoding="utf-8")
            catalog.write_text(json.dumps([{
                "skill_id": "python-tests", "name": "Python Tests",
                "available": True, "trigger_terms": ["python", "unit tests"],
            }]), encoding="utf-8")
            result = _run_cli("orchestration_planner.py", "route-skills", task, catalog)
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual([item["skill_id"] for item in payload["recommendations"]], ["python-tests"])
        self.assertFalse(payload["skills_loaded"])
        self.assertFalse(payload["recommendations"][0]["auto_load"])


class SchedulerTests(unittest.TestCase):
    def state(self):
        return {
            "budget_profile": {"max_concurrent_read_workers": 3, "max_concurrent_write_workers": 1},
            "write_freeze": None,
            "workers": [],
            "tasks": [
                {"task_id": "T-dep", "status": "VERIFIED", "required_dependencies": [], "permission_class": "A0"},
                {"task_id": "T-next", "status": "PLANNED", "required_dependencies": [], "permission_class": "A0"},
                {"task_id": "T-blocked", "status": "READY", "required_dependencies": ["T-next"], "permission_class": "A0", "execution_mode": "parallel_eligible"},
                {"task_id": "T-low", "status": "READY", "required_dependencies": ["T-dep"], "permission_class": "A0", "execution_mode": "parallel_eligible", "priority": "low"},
                {"task_id": "T-high", "status": "READY", "required_dependencies": ["T-dep"], "permission_class": "A0", "execution_mode": "parallel_eligible", "priority": "high"},
                {"task_id": "T-write", "status": "READY", "required_dependencies": ["T-dep"], "permission_class": "A1", "write_scope": ["src/**"], "execution_mode": "parallel_eligible"},
            ],
        }

    def test_only_verified_dependencies_and_available_read_tasks_are_scheduled(self):
        selected = select_ready_tasks(self.state(), host_parallelism=True, max_dispatch=3)
        self.assertEqual(selected, ["T-high", "T-low"])

    def test_write_parallelism_requires_host_enforced_worktree_isolation(self):
        state = self.state()
        state["budget_profile"]["max_concurrent_write_workers"] = 2
        state["tasks"] = [state["tasks"][0], state["tasks"][-1], {"task_id": "T-write2", "status": "READY", "required_dependencies": ["T-dep"], "permission_class": "A1", "write_scope": ["docs/**"], "execution_mode": "parallel_eligible", "worktree_id": "wt-2"}]
        state["tasks"][1]["worktree_id"] = "wt-1"
        self.assertEqual(select_ready_tasks(state, host_parallelism=True), ["T-write"])
        self.assertEqual(select_ready_tasks(state, host_parallelism=True, write_isolation_verified=True), ["T-write", "T-write2"])

    def test_unknown_writer_freeze_blocks_writes(self):
        state = self.state()
        state["tasks"] = [state["tasks"][0], state["tasks"][-1]]
        state["workers"] = [{"status": "UNKNOWN_WORKER_STATE", "permission_class": "A1", "write_scope": ["src/**"]}]
        state["write_freeze"] = {"status": "ACTIVE", "scope": ["*"]}
        self.assertEqual(select_ready_tasks(state, host_parallelism=True, write_isolation_verified=True), [])

    def test_released_write_freeze_does_not_block_new_work(self):
        state = self.state()
        state["tasks"] = [state["tasks"][0], state["tasks"][-1]]
        state["write_freeze"] = {"status": "RELEASED", "scope": ["src/**"]}
        self.assertEqual(select_ready_tasks(state), ["T-write"])

    def test_a0_task_cannot_claim_a_write_scope(self):
        state = self.state()
        state["tasks"] = [{"task_id": "T-bad", "status": "READY", "required_dependencies": [], "permission_class": "A0", "write_scope": ["src/**"]}]
        with self.assertRaises(ValueError):
            select_ready_tasks(state)

    def test_active_resource_lock_blocks_conflicting_task(self):
        state = self.state()
        state["tasks"] = [state["tasks"][0], {"task_id": "T-write", "status": "READY", "required_dependencies": ["T-dep"], "permission_class": "A1", "write_scope": ["src/**"], "resource_locks": ["repo:src"], "execution_mode": "parallel_eligible"}]
        state["workers"] = [{"status": "RUNNING", "permission_class": "A0", "resource_locks": ["repo:src"]}]
        self.assertEqual(select_ready_tasks(state, host_parallelism=True), [])

    def test_sequential_default_dispatches_one_task(self):
        state = self.state()
        self.assertEqual(select_ready_tasks(state), ["T-high"])


    def test_schedule_cli_recommends_without_dispatching(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "state.json"
            path.write_text(json.dumps({
                "budget_profile": {"max_concurrent_read_workers": 1, "max_concurrent_write_workers": 1},
                "workers": [], "write_freeze": None,
                "tasks": [{
                    "task_id": "T-cli", "status": "READY", "required_dependencies": [],
                    "permission_class": "A0", "write_scope": [],
                }],
            }), encoding="utf-8")
            result = _run_cli("orchestration_planner.py", "schedule", path)
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["selected_task_ids"], ["T-cli"])
        self.assertFalse(payload["dispatch_performed"])

    def test_malformed_worker_record_fails_closed(self):
        state = self.state()
        state["workers"] = [None]
        with self.assertRaisesRegex(ValueError, "worker record"):
            select_ready_tasks(state)

    def test_unknown_worker_status_fails_closed(self):
        state = self.state()
        state["workers"] = [{"status": "MAYBE_RUNNING", "permission_class": "A0", "write_scope": []}]
        with self.assertRaisesRegex(ValueError, "unknown or missing status"):
            select_ready_tasks(state)

    def test_unknown_task_status_fails_closed(self):
        state = self.state()
        state["tasks"][-1]["status"] = "MAYBE_READY"
        with self.assertRaisesRegex(ValueError, "unknown or missing status"):
            select_ready_tasks(state)

    def test_sequential_task_stops_the_dispatch_batch(self):
        state = self.state()
        state["budget_profile"] = {"max_concurrent_read_workers": 3, "max_concurrent_write_workers": 0}
        state["tasks"] = [
            {"task_id": "T-first", "status": "READY", "required_dependencies": [], "permission_class": "A0", "execution_mode": "sequential"},
            {"task_id": "T-next", "status": "READY", "required_dependencies": [], "permission_class": "A0", "execution_mode": "parallel_eligible"},
        ]
        self.assertEqual(select_ready_tasks(state, host_parallelism=True), ["T-first"])

    def test_consequential_actions_cannot_be_parallel_eligible(self):
        state = self.state()
        state["tasks"] = [{
            "task_id": "T-publish", "status": "READY", "required_dependencies": [],
            "permission_class": "A2", "write_scope": ["release"], "execution_mode": "parallel_eligible",
        }]
        with self.assertRaisesRegex(ValueError, "must use sequential"):
            select_ready_tasks(state, host_parallelism=True, write_isolation_verified=True)

    def test_consequential_action_waits_for_any_active_worker(self):
        state = self.state()
        state["tasks"] = [{
            "task_id": "T-publish", "status": "READY", "required_dependencies": [],
            "permission_class": "A2", "write_scope": ["release"], "execution_mode": "sequential",
        }]
        state["workers"] = [{"status": "RUNNING", "permission_class": "A0", "write_scope": []}]
        self.assertEqual(select_ready_tasks(state, host_parallelism=True), [])

    def test_duplicate_active_worktree_ids_block_new_writes(self):
        state = self.state()
        state["budget_profile"] = {"max_concurrent_read_workers": 0, "max_concurrent_write_workers": 3}
        state["workers"] = [
            {"status": "RUNNING", "permission_class": "A1", "write_scope": ["src/**"], "worktree_id": "shared"},
            {"status": "RUNNING", "permission_class": "A1", "write_scope": ["docs/**"], "worktree_id": "shared"},
        ]
        state["tasks"] = [{
            "task_id": "T-new", "status": "READY", "required_dependencies": [],
            "permission_class": "A1", "write_scope": ["tests/**"],
            "execution_mode": "parallel_eligible", "worktree_id": "new-worktree",
        }]
        self.assertEqual(select_ready_tasks(state, host_parallelism=True, write_isolation_verified=True), [])

    def test_scheduler_rejects_non_boolean_host_capabilities_and_non_integer_limits(self):
        state = self.state()
        with self.assertRaisesRegex(ValueError, "must be booleans"):
            select_ready_tasks(state, host_parallelism=1)
        with self.assertRaisesRegex(ValueError, "must be booleans"):
            select_ready_tasks(state, write_isolation_verified=1)
        with self.assertRaisesRegex(ValueError, "positive integer"):
            select_ready_tasks(state, max_dispatch=1.5)
        with self.assertRaisesRegex(ValueError, "positive integer"):
            select_ready_tasks(state, max_dispatch=True)

    def test_unhashable_state_values_return_value_errors(self):
        state = self.state()
        state["workers"] = [{"status": []}]
        with self.assertRaisesRegex(ValueError, "unknown or missing status"):
            select_ready_tasks(state)
        state = self.state()
        state["tasks"] = [state["tasks"][0], state["tasks"][-1]]
        state["tasks"][-1]["permission_class"] = []
        with self.assertRaisesRegex(ValueError, "unsupported permission_class"):
            select_ready_tasks(state)
        state = self.state()
        state["tasks"] = [state["tasks"][0], state["tasks"][-1]]
        state["tasks"][-1]["execution_mode"] = []
        with self.assertRaisesRegex(ValueError, "unsupported execution_mode"):
            select_ready_tasks(state)

class ProjectMemoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        self.future = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()

    def tearDown(self):
        self.temp.cleanup()

    def test_memory_requires_explicit_approval_and_non_sensitive_confirmation(self):
        with self.assertRaises(MemoryError):
            add_memory(self.root, "demo", "Uses Python", ["E-1"], self.future, user_approved=False, non_sensitive_confirmed=True)

    def test_memory_expiry_must_be_future_and_within_one_year(self):
        past = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
        with self.assertRaises(MemoryError):
            add_memory(self.root, "demo", "Uses Python", ["E-1"], past, user_approved=True, non_sensitive_confirmed=True)
        distant = (datetime.now(timezone.utc) + timedelta(days=400)).isoformat()
        with self.assertRaises(MemoryError):
            add_memory(self.root, "demo", "Uses Python", ["E-1"], distant, user_approved=True, non_sensitive_confirmed=True)

    def test_memory_requires_at_least_one_source_evidence_id(self):
        with self.assertRaises(MemoryError):
            add_memory(self.root, "demo", "Uses Python", [], self.future, user_approved=True, non_sensitive_confirmed=True)

    def test_memory_is_project_scoped_and_evidence_linked(self):
        entry = add_memory(self.root, "demo", "Project uses Python 3.13", ["E-1", "E-2"], self.future, user_approved=True, non_sensitive_confirmed=True)
        self.assertTrue(memory_path(self.root, "demo").is_file())
        self.assertEqual(entry["source_evidence_ids"], ["E-1", "E-2"])
        self.assertEqual(len(search_memory(self.root, "demo", "Python 3.13")), 1)
        self.assertEqual(search_memory(self.root, "other-project"), [])

    def test_expired_memory_is_not_returned(self):
        entry = add_memory(self.root, "demo", "Use the documented fallback", ["E-3"], self.future, user_approved=True, non_sensitive_confirmed=True)
        path = memory_path(self.root, "demo")
        store = json.loads(path.read_text(encoding="utf-8"))
        now = datetime.now(timezone.utc)
        store["entries"][0]["created_at"] = (now - timedelta(days=30)).isoformat()
        store["entries"][0]["approved_at"] = (now - timedelta(days=30)).isoformat()
        store["entries"][0]["expires_at"] = (now - timedelta(days=1)).isoformat()
        path.write_text(json.dumps(store), encoding="utf-8")
        self.assertEqual(search_memory(self.root, "demo"), [])

    def test_secret_like_content_is_rejected(self):
        with self.assertRaises(MemoryError):
            add_memory(self.root, "demo", "api_key=abcdef1234567890", ["E-4"], self.future, user_approved=True, non_sensitive_confirmed=True)

    def test_malformed_store_is_preserved(self):
        path = memory_path(self.root, "demo")
        path.parent.mkdir(parents=True)
        path.write_text("{bad", encoding="utf-8")
        with self.assertRaises(MemoryError):
            add_memory(self.root, "demo", "safe fact", ["E-5"], self.future, user_approved=True, non_sensitive_confirmed=True)
        self.assertEqual(path.read_text(encoding="utf-8"), "{bad")

    def test_existing_memory_lock_is_not_overwritten_or_removed(self):
        path = memory_path(self.root, "demo")
        path.parent.mkdir(parents=True)
        lock = path.with_suffix(".lock")
        lock.write_text("another-owner", encoding="ascii")
        with self.assertRaises(MemoryError):
            add_memory(self.root, "demo", "safe fact", ["E-6"], self.future, user_approved=True, non_sensitive_confirmed=True)
        self.assertEqual(lock.read_text(encoding="ascii"), "another-owner")

    def test_symlinked_memory_file_is_rejected(self):
        path = memory_path(self.root, "demo")
        path.parent.mkdir(parents=True)
        outside = self.root.parent / "outside-memory.json"
        outside.write_text("{\"do_not_touch\": true}", encoding="utf-8")
        path.symlink_to(outside)
        with self.assertRaises(MemoryError):
            add_memory(self.root, "demo", "safe fact", ["E-7"], self.future, user_approved=True, non_sensitive_confirmed=True)
        self.assertEqual(outside.read_text(encoding="utf-8"), "{\"do_not_touch\": true}")


    def test_duplicate_json_keys_are_rejected_and_original_is_preserved(self):
        path = memory_path(self.root, "demo")
        path.parent.mkdir(parents=True)
        original = '{"schema_version":1,"project_id":"demo","project_id":"other","entries":[]}\n'
        path.write_text(original, encoding="utf-8")
        with self.assertRaisesRegex(MemoryError, "duplicate JSON key"):
            search_memory(self.root, "demo")
        self.assertEqual(path.read_text(encoding="utf-8"), original)

    def test_duplicate_memory_ids_are_rejected(self):
        add_memory(self.root, "demo", "Project uses Python 3.13", ["E-8"], self.future, user_approved=True, non_sensitive_confirmed=True)
        path = memory_path(self.root, "demo")
        store = json.loads(path.read_text(encoding="utf-8"))
        store["entries"].append(dict(store["entries"][0]))
        path.write_text(json.dumps(store), encoding="utf-8")
        with self.assertRaisesRegex(MemoryError, "duplicate memory_id"):
            search_memory(self.root, "demo")

    def test_broken_symlink_memory_directory_is_rejected(self):
        raw = subprocess.run(["git", "-C", str(self.root), "rev-parse", "--git-common-dir"], text=True, capture_output=True, check=True).stdout.strip()
        common = (self.root / raw).resolve() if not Path(raw).is_absolute() else Path(raw).resolve()
        link = common / "loop-orchestrator"
        target = common / "alternate-memory-root"
        link.symlink_to(target, target_is_directory=True)
        with self.assertRaisesRegex(MemoryError, "refusing symlink"):
            memory_path(self.root, "demo")
        self.assertFalse(target.exists())

    def test_invalid_utf8_memory_is_rejected_and_preserved(self):
        path = memory_path(self.root, "demo")
        path.parent.mkdir(parents=True)
        original = bytes([255, 254, 128])
        path.write_bytes(original)
        with self.assertRaisesRegex(MemoryError, "unreadable or malformed"):
            search_memory(self.root, "demo")
        self.assertEqual(path.read_bytes(), original)

    def test_future_created_and_approved_timestamps_are_rejected(self):
        add_memory(self.root, "demo", "Project uses Python 3.13", ["E-9"], self.future, user_approved=True, non_sensitive_confirmed=True)
        path = memory_path(self.root, "demo")
        store = json.loads(path.read_text(encoding="utf-8"))
        future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
        store["entries"][0]["created_at"] = future
        store["entries"][0]["approved_at"] = future
        path.write_text(json.dumps(store), encoding="utf-8")
        with self.assertRaisesRegex(MemoryError, "inconsistent timestamps"):
            search_memory(self.root, "demo")

    def test_memory_removal_requires_approval(self):
        entry = add_memory(self.root, "demo", "Project uses Python 3.13", ["E-10"], self.future, user_approved=True, non_sensitive_confirmed=True)
        with self.assertRaisesRegex(MemoryError, "requires --user-approved"):
            remove_memory(self.root, "demo", entry["memory_id"], user_approved=False)

    def test_memory_removal_deletes_only_the_selected_entry(self):
        first = add_memory(self.root, "demo", "Project uses Python 3.13", ["E-11"], self.future, user_approved=True, non_sensitive_confirmed=True)
        second = add_memory(self.root, "demo", "Tests run on Linux", ["E-12"], self.future, user_approved=True, non_sensitive_confirmed=True)
        result = remove_memory(self.root, "demo", first["memory_id"], user_approved=True)
        self.assertTrue(result["removed"])
        remaining = search_memory(self.root, "demo")
        self.assertEqual([entry["memory_id"] for entry in remaining], [second["memory_id"]])

    def test_removing_unknown_memory_id_is_a_noop(self):
        result = remove_memory(self.root, "demo", "mem-not-present", user_approved=True)
        self.assertFalse(result["removed"])
        self.assertFalse(memory_path(self.root, "demo").exists())

    def test_memory_cli_add_search_and_remove_round_trip(self):
        add = _run_cli(
            "project_memory.py", "add", "--project-root", self.root,
            "--project-id", "demo", "--content", "Project uses Python 3.13",
            "--source-evidence-id", "E-CLI-1", "--expires-at", self.future,
            "--user-approved", "--non-sensitive-confirmed",
        )
        self.assertEqual(add.returncode, 0, add.stderr)
        memory_id = json.loads(add.stdout)["memory_id"]
        search = _run_cli(
            "project_memory.py", "search", "--project-root", self.root,
            "--project-id", "demo", "--query", "Python 3.13",
        )
        self.assertEqual(search.returncode, 0, search.stderr)
        self.assertEqual([x["memory_id"] for x in json.loads(search.stdout)["entries"]], [memory_id])
        remove = _run_cli(
            "project_memory.py", "remove", "--project-root", self.root,
            "--project-id", "demo", "--memory-id", memory_id, "--user-approved",
        )
        self.assertEqual(remove.returncode, 0, remove.stderr)
        self.assertTrue(json.loads(remove.stdout)["removed"])
        self.assertEqual(search_memory(self.root, "demo"), [])


class WorktreeManagerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "repo"
        self.root.mkdir()
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        subprocess.run(["git", "-C", str(self.root), "config", "user.name", "LOOP Tests"], check=True)
        subprocess.run(["git", "-C", str(self.root), "config", "user.email", "loop-tests@example.invalid"], check=True)
        (self.root / "README.md").write_text("fixture\n", encoding="utf-8")
        (self.root / ".gitignore").write_text("*.cache\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(self.root), "add", "README.md", ".gitignore"], check=True)
        subprocess.run(["git", "-C", str(self.root), "commit", "-qm", "initial"], check=True)

    def tearDown(self):
        self.temp.cleanup()

    def test_add_is_dry_run_by_default(self):
        result = add_worktree(self.root, "run-1", "task-1")
        self.assertFalse(result["applied"])
        self.assertFalse(Path(result["path"]).exists())

    def test_add_cli_is_dry_run_without_apply(self):
        result = _run_cli(
            "worktree_manager.py", "add", "--repo", self.root,
            "--run-id", "run-cli", "--task-id", "task-cli",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertFalse(payload["applied"])
        self.assertFalse(Path(payload["path"]).exists())

    def test_add_and_list_registered_worktree(self):
        result = add_worktree(self.root, "run-1", "task-1", apply=True)
        self.assertTrue(result["applied"])
        main_status = subprocess.run(["git", "-C", str(self.root), "status", "--porcelain"], text=True, capture_output=True, check=True)
        self.assertEqual(main_status.stdout, "")
        records = inspect_worktrees(self.root, "run-1")
        self.assertEqual(len(records), 1)
        self.assertTrue(records[0]["clean_including_ignored"])

    def test_existing_worktree_is_not_overwritten(self):
        add_worktree(self.root, "run-1", "task-1", apply=True)
        with self.assertRaises(WorktreeError):
            add_worktree(self.root, "run-1", "task-1", apply=True)

    def test_dirty_worktree_cannot_be_removed(self):
        result = add_worktree(self.root, "run-1", "task-1", apply=True)
        (Path(result["path"]) / "untracked.txt").write_text("keep me", encoding="utf-8")
        with self.assertRaises(WorktreeError):
            remove_worktree(self.root, "run-1", "task-1", apply=True)
        self.assertTrue((Path(result["path"]) / "untracked.txt").exists())

    def test_clean_worktree_remove_preserves_branch(self):
        result = add_worktree(self.root, "run-1", "task-1", apply=True)
        removed = remove_worktree(self.root, "run-1", "task-1", apply=True)
        self.assertTrue(removed["applied"])
        branch = subprocess.run(["git", "-C", str(self.root), "show-ref", "--verify", "--quiet", "refs/heads/loop/run-1/task-1"], check=False)
        self.assertEqual(branch.returncode, 0)
        self.assertFalse(Path(result["path"]).exists())

    def test_remove_refuses_unexpected_branch_at_managed_path(self):
        common = Path(subprocess.run(
            ["git", "-C", str(self.root), "rev-parse", "--git-common-dir"],
            text=True, capture_output=True, check=True,
        ).stdout.strip())
        if not common.is_absolute():
            common = (self.root / common).resolve()
        path = common / "loop-orchestrator" / "worktrees" / "run-1" / "task-1"
        path.parent.mkdir(parents=True)
        subprocess.run(
            ["git", "-C", str(self.root), "worktree", "add", "-b", "unrelated/branch", str(path), "HEAD"],
            text=True, capture_output=True, check=True,
        )
        with self.assertRaisesRegex(WorktreeError, "unexpected branch"):
            remove_worktree(self.root, "run-1", "task-1", apply=True)
        self.assertTrue(path.exists())
        records = inspect_worktrees(self.root, "run-1")
        self.assertEqual(records[0]["branch"], "unrelated/branch")


    def test_ignored_files_prevent_worktree_removal(self):
        result = add_worktree(self.root, "run-1", "task-ignored", apply=True)
        ignored = Path(result["path"]) / "private.cache"
        ignored.write_text("keep this", encoding="utf-8")
        with self.assertRaises(WorktreeError):
            remove_worktree(self.root, "run-1", "task-ignored", apply=True)
        self.assertTrue(ignored.exists())

    def test_path_traversal_id_is_rejected(self):
        with self.assertRaises(WorktreeError):
            add_worktree(self.root, "../escape", "task-1")


    def test_broken_symlink_managed_directory_is_rejected(self):
        raw = subprocess.run(["git", "-C", str(self.root), "rev-parse", "--git-common-dir"], text=True, capture_output=True, check=True).stdout.strip()
        common = (self.root / raw).resolve() if not Path(raw).is_absolute() else Path(raw).resolve()
        link = common / "loop-orchestrator"
        target = common / "alternate-worktree-root"
        link.symlink_to(target, target_is_directory=True)
        with self.assertRaisesRegex(WorktreeError, "refusing symlink"):
            add_worktree(self.root, "run-1", "task-1", apply=True)
        self.assertFalse(target.exists())

if __name__ == "__main__":
    unittest.main()