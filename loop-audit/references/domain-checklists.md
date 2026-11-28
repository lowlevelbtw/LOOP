# Domain checklists

Choose checks that fit the deliverable and its intended use. This list guides inspection; it is not a quota for findings.

## Every deliverable

- Does it meet the brief and stated constraints?
- Are claims, assumptions, and dependencies traceable?
- Are there material omissions, contradictions, or unhandled edge cases?
- Is it usable by its intended audience?
- Are uncertainty and verification limits clear?
- What already works and must be preserved?

## Software and code

- Correctness, edge cases, error handling, security, privacy, and data integrity
- Dependencies, configuration, secrets, migrations, compatibility, and run instructions
- Test relevance, coverage, repeatability, and false positives/negatives
- Performance and maintainability in proportion to the use case

## Research and factual analysis

- Source quality, provenance, date, and relevance
- Claim-to-source traceability; primary vs. secondary evidence
- Conflicting evidence, uncertainty, sampling bias, and causal overreach
- Calculation accuracy and reproducibility

## Writing and editorial work

- Audience, purpose, argument, structure, clarity, and tone
- Factual accuracy, terminology, unsupported claims, and ambiguity
- Counterarguments, repetition, and missing context
- Authorial voice, effective passages, attribution, and quotation limits

## Data and spreadsheets

- Source data, schema, units, missing values, duplicates, and outliers
- Formula references, hidden rows/columns, filters, dates, and locale handling
- Totals, rounding, assumptions, and sensitivity
- Chart scales, labels, and misleading encodings

## Strategy and decisions

- Problem definition, objectives, constraints, and alternatives
- Evidence, assumptions, incentives, trade-offs, and opportunity cost
- Risks, dependencies, reversibility, and ownership
- Metrics, milestones, decision thresholds, and failure criteria

## Presentations and visual work

- Narrative, audience fit, hierarchy, readability, and consistency
- Chart accuracy, labels, units, sources, and presentation-size legibility
- Image provenance, rights, contrast, and accessibility
- Rendered output, not just editable source

## Prompts, skills, and automations

- Triggers, scope, exclusions, and instruction conflicts
- Tool/API assumptions, schemas, permissions, and error paths
- Prompt injection, untrusted inputs, and secret handling
- Idempotency, retries, duplicate actions, and state recovery
- Human approval for consequential actions

## Education

- Learning objectives, prerequisites, and factual correctness
- Explanation quality, examples, and likely misconceptions
- Assessment alignment, answers, and feedback
- Accessibility, age fit, and academic integrity

## Operations

- Roles, handoffs, authority, escalation, and accountability
- Preconditions, sequence, exceptions, and service levels
- Safety, privacy, compliance, and audit trail
- Cost, resources, contingency, and rollback

For execution limits, approvals, and privacy, use `safety-and-permissions.md`.
