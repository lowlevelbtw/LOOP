#!/usr/bin/env python3
"""Validate the machine-readable completion gate in a LOOP report or state file."""

import argparse
import json
import re
import sys
from pathlib import Path

GATE_BLOCK = re.compile(r"```loop-gate\s*\n(.*?)\n```", re.DOTALL)
FINDING_ID = re.compile(r"^LOOP-\d{3,}$")
STRENGTH_ID = re.compile(r"^STR-\d{3,}$")

REPORT_STATUSES = {"COMPLETED", "INCOMPLETE", "BLOCKED", "CANCELLED"}
CHECK_STATUSES = {"PASSED", "FAILED", "NOT RUN", "INCONCLUSIVE"}
FINDING_STATUSES = {
    "OPEN",
    "FIXED_UNVERIFIED",
    "VERIFIED",
    "ACCEPTED_BY_USER",
    "NOT_APPLICABLE",
}
SEVERITIES = {"Critical", "High", "Medium", "Low"}


def _unique_json_object(pairs):
    """Reject duplicate keys instead of silently accepting the last value."""
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def load_record(path):
    """Read exactly one fenced JSON gate record from a Markdown file."""
    raw_text = Path(path).read_text(encoding="utf-8")
    blocks = GATE_BLOCK.findall(raw_text)
    if len(blocks) != 1:
        raise ValueError(
            f"expected exactly one fenced loop-gate JSON block; found {len(blocks)}"
        )

    try:
        record = json.loads(blocks[0], object_pairs_hook=_unique_json_object)
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid JSON in loop-gate block: {exc}") from exc

    if not isinstance(record, dict):
        raise ValueError("loop-gate JSON must be an object")
    return record


def _validate_id(item, pattern, field_name, index, seen, errors):
    """Check an item ID's format and uniqueness within its register."""
    item_id = item.get("id")
    if not isinstance(item_id, str) or pattern.fullmatch(item_id) is None:
        errors.append(
            f"{field_name}[{index}].id must match {pattern.pattern}"
        )
        return
    if item_id in seen:
        errors.append(f"duplicate {field_name} ID: {item_id}")
    seen.add(item_id)


def validate(record):
    """Return every schema or completion-gate error found in a record."""
    if not isinstance(record, dict):
        return ["loop-gate JSON must be an object"]
    errors = []
    status = record.get("status")
    if not isinstance(status, str) or status not in REPORT_STATUSES:
        errors.append(
            "status must be one of: COMPLETED, INCOMPLETE, BLOCKED, CANCELLED"
        )

    areas = record.get("scope_areas")
    strengths = record.get("strengths")
    checks = record.get("checks")
    findings = record.get("findings")
    collections = {
        "scope_areas": areas,
        "strengths": strengths,
        "checks": checks,
        "findings": findings,
    }
    for name, value in collections.items():
        if not isinstance(value, list):
            errors.append(f"{name} must be an array")
    if errors:
        return errors

    if status == "COMPLETED":
        if not areas:
            errors.append("COMPLETED requires at least one scope area")
        if not checks:
            errors.append("COMPLETED requires at least one acceptance check")
        if areas and not any(isinstance(area, dict) and area.get("material") is True for area in areas):
            errors.append("COMPLETED requires at least one material scope area")
        if checks and not any(isinstance(check, dict) and check.get("material") is True for check in checks):
            errors.append("COMPLETED requires at least one material acceptance check")

    for index, area in enumerate(areas):
        if not isinstance(area, dict):
            errors.append(f"scope_areas[{index}] must be an object")
            continue
        for field_name in ("name", "why", "location", "evidence"):
            value = area.get(field_name)
            if not isinstance(value, str) or not value.strip():
                errors.append(f"scope_areas[{index}].{field_name} must be a non-empty string")

        material = area.get("material")
        excluded = area.get("excluded")
        if not isinstance(material, bool):
            errors.append(f"scope_areas[{index}].material must be a boolean")
            continue
        if not isinstance(excluded, bool):
            errors.append(f"scope_areas[{index}].excluded must be a boolean")

        if material:
            reviewed = area.get("reviewed")
            accessible = area.get("accessible")
            if not isinstance(reviewed, bool) or not isinstance(accessible, bool):
                errors.append(
                    f"material scope area {index} requires boolean reviewed "
                    "and accessible fields"
                )
            elif status == "COMPLETED" and (not reviewed or not accessible):
                errors.append(
                    f"material scope area {index} is not both reviewed and accessible"
                )
            if status == "COMPLETED" and excluded is True:
                errors.append(f"material scope area {index} is excluded")

    for index, check in enumerate(checks):
        if not isinstance(check, dict):
            errors.append(f"checks[{index}] must be an object")
            continue
        name = check.get("name")
        if not isinstance(name, str) or not name.strip():
            errors.append(f"checks[{index}].name must be a non-empty string")

        material = check.get("material")
        if not isinstance(material, bool):
            errors.append(f"checks[{index}].material must be a boolean")
            continue

        check_status = check.get("status")
        if not isinstance(check_status, str) or check_status not in CHECK_STATUSES:
            errors.append(
                f"checks[{index}].status must be one of: "
                "PASSED, FAILED, NOT RUN, INCONCLUSIVE"
            )
        elif check_status != "NOT RUN":
            evidence = check.get("evidence")
            if not isinstance(evidence, str) or not evidence.strip():
                errors.append(f"checks[{index}] requires non-empty evidence when status is {check_status!r}")
        if isinstance(check_status, str) and check_status in CHECK_STATUSES and status == "COMPLETED" and material and check_status != "PASSED":
            errors.append(
                f"material check {index} is {check_status!r}, not PASSED"
            )

    strength_ids = set()
    for index, strength in enumerate(strengths):
        if not isinstance(strength, dict):
            errors.append(f"strengths[{index}] must be an object")
            continue
        _validate_id(
            strength,
            STRENGTH_ID,
            "strengths",
            index,
            strength_ids,
            errors,
        )
        for field_name in ("location", "evidence", "preserve"):
            value = strength.get(field_name)
            if not isinstance(value, str) or not value.strip():
                errors.append(f"strengths[{index}].{field_name} must be a non-empty string")

    finding_ids = set()
    for index, finding in enumerate(findings):
        if not isinstance(finding, dict):
            errors.append(f"findings[{index}] must be an object")
            continue

        _validate_id(
            finding,
            FINDING_ID,
            "findings",
            index,
            finding_ids,
            errors,
        )

        for field_name in ("location", "evidence", "impact", "recommended_action", "preservation_note"):
            value = finding.get(field_name)
            if not isinstance(value, str) or not value.strip():
                errors.append(f"findings[{index}].{field_name} must be a non-empty string")
        if not isinstance(finding.get("safe_to_fix"), bool):
            errors.append(f"findings[{index}].safe_to_fix must be a boolean")

        severity = finding.get("severity")
        if not isinstance(severity, str) or severity not in SEVERITIES:
            errors.append(
                f"findings[{index}].severity must be one of: "
                "Critical, High, Medium, Low"
            )
            continue

        finding_status = finding.get("status")
        if (
            not isinstance(finding_status, str)
            or finding_status not in FINDING_STATUSES
        ):
            errors.append(
                f"findings[{index}].status must be one of: "
                "OPEN, FIXED_UNVERIFIED, VERIFIED, ACCEPTED_BY_USER, NOT_APPLICABLE"
            )
            continue

        if finding_status == "VERIFIED":
            for field_name in ("fresh_read_evidence", "falsification_check"):
                value = finding.get(field_name)
                if not isinstance(value, str) or not value.strip():
                    errors.append(
                        f"VERIFIED finding {finding.get('id', index)} requires "
                        f"non-empty string {field_name}"
                    )

        if (
            finding_status == "ACCEPTED_BY_USER"
            and finding.get("user_accepted") is not True
        ):
            errors.append(
                f"finding {finding.get('id', index)} uses ACCEPTED_BY_USER "
                "without user_accepted: true"
            )

        if finding_status == "ACCEPTED_BY_USER":
            acceptance_reason = finding.get("user_acceptance_reason")
            if not isinstance(acceptance_reason, str) or not acceptance_reason.strip():
                errors.append(
                    f"finding {finding.get('id', index)} requires non-empty user_acceptance_reason"
                )
        if finding_status == "NOT_APPLICABLE":
            not_applicable_reason = finding.get("not_applicable_reason")
            if not isinstance(not_applicable_reason, str) or not not_applicable_reason.strip():
                errors.append(
                    f"finding {finding.get('id', index)} requires non-empty not_applicable_reason"
                )

        if status != "COMPLETED":
            continue

        if severity in {"Critical", "High"}:
            if finding_status not in {"VERIFIED", "NOT_APPLICABLE"}:
                errors.append(
                    f"unresolved {severity} finding {finding.get('id', index)}; "
                    "only VERIFIED or NOT_APPLICABLE is allowed"
                )
        elif severity == "Medium" and finding_status not in {
            "VERIFIED",
            "NOT_APPLICABLE",
            "ACCEPTED_BY_USER",
        }:
            errors.append(
                f"unresolved Medium finding {finding.get('id', index)} "
                "lacks explicit user acceptance"
            )

    return errors


def main():
    """Run the validator and return a stable process exit code."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "file",
        help="Markdown report or state file containing one loop-gate JSON block",
    )
    parser.add_argument(
        "--format",
        choices=("json", "text"),
        default="text",
        help="output format (default: text)",
    )
    args = parser.parse_args()

    try:
        record = load_record(args.file)
        errors = validate(record)
    except (OSError, ValueError, TypeError) as exc:
        result = {"valid": False, "errors": [str(exc)]}
        if args.format == "json":
            print(json.dumps(result, indent=2))
        else:
            print(f"ERROR: {exc}", file=sys.stderr)
        return 3

    result = {
        "valid": not errors,
        "claimed_status": record.get("status"),
        "errors": errors,
    }
    if args.format == "json":
        print(json.dumps(result, indent=2))
    else:
        print("VALID" if not errors else "INVALID")
        for error in errors:
            print(f"- {error}")
    return 0 if not errors else 2


if __name__ == "__main__":
    raise SystemExit(main())
