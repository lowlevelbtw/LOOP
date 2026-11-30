# LOOP review report

## Result

- **Status:** `COMPLETED | INCOMPLETE | BLOCKED | CANCELLED`
- **Deliverable:**
- **Version or hash:**
- **Date:**
- **Scope:**

## Coverage

| Area | Why it matters | Location | Evidence | Material? | Reviewed? | Accessible? | Excluded? |
|---|---|---|---|---|---|

## Verified strengths

| Strength ID | Location | Evidence | Preserve |
|---|---|---|---|

Use IDs such as `STR-001`. Leave this table empty when no strengths were verified.

## Findings

| Finding ID | Severity | Status | Location | Evidence | Impact | Recommended action | Safe to fix? | Preservation note |
|---|---|---|---|---|---|---|---|---|

Use IDs such as `LOOP-001`. Record `FRESH_READ_EVIDENCE` and `FALSIFICATION_CHECK` for every material fix marked `VERIFIED`.

## Checks and fixes

Check results: `PASSED`, `FAILED`, `NOT RUN`, `INCONCLUSIVE`. Finding states and ID formats are defined in `../references/review-framework.md`.

| Check or finding ID | Result | Undo path / evidence | Fresh-read evidence | Falsification check |
|---|---|---|---|---|

## Decisions and limitations

- Medium findings explicitly accepted by the user:
- Actions requiring approval and approval status:
- External reviewer and privacy handling:
- Checks not run:
- Excluded or inaccessible material areas:

## Completion rationale

State why the result meets the gate in `../references/review-framework.md`. For `INCOMPLETE` or `BLOCKED`, list the exact blocker and next safe step.

## Machine-readable gate record

Include one `loop-gate` JSON block. Use the schema and exact ID/status values in `../references/review-framework.md`.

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
  "strengths": [],
  "checks": [
    {"name": "Core acceptance", "material": true, "status": "NOT RUN"}
  ],
  "findings": []
}
```
