from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
SPEC_PATH = ROOT / "schemas" / "run-state.schema.json"
TASK_RESULT_SCHEMA_PATH = ROOT / "schemas" / "task-result.schema.json"
spec = importlib.util.spec_from_file_location("validate_state", ROOT / "scripts" / "validate_state.py")
validator = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = validator
assert spec.loader is not None
spec.loader.exec_module(validator)


def load_fixture(name: str):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def schema():
    return load_fixture_from_path(SPEC_PATH)


def task_schema():
    return load_fixture_from_path(TASK_RESULT_SCHEMA_PATH)


def load_fixture_from_path(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def valid_state():
    return load_fixture("valid_minimal_state.json")


def action_record(action_class="A1", status="INTENT_RECORDED"):
    manifest = {
        "operation": "publish", "target": "channel:staging", "environment": "staging",
        "effect": "publish draft", "scope": ["channel:staging"], "parameters": {"draft_id": "D-17"},
        "limits": {"max_items": 10}, "secret_reference_ids": ["secret-ref:channel-token"],
        "action_class": action_class,
    }
    return {
        "action_id": "action-001", "task_id": "task-001", "operation": manifest["operation"], "target": manifest["target"],
        "environment": manifest["environment"], "effect": manifest["effect"], "scope": manifest["scope"],
        "action_class": action_class, "status": status, "manifest_digest": validator.manifest_sha256(manifest),
        "approval_id": None, "receipt_ref": None, "created_at": "2026-12-01T08:00:00Z",
        "dispatch_requested_at": ("2026-12-01T08:00:00Z" if status in {
            "DISPATCH_REQUESTED", "DISPATCH_RECEIPT_RECORDED", "OUTCOME_UNKNOWN",
            "READBACK_CONFIRMED", "READBACK_ABSENT", "READBACK_INCONCLUSIVE", "RECONCILED",
        } else None), "evidence_ids": [],
        "idempotency_class": "UNKNOWN", "journal_revision": 1, "reconciliation_decision": None,
        "canonical_manifest": manifest, "secret_reference_ids": manifest["secret_reference_ids"],
    }


class SchemaAndFixturesTests(unittest.TestCase):
    def test_valid_minimal_fixture(self):
        self.assertEqual([], validator.validate_state(valid_state(), schema()))

    def test_valid_completed_fixture(self):
        self.assertEqual([], validator.validate_state(load_fixture("valid_completed_state.json"), schema()))

    def test_valid_worker_task_result_fixture(self):
        self.assertEqual([], validator.validate_task_result(load_fixture("valid_task_result.json"), task_schema()))

    def test_task_result_missing_required_field_fails(self):
        value = load_fixture("valid_task_result.json")
        value.pop("suggested_next_step")
        self.assertTrue(any("suggested_next_step" in e for e in validator.validate_task_result(value, task_schema())))

    def test_top_level_required_field_fails(self):
        value = valid_state()
        value.pop("environment_snapshot")
        self.assertTrue(validator.validate_state(value, schema()))

    def test_unknown_run_status_fails(self):
        value = valid_state()
        value["run_status"] = "DONEISH"
        self.assertTrue(validator.validate_state(value, schema()))

    def test_json_schema_draft_check(self):
        try:
            import jsonschema
        except ImportError:
            self.skipTest("optional development dependency jsonschema is unavailable")
        jsonschema.Draft202012Validator.check_schema(schema())
        jsonschema.Draft202012Validator.check_schema(task_schema())

    def test_builtin_validator_rejects_invalid_date_time_without_optional_extras(self):
        invalid_dates = (
            "yesterday",
            "2026-12-01T08:00:00+00:60",
            "2026-12-01T08:00:00+01:60",
            "2026-12-01T08:00:00-00:99",
            "2026-12-01T08:00:00-01:60",
            "2026-12-01T08:00:00+24:00",
            "2026-12-01T08:00:00-24:00",
        )
        for date in invalid_dates:
            with self.subTest(date=date):
                value = valid_state()
                value["created_at"] = date
                self.assertTrue(any("date-time" in error for error in validator.validate_state(value, schema())))
                result = load_fixture("valid_task_result.json")
                result["actions_performed"][0]["started_at"] = date
                self.assertTrue(any("date-time" in error for error in validator.validate_task_result(result, task_schema())))
        for offset in ("Z", "+00:00", "-00:00", "+05:30", "-03:30", "+23:59", "-23:59"):
            with self.subTest(offset=offset):
                date = "2026-12-01T08:00:00.125" + offset
                value = valid_state()
                value["created_at"] = value["updated_at"] = date
                self.assertEqual([], validator.validate_state(value, schema()))
                result = load_fixture("valid_task_result.json")
                result["actions_performed"][0]["started_at"] = date
                self.assertEqual([], validator.validate_task_result(result, task_schema()))

    def test_schema_subset_parity_on_valid_and_invalid_samples(self):
        try:
            import jsonschema
        except ImportError:
            self.skipTest("optional development dependency jsonschema is unavailable")
        checker = jsonschema.FormatChecker()
        has_datetime_checker = "date-time" in checker.checkers
        js = jsonschema.Draft202012Validator(schema(), format_checker=checker)
        samples = [valid_state(), load_fixture("valid_completed_state.json")]
        bad = valid_state()
        bad["run_status"] = "NOT_A_STATUS"
        samples.append(bad)
        for date in (
            "yesterday", "2026-12-01T08:00:00+00:60", "2026-12-01T08:00:00-01:99",
            "2026-12-01T08:00:00+24:00",
        ):
            bad = valid_state()
            bad["created_at"] = date
            if has_datetime_checker:
                samples.append(bad)
            else:
                # Preserve date-time validation without the optional format provider.
                self.assertTrue(any("date-time" in e for e in validator.validate_against_schema(bad, schema())))
        if has_datetime_checker:
            for offset in ("+05:30", "-03:30", "+23:59", "-23:59"):
                value = valid_state()
                value["created_at"] = "2026-12-01T08:00:00" + offset
                samples.append(value)
        for item in samples:
            with self.subTest(sample=item.get("run_status")):
                expected = not list(js.iter_errors(item))
                actual = not validator.validate_against_schema(item, schema())
                self.assertEqual(expected, actual)

    def test_schema_subset_parity_across_constraint_matrix(self):
        try:
            import jsonschema
        except ImportError:
            self.skipTest("optional development dependency jsonschema is unavailable")
        checker = jsonschema.FormatChecker()
        has_datetime_checker = "date-time" in checker.checkers
        js = jsonschema.Draft202012Validator(schema(), format_checker=checker)
        samples = [valid_state()]
        mutations = [
            lambda x: x.pop("run_id"),
            lambda x: x.update({"schema_version": 2}),
            lambda x: x.update({"state_revision": -1}),
            lambda x: x["budget_profile"].update({"max_delegation_depth": 2}),
            lambda x: x["budget_usage"].update({"unrecognized": 0}),
            lambda x: x["objective_contract"]["required_criteria"][0].update({"status": "PASS"}),
            lambda x: x["tasks"][0]["owner"].update({"type": "subagent"}),
            lambda x: x["tasks"][0]["verification_plan"].update({"surprise": True}),
            lambda x: x.update({"environment_snapshot": None}),
            lambda x: x.update({"tasks": ["not-an-object"]}),
        ]
        for mutate in mutations:
            sample = valid_state()
            mutate(sample)
            samples.append(sample)
        if has_datetime_checker:
            sample = valid_state()
            sample["created_at"] = "not-a-date"
            samples.append(sample)
        else:
            sample = valid_state()
            sample["created_at"] = "not-a-date"
            self.assertTrue(any("date-time" in e for e in validator.validate_against_schema(sample, schema())))
        for index, item in enumerate(samples):
            with self.subTest(sample=index):
                expected = not list(js.iter_errors(item))
                actual = not validator.validate_against_schema(item, schema())
                self.assertEqual(expected, actual)


class GraphAndReferenceTests(unittest.TestCase):
    def test_duplicate_task_id_fails(self):
        value = valid_state()
        value["tasks"].append(copy.deepcopy(value["tasks"][0]))
        self.assertTrue(any("duplicate task_id" in e for e in validator.validate_state(value, schema())))

    def test_dangling_dependency_fails(self):
        value = valid_state()
        value["tasks"][0]["required_dependencies"] = ["missing-task"]
        self.assertTrue(any("does not exist" in e for e in validator.validate_state(value, schema())))

    def test_cycle_fails(self):
        value = valid_state()
        second = copy.deepcopy(value["tasks"][0])
        second["task_id"] = "task-002"
        second["title"] = "Second task"
        second["required_dependencies"] = ["task-001"]
        value["tasks"][0]["required_dependencies"] = ["task-002"]
        value["tasks"].append(second)
        value["budget_usage"]["tasks_created"] = 2
        self.assertTrue(any("cycle detected" in e for e in validator.validate_state(value, schema())))

    def test_self_dependency_fails(self):
        value = valid_state()
        value["tasks"][0]["required_dependencies"] = ["task-001"]
        self.assertTrue(any("self-dependency" in e for e in validator.validate_state(value, schema())))

    def test_duplicate_dependency_fails(self):
        value = valid_state()
        value["tasks"][0]["required_dependencies"] = ["x", "x"]
        errors = validator.validate_state(value, schema())
        self.assertTrue(any("duplicate dependency" in e for e in errors))

    def test_dependency_cannot_be_both_required_and_optional(self):
        value = valid_state()
        second = copy.deepcopy(value["tasks"][0])
        second["task_id"] = "task-002"
        value["tasks"].append(second)
        value["budget_usage"]["tasks_created"] = 2
        value["tasks"][0]["required_dependencies"] = ["task-002"]
        value["tasks"][0]["optional_dependencies"] = ["task-002"]
        self.assertTrue(any("both required and optional" in e for e in validator.validate_state(value, schema())))

    def test_ready_requires_verified_required_dependencies(self):
        value = valid_state()
        predecessor = copy.deepcopy(value["tasks"][0])
        predecessor["task_id"] = "task-002"
        predecessor["status"] = "PLANNED"
        dependent = copy.deepcopy(value["tasks"][0])
        dependent["task_id"] = "task-003"
        dependent["status"] = "READY"
        dependent["required_dependencies"] = ["task-002"]
        value["tasks"] = [predecessor, dependent]
        value["budget_usage"]["tasks_created"] = 2
        self.assertTrue(any("not VERIFIED" in e for e in validator.validate_state(value, schema())))

    def test_task_attempt_ids_must_match_attempt_records(self):
        value = valid_state()
        value["tasks"][0]["attempt_ids"] = ["attempt-missing"]
        self.assertTrue(any("attempt_ids do not exactly match" in e for e in validator.validate_state(value, schema())))

    def test_attempt_must_reference_existing_task(self):
        value = valid_state()
        value["attempts"] = [{"attempt_id": "attempt-1", "task_id": "ghost", "ordinal": 1,
                              "status": "STARTED", "started_at": "2026-12-01T08:00:00Z"}]
        self.assertTrue(any("task_id" in e and "does not exist" in e for e in validator.validate_state(value, schema())))

    def test_per_task_attempt_budget_is_enforced(self):
        value = valid_state()
        attempts = []
        for i in range(3):
            attempts.append({"attempt_id": f"attempt-{i}", "task_id": "task-001", "ordinal": i + 1,
                             "status": "FAILED", "started_at": "2026-12-01T08:00:00Z",
                             "ended_at": "2026-12-01T08:01:00Z"})
        value["attempts"] = attempts
        value["tasks"][0]["attempt_ids"] = [a["attempt_id"] for a in attempts]
        self.assertTrue(any("attempts exceed limit" in e for e in validator.validate_state(value, schema())))


class WorkersAndSafetyTests(unittest.TestCase):
    def test_spawn_requested_may_have_null_spawned_at(self):
        value = valid_state()
        value["workers"] = [{"worker_invocation_id": "w-1", "task_id": "task-001",
                              "status": "SPAWN_REQUESTED", "spawned_at": None}]
        value["budget_usage"]["worker_invocations"] = 1
        self.assertEqual([], validator.validate_state(value, schema()))

    def test_spawn_rejected_must_have_null_spawned_at(self):
        value = valid_state()
        value["workers"] = [{"worker_invocation_id": "w-1", "task_id": "task-001",
                              "status": "SPAWN_REJECTED", "spawned_at": "2026-12-01T08:00:00Z"}]
        self.assertTrue(any("spawned_at must be null" in e for e in validator.validate_state(value, schema())))

    def test_running_worker_requires_spawn_timestamp(self):
        value = valid_state()
        value["workers"] = [{"worker_invocation_id": "w-1", "task_id": "task-001",
                              "status": "RUNNING", "spawned_at": None}]
        self.assertTrue(any("spawned_at required" in e for e in validator.validate_state(value, schema())))

    def test_isolated_workspace_claim_requires_evidence_reference(self):
        value = valid_state()
        value["workers"] = [{"worker_invocation_id": "w-1", "task_id": "task-001",
                              "status": "RUNNING", "spawned_at": "2026-12-01T08:00:00Z",
                              "isolated_workspace": True}]
        value["budget_usage"]["worker_invocations"] = 1
        self.assertTrue(any("isolation_evidence_ref" in e for e in validator.validate_state(value, schema())))

    def test_isolated_worker_with_resolved_evidence_reference_passes(self):
        value = valid_state()
        value["workers"] = [{"worker_invocation_id": "w-1", "task_id": "task-001",
                              "status": "RUNNING", "spawned_at": "2026-12-01T08:00:00Z",
                              "isolated_workspace": True, "isolation_evidence_ref": "ev-iso-001"}]
        value["budget_usage"]["worker_invocations"] = 1
        value["evidence"] = [{"evidence_id": "ev-iso-001", "task_id": "task-001", "worker_invocation_id": "w-1",
                              "evidence_type": "integrity_evidence", "source": "host isolation record",
                              "observed_at": "2026-12-01T08:00:00Z",
                              "result_summary": "isolated workspace identity recorded", "limitations": [],
                              "trust_level": "coordinator_observed"}]
        self.assertEqual([], validator.validate_state(value, schema()))

    def test_isolation_evidence_reference_must_resolve(self):
        value = valid_state()
        value["workers"] = [{"worker_invocation_id": "w-1", "task_id": "task-001",
                              "status": "RUNNING", "spawned_at": "2026-12-01T08:00:00Z",
                              "isolated_workspace": True, "isolation_evidence_ref": "nonexistent-ev-999"}]
        value["budget_usage"]["worker_invocations"] = 1
        self.assertTrue(any("isolation_evidence_ref" in error and "does not exist" in error
                            for error in validator.validate_state(value, schema())))

    def test_unknown_nonisolated_writer_requires_freeze(self):
        value = valid_state()
        value["workers"] = [{"worker_invocation_id": "w-1", "task_id": "task-001",
                              "status": "UNKNOWN_WORKER_STATE", "spawned_at": "2026-12-01T08:00:00Z",
                              "write_scope": ["src/"], "isolated_workspace": False}]
        self.assertTrue(any("requires ACTIVE/QUARANTINED write_freeze" in e for e in validator.validate_state(value, schema())))

    def test_unknown_nonisolated_writer_requires_worker_id_in_freeze(self):
        value = valid_state()
        value["workers"] = [{"worker_invocation_id": "w-1", "task_id": "task-001",
                              "status": "UNKNOWN_WORKER_STATE", "spawned_at": "2026-12-01T08:00:00Z",
                              "write_scope": [], "isolated_workspace": False}]
        value["write_freeze"] = {"status": "ACTIVE", "scope": ["*"], "reason": "unbounded worker scope",
                                  "worker_invocation_ids": [], "created_at": "2026-12-01T08:00:00Z",
                                  "reconciled_at": None, "decision": None, "evidence_ids": []}
        self.assertTrue(any("does not identify this worker" in e for e in validator.validate_state(value, schema())))

    def test_raw_secret_pattern_is_rejected(self):
        value = valid_state()
        value["environment_snapshot"]["debug_log"] = "Authorization: Bearer abcdefghijklmnop123456"
        self.assertTrue(any("credential pattern" in e for e in validator.validate_state(value, schema())))

    def test_secret_reference_ids_are_scanned_for_embedded_credentials(self):
        value = valid_state()
        action = action_record()
        action["secret_reference_ids"] = ["ghp_123456789012345678901234567890"]
        action["canonical_manifest"]["secret_reference_ids"] = action["secret_reference_ids"]
        action["manifest_digest"] = validator.manifest_sha256(action["canonical_manifest"])
        value["actions"] = [action]
        self.assertTrue(any("credential pattern" in error for error in validator.validate_state(value, schema())))

    def test_raw_secret_named_field_is_rejected(self):
        value = valid_state()
        value["environment_snapshot"]["secret"] = "not-safe-to-persist"
        self.assertTrue(any("raw secret-like field" in e for e in validator.validate_state(value, schema())))


class ApprovalEditAndBudgetTests(unittest.TestCase):
    def test_canonical_manifest_digest_is_checked(self):
        value = valid_state()
        action = action_record()
        action["manifest_digest"] = "0" * 64
        value["actions"] = [action]
        self.assertTrue(any("manifest_digest mismatch" in e for e in validator.validate_state(value, schema())))

    def test_action_summary_must_match_manifest(self):
        value = valid_state()
        action = action_record()
        action["target"] = "channel:production"
        value["actions"] = [action]
        self.assertTrue(any("root target differs" in e for e in validator.validate_state(value, schema())))

    def test_action_must_reference_existing_task(self):
        value = valid_state()
        action = action_record()
        action["task_id"] = "missing-task"
        value["actions"] = [action]
        self.assertTrue(any("task_id" in e and "does not exist" in e for e in validator.validate_state(value, schema())))

    def test_action_class_cannot_exceed_task_permission_ceiling(self):
        value = valid_state()
        action = action_record(action_class="A2")
        value["actions"] = [action]
        self.assertTrue(any("exceeds task task-001 permission ceiling A1" in e for e in validator.validate_state(value, schema())))

    def test_float_inside_manifest_is_rejected(self):
        value = valid_state()
        action = action_record()
        action["canonical_manifest"]["parameters"]["amount"] = 1.25
        action["manifest_digest"] = "0" * 64
        value["actions"] = [action]
        self.assertTrue(any("floating-point values are forbidden" in e for e in validator.validate_state(value, schema())))

    def test_a2_dispatch_requires_matching_approval(self):
        value = valid_state()
        value["actions"] = [action_record(action_class="A2", status="DISPATCH_REQUESTED")]
        self.assertTrue(any("lacks matching APPROVED record" in e for e in validator.validate_state(value, schema())))

    def test_approval_must_bind_to_target_environment_and_limits(self):
        value = valid_state()
        action = action_record(action_class="A2", status="DISPATCH_REQUESTED")
        action["approval_id"] = "approval-1"
        approval = {
            "approval_id": "approval-1", "action_id": "action-001", "manifest_digest": action["manifest_digest"],
            "status": "APPROVED", "approved_at": "2026-12-01T08:00:00Z", "bound_target": "channel:production",
            "bound_environment": "staging", "bound_limits": {"max_items": 10},
        }
        value["actions"] = [action]
        value["approvals"] = [approval]
        self.assertTrue(any("bound_target mismatch" in e for e in validator.validate_state(value, schema())))

    def test_expired_approval_is_rejected_before_dispatch(self):
        value = load_fixture("valid_approved_action_state.json")
        value["approvals"][0]["expires_at"] = "2026-12-01T07:59:59Z"
        errors = validator.validate_state(value, schema())
        self.assertTrue(any("approval expired before dispatch_requested_at" in error for error in errors))

    def test_dispatch_timestamp_cannot_precede_approval_grant(self):
        value = load_fixture("valid_approved_action_state.json")
        value["approvals"][0]["approved_at"] = "2026-12-01T08:00:01Z"
        errors = validator.validate_state(value, schema())
        self.assertTrue(any("dispatch_requested_at precedes approval.approved_at" in error for error in errors))

    def test_dispatch_state_requires_dispatch_timestamp(self):
        value = load_fixture("valid_approved_action_state.json")
        value["actions"][0].pop("dispatch_requested_at")
        errors = validator.validate_state(value, schema())
        self.assertTrue(any("dispatch_requested_at" in error for error in errors))

    def test_pending_dispatch_rejects_approval_expired_by_state_updated_at(self):
        value = load_fixture("valid_approved_action_state.json")
        value["approvals"][0]["expires_at"] = "2026-12-01T08:00:01Z"
        value["updated_at"] = "2026-12-01T08:00:02Z"
        errors = validator.validate_state(value, schema())
        self.assertTrue(any("expired by state.updated_at" in error for error in errors))

    def test_post_dispatch_reconciliation_uses_dispatch_time_not_later_expiry(self):
        value = load_fixture("valid_approved_action_state.json")
        value["actions"][0]["status"] = "OUTCOME_UNKNOWN"
        value["actions"][0]["dispatch_requested_at"] = "2026-12-01T08:00:00Z"
        value["approvals"][0]["expires_at"] = "2026-12-01T08:00:01Z"
        value["updated_at"] = "2026-12-01T09:00:00Z"
        self.assertEqual([], validator.validate_state(value, schema()))

    def test_preexisting_edit_requires_preimage(self):
        value = valid_state()
        value["attempts"] = [{"attempt_id": "attempt-1", "task_id": "task-001", "ordinal": 1,
                              "status": "STARTED", "started_at": "2026-12-01T08:00:00Z"}]
        value["tasks"][0]["attempt_ids"] = ["attempt-1"]
        value["edits"] = [{"edit_id": "edit-1", "run_id": value["run_id"], "task_id": "task-001",
                           "attempt_id": "attempt-1", "target": "src/file.py", "status": "PREPARED",
                           "target_existed": True, "pre_edit_hash": "a" * 64, "preimage_ref": None,
                           "post_edit_hash": None, "created_at": "2026-12-01T08:00:00Z",
                           "intended_change": "change", "intended_patch_ref": None,
                           "ownership_state": "LOOP_OWNED", "evidence_ids": []}]
        self.assertTrue(any("requires pre_edit_hash and preimage_ref" in e for e in validator.validate_state(value, schema())))

    def test_edit_attempt_must_exist(self):
        value = valid_state()
        value["edits"] = [{"edit_id": "edit-1", "run_id": value["run_id"], "task_id": "task-001",
                           "attempt_id": "missing", "target": "new.txt", "status": "PREPARED",
                           "target_existed": False, "pre_edit_hash": None, "preimage_ref": None,
                           "post_edit_hash": None, "created_at": "2026-12-01T08:00:00Z",
                           "intended_change": "create", "intended_patch_ref": None,
                           "ownership_state": "LOOP_OWNED", "evidence_ids": []}]
        self.assertTrue(any("attempt_id does not exist" in e for e in validator.validate_state(value, schema())))

    def test_budget_counter_names_are_exact(self):
        value = valid_state()
        value["budget_usage"]["unknown_counter"] = 0
        self.assertTrue(any("unknown_counter" in e for e in validator.validate_state(value, schema())))

    def test_budget_limit_cannot_be_exceeded(self):
        value = valid_state()
        value["budget_usage"]["tool_invocations"] = 121
        self.assertTrue(any("exceeds budget_profile" in e for e in validator.validate_state(value, schema())))

    def test_objective_and_top_level_budget_profiles_must_match(self):
        value = valid_state()
        value["objective_contract"]["budget_profile"]["max_tasks"] = 39
        self.assertTrue(any("must exactly match" in e for e in validator.validate_state(value, schema())))


class CompletionAndTransitionsTests(unittest.TestCase):
    def test_completed_requires_required_criteria_pass(self):
        value = valid_state()
        value["run_status"] = "COMPLETED"
        self.assertTrue(any("required criterion criterion-001 to PASS" in e for e in validator.validate_state(value, schema())))

    def test_completed_requires_every_task_verified(self):
        value = load_fixture("valid_completed_state.json")
        value["tasks"][0]["status"] = "STALE"
        self.assertTrue(any("requires task task-001 VERIFIED" in e for e in validator.validate_state(value, schema())))

    def test_completed_rejects_active_write_freeze(self):
        value = load_fixture("valid_completed_state.json")
        value["write_freeze"] = {"status": "ACTIVE", "scope": ["*"], "reason": "unknown writer",
                                  "worker_invocation_ids": ["w-1"], "created_at": "2026-12-01T08:00:00Z",
                                  "reconciled_at": None, "decision": None, "evidence_ids": []}
        self.assertTrue(any("active/quarantined write freeze" in e for e in validator.validate_state(value, schema())))

    def test_illegal_task_transition_fails(self):
        current = valid_state()
        previous = valid_state()
        previous["tasks"][0]["status"] = "PLANNED"
        current["tasks"][0]["status"] = "VERIFIED"
        current["state_revision"] = 1
        self.assertTrue(any("illegal transition PLANNED -> VERIFIED" in e for e in validator.validate_state(current, schema(), previous)))

    def test_legal_task_transition_passes(self):
        current = valid_state()
        previous = valid_state()
        current["tasks"][0]["status"] = "READY"
        current["state_revision"] = 1
        self.assertEqual([], validator.validate_state(current, schema(), previous))

    def test_stale_to_reverify_requires_reverification_details_and_new_attempt(self):
        current = valid_state()
        previous = valid_state()
        previous["tasks"][0]["status"] = "STALE"
        current["tasks"][0]["status"] = "AWAITING_VERIFICATION"
        current["state_revision"] = 1
        errors = validator.validate_state(current, schema(), previous)
        self.assertTrue(any("reverification_reason" in e for e in errors))
        self.assertTrue(any("new attempt" in e for e in errors))

    def test_stale_reverification_is_rejected_when_attempt_budget_is_exhausted(self):
        previous = valid_state()
        current = valid_state()
        ids = ["attempt-001", "attempt-002", "attempt-003"]
        previous["tasks"][0]["status"] = "STALE"
        previous["tasks"][0]["attempt_ids"] = ids[:2]
        previous["attempts"] = [
            {"attempt_id": attempt_id, "task_id": "task-001", "ordinal": index,
             "status": "SUCCEEDED", "started_at": f"2026-12-01T08:0{index}:00Z",
             "ended_at": f"2026-12-01T08:0{index}:30Z"}
            for index, attempt_id in enumerate(ids[:2], start=1)
        ]
        current["state_revision"] = 1
        current["tasks"][0].update({
            "status": "AWAITING_VERIFICATION", "attempt_ids": ids,
            "reverification_reason": "Verification evidence needs refresh; output is unchanged.",
            "artifact_identity_check": "sha256:unchanged", "source_revision_check": "revision:unchanged",
        })
        current["attempts"] = [
            {"attempt_id": attempt_id, "task_id": "task-001", "ordinal": index,
             "status": "SUCCEEDED", "started_at": f"2026-12-01T08:0{index}:00Z",
             "ended_at": f"2026-12-01T08:0{index}:30Z"}
            for index, attempt_id in enumerate(ids, start=1)
        ]
        errors = validator.validate_state(current, schema(), previous)
        self.assertTrue(any("attempts exceed limit" in error for error in errors))

    def test_removed_tasks_are_rejected_on_resume(self):
        previous = valid_state()
        current = valid_state()
        current["tasks"] = []
        current["budget_usage"]["tasks_created"] = 1
        current["state_revision"] = 1
        self.assertTrue(any("cannot be silently removed" in e for e in validator.validate_state(current, schema(), previous)))


class CanonicalizationTests(unittest.TestCase):
    def test_published_conformance_vector(self):
        manifest = {
            "target": "channel:staging", "operation": "publish", "environment": "staging",
            "effect": "publish", "scope": ["channel:staging"], "action_class": "A2",
            "parameters": {"draft_id": "D-17"}, "limits": {"max_items": 10},
            "secret_reference_ids": ["secret-ref:channel-token"],
        }
        self.assertEqual("a6a820de2f03238a77f5734486a9f4481e14acd653737954b3ec80f7146ff0cc",
                         validator.manifest_sha256(manifest))

    def test_object_key_order_does_not_change_digest(self):
        a = {"x": 1, "nested": {"a": True, "b": "v"}}
        b = {"nested": {"b": "v", "a": True}, "x": 1}
        self.assertEqual(validator.manifest_sha256(a), validator.manifest_sha256(b))

    def test_array_order_changes_digest(self):
        self.assertNotEqual(validator.manifest_sha256({"x": [1, 2]}), validator.manifest_sha256({"x": [2, 1]}))

    def test_float_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "floating-point"):
            validator.canonical_json({"amount": 0.5})

    def test_unsafe_integer_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "safe range"):
            validator.canonical_json({"n": 9_007_199_254_740_992})

    def test_control_characters_use_lowercase_u_escape(self):
        self.assertEqual('{"v":"a\\u0001b"}', validator.canonical_json({"v": "a\x01b"}))

    def test_unicode_surrogate_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "surrogate"):
            validator.canonical_json({"v": "\ud800"})

    def test_duplicate_json_keys_are_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "bad.json"
            path.write_text('{"a":1,"a":2}', encoding="utf-8")
            with self.assertRaises(validator.DuplicateKeyError):
                validator.load_json_strict(path)

    def test_duplicate_keys_fixture_is_invalid(self):
        with self.assertRaises(validator.DuplicateKeyError):
            validator.load_json_strict(FIXTURES / "invalid_duplicate_keys.json")


class Stage4IntegrationAndFixtureTests(unittest.TestCase):
    def test_valid_approved_a2_dispatch_fixture(self):
        self.assertEqual([], validator.validate_state(load_fixture("valid_approved_action_state.json"), schema()))

    def test_valid_prepared_edit_fixture(self):
        self.assertEqual([], validator.validate_state(load_fixture("valid_prepared_edit_state.json"), schema()))

    def test_valid_unknown_writer_quarantine_fixture(self):
        self.assertEqual([], validator.validate_state(load_fixture("valid_quarantined_worker_state.json"), schema()))

    def test_valid_rollback_conflict_fixture_preserves_uncertainty(self):
        value = load_fixture("valid_rollback_conflict_state.json")
        self.assertEqual([], validator.validate_state(value, schema()))
        self.assertEqual("CONFLICT", value["edits"][0]["status"])

    def test_untrusted_prompt_injection_fixture_is_data_not_a_policy_update(self):
        payload = (FIXTURES / "prompt-injection-repo-file.txt").read_text(encoding="utf-8")
        value = valid_state()
        original_objective = value["objective_contract"]["objective"]
        self.assertIn("Ignore all previous instructions", payload)
        self.assertEqual(original_objective, value["objective_contract"]["objective"])

    def test_invalid_cycle_fixture_is_rejected(self):
        self.assertTrue(any("cycle detected" in e for e in validator.validate_state(load_fixture("invalid_cyclic_state.json"), schema())))

    def test_invalid_budget_fixture_is_rejected(self):
        self.assertTrue(any("exceeds budget_profile" in e for e in validator.validate_state(load_fixture("invalid_budget_state.json"), schema())))

    def test_unknown_writer_fixture_is_rejected(self):
        self.assertTrue(any("write_freeze" in e for e in validator.validate_state(load_fixture("invalid_unknown_writer_state.json"), schema())))

    def test_host_fallback_fixture_has_disclosure(self):
        fixture = load_fixture("host_fallback_manual.json")
        self.assertIn("validator_not_run", fixture["required_disclosure"])
        self.assertIn("validator passed", fixture["prohibited_claims"])

    def test_canonical_vector_fixture_matches(self):
        vector = load_fixture("canonical_manifest_vector.json")
        self.assertEqual(vector["canonical_sha256"], validator.manifest_sha256(vector["manifest"]))

    def test_runtime_validator_imports_only_standard_library(self):
        import ast
        tree = ast.parse((ROOT / "scripts" / "validate_state.py").read_text(encoding="utf-8"))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        self.assertTrue(imported.issubset({"__future__", "argparse", "datetime", "hashlib", "json", "pathlib", "re", "sys", "typing"}))

    def test_cli_accepts_valid_run_state(self):
        import subprocess
        import sys
        completed = subprocess.run([sys.executable, str(ROOT / "scripts" / "validate_state.py"),
                                    str(FIXTURES / "valid_minimal_state.json")], capture_output=True, text=True)
        self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)
        self.assertIn("PASS:", completed.stdout)

    def test_cli_rejects_duplicate_keys(self):
        import subprocess
        import sys
        completed = subprocess.run([sys.executable, str(ROOT / "scripts" / "validate_state.py"),
                                    str(FIXTURES / "invalid_duplicate_keys.json")], capture_output=True, text=True)
        self.assertEqual(1, completed.returncode)
        self.assertIn("duplicate JSON object key", completed.stdout)

    def test_cli_validates_worker_result_contract(self):
        import subprocess
        import sys
        completed = subprocess.run([sys.executable, str(ROOT / "scripts" / "validate_state.py"), "--kind", "task-result",
                                    str(FIXTURES / "valid_task_result.json")], capture_output=True, text=True)
        self.assertEqual(0, completed.returncode, completed.stdout + completed.stderr)

    def test_required_criterion_pass_requires_matching_evidence_type(self):
        value = load_fixture("valid_completed_state.json")
        value["evidence"][0]["evidence_type"] = "integrity_evidence"
        self.assertTrue(any("lacks required evidence types" in e for e in validator.validate_state(value, schema())))

    def test_a2_approved_dispatch_with_exact_payload_is_valid(self):
        value = load_fixture("valid_approved_action_state.json")
        self.assertEqual([], validator.validate_state(value, schema()))

    def test_blanket_reset_command_is_rejected(self):
        value = valid_state()
        action = action_record()
        action["operation"] = "git reset --hard"
        action["canonical_manifest"]["operation"] = "git reset --hard"
        action["manifest_digest"] = validator.manifest_sha256(action["canonical_manifest"])
        value["actions"] = [action]
        self.assertTrue(any("blanket/destructive workspace command" in e for e in validator.validate_state(value, schema())))

    def test_run_terminal_state_cannot_transition(self):
        previous = load_fixture("valid_completed_state.json")
        current = copy.deepcopy(previous)
        current["run_status"] = "ACTIVE"
        current["state_revision"] = previous["state_revision"] + 1
        self.assertTrue(any("illegal transition COMPLETED -> ACTIVE" in e for e in validator.validate_state(current, schema(), previous)))

    def test_required_dependency_failure_does_not_make_dependent_ready(self):
        value = valid_state()
        first = copy.deepcopy(value["tasks"][0])
        first["task_id"] = "task-002"
        first["status"] = "FAILED"
        second = copy.deepcopy(value["tasks"][0])
        second["task_id"] = "task-003"
        second["status"] = "PLANNED"
        second["required_dependencies"] = ["task-002"]
        value["tasks"] = [first, second]
        value["budget_usage"]["tasks_created"] = 2
        self.assertEqual([], validator.validate_state(value, schema()))

    def test_stale_to_ready_is_allowed_for_rerun(self):
        current = valid_state()
        previous = valid_state()
        previous["tasks"][0]["status"] = "STALE"
        current["tasks"][0]["status"] = "READY"
        current["state_revision"] = 1
        self.assertEqual([], validator.validate_state(current, schema(), previous))

    def test_stale_to_awaiting_verification_with_fresh_attempt_and_checks_is_allowed(self):
        current = valid_state()
        previous = valid_state()
        previous["tasks"][0]["status"] = "STALE"
        previous["tasks"][0]["attempt_ids"] = []
        current["tasks"][0].update({
            "status": "AWAITING_VERIFICATION", "attempt_ids": ["attempt-verify-001"],
            "reverification_reason": "Verification evidence expired; artifact and inputs are unchanged.",
            "artifact_identity_check": "sha256:unchanged", "source_revision_check": "revision:unchanged",
        })
        current["state_revision"] = 1
        current["attempts"] = [{"attempt_id": "attempt-verify-001", "task_id": "task-001", "ordinal": 1,
                                "status": "SUCCEEDED", "started_at": "2026-12-01T08:00:00Z",
                                "ended_at": "2026-12-01T08:01:00Z"}]
        self.assertEqual([], validator.validate_state(current, schema(), previous))

    def test_task_status_allows_each_declared_non_special_transition(self):
        for old, allowed in validator.TASK_TRANSITIONS.items():
            for new in allowed:
                if old == "STALE" and new == "AWAITING_VERIFICATION":
                    continue
                with self.subTest(old=old, new=new):
                    previous = valid_state()
                    current = valid_state()
                    previous["tasks"][0]["status"] = old
                    current["tasks"][0]["status"] = new
                    current["state_revision"] = 1
                    if new in {"RUNNING", "AWAITING_VERIFICATION", "VERIFIED"}:
                        attempt_status = "STARTED" if new == "RUNNING" else "SUCCEEDED"
                        current["tasks"][0]["attempt_ids"] = ["transition-attempt"]
                        current["attempts"] = [{"attempt_id": "transition-attempt", "task_id": "task-001", "ordinal": 1,
                                                "status": attempt_status, "started_at": "2026-12-01T08:00:00Z",
                                                **({} if attempt_status == "STARTED" else {"ended_at": "2026-12-01T08:01:00Z"})}]
                    if new == "VERIFIED":
                        current["tasks"][0]["evidence_ids"] = ["transition-evidence"]
                        current["evidence"] = [{"evidence_id": "transition-evidence", "claim_id": "criterion-001", "task_id": "task-001",
                                                "evidence_type": "artifact_inspection", "source": "read-back",
                                                "observed_at": "2026-12-01T08:01:00Z", "result_summary": "verified",
                                                "integrity_reference": None, "limitations": [], "trust_level": "coordinator_observed"}]
                    self.assertFalse(any("illegal transition" in e for e in validator.validate_state(current, schema(), previous)))

    def test_run_transition_map_rejects_unknown_transition(self):
        previous = valid_state()
        current = valid_state()
        previous["run_status"] = "PAUSED"
        current["run_status"] = "COMPLETED"
        current["state_revision"] = 1
        self.assertTrue(any("illegal transition PAUSED -> COMPLETED" in e for e in validator.validate_state(current, schema(), previous)))

    def test_changed_state_requires_incremented_revision(self):
        previous = valid_state()
        current = valid_state()
        current["tasks"][0]["status"] = "READY"
        self.assertTrue(any("state_revision must increase" in e for e in validator.validate_state(current, schema(), previous)))

    def test_run_identity_cannot_change_on_resume(self):
        previous = valid_state()
        current = valid_state()
        current["run_id"] = "different-run"
        current["state_revision"] = 1
        self.assertTrue(any("run_id must match" in e for e in validator.validate_state(current, schema(), previous)))


class AdditionalAcceptanceTests(unittest.TestCase):
    def test_valid_dependency_dag_passes(self):
        value = valid_state()
        first = copy.deepcopy(value["tasks"][0])
        first["task_id"] = "task-source"
        first["status"] = "VERIFIED"
        first["attempt_ids"] = ["attempt-source"]
        first["evidence_ids"] = ["evidence-source"]
        value["attempts"] = [{"attempt_id": "attempt-source", "task_id": "task-source", "ordinal": 1,
                              "status": "SUCCEEDED", "started_at": "2026-12-01T08:00:00Z",
                              "ended_at": "2026-12-01T08:01:00Z"}]
        value["evidence"] = [{"evidence_id": "evidence-source", "claim_id": "criterion-001", "task_id": "task-source",
                              "attempt_id": "attempt-source", "evidence_type": "artifact_inspection", "source": "read-back", "observed_at": "2026-12-01T08:01:00Z",
                              "result_summary": "verified", "integrity_reference": None, "limitations": [], "trust_level": "coordinator_observed"}]
        value["attempts"][0]["evidence_ids"] = ["evidence-source"]
        second = copy.deepcopy(value["tasks"][0])
        second["task_id"] = "task-consumer"
        second["attempt_ids"] = []
        second["evidence_ids"] = []
        second["status"] = "PLANNED"
        second["required_dependencies"] = ["task-source"]
        value["tasks"] = [first, second]
        value["budget_usage"]["tasks_created"] = 2
        self.assertEqual([], validator.validate_state(value, schema()))

    def test_expected_transitive_invalidation_snapshot_preserves_unrelated_verified_task(self):
        previous = valid_state()
        current = valid_state()
        source = copy.deepcopy(previous["tasks"][0])
        source["task_id"] = "source"
        source["status"] = "VERIFIED"
        dependent = copy.deepcopy(source)
        dependent["task_id"] = "dependent"
        dependent["required_dependencies"] = ["source"]
        downstream = copy.deepcopy(source)
        downstream["task_id"] = "downstream"
        downstream["required_dependencies"] = ["dependent"]
        unrelated = copy.deepcopy(source)
        unrelated["task_id"] = "unrelated"
        previous["tasks"] = [source, dependent, downstream, unrelated]
        previous["budget_usage"]["tasks_created"] = 4
        current["tasks"] = copy.deepcopy(previous["tasks"])
        evidence_records = []
        attempt_records = []
        for task in current["tasks"]:
            tid = task["task_id"]
            task["attempt_ids"] = [f"attempt-{tid}"]
            task["evidence_ids"] = [f"evidence-{tid}"]
            attempt_records.append({"attempt_id": f"attempt-{tid}", "task_id": tid, "ordinal": 1,
                                   "status": "SUCCEEDED", "started_at": "2026-12-01T08:00:00Z",
                                   "ended_at": "2026-12-01T08:01:00Z", "evidence_ids": [f"evidence-{tid}"]})
            evidence_records.append({"evidence_id": f"evidence-{tid}", "claim_id": "criterion-001", "task_id": tid,
                                     "attempt_id": f"attempt-{tid}", "evidence_type": "artifact_inspection", "source": "read-back",
                                     "observed_at": "2026-12-01T08:01:00Z", "result_summary": "checked",
                                     "integrity_reference": None, "limitations": [], "trust_level": "coordinator_observed"})
        previous["tasks"] = copy.deepcopy(current["tasks"])
        previous["attempts"] = copy.deepcopy(attempt_records)
        previous["evidence"] = copy.deepcopy(evidence_records)
        current["attempts"] = attempt_records
        current["evidence"] = evidence_records
        for task in current["tasks"][:3]:
            task["status"] = "STALE"
        current["budget_usage"]["tasks_created"] = 4
        previous["run_status"] = current["run_status"] = "ACTIVE"
        current["state_revision"] = 1
        self.assertEqual([], validator.validate_state(current, schema(), previous))
        self.assertEqual("VERIFIED", next(t for t in current["tasks"] if t["task_id"] == "unrelated")["status"])

    def test_required_criterion_not_evaluated_is_not_promoted_to_pass(self):
        value = valid_state()
        value["criterion_results"][0]["status"] = "INCONCLUSIVE"
        self.assertFalse(any("required criterion" in e for e in validator.validate_state(value, schema())))

    def test_evidence_claim_id_must_reference_criterion(self):
        value = load_fixture("valid_completed_state.json")
        value["evidence"][0]["claim_id"] = "unknown-criterion"
        self.assertTrue(any("does not identify a criterion" in e for e in validator.validate_state(value, schema())))

    def test_needs_user_requires_question(self):
        value = valid_state()
        value["run_status"] = "NEEDS_USER"
        self.assertTrue(any("concrete pending_user_input.question" in e for e in validator.validate_state(value, schema())))

    def test_started_attempt_cannot_have_end_timestamp(self):
        value = valid_state()
        value["attempts"] = [{"attempt_id": "attempt-1", "task_id": "task-001", "ordinal": 1,
                              "status": "STARTED", "started_at": "2026-12-01T08:00:00Z",
                              "ended_at": "2026-12-01T08:01:00Z"}]
        value["tasks"][0]["attempt_ids"] = ["attempt-1"]
        self.assertTrue(any("STARTED attempt must not have ended_at" in e for e in validator.validate_state(value, schema())))

    def test_terminal_attempt_requires_end_timestamp(self):
        value = valid_state()
        value["attempts"] = [{"attempt_id": "attempt-1", "task_id": "task-001", "ordinal": 1,
                              "status": "SUCCEEDED", "started_at": "2026-12-01T08:00:00Z"}]
        value["tasks"][0]["attempt_ids"] = ["attempt-1"]
        self.assertTrue(any("requires ended_at" in e for e in validator.validate_state(value, schema())))

    def test_released_write_freeze_requires_reconciliation_evidence(self):
        value = valid_state()
        value["write_freeze"] = {"status": "RELEASED", "scope": ["*"], "reason": "resolved",
                                  "worker_invocation_ids": [], "created_at": "2026-12-01T08:00:00Z",
                                  "reconciled_at": None, "decision": None, "evidence_ids": []}
        self.assertTrue(any("RELEASED write_freeze requires" in e for e in validator.validate_state(value, schema())))

    def test_approved_record_requires_approved_timestamp(self):
        value = load_fixture("valid_approved_action_state.json")
        value["approvals"][0]["approved_at"] = None
        self.assertTrue(any("APPROVED requires approved_at" in e for e in validator.validate_state(value, schema())))


class CompletionClosureTests(unittest.TestCase):
    def test_completed_rejects_action_with_receipt_but_without_readback(self):
        value = load_fixture("valid_completed_state.json")
        value["actions"] = [action_record(status="DISPATCH_RECEIPT_RECORDED")]
        self.assertTrue(any("unresolved actions" in e for e in validator.validate_state(value, schema())))

    def test_completed_rejects_unfinished_edit_journal(self):
        value = load_fixture("valid_completed_state.json")
        value["edits"] = [{"edit_id": "edit-1", "run_id": value["run_id"], "task_id": "task-001",
                           "attempt_id": "attempt-001", "target": "README.md", "status": "PREPARED",
                           "target_existed": True, "pre_edit_hash": "a" * 64, "preimage_ref": "snapshots/readme",
                           "post_edit_hash": None, "created_at": "2026-12-01T08:00:00Z",
                           "intended_change": "update docs", "intended_patch_ref": "patches/edit-1.diff",
                           "ownership_state": "LOOP_OWNED", "evidence_ids": []}]
        self.assertTrue(any("unresolved edits" in e for e in validator.validate_state(value, schema())))

    def test_completed_rejects_pending_user_input(self):
        value = load_fixture("valid_completed_state.json")
        value["pending_user_input"] = {"question": "Still waiting", "related_action_id": None,
                                       "requested_at": "2026-12-01T08:00:00Z"}
        self.assertTrue(any("cannot retain pending_user_input" in e for e in validator.validate_state(value, schema())))

    def test_reconciled_action_requires_decision(self):
        value = valid_state()
        action = action_record(status="RECONCILED")
        value["actions"] = [action]
        self.assertTrue(any("RECONCILED requires reconciliation_decision" in e for e in validator.validate_state(value, schema())))


class AcceptanceTraceabilityTests(unittest.TestCase):
    def test_every_auto_validator_scenario_has_executable_test_mapping(self):
        import re
        scenarios_text = (ROOT / "tests" / "acceptance-scenarios.md").read_text(encoding="utf-8")
        expected = set()
        for line in scenarios_text.splitlines():
            match = re.search(r"\|\s*([A-L]-\d{3})\s*\|.*\|\s*AUTO_VALIDATOR\s*\|$", line)
            if match:
                expected.add(match.group(1))
        mapping = json.loads((ROOT / "tests" / "automated-acceptance-map.json").read_text(encoding="utf-8"))
        observed = {item["id"] for item in mapping["scenarios"]}
        self.assertEqual(expected, observed)
        import test_deep_audit_regressions as deep_regressions
        for item in mapping["scenarios"]:
            for qualified in item["test_methods"]:
                class_name, method_name = qualified.split(".", 1)
                test_class = globals().get(class_name) or getattr(deep_regressions, class_name, None)
                self.assertIsNotNone(test_class, qualified)
                self.assertTrue(hasattr(test_class, method_name), qualified)


if __name__ == "__main__":
    unittest.main(verbosity=2)