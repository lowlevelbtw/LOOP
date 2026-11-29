"""Behavioral tests for LOOP's persistent execution controller."""

import importlib.util
import json
import subprocess
import sys
import tempfile
import time
import unittest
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
        engine.record_approval(self.root, "EXECUTE_LOCAL_COMMAND", "task:write", "test-fixture-user-authorization")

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

    def run_write(self, content="verified output", **kwargs):
        return engine.run_task(
            self.root, "write",
            self.python_command("from pathlib import Path; Path('artifact.txt').write_text(" + repr(content) + ")"),
            True, 10, kwargs.get("key", "write-once"), kwargs.get("retry", False),
            kwargs.get("confirm", False), "test-fixture-user-authorization"
        )

    def verify_write(self, status="PASSED"):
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
        with self.assertRaisesRegex(PermissionError, "no recorded user approval"):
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
        with self.assertRaisesRegex(ValueError, "already been used"):
            engine.run_task(self.root, "write", self.python_command("print('repeat')"), True, 5, "write-once", approval_reference="test-fixture-user-authorization")

    def test_output_logs_are_bounded_and_keep_the_tail(self):
        self.plan()
        result = engine.run_task(
            self.root, "write", self.python_command("print('A' * 70000 + 'TAIL-MARKER')"),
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
            state["executions"].append({"id": "active-1", "task_id": "write", "status": "RUNNING", "idempotency_key": "active-key"})
        engine.mutate(self.root, set_running)
        engine.resume(self.root)
        state = engine.load_state(self.root)
        self.assertEqual(state["tasks"]["write"]["status"], "RUN_UNCERTAIN")
        self.assertEqual(state["executions"][-1]["status"], "RUN_UNCERTAIN")

    def test_seeded_defect_is_diagnosed_repaired_and_reverified(self):
        self.plan()
        self.run_write("wrong output")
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
        engine.record_check(self.root, "write", "write-A1", "FAILED", "Observed wrong content.", "artifact.txt")
        task = engine.load_state(self.root)["tasks"]["write"]
        self.assertEqual(task["status"], "VERIFICATION_FAILED")
        with self.assertRaises(ValueError):
            engine.run_task(self.root, "write", self.python_command("print('again')"), True, 5, "dup", True, True, "test-fixture-user-authorization")
        engine.reopen_task(self.root, "write", "The output comparison exposed a bad payload.", "artifact.txt contains bad output")
        self.assertEqual(engine.load_state(self.root)["tasks"]["write"]["status"], "READY")

    def test_retries_only_a_failed_process_after_explicit_confirmation(self):
        self.plan()
        command = self.python_command("raise SystemExit(4)")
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
        with self.assertRaisesRegex(ValueError, "only for a task whose command execution failed"):
            engine.run_task(self.root, "write", self.python_command("print('again')"), True, 5, "attempt-2", True, True, "test-fixture-user-authorization")

    def test_timeout_becomes_uncertain_and_is_not_retried(self):
        self.plan()
        result = engine.run_task(self.root, "write", self.python_command("import time; time.sleep(3)"), True, 1, "timeout-1", approval_reference="test-fixture-user-authorization")
        self.assertEqual(result["status"], "RUN_UNCERTAIN")
        with self.assertRaisesRegex(ValueError, "previous execution is uncertain"):
            engine.run_task(self.root, "write", self.python_command("print('retry')"), True, 5, "timeout-2", True, True, "test-fixture-user-authorization")

    def test_resume_reconciles_running_task_without_blind_rerun(self):
        self.plan()
        def set_running(state):
            state["tasks"]["write"]["status"] = "RUNNING"
            state["executions"].append({"id": "lost", "task_id": "write", "status": "RUNNING", "idempotency_key": "once"})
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
        engine.mutate(self.root, running)
        with self.assertRaisesRegex(RuntimeError, "interrupt its owning execution"):
            engine.cancel(self.root, "a")
        def ready(state):
            state["tasks"]["a"]["status"] = "COMPLETED"
        engine.mutate(self.root, ready)
        engine.cancel(self.root, "b")
        state = engine.load_state(self.root)
        self.assertEqual(state["tasks"]["a"]["status"], "COMPLETED")
        self.assertEqual(state["tasks"]["b"]["status"], "CANCELLED")
        self.assertEqual(engine.status(self.root)["status"], "CANCELLED")

    def test_state_lock_fails_closed(self):
        lock = self.root / ".loop" / "engine.lock"
        lock.write_text('{"pid": 1}', encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "state is locked"):
            engine.observe(self.root)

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
        engine.record_approval(self.root, "EXECUTE_LOCAL_COMMAND", "task:cli", "test-fixture-cli-approval")
        result = call("run", "--allow-execution", "--idempotency-key", "cli-run-1", "--approval-reference", "test-fixture-cli-approval", "cli", "--",
                      sys.executable, "-c", "from pathlib import Path; Path('result.txt').write_text('ok')")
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
