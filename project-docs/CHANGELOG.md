# Changelog

## v1.2.0 — Preview release

- Tightened `SKILL.md` and moved detailed schemas, status values, and review rules to their canonical reference files.
- Standardized finding IDs (`LOOP-001`), strength IDs (`STR-001`), and machine-readable finding statuses.
- Shortened the report and session templates and aligned their fields with the review framework and validator.
- Reformatted both Python helpers and the unit tests; retained gate allowlists, path containment, symlink checks, checksums, and concurrent-edit protection.
- Rewrote the root and maintainer READMEs, reduced host invocation guidance to three host-specific lines, and clarified that Claude Code reserves `/loop`.
- Selected the MIT License for the preview release.

## Repository housekeeping

- Moved the SHA256 manifest to `project-docs/integrity/SHA256SUMS` to keep the repository root focused on project entry points.

Local test results and environment details are recorded in `project-docs/tests/test-results.txt`. Live validation on Claude Code, Gemini CLI, and Codex CLI remains `NOT RUN`.
