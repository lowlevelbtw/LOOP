from __future__ import annotations

import copy
import json
import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
SCHEMA = json.loads((ROOT / "schemas" / "run-state.schema.json").read_text(encoding="utf-8"))
spec = importlib.util.spec_from_file_location("validate_state_deep", ROOT / "scripts" / "validate_state.py")
validator = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = validator
assert spec.loader is not None
spec.loader.exec_module(validator)


def fixture(name: str):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))




def add_same_attempt_edit_resolution_evidence(state):
    evidence_id = "edit-resolution-evidence"
    item = {
        "evidence_id": evidence_id,
        "claim_id": None,
        "task_id": "task-001",
        "attempt_id": "attempt-001",
        "action_id": None,
        "worker_invocation_id": None,
        "evidence_type": "integrity_evidence",
        "source": "fresh workspace re-read",
        "observed_at": "2026-12-01T08:00:02Z",
        "result_summary": "The target and edit ownership were freshly reconciled.",
        "integrity_reference": "sha256:" + "b" * 64,
        "limitations": [],
        "trust_level": "coordinator_observed",
    }
    state["evidence"].append(item)
    state["tasks"][0]["evidence_ids"].append(evidence_id)
    state["attempts"][0].setdefault("evidence_ids", []).append(evidence_id)
    state["edits"][0]["evidence_ids"].append(evidence_id)


def valid_readback_evidence(action_id: str = "action-001"):
    return {
        "evidence_id": "readback-evidence-001",
        "claim_id": None,
        "task_id": "task-001",
        "attempt_id": None,
        "action_id": action_id,
        "worker_invocation_id": None,
        "evidence_type": "external_state_readback",
        "source": "authoritative staging target read-back",
        "observed_at": "2026-12-01T08:00:02Z",
        "result_summary": "Target state was queried and the observed state was recorded.",
        "integrity_reference": "sha256:" + "a" * 64,
        "limitations": [],
        "trust_level": "coordinator_observed",
    }


class ResumeImmutabilityRegressionTests(unittest.TestCase):
    def test_resume_cannot_widen_objective_scope(self):
        previous = fixture("valid_minimal_state.json")
        current = copy.deepcopy(previous)
        current["state_revision"] = 1
        current["objective_contract"]["scope_in"] = ["*"]
        errors = validator.validate_state(current, SCHEMA, previous)
        self.assertTrue(any("objective_contract is immutable" in item for item in errors))

    def test_resume_cannot_raise_existing_task_permission_ceiling(self):
        previous = fixture("valid_minimal_state.json")
        current = copy.deepcopy(previous)
        current["state_revision"] = 1
        current["tasks"][0]["permission_class"] = "A3"
        errors = validator.validate_state(current, SCHEMA, previous)
        self.assertTrue(any("permission_class is immutable" in item for item in errors))

    def test_resume_cannot_broaden_existing_task_write_scope(self):
        previous = fixture("valid_minimal_state.json")
        current = copy.deepcopy(previous)
        current["state_revision"] = 1
        current["objective_contract"]["scope_in"] = ["sample-output.txt", "src/**"]
        previous["objective_contract"]["scope_in"] = ["sample-output.txt", "src/**"]
        current["tasks"][0]["write_scope"] = ["**"]
        errors = validator.validate_state(current, SCHEMA, previous)
        self.assertTrue(any("write_scope is immutable" in item for item in errors))

    def test_resume_cannot_increase_budget_profile(self):
        previous = fixture("valid_minimal_state.json")
        current = copy.deepcopy(previous)
        previous["objective_contract"]["budget_profile"]["max_tool_invocations"] = 120
        previous["budget_profile"]["max_tool_invocations"] = 120
        current["state_revision"] = 1
        current["objective_contract"]["budget_profile"]["max_tool_invocations"] = 121
        current["budget_profile"]["max_tool_invocations"] = 121
        errors = validator.validate_state(current, SCHEMA, previous)
        self.assertTrue(any("budget_profile is immutable" in item for item in errors))

    def test_resume_budget_usage_is_monotonic(self):
        previous = fixture("valid_minimal_state.json")
        previous["budget_usage"]["tool_invocations"] = 5
        current = copy.deepcopy(previous)
        current["state_revision"] = 1
        current["budget_usage"]["tool_invocations"] = 4
        errors = validator.validate_state(current, SCHEMA, previous)
        self.assertTrue(any("budget_usage.tool_invocations cannot decrease" in item for item in errors))


class ActionJournalRegressionTests(unittest.TestCase):
    def test_reconciled_action_cannot_be_replayed(self):
        previous = fixture("valid_approved_action_state.json")
        previous["state_revision"] = 1
        action = previous["actions"][0]
        action.update({
            "status": "RECONCILED",
            "receipt_ref": "host-receipt-001",
            "journal_revision": 3,
            "reconciliation_decision": "Target read-back reconciled the action outcome.",
            "evidence_ids": ["readback-evidence-001"],
        })
        previous["evidence"] = [valid_readback_evidence()]
        current = copy.deepcopy(previous)
        current["state_revision"] = 2
        current["updated_at"] = "2026-12-01T08:00:03Z"
        current_action = current["actions"][0]
        current_action["status"] = "DISPATCH_REQUESTED"
        current_action["journal_revision"] = 4
        current_action["reconciliation_decision"] = None
        errors = validator.validate_state(current, SCHEMA, previous)
        self.assertTrue(any("terminal RECONCILED action cannot be mutated" in item for item in errors))

    def test_action_mutation_requires_journal_revision_increment(self):
        previous = fixture("valid_approved_action_state.json")
        current = copy.deepcopy(previous)
        current["state_revision"] = 1
        current["actions"][0]["receipt_ref"] = "new-receipt"
        errors = validator.validate_state(current, SCHEMA, previous)
        self.assertTrue(any("journal_revision must increase" in item for item in errors))

    def test_action_status_must_follow_declared_transition(self):
        previous = fixture("valid_approved_action_state.json")
        previous["actions"][0]["status"] = "OUTCOME_UNKNOWN"
        current = copy.deepcopy(previous)
        current["state_revision"] = 1
        current["actions"][0]["status"] = "INTENT_RECORDED"
        current["actions"][0]["journal_revision"] += 1
        errors = validator.validate_state(current, SCHEMA, previous)
        self.assertTrue(any("illegal journal transition" in item for item in errors))

    def test_action_approved_requires_linked_approved_record(self):
        value = fixture("valid_approved_action_state.json")
        value["actions"][0]["status"] = "APPROVED"
        value["actions"][0]["dispatch_requested_at"] = None
        value["approvals"][0]["status"] = "PENDING"
        value["approvals"][0]["approved_at"] = None
        errors = validator.validate_state(value, SCHEMA)
        self.assertTrue(any("APPROVED requires a linked APPROVED approval record" in item for item in errors))

    def test_readback_confirmed_requires_receipt_and_readback_evidence(self):
        value = fixture("valid_approved_action_state.json")
        value["actions"][0]["status"] = "READBACK_CONFIRMED"
        value["actions"][0]["receipt_ref"] = None
        value["actions"][0]["evidence_ids"] = []
        errors = validator.validate_state(value, SCHEMA)
        self.assertTrue(any("READBACK_CONFIRMED requires receipt_ref" in item for item in errors))
        self.assertTrue(any("READBACK_CONFIRMED requires external_state_readback evidence" in item for item in errors))

    def test_reconciled_requires_persisted_reconciliation_evidence(self):
        value = fixture("valid_approved_action_state.json")
        value["actions"][0]["status"] = "RECONCILED"
        value["actions"][0]["reconciliation_decision"] = "We believe it succeeded."
        value["actions"][0]["evidence_ids"] = []
        errors = validator.validate_state(value, SCHEMA)
        self.assertTrue(any("RECONCILED requires authoritative read-back/reconciliation evidence" in item for item in errors))

    def test_valid_readback_with_bound_evidence_passes(self):
        value = fixture("valid_approved_action_state.json")
        value["actions"][0]["status"] = "READBACK_CONFIRMED"
        value["actions"][0]["receipt_ref"] = "host-receipt-001"
        value["actions"][0]["evidence_ids"] = ["readback-evidence-001"]
        value["evidence"] = [valid_readback_evidence()]
        self.assertEqual([], validator.validate_state(value, SCHEMA))


class EvidenceProvenanceRegressionTests(unittest.TestCase):
    def test_evidence_cannot_be_reused_for_another_claim(self):
        value = fixture("valid_completed_state.json")
        value["objective_contract"]["optional_criteria"].append({
            "criterion_id": "criterion-002",
            "claim": "A second claim is independently satisfied.",
            "required": False,
            "verification_method": "Independent check",
            "required_evidence_types": ["artifact_inspection"],
        })
        value["criterion_results"].append({
            "criterion_id": "criterion-002", "status": "PASS", "evidence_ids": ["evidence-001"]
        })
        errors = validator.validate_state(value, SCHEMA)
        self.assertTrue(any("not explicitly bound to this criterion claim" in item for item in errors))

    def test_evidence_cannot_be_reused_for_another_task(self):
        value = fixture("valid_completed_state.json")
        second = copy.deepcopy(value["tasks"][0])
        second["task_id"] = "task-002"
        second["status"] = "PLANNED"
        second["required_dependencies"] = []
        second["attempt_ids"] = []
        second["evidence_ids"] = ["evidence-001"]
        value["tasks"].append(second)
        value["budget_usage"]["tasks_created"] = 2
        errors = validator.validate_state(value, SCHEMA)
        self.assertTrue(any("not explicitly bound to this task" in item for item in errors))

    def test_attempt_evidence_must_match_attempt_identity(self):
        value = fixture("valid_completed_state.json")
        value["evidence"][0]["attempt_id"] = "wrong-attempt"
        errors = validator.validate_state(value, SCHEMA)
        self.assertTrue(any("attempt_id does not exist" in item for item in errors))

    def test_persisted_evidence_is_immutable_across_resume(self):
        previous = fixture("valid_completed_state.json")
        current = copy.deepcopy(previous)
        current["state_revision"] += 1
        current["evidence"][0]["result_summary"] = "rewritten after verification"
        errors = validator.validate_state(current, SCHEMA, previous)
        self.assertTrue(any("persisted evidence records are immutable" in item for item in errors))


class AttemptAndDependencyRegressionTests(unittest.TestCase):
    def test_verified_task_rejects_newer_failed_attempt(self):
        value = fixture("valid_completed_state.json")
        value["tasks"][0]["attempt_ids"].append("attempt-002")
        value["attempts"].append({
            "attempt_id": "attempt-002", "task_id": "task-001", "ordinal": 2,
            "status": "FAILED", "started_at": "2026-12-01T08:02:00Z",
            "ended_at": "2026-12-01T08:03:00Z", "evidence_ids": [],
        })
        errors = validator.validate_state(value, SCHEMA)
        self.assertTrue(any("latest attempt to be SUCCEEDED" in item or "latest attempt" in item for item in errors))

    def test_verified_task_rejects_newer_started_attempt(self):
        value = fixture("valid_completed_state.json")
        value["tasks"][0]["attempt_ids"].append("attempt-002")
        value["attempts"].append({
            "attempt_id": "attempt-002", "task_id": "task-001", "ordinal": 2,
            "status": "STARTED", "started_at": "2026-12-01T08:02:00Z", "ended_at": None,
            "evidence_ids": [],
        })
        errors = validator.validate_state(value, SCHEMA)
        self.assertTrue(any("latest attempt to be SUCCEEDED" in item for item in errors))

    def test_verified_descendant_rejected_when_required_dependency_stale(self):
        value = fixture("valid_completed_state.json")
        second = copy.deepcopy(value["tasks"][0])
        second["task_id"] = "task-002"
        second["required_dependencies"] = ["task-001"]
        second["attempt_ids"] = ["attempt-002"]
        second["evidence_ids"] = ["evidence-002"]
        value["tasks"].append(second)
        value["attempts"].append({
            "attempt_id": "attempt-002", "task_id": "task-002", "ordinal": 1,
            "status": "SUCCEEDED", "started_at": "2026-12-01T08:02:00Z",
            "ended_at": "2026-12-01T08:03:00Z", "evidence_ids": ["evidence-002"],
        })
        value["evidence"].append({
            "evidence_id": "evidence-002", "claim_id": None, "task_id": "task-002",
            "attempt_id": "attempt-002", "evidence_type": "artifact_inspection", "source": "read-back",
            "observed_at": "2026-12-01T08:03:00Z", "result_summary": "verified task two",
            "integrity_reference": None, "limitations": [], "trust_level": "coordinator_observed",
        })
        value["budget_usage"]["tasks_created"] = 2
        value["tasks"][0]["status"] = "STALE"
        errors = validator.validate_state(value, SCHEMA)
        self.assertTrue(any("task task-002: VERIFIED while required dependency task-001 is not VERIFIED" in item for item in errors))

    def test_malformed_previous_state_is_rejected_before_resume_checks(self):
        previous = fixture("valid_minimal_state.json")
        previous["schema_version"] = 999
        previous["tasks"] = "not-an-array"
        current = fixture("valid_minimal_state.json")
        current["state_revision"] = 1
        errors = validator.validate_state(current, SCHEMA, previous)
        self.assertTrue(any("previous_state invalid" in item for item in errors))
        self.assertTrue(any("schema_version" in item for item in errors))


class WorkerScopeRegressionTests(unittest.TestCase):
    def test_worker_write_scope_cannot_exceed_task_scope(self):
        value = fixture("valid_quarantined_worker_state.json")
        value["workers"][0]["write_scope"] = ["**"]
        value["write_freeze"]["scope"] = ["**"]
        errors = validator.validate_state(value, SCHEMA)
        self.assertTrue(any("write_scope exceeds owning task" in item for item in errors))

    def test_freeze_must_cover_entire_worker_scope(self):
        value = fixture("valid_quarantined_worker_state.json")
        value["write_freeze"]["scope"] = ["docs/**"]
        errors = validator.validate_state(value, SCHEMA)
        self.assertTrue(any("write_freeze scope does not cover" in item for item in errors))

    def test_timed_out_nonisolated_worker_requires_freeze(self):
        value = fixture("valid_quarantined_worker_state.json")
        value["workers"][0]["status"] = "TIMED_OUT"
        value["write_freeze"] = None
        errors = validator.validate_state(value, SCHEMA)
        self.assertTrue(any("unresolved non-isolated writer requires" in item for item in errors))

    def test_cancelled_worker_requires_termination_evidence(self):
        value = fixture("valid_quarantined_worker_state.json")
        value["workers"][0]["status"] = "CANCELLED"
        value["write_freeze"] = None
        errors = validator.validate_state(value, SCHEMA)
        self.assertTrue(any("CANCELLED requires persisted termination_evidence_ref" in item for item in errors))

    def test_scope_matcher_does_not_cross_slash_for_single_star(self):
        self.assertTrue(validator.scope_pattern_is_subset("src/*", "src/**"))
        self.assertFalse(validator.scope_pattern_is_subset("src/**", "src/*"))
        self.assertTrue(validator.scope_pattern_is_subset("src/", "src/**"))
        self.assertFalse(validator.scope_pattern_is_subset("src/", "docs/**"))

    def test_scope_matcher_rejects_parent_traversal(self):
        with self.assertRaisesRegex(ValueError, "empty, .* path segment"):
            validator.scope_pattern_is_subset("../secrets.txt", "**")


class AdditionalIntegrityRegressionTests(unittest.TestCase):
    def test_cancelled_worker_cannot_be_resurrected(self):
        previous = fixture("valid_quarantined_worker_state.json")
        previous["workers"][0]["status"] = "CANCELLED"
        previous["workers"][0]["termination_evidence_ref"] = "worker-termination-001"
        previous["evidence"] = [{
            "evidence_id": "worker-termination-001", "task_id": "task-001",
            "worker_invocation_id": "worker-unknown-001", "evidence_type": "execution_result",
            "source": "host process supervisor", "observed_at": "2026-12-01T08:01:00Z",
            "result_summary": "Worker process termination confirmed.", "limitations": [],
            "trust_level": "coordinator_observed",
        }]
        previous["write_freeze"] = None
        current = copy.deepcopy(previous)
        current["state_revision"] += 1
        current["workers"][0]["status"] = "RUNNING"
        current["workers"][0]["termination_evidence_ref"] = None
        errors = validator.validate_state(current, SCHEMA, previous)
        self.assertTrue(any("illegal worker transition CANCELLED -> RUNNING" in item for item in errors))

    def test_worker_scope_glob_is_segment_aware(self):
        value = fixture("valid_quarantined_worker_state.json")
        value["objective_contract"]["scope_in"] = ["src/**"]
        value["tasks"][0]["write_scope"] = ["src/**"]
        value["workers"][0]["write_scope"] = ["src/*"]
        value["write_freeze"]["scope"] = ["src/**"]
        self.assertEqual([], validator.validate_state(value, SCHEMA))

    def test_freeze_must_include_all_unresolved_nonisolated_workers(self):
        value = fixture("valid_quarantined_worker_state.json")
        second = copy.deepcopy(value["workers"][0])
        second["worker_invocation_id"] = "worker-unknown-002"
        second["write_scope"] = ["sample-output.txt"]
        value["workers"].append(second)
        value["budget_usage"]["worker_invocations"] = 2
        errors = validator.validate_state(value, SCHEMA)
        self.assertTrue(any("include every unresolved non-isolated writer" in item for item in errors))

    def test_approval_pending_requires_linked_pending_record(self):
        value = fixture("valid_approved_action_state.json")
        value["actions"][0]["status"] = "APPROVAL_PENDING"
        value["actions"][0]["dispatch_requested_at"] = None
        errors = validator.validate_state(value, SCHEMA)
        self.assertTrue(any("APPROVAL_PENDING requires a linked PENDING approval record" in item for item in errors))

    def test_readback_absent_requires_external_readback_evidence(self):
        value = fixture("valid_approved_action_state.json")
        value["actions"][0]["status"] = "READBACK_ABSENT"
        value["actions"][0]["evidence_ids"] = []
        errors = validator.validate_state(value, SCHEMA)
        self.assertTrue(any("READBACK_ABSENT requires external_state_readback evidence" in item for item in errors))

    def test_running_task_cannot_continue_if_required_dependency_is_stale(self):
        value = fixture("valid_completed_state.json")
        second = copy.deepcopy(value["tasks"][0])
        second["task_id"] = "task-002"
        second["status"] = "RUNNING"
        second["required_dependencies"] = ["task-001"]
        second["attempt_ids"] = ["attempt-002"]
        second["evidence_ids"] = []
        value["tasks"].append(second)
        value["attempts"].append({
            "attempt_id": "attempt-002", "task_id": "task-002", "ordinal": 1,
            "status": "STARTED", "started_at": "2026-12-01T08:02:00Z", "ended_at": None,
            "evidence_ids": [],
        })
        value["budget_usage"]["tasks_created"] = 2
        value["budget_usage"]["tool_invocations"] += 1
        value["tasks"][0]["status"] = "STALE"
        errors = validator.validate_state(value, SCHEMA)
        self.assertTrue(any("task task-002: RUNNING while required dependency task-001 is not VERIFIED" in item for item in errors))


class EditResumeIntegrityRegressionTests(unittest.TestCase):
    def _resume_pair(self):
        previous = fixture("valid_prepared_edit_state.json")
        current = copy.deepcopy(previous)
        current["state_revision"] = previous["state_revision"] + 1
        current["updated_at"] = "2026-12-01T08:00:01Z"
        return previous, current

    def test_resume_cannot_remove_prepared_edit_record(self):
        previous, current = self._resume_pair()
        current["edits"] = []
        errors = validator.validate_state(current, SCHEMA, previous)
        self.assertTrue(any("edit journal records cannot be silently removed" in item for item in errors))

    def test_resume_cannot_rewrite_edit_baseline_fields(self):
        fields = {
            "edit_id": "edit-002",
            "run_id": "different-run",
            "task_id": "different-task",
            "attempt_id": "different-attempt",
            "target": "src/other.py",
            "target_existed": False,
            "pre_edit_hash": "b" * 64,
            "preimage_ref": "evidence/other.txt",
            "created_at": "2026-12-01T08:00:02Z",
            "intended_change": "A different edit intent.",
            "intended_patch_ref": "patches/other.diff",
            "repository_id": "different-repository",
            "base_revision": "different-revision",
        }
        for field, replacement in fields.items():
            with self.subTest(field=field):
                previous, current = self._resume_pair()
                current["edits"][0][field] = replacement
                errors = validator.validate_state(current, SCHEMA, previous)
                if field == "edit_id":
                    self.assertTrue(any("edit journal records cannot be silently removed" in item for item in errors), errors)
                else:
                    self.assertTrue(any(f"{field} is immutable across resume" in item for item in errors), errors)

    def test_resume_rejects_undeclared_edit_transition(self):
        previous, current = self._resume_pair()
        current["edits"][0]["status"] = "VERIFIED"
        current["edits"][0]["post_edit_hash"] = "b" * 64
        errors = validator.validate_state(current, SCHEMA, previous)
        self.assertTrue(any("illegal edit transition PREPARED -> VERIFIED" in item for item in errors))

    def test_resume_allows_prepared_edit_to_write_applied(self):
        previous, current = self._resume_pair()
        current["edits"][0]["status"] = "WRITE_APPLIED"
        current["edits"][0]["post_edit_hash"] = "b" * 64
        self.assertEqual([], validator.validate_state(current, SCHEMA, previous))

    def test_verified_edit_is_terminal_across_resume(self):
        previous, current = self._resume_pair()
        previous["edits"][0]["status"] = "VERIFIED"
        previous["edits"][0]["post_edit_hash"] = "b" * 64
        current["edits"][0]["status"] = "WRITE_APPLIED"
        current["edits"][0]["post_edit_hash"] = "c" * 64
        errors = validator.validate_state(current, SCHEMA, previous)
        self.assertTrue(any("terminal VERIFIED edit cannot be mutated" in item for item in errors))

    def test_resume_cannot_rewrite_recorded_post_edit_hash(self):
        previous, current = self._resume_pair()
        previous["edits"][0]["status"] = "WRITE_APPLIED"
        previous["edits"][0]["post_edit_hash"] = "b" * 64
        current["edits"][0]["status"] = "WRITE_APPLIED"
        current["edits"][0]["post_edit_hash"] = "c" * 64
        errors = validator.validate_state(current, SCHEMA, previous)
        self.assertTrue(any("post_edit_hash cannot be rewritten or cleared" in item for item in errors))


    def test_edit_evidence_references_cannot_be_removed_on_resume(self):
        previous = fixture("valid_prepared_edit_state.json")
        evidence_id = "edit-evidence-001"
        record = {
            "evidence_id": evidence_id,
            "claim_id": None,
            "task_id": "task-001",
            "attempt_id": "attempt-001",
            "action_id": None,
            "worker_invocation_id": None,
            "evidence_type": "integrity_evidence",
            "source": "persisted preimage record",
            "observed_at": "2026-12-01T08:00:00Z",
            "result_summary": "The preimage was persisted before the edit.",
            "integrity_reference": None,
            "limitations": [],
            "trust_level": "coordinator_observed",
        }
        previous["evidence"].append(record)
        previous["tasks"][0]["evidence_ids"].append(evidence_id)
        previous["attempts"][0].setdefault("evidence_ids", []).append(evidence_id)
        previous["edits"][0]["evidence_ids"].append(evidence_id)
        current = copy.deepcopy(previous)
        current["state_revision"] += 1
        current["updated_at"] = "2026-12-01T08:00:01Z"
        current["edits"][0]["evidence_ids"] = []
        errors = validator.validate_state(current, SCHEMA, previous)
        self.assertTrue(any("evidence_ids cannot lose persisted references" in item for item in errors))

    def test_edit_conflict_resolution_requires_fresh_bound_evidence(self):
        previous = fixture("valid_prepared_edit_state.json")
        previous["edits"][0]["status"] = "CONFLICT"
        current = copy.deepcopy(previous)
        current["state_revision"] += 1
        current["updated_at"] = "2026-12-01T08:00:01Z"
        current["edits"][0]["status"] = "UNKNOWN"
        errors = validator.validate_state(current, SCHEMA, previous)
        self.assertTrue(any("resolving CONFLICT requires new evidence" in item for item in errors))

    def test_edit_conflict_rejects_evidence_not_bound_to_original_attempt(self):
        previous = fixture("valid_prepared_edit_state.json")
        previous["edits"][0]["status"] = "CONFLICT"
        current = copy.deepcopy(previous)
        current["state_revision"] += 1
        current["updated_at"] = "2026-12-01T08:00:02Z"
        current["edits"][0]["status"] = "UNKNOWN"
        evidence_id = "unbound-edit-resolution-evidence"
        current["evidence"].append({
            "evidence_id": evidence_id,
            "claim_id": None,
            "task_id": "task-001",
            "attempt_id": None,
            "action_id": None,
            "worker_invocation_id": None,
            "evidence_type": "integrity_evidence",
            "source": "unbound workspace note",
            "observed_at": "2026-12-01T08:00:02Z",
            "result_summary": "Evidence is not tied to the edit's original attempt.",
            "integrity_reference": None,
            "limitations": [],
            "trust_level": "coordinator_observed",
        })
        current["tasks"][0]["evidence_ids"].append(evidence_id)
        current["edits"][0]["evidence_ids"].append(evidence_id)
        errors = validator.validate_state(current, SCHEMA, previous)
        self.assertTrue(any("resolving CONFLICT requires new evidence bound to the same task and attempt" in item for item in errors))

    def test_edit_conflict_can_be_reconciled_with_new_bound_evidence(self):
        previous = fixture("valid_prepared_edit_state.json")
        previous["edits"][0]["status"] = "CONFLICT"
        current = copy.deepcopy(previous)
        current["state_revision"] += 1
        current["updated_at"] = "2026-12-01T08:00:02Z"
        current["edits"][0]["status"] = "UNKNOWN"
        add_same_attempt_edit_resolution_evidence(current)
        self.assertEqual([], validator.validate_state(current, SCHEMA, previous))


class CompletionWorkerIntegrityRegressionTests(unittest.TestCase):
    def test_completed_run_rejects_running_and_spawn_requested_workers(self):
        for status in ("RUNNING", "SPAWN_REQUESTED"):
            with self.subTest(status=status):
                value = fixture("valid_completed_state.json")
                value["workers"] = [{
                    "worker_invocation_id": "worker-001",
                    "task_id": "task-001",
                    "status": status,
                    "spawned_at": "2026-12-01T08:00:00Z" if status == "RUNNING" else None,
                    "isolated_workspace": False,
                    "write_scope": [],
                    "result_ref": None,
                    "late_result": False,
                    "termination_evidence_ref": None,
                    "evidence_ids": [],
                }]
                value["budget_usage"]["worker_invocations"] = 1
                errors = validator.validate_state(value, SCHEMA)
                self.assertTrue(any("COMPLETED run has unresolved workers" in item for item in errors), errors)


class VerificationTrustRegressionTests(unittest.TestCase):
    def test_worker_reported_evidence_alone_cannot_verify_task_or_pass_criterion(self):
        value = fixture("valid_completed_state.json")
        value["evidence"][0]["trust_level"] = "worker_reported"
        errors = validator.validate_state(value, SCHEMA)
        self.assertTrue(any("VERIFIED requires coordinator-observed or authoritative evidence" in item for item in errors))
        self.assertTrue(any("PASS requires coordinator-observed or authoritative evidence" in item for item in errors))

    def test_unknown_evidence_trust_level_is_rejected(self):
        value = fixture("valid_completed_state.json")
        value["evidence"][0]["trust_level"] = "unverified_guess"
        errors = validator.validate_state(value, SCHEMA)
        self.assertTrue(any("trust_level" in item and "not in enum" in item for item in errors))

    def test_evidence_without_trust_level_is_rejected(self):
        value = fixture("valid_completed_state.json")
        del value["evidence"][0]["trust_level"]
        errors = validator.validate_state(value, SCHEMA)
        self.assertTrue(any("missing required property 'trust_level'" in item for item in errors))

    def test_authoritative_evidence_can_support_verification(self):
        value = fixture("valid_completed_state.json")
        value["evidence"][0]["trust_level"] = "authoritative"
        self.assertEqual([], validator.validate_state(value, SCHEMA))


    def test_latest_successful_attempt_requires_non_worker_reported_evidence(self):
        value = fixture("valid_completed_state.json")
        task = value["tasks"][0]
        task["attempt_ids"].append("attempt-002")
        task["evidence_ids"].append("evidence-002")
        value["attempts"].append({
            "attempt_id": "attempt-002",
            "task_id": "task-001",
            "ordinal": 2,
            "status": "SUCCEEDED",
            "started_at": "2026-12-01T08:02:00Z",
            "ended_at": "2026-12-01T08:03:00Z",
            "actor_tool": "worker",
            "evidence_ids": ["evidence-002"],
        })
        value["evidence"].append({
            "evidence_id": "evidence-002",
            "claim_id": None,
            "task_id": "task-001",
            "attempt_id": "attempt-002",
            "evidence_type": "artifact_inspection",
            "source": "worker report",
            "observed_at": "2026-12-01T08:03:00Z",
            "result_summary": "Worker says artifact was inspected.",
            "integrity_reference": None,
            "limitations": [],
            "trust_level": "worker_reported",
        })
        errors = validator.validate_state(value, SCHEMA)
        self.assertTrue(any("latest successful attempt requires coordinator-observed or authoritative" in item for item in errors))

if __name__ == "__main__":
    unittest.main()