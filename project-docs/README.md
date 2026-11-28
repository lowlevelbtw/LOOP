# LOOP — maintainer notes

LOOP (`loop-audit`) is an independent review skill for checking existing deliverables, preserving verified strengths, and making safe, evidence-backed corrections.

**Status:** Preview release — local unit tests passed (27/27); live Claude Code, Gemini CLI, and Codex CLI validation is still **NOT RUN**.

## Install

Copy only `loop-audit/` to the relevant user skill directory:

- **Claude Code:** `~/.claude/skills/loop-audit/` — invoke `/loop-audit` (`/loop` is built in).
- **Gemini CLI:** `~/.gemini/skills/loop-audit/` — run `/skills list`, then ask Gemini to use `loop-audit`.
- **Codex CLI:** `~/.agents/skills/loop-audit/` — invoke `$loop-audit` or choose it with `/skills`.

Do not install `project-docs/` as part of the skill. Check an existing skill directory before replacing it.

## Optional scripts

Both helpers use the Python 3 standard library and require Python 3.8 or later:

- `loop-audit/scripts/validate_gate.py` validates one fenced `loop-gate` JSON record in a report or state file.
- `loop-audit/scripts/snapshot_helper.py` creates non-overwriting snapshots and restores a file only when path checks and the expected current SHA256 match.

The scripts are optional. If shell or Python execution is unavailable, follow the Markdown workflow; the completion gate still applies.

## Validation

- Local unit-test transcript: [`tests/test-results.txt`](tests/test-results.txt).
- Manual behavioral scenarios: [`tests/acceptance-scenarios.md`](tests/acceptance-scenarios.md).
- From the repository root, verify project files with `sha256sum -c project-docs/integrity/SHA256SUMS`.
- Live validation on Claude Code, Gemini CLI, and Codex CLI: **NOT RUN**. No live compatibility claim is made.

## License

LOOP is released under the MIT License. See the repository-root [`LICENSE`](../LICENSE).

**Copyright © 2026 Ritvik Raj.**
