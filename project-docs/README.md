# LOOP — maintainer notes

LOOP (`loop-audit`) is an autonomous execution and verification skill with an evidence-based review subsystem. The installable unit is `loop-audit/`; `project-docs/` contains maintainer documentation, tests, acceptance scenarios, and integrity records.

**Status:** Preview / audit branch. The engine and helper suites must be run against the exact current revision before making a release claim. Live Claude Code, Gemini CLI, and Codex CLI validation remains **NOT RUN**.

## Install

Copy only `loop-audit/` to the relevant user skill directory:

- **Claude Code:** `~/.claude/skills/loop-audit/` — invoke `/loop-audit` (`/loop` is built in).
- **Gemini CLI:** `~/.gemini/skills/loop-audit/` — run `/skills list`, then ask Gemini to use `loop-audit`.
- **Codex CLI:** `~/.agents/skills/loop-audit/` — invoke `$loop-audit` or choose it with `/skills`.

Do not install `project-docs/` as part of the skill. Check an existing skill directory before replacing it.

## Runtime

The skill uses a standard-library Python execution controller (`engine.py`), plus two review/snapshot helpers:

- `engine.py` manages the workspace-local `.loop/state.json`, task graph, bounded local commands, receipts, persisted work products, evidence hashes, recovery, blockers, defects, and cancellation.
- `validate_gate.py` validates one fenced `loop-gate` JSON record in a report or state file.
- `snapshot_helper.py` creates non-overwriting snapshots; restore requires a manifest and payload from the same workspace-local backup snapshot and checks path, symlink, and SHA256 constraints. The manifest is not cryptographically authenticated.

Every completed task requires a persisted work-product file registered with `mark-work`; command stdout/stderr logs are not deliverables. The task and global acceptance checks also require persisted evidence files. The latest workspace inventory errors from `init`, `observe`, or `resume` are persisted; `status` reports them and refuses `COMPLETED` until a clean refresh. `status` is read-only and does not rescan the workspace.

The approval ledger is a caller-attested record, not user authentication. The host must obtain and enforce genuine user consent before invoking approval-record or execution commands. A reference string cannot prove who approved an action.

If shell or Python execution is unavailable, follow the Markdown workflow and disclose that the controller did not run. Do not claim controller persistence or CLI enforcement in text-only mode.

## Validation

From the repository root, run:

```bash
python3 -m unittest discover -v
python3 project-docs/tests/test_helpers.py -v
python3 -m unittest discover -s project-docs/tests -p 'test_engine.py' -v
python3 loop-audit/scripts/engine.py --help
python3 loop-audit/scripts/engine.py run --help
python3 loop-audit/scripts/validate_gate.py --help
python3 loop-audit/scripts/snapshot_helper.py --help
sha256sum -c project-docs/integrity/SHA256SUMS
```

Manual behavioral scenarios are in [`tests/acceptance-scenarios.md`](tests/acceptance-scenarios.md). The test transcript records the exact revision/time of each actual run; never treat historical results as validation of later edits.

## License

LOOP is released under the MIT License. See the repository-root [`LICENSE`](../LICENSE).

Copyright © 2026 Ritvik Raj.
