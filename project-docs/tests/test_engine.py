"""Behavioral tests for LOOP's persistent execution controller."""

import importlib.util
import json
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ENGINE_PATH = ROOT / "loop-audit" / "scripts" / "engine.py"
spec = importlib.util.spec_from_file_location("loop_engine", ENGINE_PATH)
engine = importlib.util.module_from_spec(spec)
spec.loader.exec_module(engine)


class EngineCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        engine.init(self.root, "Complete a bounded local task", ["The final output is correct"])

    def tearDown(self):
        self.temp.cleanup()

    def plan(self, tasks=None):
        tasks = tasks or [{
            "id": "write", "objective": "Write the expected result", "owner": "orchestrator",
            "depends_on": [], "acceptance": ["artifact has expected contents"]
        }]
        plan_path = self.root / "plan.json"
        plan_path.write_text(json.dumps({"tasks": tasks}), encoding="utf-8")
        return engine.add_plan(self.root, plan_path)

    def python_command(self, source):
        return [sys.executable, "-c", source]

    def approve_command(self, task_id, argv, reference="test-fixture-user-authorization"):
        fingerprint = engine.argv_fingerprint(argv)
        engine.record_approval(
            self.root, "EXECUTE_LOCAL_COMMAND", f"task:{task_id}", reference, fingerprint
        )
        return fingerprint

    def run_write(self, content="verified output", **kwargs):
        argv = self.python_command(
            "from pathlib import Path; Path('artifact.txt').write_text(" + repr(content) + ")"
        )
        self.approve_command("write", argv)
        return engine.run_task(
            self.root, "write", argv,
            True, 10, kwargs.get("key", "write-once"), kwargs.get("retry", False),
            kwargs.get("confirm", False), "test-fixture-user-authorization"
        )

    def verify_write(self, status="PASSED"):
        engine.mark_work(self.root, "write", "Registered the persisted task output", "artifact.txt")
        return engine.record_check(
            self.root, "write", "write-A1", status,
            "Re-read artifact.txt and compared it with the acceptance criterion.",
            "artifact.txt" if status == "PASSED" else None
        )

    def test_locate_records_workspace_objective_and_baseline(self):
        baseline_root = self.root / "baseline-workspace"
        baseline_root.mkdir()
        (baseline_root / "existing.txt").write_text("baseline", encoding="utf-8")
        state = engine.init(baseline_root, "Locate this workspace", ["output exists"])
        self.assertEqual(state["objective"], "Locate this workspace")
        self.assertIn("existing.txt", state["baseline"])
        self.assertEqual(state["workspace"], str(baseline_root))
        with self.assertRaises(FileExistsError):
            engine.init(baseline_root, "overwrite", ["no"])
        self.assertEqual(engine.load_state(baseline_root)["objective"], "Locate this workspace")

    def test_plan_rejects_task_ids_that_overflow_generated_criterion_ids(self):
        too_long = "t" * 64
        with self.assertRaisesRegex(ValueError, "too long to generate valid acceptance criterion IDs"):
            self.plan([{
                "id": too_long, "objective": "Long ID", "depends_on": [],
                "acceptance": ["criterion"]
            }])
        state = engine.load_state(self.root)
        self.assertNotIn(too_long, state["tasks"])
        self.assertEqual(state["revision"], 0)

    def test_plan_builds_dependency_order_and_readiness(self):
        state = self.plan([
            {"id": "b", "objective": "Second", "owner": "agent", "depends_on": ["a"], "acceptance": ["b done"]},
            {"id": "a", "objective": "First", "owner": "orchestrator", "depends_on": [], "acceptance": ["a done"]},
        ])
        self.assertEqual(state["task_order"], ["a", "b"])
        self.assertEqual(state["tasks"]["a"]["status"], "READY")
        self.assertEqual(state["tasks"]["b"]["status"], "PENDING")

    def test_rejects_dependency_cycles_unknown_and_duplicate_edges(self):
        cases = [
            ([{"id": "a", "objective": "A", "depends_on": ["b"], "acceptance": ["x"]},
              {"id": "b", "objective": "B", "depends_on": ["a"], "acceptance": ["y"]}], "cycle"),
            ([{"id": "a", "objective": "A", "depends_on": ["missing"], "acceptance": ["x"]}], "unknown task"),
            ([{"id": "a", "objective": "A", "depends_on": ["a"], "acceptance": ["x"]}], "itself"),
            ([{"id": "a", "objective": "A", "depends_on": [], "acceptance": ["x"]},
              {"id": "b", "objective": "B", "depends_on": ["a", "a"], "acceptance": ["y"]}], "duplicate dependencies"),
        ]
        for tasks, expected in cases:
            with self.subTest(expected=expected):
                path = self.root / "bad-plan.json"
                path.write_text(json.dumps({"tasks": tasks}), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, expected):
                    engine.add_plan(self.root, path)

    def test_rejects_empty_or_invalid_plan(self):
        for tasks in ([], [{"id": "bad/id", "objective": "x", "depends_on": [], "acceptance": ["ok"]}],
                      [{"id": "x", "objective": "", "depends_on": [], "acceptance": ["ok"]}],
                      [{"id": "x", "objective": "x", "depends_on": [], "acceptance": []}]):
            path = self.root / "bad-plan.json"
            path.write_text(json.dumps({"tasks": tasks}), encoding="utf-8")
            with self.assertRaises(ValueError):
                engine.add_plan(self.root, path)

    def test_invalid_task_transition_cannot_complete_pending_work(self):
        self.plan()
        with self.assertRaisesRegex(ValueError, "all acceptance criteria"):
            engine.complete_task(self.root, "write")

    def test_execution_requires_explicit_permission(self):
        self.plan()
        with self.assertRaises(PermissionError):
            engine.run_task(self.root, "write", self.python_command("print('x')"), False, 5, "k")
        self.assertEqual(engine.load_state(self.root)["tasks"]["write"]["status"], "READY")

    def test_execution_requires_a_task_scoped_recorded_approval(self):
        self.plan()
        with self.assertRaisesRegex(PermissionError, "recorded task-scoped approval"):
            engine.run_task(self.root, "write", self.python_command("print('x')"), True, 5, "approval-missing")
        with self.assertRaisesRegex(PermissionError, "caller-attested approval receipt"):
            engine.run_task(self.root, "write", self.python_command("print('x')"), True, 5, "approval-wrong", approval_reference="wrong-reference")
        self.assertEqual(engine.load_state(self.root)["tasks"]["write"]["status"], "READY")

    def test_executes_a_real_command_and_persists_receipt(self):
        self.plan()
        result = self.run_write()
        state = engine.load_state(self.root)
        self.assertEqual(result["status"], "SUCCEEDED")
        self.assertEqual(state["tasks"]["write"]["status"], "SUCCEEDED")
        self.assertEqual((self.root / "artifact.txt").read_text(), "verified output")
        receipt = state["executions"][0]
        self.assertEqual(receipt["returncode"], 0)
        self.assertTrue((self.root / receipt["stdout_path"]).is_file())
        self.assertTrue((self.root / receipt["stderr_path"]).is_file())

    def test_shell_metacharacters_are_passed_as_data_not_shell_syntax(self):
        self.plan()
        self.run_write("literal ; touch injected.txt")
        self.assertFalse((self.root / "injected.txt").exists())
        self.assertEqual((self.root / "artifact.txt").read_text(), "literal ; touch injected.txt")

    def test_rejects_duplicate_idempotency_key(self):
        self.plan()
        self.run_write()
        repeated_command = self.python_command("print('repeat')")
        self.approve_command("write", repeated_command)
        with self.assertRaisesRegex(ValueError, "already been used"):
            engine.run_task(self.root, "write", repeated_command, True, 5, "write-once", approval_reference="test-fixture-user-authorization")

    def test_output_logs_are_bounded_and_keep_the_tail(self):
        self.plan()
        command = self.python_command("print('A' * 70000 + 'TAIL-MARKER')")
        self.approve_command("write", command)
        result = engine.run_task(
            self.root, "write", command,
            True, 10, "bounded-log-1", approval_reference="test-fixture-user-authorization"
        )
        log_path = self.root / result["stdout"]
        content = log_path.read_text(encoding="utf-8")
        self.assertLessEqual(log_path.stat().st_size, engine.MAX_OUTPUT_BYTES)
        self.assertIn("TAIL-MARKER", content)

    def test_resume_marks_the_active_execution_receipt_uncertain(self):
        self.plan()
        def set_running(state):
            state["tasks"]["write"]["status"] = "RUNNING"
            state["tasks"]["write"]["attempts"] = 1
            state["executions"].append({
                "id": "active-1", "task_id": "write", "status": "RUNNING",
                "argv": self.python_command("print('active')"), "attempt": 1,
                "idempotency_key": "active-key"
            })
        engine.mutate(self.root, set_running)
        engine.resume(self.root)
        state = engine.load_state(self.root)
        self.assertEqual(state["tasks"]["write"]["status"], "RUN_UNCERTAIN")
        self.assertEqual(state["executions"][-1]["status"], "RUN_UNCERTAIN")

    def test_seeded_defect_is_diagnosed_repaired_and_reverified(self):
        self.plan()
        self.run_write("wrong output")
        engine.mark_work(self.root, "write", "Registered the incorrect output for verification", "artifact.txt")
        engine.record_check(self.root, "write", "write-A1", "FAILED", "Persisted result has wrong content", "artifact.txt")
        engine.note_defect(self.root, "DEF-REPAIR", "High", "Result content is incorrect", "artifact.txt contains wrong output")
        engine.reopen_task(self.root, "write", "Output did not match the acceptance criterion", "Re-read artifact.txt and confirmed mismatch")
        (self.root / "artifact.txt").write_text("correct output", encoding="utf-8")
        engine.mark_work(self.root, "write", "Applied a focused correction and saved the output", "artifact.txt")
        engine.record_check(self.root, "write", "write-A1", "PASSED", "Re-read saved output and matched expected content", "artifact.txt")
        (self.root / "repair-proof.txt").write_text("counterexample and regression check passed", encoding="utf-8")
        engine.resolve_defect(self.root, "DEF-REPAIR", "The original output value was wrong", "Corrected the persisted value", "Re-read the corrected file and ran the regression check", "repair-proof.txt")
        engine.complete_task(self.root, "write")
        state = engine.load_state(self.root)
        self.assertEqual(state["tasks"]["write"]["status"], "COMPLETED")
        self.assertEqual(state["defects"][0]["status"], "RESOLVED_VERIFIED")

    def test_task_completion_requires_hash_bound_persisted_evidence(self):
        self.plan()
        self.run_write()
        self.verify_write()
        engine.complete_task(self.root, "write")
        self.assertEqual(engine.load_state(self.root)["tasks"]["write"]["status"], "COMPLETED")

    def test_rejects_pass_without_file_evidence(self):
        self.plan()
        self.run_write()
        with self.assertRaisesRegex(ValueError, "mark-work"):
            engine.record_check(self.root, "write", "write-A1", "PASSED", "model says passed", "artifact.txt")
        engine.mark_work(self.root, "write", "Persisted output is now registered", "artifact.txt")
        with self.assertRaisesRegex(ValueError, "persisted"):
            engine.record_check(self.root, "write", "write-A1", "PASSED", "model says passed")

    def test_stale_evidence_is_invalidated_on_completion(self):
        self.plan()
        self.run_write()
        self.verify_write()
        (self.root / "artifact.txt").write_text("concurrent edit", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "evidence changed"):
            engine.complete_task(self.root, "write")
        task = engine.load_state(self.root)["tasks"]["write"]
        self.assertEqual(task["acceptance"][0]["status"], "INCONCLUSIVE")
        self.assertEqual(task["status"], "AWAITING_VERIFICATION")

    def test_verified_output_edit_after_completion_reopens_on_resume(self):
        self.plan()
        self.run_write()
        self.verify_write()
        engine.complete_task(self.root, "write")
        (self.root / "artifact.txt").write_text("changed later", encoding="utf-8")
        engine.resume(self.root)
        task = engine.load_state(self.root)["tasks"]["write"]
        self.assertEqual(task["status"], "AWAITING_VERIFICATION")
        self.assertEqual(task["acceptance"][0]["status"], "INCONCLUSIVE")

    def test_verification_failure_requires_diagnosis_before_reopen(self):
        self.plan()
        self.run_write("bad")
        engine.mark_work(self.root, "write", "Registered output for failed verification", "artifact.txt")
        engine.record_check(self.root, "write", "write-A1", "FAILED", "Observed wrong content.", "artifact.txt")
        task = engine.load_state(self.root)["tasks"]["write"]
        self.assertEqual(task["status"], "VERIFICATION_FAILED")
        changed_command = self.python_command("print('again')")
        self.approve_command("write", changed_command)
        with self.assertRaises(ValueError):
            engine.run_task(self.root, "write", changed_command, True, 5, "dup", True, True, "test-fixture-user-authorization")
        engine.reopen_task(self.root, "write", "The output comparison exposed a bad payload.", "artifact.txt contains bad output")
        self.assertEqual(engine.load_state(self.root)["tasks"]["write"]["status"], "READY")

    def test_retries_only_a_failed_process_after_explicit_confirmation(self):
        self.plan()
        command = self.python_command("raise SystemExit(4)")
        self.approve_command("write", command)
        first = engine.run_task(self.root, "write", command, True, 5, "attempt-1", approval_reference="test-fixture-user-authorization")
        self.assertEqual(first["status"], "FAILED")
        with self.assertRaises(PermissionError):
            engine.run_task(self.root, "write", command, True, 5, "attempt-2", True, False, "test-fixture-user-authorization")
        second = engine.run_task(self.root, "write", command, True, 5, "attempt-2", True, True, "test-fixture-user-authorization")
        self.assertEqual(second["status"], "FAILED")
        self.assertEqual(engine.load_state(self.root)["tasks"]["write"]["attempts"], 2)

    def test_successful_command_cannot_be_retried_as_a_side_effect(self):
        self.plan()
        self.run_write()
        another_command = self.python_command("print('again')")
        self.approve_command("write", another_command)
        with self.assertRaisesRegex(ValueError, "only for a task whose command execution failed"):
            engine.run_task(self.root, "write", another_command, True, 5, "attempt-2", True, True, "test-fixture-user-authorization")

    def test_timeout_becomes_uncertain_and_is_not_retried(self):
        self.plan()
        timeout_command = self.python_command("import time; time.sleep(3)")
        self.approve_command("write", timeout_command)
        result = engine.run_task(self.root, "write", timeout_command, True, 1, "timeout-1", approval_reference="test-fixture-user-authorization")
        self.assertEqual(result["status"], "RUN_UNCERTAIN")
        retry_command = self.python_command("print('retry')")
        self.approve_command("write", retry_command)
        with self.assertRaisesRegex(ValueError, "previous execution is uncertain"):
            engine.run_task(self.root, "write", retry_command, True, 5, "timeout-2", True, True, "test-fixture-user-authorization")

    def test_resume_reconciles_running_task_without_blind_rerun(self):
        self.plan()
        def set_running(state):
            state["tasks"]["write"]["status"] = "RUNNING"
            state["tasks"]["write"]["attempts"] = 1
            state["executions"].append({
                "id": "lost", "task_id": "write", "status": "RUNNING",
                "argv": self.python_command("print('lost')"), "attempt": 1,
                "idempotency_key": "once"
            })
        engine.mutate(self.root, set_running)
        report = engine.resume(self.root)
        self.assertEqual(report["uncertain_tasks"], ["write"])
        self.assertEqual(engine.load_state(self.root)["tasks"]["write"]["status"], "RUN_UNCERTAIN")

    def test_resume_detects_concurrent_workspace_changes_without_overwriting_them(self):
        self.plan()
        user_file = self.root / "user-change.txt"
        user_file.write_text("user content", encoding="utf-8")
        report = engine.resume(self.root)
        self.assertIn("user-change.txt", report["added"])
        self.assertEqual(user_file.read_text(), "user content")

    def test_agent_result_requires_actual_invocation_reference_and_stays_unverified(self):
        self.plan()
        (self.root / "agent-result.txt").write_text("agent output", encoding="utf-8")
        with self.assertRaises(ValueError):
            engine.record_agent(self.root, "write", "specialist", "", "agent-result.txt")
        record = engine.record_agent(self.root, "write", "specialist", "host-call-42", "agent-result.txt")
        self.assertEqual(record["trust"], "UNVERIFIED")
        self.assertEqual(len(engine.load_state(self.root)["agent_executions"]), 1)

    def test_safe_cancellation_preserves_completed_work_and_blocks_running_task(self):
        self.plan([
            {"id": "a", "objective": "A", "depends_on": [], "acceptance": ["a"]},
            {"id": "b", "objective": "B", "depends_on": ["a"], "acceptance": ["b"]},
        ])
        def running(state):
            state["tasks"]["a"]["status"] = "RUNNING"
            state["tasks"]["a"]["attempts"] = 1
            state["executions"].append({
                "id": "active-a", "task_id": "a", "status": "RUNNING",
                "argv": self.python_command("print('active')"), "attempt": 1,
                "idempotency_key": "active-a"
            })
        engine.mutate(self.root, running)
        with self.assertRaisesRegex(RuntimeError, "interrupt its owning execution"):
            engine.cancel(self.root, "a")
        def succeeded(state):
            state["tasks"]["a"]["status"] = "SUCCEEDED"
            state["executions"][-1]["status"] = "SUCCEEDED"
        engine.mutate(self.root, succeeded)
        (self.root / "a.txt").write_text("completed A", encoding="utf-8")
        engine.mark_work(self.root, "a", "Registered task A output", "a.txt")
        engine.record_check(
            self.root, "a", "a-A1", "PASSED",
            "Re-read a.txt and confirmed task A output", "a.txt"
        )
        engine.complete_task(self.root, "a")
        engine.cancel(self.root, "b")
        state = engine.load_state(self.root)
        self.assertEqual(state["tasks"]["a"]["status"], "COMPLETED")
        self.assertEqual(state["tasks"]["b"]["status"], "CANCELLED")
        self.assertEqual(state["continuation"], "READY")
        self.assertEqual(engine.status(self.root)["status"], "INCOMPLETE")

    def test_state_lock_fails_closed(self):
        lock = self.root / ".loop" / "engine.lock"
        lock.write_text('{"pid": 1}', encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "state is locked"):
            engine.observe(self.root)

    def test_verified_and_completed_states_require_passed_hash_bound_evidence(self):
        self.plan()
        self.run_write()
        engine.mark_work(self.root, "write", "Registered the persisted task output", "artifact.txt")
        engine.record_check(
            self.root, "write", "write-A1", "FAILED",
            "The artifact did not satisfy its acceptance criterion", "artifact.txt"
        )

        for invalid_status in ("VERIFIED", "COMPLETED"):
            with self.subTest(status=invalid_status):
                def promote_without_pass(state):
                    state["tasks"]["write"]["status"] = invalid_status

                with self.assertRaisesRegex(ValueError, "requires every acceptance criterion to be PASSED"):
                    engine.mutate(self.root, promote_without_pass)
                self.assertEqual(
                    engine.load_state(self.root)["tasks"]["write"]["status"],
                    "VERIFICATION_FAILED"
                )

    def test_mutate_rejects_invalid_state_transitions_before_persisting(self):
        self.plan()
        before = engine.load_state(self.root)

        def malformed_running_state(state):
            state["tasks"]["write"]["status"] = "RUNNING"

        with self.assertRaisesRegex(ValueError, "has no matching RUNNING execution receipt"):
            engine.mutate(self.root, malformed_running_state)

        after = engine.load_state(self.root)
        self.assertEqual(after["revision"], before["revision"])
        self.assertEqual(after["tasks"]["write"]["status"], "READY")

        blocker = engine.record_blocker(
            self.root, "Required permission is absent", "Ask the user for approval"
        )

        def malformed_blocker_state(state):
            state["continuation"] = "READY"

        with self.assertRaisesRegex(ValueError, "open blocker requires BLOCKED continuation"):
            engine.mutate(self.root, malformed_blocker_state)

        persisted = engine.load_state(self.root)
        self.assertEqual(persisted["continuation"], "BLOCKED")
        self.assertEqual(persisted["blockers"][0]["id"], blocker["record"]["id"])

    def test_blocker_prevents_completion_and_is_persisted(self):
        result = engine.record_blocker(self.root, "Required permission is absent", "Ask the user for approval")
        self.assertEqual(result["record"]["status"], "OPEN")
        self.assertEqual(engine.status(self.root)["status"], "BLOCKED")

    def test_blocker_can_be_resolved_with_persisted_evidence_and_reopens_if_proof_changes(self):
        result = engine.record_blocker(self.root, "Waiting for explicit permission", "Ask user and record the approval")
        blocker_id = result["record"]["id"]
        self.assertEqual(engine.status(self.root)["status"], "BLOCKED")
        proof = self.root / "permission-proof.txt"
        proof.write_text("User approved this bounded local action", encoding="utf-8")
        engine.resolve_blocker(self.root, blocker_id, "Permission received and saved", "permission-proof.txt")
        self.assertEqual(engine.status(self.root)["status"], "INCOMPLETE")
        proof.write_text("proof changed", encoding="utf-8")
        engine.resume(self.root)
        self.assertEqual(engine.status(self.root)["status"], "BLOCKED")

    def test_cancellation_while_blocked_remains_sticky_after_resolution(self):
        blocker = engine.record_blocker(
            self.root, "Waiting for permission", "Request and record permission"
        )
        engine.cancel(self.root)
        state = engine.load_state(self.root)
        self.assertEqual(state["continuation"], "CANCELLED")
        self.assertEqual(state["continuation_before_blocked"], "CANCELLED")
        self.assertEqual(state["blockers"][0]["status"], "OPEN")
        self.assertEqual(engine.status(self.root)["status"], "CANCELLED")

        # Resume must not replace the terminal cancellation with a temporary BLOCKED status.
        report = engine.resume(self.root)
        self.assertEqual(report["uncertain_tasks"], [])
        state = engine.load_state(self.root)
        self.assertEqual(state["continuation"], "CANCELLED")
        self.assertEqual(state["continuation_before_blocked"], "CANCELLED")
        self.assertEqual(engine.status(self.root)["status"], "CANCELLED")

        proof = self.root / "cancelled-blocker-proof.txt"
        proof.write_text("The blocker was resolved after cancellation", encoding="utf-8")
        engine.resolve_blocker(
            self.root, blocker["record"]["id"], "Permission received", "cancelled-blocker-proof.txt"
        )
        state = engine.load_state(self.root)
        self.assertEqual(state["continuation"], "CANCELLED")
        self.assertEqual(state["blockers"][0]["status"], "RESOLVED")
        self.assertEqual(engine.status(self.root)["status"], "CANCELLED")

    def test_defect_and_verified_resolution_are_persisted(self):
        engine.note_defect(self.root, "DEF-001", "High", "Output check failed", "Observed wrong file content")
        (self.root / "repair-proof.txt").write_text("re-read and regression check passed", encoding="utf-8")
        engine.resolve_defect(self.root, "DEF-001", "Wrong output mapping", "Corrected output mapping", "Re-read saved file and reran regression", "repair-proof.txt")
        defect = engine.load_state(self.root)["defects"][0]
        self.assertEqual(defect["status"], "RESOLVED_VERIFIED")
        (self.root / "repair-proof.txt").write_text("proof changed", encoding="utf-8")
        engine.resume(self.root)
        self.assertEqual(engine.load_state(self.root)["defects"][0]["status"], "OPEN")

    def test_approval_is_recorded_with_scope_and_reference(self):
        state = engine.record_approval(self.root, "run local check", "test fixture only", "user-message-approval")
        self.assertEqual(state["approvals"][-1]["scope"], "test fixture only")

    def test_stagnation_and_iteration_limits_stop_unproductive_cycles(self):
        for _ in range(3):
            engine.observe(self.root)
        state = engine.load_state(self.root)
        self.assertEqual(state["continuation"], "STAGNATED")
        self.assertEqual(state["no_progress_cycles"], 3)

    def test_changed_global_objective_evidence_prevents_completed_status(self):
        self.plan()
        self.run_write()
        self.verify_write()
        engine.complete_task(self.root, "write")
        objective_proof = self.root / "objective-proof.txt"
        objective_proof.write_text("global objective evidence", encoding="utf-8")
        engine.record_check(self.root, "objective", "OBJ-A1", "PASSED", "Re-read the final deliverable", "objective-proof.txt")
        self.assertEqual(engine.status(self.root)["status"], "COMPLETED")
        objective_proof.write_text("changed after verification", encoding="utf-8")
        self.assertEqual(engine.status(self.root)["status"], "INCOMPLETE")

    def test_resume_invalidates_changed_global_objective_evidence(self):
        self.plan()
        self.run_write()
        self.verify_write()
        engine.complete_task(self.root, "write")
        objective_proof = self.root / "objective-proof.txt"
        objective_proof.write_text("global objective evidence", encoding="utf-8")
        engine.record_check(self.root, "objective", "OBJ-A1", "PASSED", "Re-read the final deliverable", "objective-proof.txt")
        objective_proof.write_text("changed after verification", encoding="utf-8")
        engine.resume(self.root)
        criterion = engine.load_state(self.root)["acceptance_criteria"][0]
        self.assertEqual(criterion["status"], "INCONCLUSIVE")
        self.assertIsNone(criterion["evidence"])
        self.assertEqual(engine.status(self.root)["status"], "INCOMPLETE")

    def test_end_to_end_cli_invocation_completes_only_with_evidence(self):
        plan = self.root / "cli-plan.json"
        plan.write_text(json.dumps({"tasks": [{"id": "cli", "objective": "Write a result", "depends_on": [], "acceptance": ["result contains ok"]}]}), encoding="utf-8")
        def call(*args):
            return subprocess.run([sys.executable, str(ENGINE_PATH), "--workspace", str(self.root), *args],
                                  capture_output=True, text=True, check=False)
        result = call("plan", str(plan))
        self.assertEqual(result.returncode, 0, result.stderr)
        cli_command = [sys.executable, "-c", "from pathlib import Path; Path('result.txt').write_text('ok')"]
        fingerprint_result = call("fingerprint", "--", *cli_command)
        self.assertEqual(fingerprint_result.returncode, 0, fingerprint_result.stderr)
        fingerprint = json.loads(fingerprint_result.stdout)["result"]["command_fingerprint"]
        self.assertEqual(fingerprint, engine.argv_fingerprint(cli_command))
        approval = call("approve", "--action", "EXECUTE_LOCAL_COMMAND", "--scope", "task:cli",
                        "--approval-reference", "test-fixture-cli-approval",
                        "--command-fingerprint", fingerprint)
        self.assertEqual(approval.returncode, 0, approval.stderr)
        result = call("run", "--allow-execution", "--idempotency-key", "cli-run-1", "--approval-reference", "test-fixture-cli-approval", "cli", "--",
                      *cli_command)
        self.assertEqual(result.returncode, 0, result.stderr)
        result = call("mark-work", "cli", "--summary", "Registered the persisted CLI output", "--path", "result.txt")
        self.assertEqual(result.returncode, 0, result.stderr)
        result = call("check", "cli", "cli-A1", "--status", "PASSED", "--evidence", "Re-read result.txt", "--path", "result.txt")
        self.assertEqual(result.returncode, 0, result.stderr)
        result = call("complete", "cli")
        self.assertEqual(result.returncode, 0, result.stderr)
        result = call("check", "objective", "OBJ-A1", "--status", "PASSED", "--evidence", "Objective artifact re-read", "--path", "result.txt")
        self.assertEqual(result.returncode, 0, result.stderr)
        result = call("status")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["result"]["status"], "COMPLETED")


    def test_plan_merges_new_tasks_and_rejects_unsafe_redefinitions(self):
        self.plan()
        original_created = engine.load_state(self.root)["tasks"]["write"]["created_utc"]
        merged = self.plan([
            {"id": "write", "objective": "Write the expected result", "owner": "orchestrator",
             "depends_on": [], "acceptance": ["artifact has expected contents"]},
            {"id": "review", "objective": "Review the result", "owner": "reviewer",
             "depends_on": ["write"], "acceptance": ["review evidence exists"]},
        ])
        self.assertEqual(merged["tasks"]["write"]["created_utc"], original_created)
        self.assertEqual(merged["tasks"]["review"]["status"], "PENDING")
        self.assertEqual(merged["task_order"], ["write", "review"])

        self.run_write()
        path = self.root / "plan-change.json"
        path.write_text(json.dumps({"tasks": [
            {"id": "write", "objective": "Changed objective", "depends_on": [],
             "acceptance": ["different criterion"]}
        ]}), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "has started|immutable"):
            engine.add_plan(self.root, path)

    def test_plan_merge_validates_cycles_across_existing_and_new_tasks(self):
        self.plan([
            {"id": "a", "objective": "A", "depends_on": [], "acceptance": ["a"]},
        ])
        path = self.root / "cycle-merge.json"
        path.write_text(json.dumps({"tasks": [
            {"id": "a", "objective": "A", "depends_on": ["b"], "acceptance": ["a"]},
            {"id": "b", "objective": "B", "depends_on": ["a"], "acceptance": ["b"]},
        ]}), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "cycle"):
            engine.add_plan(self.root, path)

    def test_changed_failed_command_requires_explicit_reopen_not_retry(self):
        self.plan()
        first_command = self.python_command("raise SystemExit(5)")
        self.approve_command("write", first_command)
        failed = engine.run_task(
            self.root, "write", first_command,
            True, 5, "bad-command", approval_reference="test-fixture-user-authorization"
        )
        self.assertEqual(failed["status"], "FAILED")
        repaired_command = self.python_command(
            "from pathlib import Path; Path('artifact.txt').write_text('repaired')"
        )
        self.approve_command("write", repaired_command)
        with self.assertRaisesRegex(ValueError, "differs from failed attempt"):
            engine.run_task(
                self.root, "write", repaired_command, True, 5,
                "changed-without-reopen", True, True, "test-fixture-user-authorization"
            )
        engine.reopen_task(self.root, "write", "The first command failed before producing the expected file",
                           "Exit code 5; reviewed the failed command output")
        corrected_approval = "approved-after-diagnosis"
        self.approve_command("write", repaired_command, corrected_approval)
        repaired = engine.run_task(
            self.root, "write", repaired_command, True, 5,
            "changed-after-diagnosis", approval_reference=corrected_approval
        )
        self.assertEqual(repaired["status"], "SUCCEEDED")
        self.assertEqual(engine.load_state(self.root)["tasks"]["write"]["attempts"], 2)

    def test_status_detects_changed_work_product_without_resume(self):
        self.plan()
        self.run_write()
        self.verify_write()
        engine.complete_task(self.root, "write")
        (self.root / "artifact.txt").write_text("tampered after completion", encoding="utf-8")
        report = engine.status(self.root)
        self.assertEqual(report["status"], "INCOMPLETE")
        self.assertEqual(report["tasks"]["write"], "AWAITING_VERIFICATION")

    def test_resume_invalidates_completed_dependents_when_parent_evidence_changes(self):
        self.plan([
            {"id": "a", "objective": "Produce A", "depends_on": [], "acceptance": ["A is valid"]},
            {"id": "b", "objective": "Produce B from A", "depends_on": ["a"], "acceptance": ["B is valid"]},
        ])
        for task_id in ("a", "b"):
            artifact = self.root / f"{task_id}.txt"
            artifact.write_text(f"{task_id} output", encoding="utf-8")
            def finish_task(state, task_id=task_id, artifact=artifact):
                task = state["tasks"][task_id]
                relative = artifact.name
                proof = {"description": "Persisted output", "path": relative,
                         "sha256": engine.digest_file(artifact), "recorded_utc": engine.utc_now()}
                task["work_evidence"] = proof
                task["acceptance"][0]["status"] = "PASSED"
                task["acceptance"][0]["evidence"] = proof
                task["status"] = "COMPLETED"
            engine.mutate(self.root, finish_task)
        (self.root / "a.txt").write_text("A changed after completion", encoding="utf-8")
        live = engine.status(self.root)
        self.assertEqual(live["tasks"]["a"], "AWAITING_VERIFICATION")
        self.assertEqual(live["tasks"]["b"], "PENDING")
        report = engine.resume(self.root)
        self.assertIn("b", report["invalidated_dependent_tasks"])
        state = engine.load_state(self.root)
        self.assertEqual(state["tasks"]["a"]["status"], "AWAITING_VERIFICATION")
        self.assertEqual(state["tasks"]["b"]["status"], "PENDING")
        self.assertIsNone(state["tasks"]["b"].get("work_evidence"))
        self.assertEqual(state["tasks"]["b"]["acceptance"][0]["status"], "NOT RUN")

    def test_status_reopens_stale_blocker_proof_before_resume(self):
        result = engine.record_blocker(self.root, "Waiting for permission", "Request permission")
        proof = self.root / "blocker-proof.txt"
        proof.write_text("permission received", encoding="utf-8")
        engine.resolve_blocker(self.root, result["record"]["id"], "Permission received", "blocker-proof.txt")
        self.assertEqual(engine.status(self.root)["status"], "INCOMPLETE")
        proof.write_text("changed", encoding="utf-8")
        report = engine.status(self.root)
        self.assertEqual(report["status"], "BLOCKED")
        self.assertEqual(report["blockers"][0]["status"], "OPEN")

    def test_status_reopens_stale_defect_proof_before_resume(self):
        engine.note_defect(self.root, "DEF-STATUS", "High", "Failed output check", "Bad result was observed")
        proof = self.root / "defect-proof.txt"
        proof.write_text("re-read and regression passed", encoding="utf-8")
        engine.resolve_defect(self.root, "DEF-STATUS", "Wrong output", "Corrected output",
                              "Re-read saved output and reran test", "defect-proof.txt")
        self.assertEqual(engine.status(self.root)["open_or_unverified_defects"], [])
        proof.write_text("altered proof", encoding="utf-8")
        self.assertEqual(engine.status(self.root)["status"], "INCOMPLETE")
        self.assertEqual(engine.status(self.root)["open_or_unverified_defects"], ["DEF-STATUS"])

    def test_stagnation_and_cycle_cap_prevent_new_execution(self):
        self.plan()
        for _ in range(4):
            engine.observe(self.root)
        with self.assertRaisesRegex(RuntimeError, "continuation is STAGNATED"):
            self.run_write(key="blocked-after-stagnation")
        engine.mutate(self.root, lambda state: state.update({"continuation": "CYCLE_LIMIT_REACHED"}))
        with self.assertRaisesRegex(RuntimeError, "continuation is CYCLE_LIMIT_REACHED"):
            self.run_write(key="blocked-after-cycle-cap")

    def test_resume_inventory_errors_prevent_completed_status(self):
        self.plan()
        self.run_write()
        self.verify_write()
        engine.complete_task(self.root, "write")
        engine.record_check(
            self.root, "objective", "OBJ-A1", "PASSED",
            "Re-read the final persisted deliverable", "artifact.txt"
        )
        self.assertEqual(engine.status(self.root)["status"], "COMPLETED")

        blocked = self.root / "restricted"

        def walk_with_error(path, topdown=True, followlinks=False, onerror=None):
            if onerror is not None:
                onerror(PermissionError(13, "permission denied", str(blocked)))
            return iter(())

        with patch.object(engine.os, "walk", side_effect=walk_with_error):
            report = engine.resume(self.root)

        self.assertEqual(report["inventory_errors"], ["restricted: PermissionError"])
        status = engine.status(self.root)
        self.assertEqual(status["status"], "INCOMPLETE")
        self.assertEqual(status["inventory_errors"], ["restricted: PermissionError"])

    def test_inventory_reports_walk_permission_errors(self):
        blocked = self.root / "restricted"

        def walk_with_error(path, topdown=True, followlinks=False, onerror=None):
            if onerror is not None:
                onerror(PermissionError(13, "permission denied", str(blocked)))
            return iter(())

        with patch.object(engine.os, "walk", side_effect=walk_with_error):
            _, errors = engine.inventory(self.root)

        self.assertEqual(errors, ["restricted: PermissionError"])

    def test_inventory_records_symlink_targets_without_following_them(self):
        target_a = self.root.parent / (self.root.name + "-symlink-target-a")
        target_b = self.root.parent / (self.root.name + "-symlink-target-b")
        target_a.mkdir()
        target_b.mkdir()
        (target_a / "outside.txt").write_text("not part of the workspace", encoding="utf-8")
        link_dir = self.root / "linked-dir"
        link_file = self.root / "linked-file.txt"
        try:
            link_dir.symlink_to(target_a, target_is_directory=True)
            link_file.symlink_to(target_a / "outside.txt")
        except (OSError, NotImplementedError):
            for path in (link_dir, link_file):
                if path.is_symlink():
                    path.unlink()
            (target_a / "outside.txt").unlink()
            target_a.rmdir()
            target_b.rmdir()
            self.skipTest("symlink creation is unavailable on this host")

        try:
            first, errors = engine.inventory(self.root)
            self.assertEqual(errors, [])
            self.assertEqual(first["linked-dir"], {"kind": "symlink", "target": str(target_a)})
            self.assertEqual(first["linked-file.txt"], {"kind": "symlink", "target": str(target_a / "outside.txt")})
            self.assertNotIn("linked-dir/outside.txt", first)

            link_dir.unlink()
            link_dir.symlink_to(target_b, target_is_directory=True)
            second, errors = engine.inventory(self.root)
            self.assertEqual(errors, [])
            self.assertNotEqual(first["linked-dir"], second["linked-dir"])
        finally:
            for path in (link_dir, link_file):
                if path.is_symlink():
                    path.unlink()
            (target_a / "outside.txt").unlink(missing_ok=True)
            target_a.rmdir()
            target_b.rmdir()

    def test_safe_relative_rejects_intermediate_symlink_traversal(self):
        outside = self.root.parent / (self.root.name + "-outside")
        outside.mkdir()
        (outside / "proof.txt").write_text("outside", encoding="utf-8")
        link = self.root / "linked-dir"
        try:
            link.symlink_to(outside, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlink creation is unavailable on this host")
        try:
            with self.assertRaisesRegex(ValueError, "symlinks"):
                engine.safe_relative(self.root, "linked-dir/proof.txt", must_exist=True)
        finally:
            link.unlink()
            (outside / "proof.txt").unlink()
            outside.rmdir()

    def test_rejects_malformed_argv_and_idempotency_key(self):
        self.plan()
        for argv in ([], ["", "arg"], ["python", "bad\u0000arg"], ["python", 7]):
            with self.subTest(argv=argv):
                with self.assertRaises(ValueError):
                    engine.run_task(self.root, "write", argv, True, 5, "invalid-argv",
                                    approval_reference="test-fixture-user-authorization")
        with self.assertRaises(ValueError):
            engine.run_task(self.root, "write", self.python_command("pass"), True, 5, " ",
                            approval_reference="test-fixture-user-authorization")


    def test_agent_result_validates_metadata_and_rejects_duplicate_invocations(self):
        self.plan()
        (self.root / "agent-result.txt").write_text("agent output", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "agent name"):
            engine.record_agent(self.root, "write", "", "host-call-43", "agent-result.txt")
        engine.record_agent(self.root, "write", "specialist", "host-call-43", "agent-result.txt")
        with self.assertRaisesRegex(ValueError, "already been recorded"):
            engine.record_agent(self.root, "write", "specialist", "host-call-43", "agent-result.txt")

    def test_resolving_blocker_does_not_clear_cancellation(self):
        self.plan()
        engine.cancel(self.root)
        blocker = engine.record_blocker(self.root, "An external dependency is unresolved", "Wait for the dependency")
        for _ in range(3):
            engine.observe(self.root)
        proof = self.root / "blocker-resolution.txt"
        proof.write_text("Dependency resolution was confirmed", encoding="utf-8")
        engine.resolve_blocker(self.root, blocker["record"]["id"], "Dependency resolved", "blocker-resolution.txt")
        state = engine.load_state(self.root)
        self.assertEqual(state["continuation"], "CANCELLED")
        self.assertEqual(engine.status(self.root)["status"], "CANCELLED")

    def test_resolving_blocker_preserves_stagnation_stop(self):
        for _ in range(3):
            engine.observe(self.root)
        self.assertEqual(engine.load_state(self.root)["continuation"], "STAGNATED")
        blocker = engine.record_blocker(self.root, "Required evidence is unavailable", "Wait for evidence")
        proof = self.root / "stagnation-blocker-resolution.txt"
        proof.write_text("Evidence is available", encoding="utf-8")
        engine.resolve_blocker(self.root, blocker["record"]["id"], "Evidence arrived", "stagnation-blocker-resolution.txt")
        self.assertEqual(engine.load_state(self.root)["continuation"], "STAGNATED")
        self.assertEqual(engine.status(self.root)["status"], "INCOMPLETE")

    def test_cancel_unknown_task_returns_value_error(self):
        with self.assertRaisesRegex(ValueError, "unknown task"):
            engine.cancel(self.root, "does-not-exist")


    def test_reopening_prerequisite_invalidates_completed_descendants_immediately(self):
        self.plan([
            {"id": "a", "objective": "Produce source artifact", "depends_on": [], "acceptance": ["A is valid"]},
            {"id": "b", "objective": "Produce dependent artifact", "depends_on": ["a"], "acceptance": ["B is valid"]},
        ])
        def finish(task_id, key):
            ref = f"approval-{key}"
            command = self.python_command(
                f"from pathlib import Path; Path('{task_id}.txt').write_text('{task_id} output')"
            )
            self.approve_command(task_id, command, ref)
            result = engine.run_task(
                self.root, task_id, command, True, 5, f"idempotency-{key}",
                approval_reference=ref
            )
            self.assertEqual(result["status"], "SUCCEEDED")
            engine.mark_work(self.root, task_id, "Saved task deliverable", f"{task_id}.txt")
            engine.record_check(self.root, task_id, f"{task_id}-A1", "PASSED",
                                "Re-read the saved task deliverable", f"{task_id}.txt")
            engine.complete_task(self.root, task_id)

        finish("a", "a-first")
        finish("b", "b-first")
        engine.reopen_task(self.root, "a", "Upstream artifact needs correction",
                           "A reviewer found a source defect")
        state = engine.load_state(self.root)
        self.assertEqual(state["tasks"]["b"]["status"], "PENDING")
        self.assertIsNone(state["tasks"]["b"].get("work_evidence"))
        finish("a", "a-second")
        self.assertEqual(engine.load_state(self.root)["tasks"]["b"]["status"], "READY")

    def test_task_scoped_cancellation_does_not_cancel_independent_tasks(self):
        self.plan([
            {"id": "a", "objective": "Optional branch", "depends_on": [], "acceptance": ["A is valid"]},
            {"id": "b", "objective": "Independent branch", "depends_on": [], "acceptance": ["B is valid"]},
            {"id": "c", "objective": "Dependent branch", "depends_on": ["a"], "acceptance": ["C is valid"]},
        ])
        engine.cancel(self.root, "a")
        state = engine.load_state(self.root)
        self.assertEqual(state["tasks"]["a"]["status"], "CANCELLED")
        self.assertEqual(state["tasks"]["b"]["status"], "READY")
        self.assertEqual(state["tasks"]["c"]["status"], "PENDING")
        self.assertNotEqual(state["continuation"], "CANCELLED")
        ref = "approval-independent-b"
        command = self.python_command("from pathlib import Path; Path('b.txt').write_text('B output')")
        self.approve_command("b", command, ref)
        result = engine.run_task(self.root, "b", command, True, 5, "independent-b-run",
                                 approval_reference=ref)
        self.assertEqual(result["status"], "SUCCEEDED")


    def test_relative_plan_path_is_resolved_from_workspace_and_symlinks_are_rejected(self):
        self.plan()
        merged = engine.add_plan(self.root, "plan.json")
        self.assertEqual(merged["tasks"]["write"]["status"], "READY")
        outside = self.root.parent / (self.root.name + "-external-plan.json")
        outside.write_text(json.dumps({"tasks": [
            {"id": "outside", "objective": "Outside plan", "depends_on": [],
             "acceptance": ["outside"]}
        ]}), encoding="utf-8")
        link = self.root / "linked-plan.json"
        try:
            link.symlink_to(outside)
        except (OSError, NotImplementedError):
            outside.unlink(missing_ok=True)
            self.skipTest("symlink creation is unavailable on this host")
        try:
            with self.assertRaisesRegex(ValueError, "symlinks"):
                engine.add_plan(self.root, "linked-plan.json")
        finally:
            link.unlink()
            outside.unlink(missing_ok=True)


    def test_load_state_rejects_malformed_top_level_collections(self):
        state_path = self.root / ".loop" / "state.json"
        data = json.loads(state_path.read_text(encoding="utf-8"))
        data["tasks"] = []
        state_path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "tasks must be an object"):
            engine.load_state(self.root)

    def test_load_state_rejects_invalid_nested_task_status(self):
        self.plan()
        state_path = self.root / ".loop" / "state.json"
        data = json.loads(state_path.read_text(encoding="utf-8"))
        data["tasks"]["write"]["status"] = {"status": "COMPLETED"}
        state_path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "task write status is invalid"):
            engine.load_state(self.root)


    def test_stale_prerequisite_blocks_dependent_run_and_completion_without_resume(self):
        self.plan([
            {"id": "parent", "objective": "Produce source file", "depends_on": [], "acceptance": ["source is valid"]},
            {"id": "completed-child", "objective": "Produce dependent file", "depends_on": ["parent"], "acceptance": ["dependent file is valid"]},
            {"id": "ready-child", "objective": "Prepare another dependent action", "depends_on": ["parent"], "acceptance": ["second output is valid"]},
        ])

        def finish_task(task_id, key):
            approval = f"approval-{key}"
            command = self.python_command(
                f"from pathlib import Path; Path('{task_id}.txt').write_text('{task_id} output')"
            )
            self.approve_command(task_id, command, approval)
            result = engine.run_task(
                self.root, task_id, command, True, 5, f"run-{key}",
                approval_reference=approval
            )
            self.assertEqual(result["status"], "SUCCEEDED")
            engine.mark_work(self.root, task_id, "Registered saved output", f"{task_id}.txt")
            engine.record_check(self.root, task_id, f"{task_id}-A1", "PASSED",
                                "Re-read saved output", f"{task_id}.txt")
            engine.complete_task(self.root, task_id)

        finish_task("parent", "parent")
        finish_task("completed-child", "completed-child")
        self.assertEqual(engine.status(self.root)["tasks"]["ready-child"], "READY")
        (self.root / "parent.txt").write_text("changed upstream output", encoding="utf-8")

        live = engine.status(self.root)
        self.assertEqual(live["tasks"]["parent"], "AWAITING_VERIFICATION")
        self.assertEqual(live["tasks"]["completed-child"], "PENDING")
        self.assertEqual(live["tasks"]["ready-child"], "PENDING")

        with self.assertRaisesRegex(ValueError, "cannot complete"):
            engine.complete_task(self.root, "completed-child")

        approval = "approval-ready-child"
        command = self.python_command(
            "from pathlib import Path; Path('ready-child.txt').write_text('must not run')"
        )
        self.approve_command("ready-child", command, approval)
        with self.assertRaisesRegex(ValueError, "not READY"):
            engine.run_task(self.root, "ready-child", command, True, 5, "run-ready-child",
                            approval_reference=approval)
        self.assertFalse((self.root / "ready-child.txt").exists())


    def run_uncertain(self, command=None):
        self.plan()
        argv = command or self.python_command("import time; time.sleep(2)")
        self.approve_command("write", argv)
        result = engine.run_task(
            self.root, "write", argv, True, 1, "uncertain-attempt",
            approval_reference="test-fixture-user-authorization"
        )
        self.assertEqual(result["status"], "RUN_UNCERTAIN")
        self.assertEqual(engine.load_state(self.root)["tasks"]["write"]["status"], "RUN_UNCERTAIN")
        return argv

    def test_uncertain_applied_reconciliation_allows_work_registration(self):
        argv = self.run_uncertain()
        (self.root / "artifact.txt").write_text("the external effect is present", encoding="utf-8")
        (self.root / "reconciliation.txt").write_text(
            "Inspected the actual target state and confirmed the effect is present.",
            encoding="utf-8"
        )
        result = engine.reconcile_uncertain_task(
            self.root, "write", "APPLIED", "The intended effect is present and verified.",
            "reconciliation.txt"
        )
        state = engine.load_state(self.root)
        self.assertEqual(state["tasks"]["write"]["status"], "SUCCEEDED")
        self.assertEqual(state["executions"][-1]["status"], "SUCCEEDED")
        self.assertEqual(state["tasks"]["write"]["uncertain_reconciliation"]["outcome"], "APPLIED")
        engine.mark_work(self.root, "write", "Registered the observed output", "artifact.txt")
        engine.record_check(self.root, "write", "write-A1", "PASSED",
                            "Re-read the output and confirmed the observed effect.", "artifact.txt")
        engine.complete_task(self.root, "write")
        self.assertEqual(engine.load_state(self.root)["tasks"]["write"]["status"], "COMPLETED")

    def test_uncertain_not_applied_reconciliation_allows_only_confirmed_retry(self):
        argv = self.run_uncertain()
        (self.root / "reconciliation.txt").write_text(
            "Inspected the target state; the intended effect is absent.",
            encoding="utf-8"
        )
        engine.reconcile_uncertain_task(
            self.root, "write", "NOT_APPLIED", "The effect is absent after inspection.",
            "reconciliation.txt"
        )
        state = engine.load_state(self.root)
        self.assertEqual(state["tasks"]["write"]["status"], "FAILED")
        self.assertEqual(state["executions"][-1]["status"], "FAILED")
        with self.assertRaisesRegex(PermissionError, "confirm-safe-retry"):
            engine.run_task(
                self.root, "write", argv, True, 5, "retry-without-confirmation",
                retry=True, approval_reference="test-fixture-user-authorization"
            )
        retried = engine.run_task(
            self.root, "write", argv, True, 5, "retry-after-reconciliation",
            retry=True, confirm_safe_retry=True,
            approval_reference="test-fixture-user-authorization"
        )
        self.assertEqual(retried["status"], "SUCCEEDED")

    def test_tampered_uncertain_reconciliation_proof_restores_uncertain_state(self):
        self.run_uncertain()
        (self.root / "artifact.txt").write_text("observed output", encoding="utf-8")
        proof = self.root / "reconciliation.txt"
        proof.write_text("Inspected the actual target and confirmed the effect.", encoding="utf-8")
        engine.reconcile_uncertain_task(
            self.root, "write", "APPLIED", "The effect is present.",
            "reconciliation.txt"
        )
        engine.mark_work(self.root, "write", "Registered observed output", "artifact.txt")
        proof.write_text("The reconciliation assertion has been changed.", encoding="utf-8")
        report = engine.status(self.root)
        self.assertEqual(report["tasks"]["write"], "RUN_UNCERTAIN")
        with self.assertRaisesRegex(ValueError, "requires manual reconciliation"):
            engine.mark_work(self.root, "write", "Try to proceed", "artifact.txt")

    def test_uncertain_reconciliation_requires_a_persisted_proof(self):
        self.run_uncertain()
        with self.assertRaises(ValueError):
            engine.reconcile_uncertain_task(
                self.root, "write", "APPLIED", "Effect was observed.", "missing-proof.txt"
            )
        self.assertEqual(engine.load_state(self.root)["tasks"]["write"]["status"], "RUN_UNCERTAIN")


    def test_load_state_rejects_empty_global_acceptance_criteria(self):
        state_path = self.root / ".loop" / "state.json"
        data = json.loads(state_path.read_text(encoding="utf-8"))
        data["acceptance_criteria"] = []
        state_path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "global acceptance criteria cannot be empty"):
            engine.load_state(self.root)

    def test_load_state_rejects_unknown_blocker_status(self):
        engine.record_blocker(self.root, "Permission is missing", "Obtain permission")
        state_path = self.root / ".loop" / "state.json"
        data = json.loads(state_path.read_text(encoding="utf-8"))
        data["blockers"][0]["status"] = "CLOSED"
        state_path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "blocker record is invalid"):
            engine.load_state(self.root)

    def test_load_state_rejects_malformed_blocked_continuation_overlay(self):
        engine.record_blocker(self.root, "Permission is missing", "Obtain permission")
        state_path = self.root / ".loop" / "state.json"
        data = json.loads(state_path.read_text(encoding="utf-8"))
        data["continuation_before_blocked"] = []
        state_path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "continuation_before_blocked is invalid"):
            engine.load_state(self.root)

    def test_load_state_rejects_task_order_that_disagrees_with_graph(self):
        self.plan([
            {"id": "a", "objective": "First", "depends_on": [], "acceptance": ["A"]},
            {"id": "b", "objective": "Second", "depends_on": ["a"], "acceptance": ["B"]},
        ])
        state_path = self.root / ".loop" / "state.json"
        data = json.loads(state_path.read_text(encoding="utf-8"))
        data["task_order"] = ["b", "a"]
        state_path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "task_order does not match"):
            engine.load_state(self.root)


    def test_stale_reconciliation_proof_can_be_replaced_after_fresh_review(self):
        self.run_uncertain()
        (self.root / "artifact.txt").write_text("the effect is present", encoding="utf-8")
        proof = self.root / "reconciliation.txt"
        proof.write_text("First inspection: effect present.", encoding="utf-8")
        engine.reconcile_uncertain_task(
            self.root, "write", "APPLIED", "First inspection found the effect.",
            "reconciliation.txt"
        )
        proof.write_text("Second inspection: effect independently reconfirmed.", encoding="utf-8")
        self.assertEqual(engine.status(self.root)["tasks"]["write"], "RUN_UNCERTAIN")
        result = engine.reconcile_uncertain_task(
            self.root, "write", "APPLIED", "Fresh inspection reconfirmed the effect.",
            "reconciliation.txt"
        )
        self.assertEqual(result["tasks"]["write"]["status"], "SUCCEEDED")
        self.assertEqual(result["executions"][-1]["status"], "SUCCEEDED")
        engine.mark_work(self.root, "write", "Registered the observed output", "artifact.txt")
        engine.record_check(self.root, "write", "write-A1", "PASSED",
                            "Re-read the observed output.", "artifact.txt")
        engine.complete_task(self.root, "write")

    def test_resume_reports_already_uncertain_tasks(self):
        self.run_uncertain()
        result = engine.resume(self.root)
        self.assertEqual(result["uncertain_tasks"], ["write"])
        self.assertEqual(engine.load_state(self.root)["continuation"], "RECONCILED_WITH_UNCERTAINTY")

    def test_load_state_rejects_malformed_uncertain_reconciliation_record(self):
        self.run_uncertain()
        (self.root / "reconciliation.txt").write_text("proof", encoding="utf-8")
        engine.reconcile_uncertain_task(
            self.root, "write", "APPLIED", "Effect confirmed.", "reconciliation.txt"
        )
        state_path = self.root / ".loop" / "state.json"
        data = json.loads(state_path.read_text(encoding="utf-8"))
        data["tasks"]["write"]["uncertain_reconciliation"]["outcome"] = []
        state_path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "reconciliation record is invalid"):
            engine.load_state(self.root)


    def test_local_execution_approval_is_bound_to_exact_argv(self):
        self.plan()
        approved_command = self.python_command("print('approved command')")
        self.approve_command("write", approved_command)
        changed_command = self.python_command("print('different command')")
        with self.assertRaisesRegex(PermissionError, "exact argv fingerprint"):
            engine.run_task(
                self.root, "write", changed_command, True, 5, "unapproved-command",
                approval_reference="test-fixture-user-authorization"
            )
        self.approve_command("write", changed_command)
        result = engine.run_task(
            self.root, "write", changed_command, True, 5, "fresh-command-approval",
            approval_reference="test-fixture-user-authorization"
        )
        self.assertEqual(result["status"], "SUCCEEDED")


if __name__ == "__main__":
    unittest.main(verbosity=2)
