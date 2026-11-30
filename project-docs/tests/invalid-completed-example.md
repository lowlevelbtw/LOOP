# Invalid completion-gate fixture

This fixture must be rejected: the material area is excluded and unreviewed, the material check was not run, and a High finding remains open.

```loop-gate
{
  "status": "COMPLETED",
  "scope_areas": [
    {
      "name": "Excluded area",
      "why": "This is the primary interface under review.",
      "location": "loop-audit/SKILL.md",
      "evidence": "The relevant workflow section was inspected.",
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
    {
      "id": "LOOP-001",
      "severity": "High",
      "status": "OPEN",
      "location": "loop-audit/SKILL.md: execution section",
      "evidence": "A missing safety boundary was observed.",
      "impact": "An execution could occur without the required control.",
      "recommended_action": "Add an explicit pre-execution approval boundary.",
      "safe_to_fix": true,
      "preservation_note": "Keep the existing bounded command interface."
    }
  ]
}
```
