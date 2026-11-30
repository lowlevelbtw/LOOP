# Review framework

This file defines LOOP's reporting schema. Use the same IDs and status values in reports, saved state, and machine-readable gate records.

## IDs and status values

Assign finding IDs sequentially as `LOOP-001`, `LOOP-002`, and strength IDs as `STR-001`, `STR-002`. Keep IDs unique within a review; never reuse an ID for a different item.

Use these exact status values:

| Field | Allowed values |
|---|---|
| Overall result | `COMPLETED`, `INCOMPLETE`, `BLOCKED`, `CANCELLED` |
| Check result | `PASSED`, `FAILED`, `NOT RUN`, `INCONCLUSIVE` |
| Finding status | `OPEN`, `FIXED_UNVERIFIED`, `VERIFIED`, `ACCEPTED_BY_USER`, `NOT_APPLICABLE` |

Severity is `Critical`, `High`, `Medium`, or `Low`. Use `ACCEPTED_BY_USER` only after the user explicitly accepts the finding, and record a non-empty `user_acceptance_reason`. An agent cannot accept a finding on the user's behalf. For `NOT_APPLICABLE`, record a non-empty `not_applicable_reason` that explains why the finding does not apply.

## Evidence states

- **PASSED:** direct evidence shows the criterion is met for the stated scope.
- **FAILED:** direct evidence shows the criterion is not met.
- **NOT RUN:** the check was not performed.
- **INCONCLUSIVE:** available evidence is missing, ambiguous, or contradictory.

A documented alternative may pass only when it tests the same material requirement adequately. Record the alternative and its evidence; never relabel an unrun check as passed.

## Coverage map

For each area, record non-empty `name`, `why`, `location`, and `evidence` fields; record `material` and `excluded` as booleans; and, for material areas, record boolean `reviewed` and `accessible` fields. List excluded areas. A material area that is excluded, unreviewed, or inaccessible prevents `COMPLETED`.

## Strengths and findings

Record verified strengths separately from findings. Use `STR-###` for strengths and `LOOP-###` for findings.

Each strength requires a unique `STR-###` ID and non-empty `location`, `evidence`, and `preserve` fields. Each finding requires a unique `LOOP-###` ID and:

- Severity and status
- Non-empty location (path, section, page, cell, timestamp, or equivalent)
- Non-empty evidence and impact
- Non-empty recommended action and boolean `safe_to_fix` decision
- Non-empty preservation note for adjacent work that must not be damaged
- For `VERIFIED`: non-empty fresh-read evidence and falsification check
- For `ACCEPTED_BY_USER`: `user_accepted: true` and non-empty `user_acceptance_reason`
- For `NOT_APPLICABLE`: non-empty `not_applicable_reason`

Each check requires a non-empty name, a material boolean, and an allowed status. Any check that was run (`PASSED`, `FAILED`, or `INCONCLUSIVE`) must include non-empty evidence; `NOT RUN` must not be presented as a pass.

A material fix is `VERIFIED` only after the persisted result has been read again and a concrete attempt to disprove the fix has failed. Record what was re-read and what counterexample was tested.

## Completion gate

`COMPLETED` requires all of the following:

1. Every material scope area was reviewed and accessible; none was excluded.
2. Every material check is `PASSED` or has a documented passing alternative.
3. No Critical or High finding remains unresolved. These findings must be `VERIFIED` or `NOT_APPLICABLE`.
4. Every unresolved Medium finding is `ACCEPTED_BY_USER` with `user_accepted: true`.
5. Every finding marked `VERIFIED` has non-empty fresh-read evidence and a falsification check.
6. No material limitation contradicts the result.

Use `INCOMPLETE` when work or evidence remains. Use `BLOCKED` when permission, access, safety, or an external dependency prevents safe progress. Low findings may remain if disclosed and they do not undermine a core requirement.

## Independent review

A second reviewer is independent only if it receives the artifact, scope, and criteria before seeing LOOP's findings. Compare findings after its first pass. A second persona or a later pass by the same model is not independent. Get the user's approval before sharing confidential material or incurring review costs; redact and minimize the material first. Record the reviewer, artifact version/hash, scope, date, and limitations.

## Machine-readable gate record

A report or state file may contain exactly one fenced `loop-gate` JSON block. The `strengths` and `findings` arrays are required but may be empty. Each strength requires a `STR-###` ID and non-empty `location`, `evidence`, and `preserve` fields. Each finding requires a `LOOP-###` ID, an allowed severity and status, non-empty `location`, `evidence`, `impact`, `recommended_action`, and `preservation_note` fields, plus boolean `safe_to_fix`. A `VERIFIED` finding also requires non-empty `fresh_read_evidence` and `falsification_check`; an `ACCEPTED_BY_USER` finding requires `user_accepted: true` and a non-empty `user_acceptance_reason`; a `NOT_APPLICABLE` finding requires a non-empty `not_applicable_reason`. Each check requires a non-empty `name`, boolean `material`, and allowed status; a check that was run requires non-empty `evidence`. The validator checks structure and gate conditions; it does not verify whether supplied evidence is true.

```loop-gate
{
  "status": "INCOMPLETE",
  "scope_areas": [
    {
      "name": "Main deliverable",
      "why": "It is the primary artifact in scope.",
      "location": "deliverable.md",
      "evidence": "The artifact was inspected.",
      "material": true,
      "reviewed": false,
      "accessible": true,
      "excluded": false
    }
  ],
  "strengths": [
    {
      "id": "STR-001",
      "location": "deliverable.md: overview",
      "evidence": "The key requirement is clearly implemented.",
      "preserve": "Keep the verified interface behavior."
    }
  ],
  "checks": [
    {"name": "Core acceptance", "material": true, "status": "NOT RUN"}
  ],
  "findings": [
    {
      "id": "LOOP-001",
      "severity": "High",
      "status": "OPEN",
      "location": "deliverable.md: execution flow",
      "evidence": "The required guard is absent.",
      "impact": "A task may proceed without the intended prerequisite.",
      "recommended_action": "Add and test the missing guard.",
      "safe_to_fix": true,
      "preservation_note": "Preserve the existing input format."
    }
  ]
}
```
