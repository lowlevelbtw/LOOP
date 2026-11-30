"""Unit tests for LOOP's optional Python helpers."""

import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VALIDATOR_PATH = ROOT / "loop-audit" / "scripts" / "validate_gate.py"
SNAPSHOT_PATH = ROOT / "loop-audit" / "scripts" / "snapshot_helper.py"
INVALID_FIXTURE = ROOT / "project-docs" / "tests" / "invalid-completed-example.md"


def load_module(module_name, path):
    """Load a script module directly so unit tests do not spawn a process."""
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load module from {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


VALIDATOR = load_module("loop_validate_gate", VALIDATOR_PATH)
SNAPSHOT = load_module("loop_snapshot_helper", SNAPSHOT_PATH)


def gate_document(record):
    """Wrap a record in the fenced block read by validate_gate.py."""
    payload = json.dumps(record, indent=2)
    return f"# Test report\n\n```loop-gate\n{payload}\n```\n"


def finding_record(item_id, severity, status, **overrides):
    """Build a fully described finding for gate-behavior tests."""
    record = {
        "id": item_id,
        "severity": severity,
        "status": status,
        "location": "loop-audit/SKILL.md: workflow section",
        "evidence": "The persisted instruction was re-read.",
        "impact": "The omission can make an execution outcome unreliable.",
        "recommended_action": "Correct the documented workflow and add a regression.",
        "safe_to_fix": True,
        "preservation_note": "Preserve existing scope and user-authored content.",
    }
    record.update(overrides)
    return record


def valid_record():
    """Return a fully described record that satisfies the COMPLETED gate."""
    return {
        "status": "COMPLETED",
        "scope_areas": [
            {
                "name": "Main area",
                "why": "It contains the primary workflow under review.",
                "location": "loop-audit/SKILL.md",
                "evidence": "The complete workflow section was read.",
                "material": True,
                "reviewed": True,
                "accessible": True,
                "excluded": False,
            }
        ],
        "strengths": [{
            "id": "STR-001",
            "location": "loop-audit/SKILL.md: safety section",
            "evidence": "The approval boundary is explicitly stated.",
            "preserve": "Keep the explicit user-consent requirement.",
        }],
        "checks": [
            {"name": "Acceptance", "material": True, "status": "PASSED",
             "evidence": "The required acceptance check passed."}
        ],
        "findings": [
            finding_record(
                "LOOP-001", "Medium", "ACCEPTED_BY_USER", user_accepted=True,
                user_acceptance_reason="The user explicitly accepts this documented residual risk."
            )
        ],
    }


class ValidatorTests(unittest.TestCase):
    """Test schema validation, gate decisions, and the command-line entry point."""

    def assert_rejected(self, record, expected_message):
        errors = VALIDATOR.validate(record)
        self.assertTrue(errors, "record unexpectedly passed validation")
        self.assertIn(expected_message, "\n".join(errors))

    def test_valid_completed_record(self):
        self.assertEqual(VALIDATOR.validate(valid_record()), [])

    def test_accept_verified_and_not_applicable_critical_findings(self):
        record = valid_record()
        record["findings"] = [
            finding_record(
                "LOOP-001", "Critical", "NOT_APPLICABLE",
                not_applicable_reason="The finding concerns a feature that is not present in this artifact."
            ),
            finding_record("LOOP-002", "High", "VERIFIED",
                           fresh_read_evidence="Re-read section 2 on disk.",
                           falsification_check="A counterexample did not reproduce."),
            finding_record("LOOP-003", "Medium", "VERIFIED",
                           fresh_read_evidence="Re-read section 3 on disk.",
                           falsification_check="The regression case passed."),
        ]
        self.assertEqual(VALIDATOR.validate(record), [])

    def test_reject_excluded_material_area(self):
        record = valid_record()
        record["scope_areas"][0]["excluded"] = True
        self.assert_rejected(record, "is excluded")

    def test_reject_material_check_not_passed(self):
        for check_status in ("FAILED", "NOT RUN", "INCONCLUSIVE"):
            with self.subTest(check_status=check_status):
                record = valid_record()
                record["checks"][0]["status"] = check_status
                self.assert_rejected(record, "not PASSED")

    def test_reject_empty_scope_or_checks(self):
        record = valid_record()
        record["scope_areas"] = []
        self.assert_rejected(record, "at least one scope area")

        record = valid_record()
        record["checks"] = []
        self.assert_rejected(record, "at least one acceptance check")

    def test_strength_register_is_required(self):
        record = valid_record()
        record.pop("strengths")
        self.assert_rejected(record, "strengths must be an array")

    def test_reject_user_acceptance_without_reason(self):
        record = valid_record()
        record["findings"][0].pop("user_acceptance_reason")
        self.assert_rejected(record, "requires non-empty user_acceptance_reason")

    def test_reject_not_applicable_without_reason(self):
        record = valid_record()
        record["findings"] = [
            finding_record("LOOP-001", "Critical", "NOT_APPLICABLE")
        ]
        self.assert_rejected(record, "requires non-empty not_applicable_reason")

    def test_reject_duplicate_json_keys(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            report = Path(temp_dir) / "report.md"
            report.write_text(
                '```loop-gate\n{"status":"INCOMPLETE","status":"COMPLETED"}\n```',
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "duplicate JSON key: status"):
                VALIDATOR.load_record(report)

    def test_reject_medium_acceptance_without_user_flag(self):
        record = valid_record()
        record["findings"][0]["user_accepted"] = False
        self.assert_rejected(record, "without user_accepted: true")

    def test_reject_open_critical_or_high_findings(self):
        for severity in ("Critical", "High"):
            record = valid_record()
            record["findings"] = [
                finding_record("LOOP-001", severity, "OPEN")
            ]
            with self.subTest(severity=severity):
                self.assert_rejected(record, f"unresolved {severity} finding")

    def test_reject_unverified_or_accepted_critical_and_high(self):
        for severity in ("Critical", "High"):
            for finding_status in ("FIXED_UNVERIFIED", "ACCEPTED_BY_USER"):
                record = valid_record()
                record["findings"] = [
                    finding_record("LOOP-001", severity, finding_status, user_accepted=True)
                ]
                with self.subTest(severity=severity, status=finding_status):
                    self.assert_rejected(record, f"unresolved {severity} finding")

    def test_reject_unaccepted_medium_finding(self):
        record = valid_record()
        record["findings"][0].update(
            status="OPEN",
            user_accepted=False,
        )
        self.assert_rejected(record, "unresolved Medium finding")

    def test_reject_verified_finding_without_evidence(self):
        record = valid_record()
        record["findings"] = [
            finding_record("LOOP-001", "Low", "VERIFIED")
        ]
        self.assert_rejected(record, "fresh_read_evidence")

    def test_verified_evidence_required_for_every_report_status(self):
        record = valid_record()
        record["status"] = "INCOMPLETE"
        record["findings"] = [
            finding_record("LOOP-001", "Low", "VERIFIED",
                           fresh_read_evidence="   ", falsification_check=True)
        ]
        errors = VALIDATOR.validate(record)
        self.assertIn("fresh_read_evidence", "\n".join(errors))
        self.assertIn("falsification_check", "\n".join(errors))

    def test_reject_missing_or_non_boolean_scope_fields(self):
        cases = (
            ("material", None, ".material must be a boolean"),
            ("excluded", "false", ".excluded must be a boolean"),
        )
        for field, value, message in cases:
            record = valid_record()
            if value is None:
                record["scope_areas"][0].pop(field)
            else:
                record["scope_areas"][0][field] = value
            with self.subTest(field=field):
                self.assert_rejected(record, message)

    def test_reject_non_boolean_material_check(self):
        record = valid_record()
        record["checks"][0]["material"] = "true"
        self.assert_rejected(record, "checks[0].material must be a boolean")

    def test_reject_unknown_finding_severity_or_status(self):
        cases = (
            ("severity", "Urgent", ".severity must be one of"),
            ("status", "DEFERRED", ".status must be one of"),
        )
        for field, value, message in cases:
            record = valid_record()
            record["findings"][0][field] = value
            with self.subTest(field=field):
                self.assert_rejected(record, message)

    def test_reject_malformed_enum_types(self):
        cases = (
            ("report status", "status", "status must be one of"),
            ("check status", "checks", "checks[0].status must be one of"),
            (
                "finding severity",
                "severity",
                "findings[0].severity must be one of",
            ),
        )
        for label, field, message in cases:
            record = valid_record()
            if field == "status":
                record[field] = []
            elif field == "checks":
                record[field][0]["status"] = []
            else:
                record["findings"][0][field] = []
            with self.subTest(field=label):
                self.assert_rejected(record, message)

    def test_reject_invalid_or_duplicate_ids(self):
        cases = (
            "missing_finding",
            "duplicate_finding",
            "invalid_strength",
            "duplicate_strength",
        )
        for case in cases:
            record = valid_record()
            if case == "missing_finding":
                record["findings"][0].pop("id")
                expected = "findings[0].id must match"
            elif case == "duplicate_finding":
                record["findings"].append(
                    finding_record("LOOP-001", "Low", "OPEN")
                )
                expected = "duplicate findings ID"
            elif case == "invalid_strength":
                record["strengths"][0]["id"] = "STRENGTH-1"
                expected = "strengths[0].id must match"
            else:
                record["strengths"].append({"id": "STR-001"})
                expected = "duplicate strengths ID"
            with self.subTest(case=case):
                self.assert_rejected(record, expected)

    def test_load_record_rejects_bad_json(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            report = Path(temp_dir) / "report.md"
            report.write_text("```loop-gate\n{bad}\n```", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "invalid JSON"):
                VALIDATOR.load_record(report)

    def test_cli_rejects_invalid_completed_fixture(self):
        result = subprocess.run(
            [sys.executable, str(VALIDATOR_PATH), str(INVALID_FIXTURE)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("unresolved High finding LOOP-001", result.stdout)


    def test_reject_missing_review_metadata(self):
        cases = (
            ("scope_areas", 0, "why", "scope_areas[0].why"),
            ("scope_areas", 0, "location", "scope_areas[0].location"),
            ("scope_areas", 0, "evidence", "scope_areas[0].evidence"),
            ("strengths", 0, "preserve", "strengths[0].preserve"),
            ("findings", 0, "impact", "findings[0].impact"),
            ("findings", 0, "recommended_action", "findings[0].recommended_action"),
            ("findings", 0, "preservation_note", "findings[0].preservation_note"),
        )
        for collection, index, field, expected in cases:
            record = valid_record()
            record[collection][index].pop(field)
            with self.subTest(collection=collection, field=field):
                self.assert_rejected(record, expected)

    def test_reject_non_boolean_safe_to_fix(self):
        record = valid_record()
        record["findings"][0]["safe_to_fix"] = "yes"
        self.assert_rejected(record, "safe_to_fix must be a boolean")

    def test_ran_checks_require_evidence_even_for_noncompleted_reports(self):
        record = valid_record()
        record["status"] = "INCOMPLETE"
        record["checks"][0]["status"] = "FAILED"
        record["checks"][0].pop("evidence")
        self.assert_rejected(record, "requires non-empty evidence")

    def test_not_run_checks_do_not_require_evidence(self):
        record = valid_record()
        record["status"] = "INCOMPLETE"
        record["checks"][0]["status"] = "NOT RUN"
        record["checks"][0].pop("evidence")
        self.assertEqual(VALIDATOR.validate(record), [])

    def test_validate_rejects_non_object_records(self):
        self.assertIn("loop-gate JSON must be an object", "\n".join(VALIDATOR.validate([])))


    def test_completed_requires_at_least_one_material_area_and_check(self):
        record = valid_record()
        record["scope_areas"][0]["material"] = False
        self.assert_rejected(record, "at least one material scope area")
        record = valid_record()
        record["checks"][0]["material"] = False
        self.assert_rejected(record, "at least one material acceptance check")


class SnapshotTests(unittest.TestCase):
    """Test snapshot integrity, containment, symlink, and rollback safeguards."""

    def create_backup(self, workspace, source="artifact.txt"):
        manifest = SNAPSHOT.backup(workspace, source)
        manifest_path = Path(manifest["backup"]).parent / "manifest.json"
        return manifest, manifest_path

    def restore(self, manifest_path, current_file):
        current_hash = hashlib.sha256(current_file.read_bytes()).hexdigest()
        return SNAPSHOT.restore(manifest_path, current_hash)

    def test_backup_and_guarded_restore(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            source = workspace / "artifact.txt"
            source.write_text("before", encoding="utf-8")
            _, manifest_path = self.create_backup(workspace)
            source.write_text("LOOP edit", encoding="utf-8")

            result = self.restore(manifest_path, source)

            self.assertEqual(result["restored"], str(source))
            self.assertEqual(source.read_text(encoding="utf-8"), "before")

    def test_backup_and_restore_source_named_manifest_json(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            source = workspace / "manifest.json"
            source.write_text("source payload", encoding="utf-8")
            manifest, manifest_path = self.create_backup(
                workspace, source="manifest.json"
            )

            self.assertEqual(Path(manifest["backup"]).name, "snapshot")
            source.write_text("edited payload", encoding="utf-8")
            self.restore(manifest_path, source)

            self.assertEqual(
                source.read_text(encoding="utf-8"), "source payload"
            )

    def test_restore_refuses_concurrent_edit(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            source = workspace / "artifact.txt"
            source.write_text("before", encoding="utf-8")
            _, manifest_path = self.create_backup(workspace)
            source.write_text("concurrent user edit", encoding="utf-8")
            wrong_hash = hashlib.sha256(b"LOOP edit").hexdigest()

            with self.assertRaisesRegex(ValueError, "possible concurrent edit"):
                SNAPSHOT.restore(manifest_path, wrong_hash)
            self.assertEqual(
                source.read_text(encoding="utf-8"), "concurrent user edit"
            )

    def test_backup_refuses_symlinked_loop_directories(self):
        for symlink_target in (".loop", ".loop/backups"):
            with self.subTest(path=symlink_target):
                with tempfile.TemporaryDirectory() as temp_dir:
                    parent = Path(temp_dir)
                    workspace = parent / "workspace"
                    workspace.mkdir()
                    (workspace / "artifact.txt").write_text(
                        "before", encoding="utf-8"
                    )
                    outside = parent / "outside"
                    outside.mkdir()

                    if symlink_target == ".loop":
                        (workspace / ".loop").symlink_to(
                            outside, target_is_directory=True
                        )
                    else:
                        (workspace / ".loop").mkdir()
                        (workspace / ".loop" / "backups").symlink_to(
                            outside, target_is_directory=True
                        )

                    with self.assertRaisesRegex(ValueError, "symlink"):
                        SNAPSHOT.backup(workspace, "artifact.txt")
                    self.assertEqual(list(outside.iterdir()), [])

    def test_restore_refuses_tampered_backup(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            source = workspace / "artifact.txt"
            source.write_text("before", encoding="utf-8")
            manifest, manifest_path = self.create_backup(workspace)
            Path(manifest["backup"]).write_text("tampered", encoding="utf-8")
            source.write_text("edited", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "backup checksum mismatch"):
                self.restore(manifest_path, source)
            self.assertEqual(source.read_text(encoding="utf-8"), "edited")

    def test_restore_refuses_dangling_temp_symlink(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            source = workspace / "artifact.txt"
            source.write_text("before", encoding="utf-8")
            _, manifest_path = self.create_backup(workspace)
            source.write_text("edited", encoding="utf-8")
            temp_path = source.with_name(source.name + ".loop-restore-tmp")
            target = workspace / "must-not-be-created.txt"

            try:
                temp_path.symlink_to(target)
            except (OSError, NotImplementedError) as exc:
                self.skipTest(f"symlinks unavailable: {exc}")

            with self.assertRaisesRegex(FileExistsError, "temporary restore path"):
                self.restore(manifest_path, source)
            self.assertTrue(temp_path.is_symlink())
            self.assertFalse(target.exists())
            self.assertEqual(source.read_text(encoding="utf-8"), "edited")

    def test_restore_requires_manifest_and_backup_from_same_snapshot(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            source = workspace / "artifact.txt"
            source.write_text("before A", encoding="utf-8")
            manifest_a, manifest_path_a = self.create_backup(workspace)
            source.write_text("before B", encoding="utf-8")
            manifest_b, manifest_path_b = self.create_backup(workspace)
            source.write_text("edited", encoding="utf-8")

            # An otherwise valid manifest copied outside .loop/backups is not trusted.
            copied_manifest = workspace / "manifest-copy.json"
            copied_manifest.write_text(manifest_path_a.read_text(encoding="utf-8"), encoding="utf-8")
            current_hash = hashlib.sha256(source.read_bytes()).hexdigest()
            with self.assertRaisesRegex(ValueError, "manifest is missing or outside"):
                SNAPSHOT.restore(copied_manifest, current_hash)

            # A manifest cannot redirect its payload to a different snapshot directory.
            data = json.loads(manifest_path_a.read_text(encoding="utf-8"))
            data["backup"] = manifest_b["backup"]
            data["backup_sha256"] = manifest_b["backup_sha256"]
            manifest_path_a.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "same snapshot directory"):
                SNAPSHOT.restore(manifest_path_a, current_hash)

            self.assertEqual(source.read_text(encoding="utf-8"), "edited")
            self.assertTrue(Path(manifest_b["backup"]).is_file())

    def test_restore_refuses_backup_outside_workspace(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            parent = Path(temp_dir)
            workspace = parent / "workspace"
            workspace.mkdir()
            source = workspace / "artifact.txt"
            source.write_text("before", encoding="utf-8")
            _, manifest_path = self.create_backup(workspace)
            external_backup = parent / "external-backup.txt"
            external_backup.write_text("external payload", encoding="utf-8")
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["backup"] = str(external_backup)
            manifest["backup_sha256"] = hashlib.sha256(
                external_backup.read_bytes()
            ).hexdigest()
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            source.write_text("edited", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "outside the recorded workspace"):
                self.restore(manifest_path, source)
            self.assertEqual(source.read_text(encoding="utf-8"), "edited")

    def test_restore_refuses_source_replaced_by_symlink(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            source = workspace / "artifact.txt"
            target = workspace / "outside.txt"
            source.write_text("before", encoding="utf-8")
            target.write_text("outside", encoding="utf-8")
            _, manifest_path = self.create_backup(workspace)
            source.unlink()

            try:
                source.symlink_to(target)
            except (OSError, NotImplementedError) as exc:
                self.skipTest(f"symlinks unavailable: {exc}")

            with self.assertRaisesRegex(ValueError, "source is a symlink"):
                self.restore(manifest_path, source)
            self.assertTrue(source.is_symlink())
            self.assertEqual(target.read_text(encoding="utf-8"), "outside")


    def test_backup_rejects_intermediate_source_symlink(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            actual_dir = workspace / "actual"
            actual_dir.mkdir()
            (actual_dir / "artifact.txt").write_text("payload", encoding="utf-8")
            alias = workspace / "alias"
            try:
                alias.symlink_to(actual_dir, target_is_directory=True)
            except (OSError, NotImplementedError) as exc:
                self.skipTest(f"symlinks unavailable: {exc}")
            with self.assertRaisesRegex(ValueError, "symlinks"):
                SNAPSHOT.backup(workspace, "alias/artifact.txt")
            self.assertFalse((workspace / ".loop").exists())

    def test_restore_rejects_intermediate_source_and_backup_symlinks(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            real_dir = workspace / "real"
            real_dir.mkdir()
            source = real_dir / "artifact.txt"
            source.write_text("before", encoding="utf-8")
            manifest, manifest_path = self.create_backup(workspace, "real/artifact.txt")
            source.write_text("edited", encoding="utf-8")
            alias = workspace / "alias"
            stamp_dir = Path(manifest["backup"]).parent
            stamp_name = stamp_dir.name
            stamp_real = stamp_dir.with_name(stamp_name + "-real")
            stamp_dir.rename(stamp_real)
            try:
                alias.symlink_to(real_dir, target_is_directory=True)
                stamp_dir.symlink_to(stamp_real, target_is_directory=True)
            except (OSError, NotImplementedError) as exc:
                self.skipTest(f"symlinks unavailable: {exc}")
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
            data["source"] = str(alias / "artifact.txt")
            manifest_path.write_text(json.dumps(data), encoding="utf-8")
            current_hash = hashlib.sha256(source.read_bytes()).hexdigest()
            with self.assertRaisesRegex(ValueError, "source is a symlink"):
                SNAPSHOT.restore(manifest_path, current_hash)
            data["source"] = str(source)
            manifest_path.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "backup is a symlink"):
                SNAPSHOT.restore(manifest_path, current_hash)
            self.assertEqual(source.read_text(encoding="utf-8"), "edited")


    def test_restore_hash_inputs_are_validated_and_case_normalized(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            workspace = Path(temp_dir)
            source = workspace / "artifact.txt"
            source.write_text("before", encoding="utf-8")
            manifest, manifest_path = self.create_backup(workspace)
            source.write_text("edited", encoding="utf-8")
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
            data["original_sha256"] = data["original_sha256"].upper()
            data["backup_sha256"] = data["backup_sha256"].upper()
            manifest_path.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "64-character hexadecimal"):
                SNAPSHOT.restore(manifest_path, "not-a-digest")
            current_hash = hashlib.sha256(source.read_bytes()).hexdigest().upper()
            SNAPSHOT.restore(manifest_path, current_hash)
            self.assertEqual(source.read_text(encoding="utf-8"), "before")


if __name__ == "__main__":
    unittest.main(verbosity=2)
