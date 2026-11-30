# LOOP session state

Use this file only for substantial or multi-cycle reviews. Store it at `.loop/state.md`; never replace unrelated state. Reconcile it with the current workspace before resuming.

## Session

- **Session ID:**
- **Started / last reconciled:**
- **Deliverable:**
- **Authorized scope:**
- **Status:** `COMPLETED | INCOMPLETE | BLOCKED | CANCELLED`
- **Cycle:** (maximum 12)

## Coverage

| Area | Why it matters | Location | Evidence | Material? | Reviewed? | Accessible? | Excluded? |
|---|---|---|---|---|---|

## Verified strengths

| Strength ID | Location | Evidence | Preserve |
|---|---|---|---|

## Findings

| Finding ID | Severity | Status | Location | Evidence | Impact | Recommended action | Safe to fix? | Preservation note |
|---|---|---|---|---|---|---|---|---|

## Checks and fixes

Check results: `PASSED`, `FAILED`, `NOT RUN`, `INCONCLUSIVE`. Finding states and ID formats are defined in `../references/review-framework.md`.

| Check or finding ID | Result | Undo path / evidence | Fresh-read evidence | Falsification check | Regression result |
|---|---|---|---|---|---|

## Decisions and limitations

- User approvals and accepted findings:
- Actions not authorized:
- External review approval / privacy handling:
- Open questions:

## Resume reconciliation

- Current workspace re-read:
- User or concurrent changes:
- State changes and reason:
- Items not resumed:

## Machine-readable gate record

Include one `loop-gate` JSON block using the schema and exact ID/status values in `../references/review-framework.md`.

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
