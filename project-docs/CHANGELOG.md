# Changelog

## Unreleased — autonomous execution engine preview

- Transformed the installable skill from reviewer-first-only guidance into a LOCATE → OPERATE → OBSERVE → PERFECT execution lifecycle while retaining the evidence-based review framework.
- Added a standard-library execution controller with a single workspace-local `.loop/state.json`, baseline inventory, dependency-checked task graph, bounded argv execution, scoped approval receipts, idempotency, hash-bound task and global acceptance evidence, recovery, cancellation, blockers, defect repair, and real-agent result recording.
- Added bounded stdout/stderr tail capture, one-task local concurrency, three-attempt limit, 900-second command timeout cap, 12 iteration cap, and fail-closed workspace state locking.
- Added 34 behavioral tests including a real CLI end-to-end execution, seeded defect repair, interrupted-run reconciliation, stale evidence detection, approval enforcement, timeout handling, and blocker recovery.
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
