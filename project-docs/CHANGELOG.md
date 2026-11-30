# Changelog

## Unreleased — autonomous execution engine preview

- Transformed the installable skill from reviewer-first-only guidance into a LOCATE → OPERATE → OBSERVE → PERFECT execution lifecycle while retaining the evidence-based review framework.
- Added a standard-library execution controller with a single workspace-local `.loop/state.json`, baseline inventory, dependency-checked task graph, bounded argv execution, scoped approval receipts, idempotency, hash-bound task and global acceptance evidence, recovery, cancellation, blockers, defect repair, and real-agent result recording.
- Added bounded stdout/stderr tail capture, one-task local concurrency, three-attempt limit, 900-second command timeout cap, 12 iteration cap, and fail-closed workspace state locking.
- Added an initial 34 behavioral tests including a real CLI end-to-end execution, seeded defect repair, interrupted-run reconciliation, stale evidence detection, approval enforcement, timeout handling, and blocker recovery.
- Updated the README and review-gate terminal-state vocabulary. Host-specific runtime validation remains unverified; no release or merge is made by this change.


## v1.2.1 — README and identity refresh

- Restored the full project README: review workflow, domain coverage, worked example, completion gate, safety, installation, compatibility, helper scripts, roadmap, provenance, and contributions.
- Replaced the cropped hero with a newly generated 900 × 416 monochrome ASCII-eye image.
- Applied the uploaded writing skill's layout: direct headings, short paragraphs, numbered steps, and scannable tables.
- Kept the SHA256 manifest under `project-docs/integrity/`.

## v1.2.0 — Preview release

- Tightened the skill instructions and moved detailed schemas, status values, and review rules to their reference files.
- Standardized finding IDs (`LOOP-001`), strength IDs (`STR-001`), and machine-readable finding statuses.
- Aligned the report and session templates with the review framework and validator.
- Added optional Python standard-library helpers and regression tests for the completion gate and safe snapshots.
- Selected the MIT License.

Live validation on Claude Code, Gemini CLI, and Codex CLI remains unverified.

## Audit hardening — execution-engine-v0.1

- Require each completed task to register a persisted work product; controller logs are no longer accepted as deliverables.
- Make live `status` check work-product, acceptance, blocker, and defect evidence hashes; stale proof cannot continue to appear complete.
- Invalidate completed downstream tasks during `resume` when a prerequisite loses valid completion evidence.
- Support non-destructive plan merging and pre-start task updates with graph-wide cycle validation; preserve started task definitions.
- Add an explicit diagnosed recovery route for failed or stale tasks while preserving the unchanged-argv retry rule and the manual reconciliation boundary for uncertain executions.
- Enforce stagnation and cycle-cap stop states at command execution; reject intermediate symlink traversal and malformed argv.
- Clarify that the approval ledger is caller-attested and cannot authenticate user consent; host integration must enforce the actual approval boundary.
- Add regression coverage for plan path containment, symlink traversal, persisted-state schema validation, task-scoped cancellation, completed-task reopening, stale proofs, dependency invalidation, and sticky stop states.
- Harden the snapshot helper against intermediate symlinks in both source and backup paths; validate and normalize restore SHA256 inputs.
- Add repository-root unittest discovery and a permanent GitHub Actions validation workflow for `main` and this audit branch.
- The audited suite now contains 73 engine tests and 40 helper tests (113 total). The branch workflow covers the full suite, explicit helper run, compilation, every engine subcommand, helper CLI checks, invalid-gate fixture, and SHA256 manifest verification. Native host integration remains unverified.
- Validate every state transition after mutation and enforce the open-blocker/continuation invariant before persisting state; add regression coverage for rejected malformed transitions, including sticky cancellation with an open blocker.
- Record symlink directory and file targets in the baseline without following them, so link-target changes are visible to later inventory comparisons.
- Capture filesystem walk permission errors instead of silently omitting inaccessible directories; persist the most recent inventory errors and prevent COMPLETED until a clean observe or resume refresh.
- Constrain snapshot restore manifests to .loop/backups/<snapshot>/manifest.json and require the payload to come from that same snapshot directory.
- Preserve CANCELLED as the terminal outcome when resume encounters an open blocker, and keep inventory errors visible in the status report.
- Correct the SKILL command example to extract the command fingerprint from the JSON result before using it as the approval fingerprint.
- Correct the safe-cancellation fixture to include a matching RUNNING execution receipt and reconcile its receipt when the fixture marks the task complete.
- Enforce that VERIFIED and COMPLETED tasks carry persisted hash-bound work evidence and PASSED evidence for every acceptance criterion; reject generated criterion IDs that exceed the identifier limit.

## Review-gate schema hardening

- Strengthened the machine-readable review validator: every scope area now requires rationale, location, and evidence; strengths require location/evidence/preservation; findings require location/evidence/impact/action/preservation plus boolean `safe_to_fix`; every executed check requires evidence.
- Hardened direct validator API input to reject non-object values cleanly.
- Updated the baseline test records, invalid fixture, review framework, and report templates to match the stricter schema.
- Reject duplicate keys in machine-readable gate JSON and require a recorded rationale for ACCEPTED_BY_USER and NOT_APPLICABLE finding dispositions.

## Uncertain execution reconciliation

- Added `reconcile-uncertain` with explicit `APPLIED` / `NOT_APPLIED` outcomes, requiring a persisted proof file and reviewer reason.
- A reconciled applied result proceeds through persisted work-product registration and normal acceptance checks; a not-applied result enables only the existing confirmed retry or a diagnosed reopen.
- Reconciliation proofs are hash-bound. Changed proofs return the task and execution receipt to `RUN_UNCERTAIN`; downstream tasks remain blocked.
- Resume now reports already-uncertain tasks, and state validation checks reconciliation records and execution receipts.
