# Invalid completion-gate fixture

This fixture must be rejected: the material area is excluded and unreviewed, the material check was not run, and a High finding remains open.

```loop-gate
{
  "status": "COMPLETED",
  "scope_areas": [
    {
      "name": "Excluded area",
      "material": true,
      "reviewed": false,
      "accessible": true,
      "excluded": true
    }
  ],
  "strengths": [],
  "checks": [
    {"name": "Required check", "material": true, "status": "NOT RUN"}
  ],
  "findings": [
    {"id": "LOOP-001", "severity": "High", "status": "OPEN"}
  ]
}
```
