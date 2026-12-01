# LOOP — Independent Agent Orchestration Skill

**LOOP** (LOCATE → OPERATE → OBSERVE → PERFECT) is a portable, evidence-oriented coordination skill for complex work performed by AI agents and tools. It provides one coordinator with bounded task planning, optional host-native delegation, persisted-state validation, evidence provenance, controlled recovery, and honest completion reporting.

> **Public pre-release: `v0.3.1`.** The Orchestrator source tree is published on the public `main` branch of [`lowlevelbtw/LOOP`](https://github.com/lowlevelbtw/LOOP) at commit `2a9f51661e1672d73c92b9dbe9dc5393f40a5de6`. The matching GitHub Release/tag has not yet been created. The implementation candidate passed an independent Gemini re-audit; this pre-release is licensed under Apache-2.0. Live host compatibility remains untested and is not certified; see [`host-adapter-matrix.md`](host-adapter-matrix.md).

## What LOOP is—and is not

LOOP is an instruction skill plus a standard-library state validator. It is not a universal agent runtime, sandbox, process supervisor, transaction manager, or guarantee that external systems obey a requested action. Host capabilities, approval controls, isolation, persistence, cancellation, and external read-back must be discovered and verified in the actual environment. A prompt cannot create permissions or stop a live process.

## Repository layout

- `SKILL.md` — portable entry point and non-negotiable coordination invariants.
- `references/` — task/state model, recovery/integrity, verification/permissions/host behavior.
- `schemas/` — descriptive Draft 2020-12 schemas.
- `scripts/validate_state.py` — Python standard-library-only persisted-state validator.
- `tests/` — unit tests, fixtures, acceptance scenarios, and executable scenario map.
- `host-adapter-matrix.md` — documented host profiles and explicit live-test status.
- `docs/` — contributor, release, operational guidance, and immutable approved Stage 2/3 baselines.

## Quick start

### Use the skill

Install the repository root as the `loop-orchestrator` skill folder using the host-specific location in [`host-adapter-matrix.md`](host-adapter-matrix.md). The root `SKILL.md` is the entry point. Host discovery and activation vary; installing the files does not enable capabilities the host does not provide.

### Validate persisted state

Run from the repository root:

```bash
python scripts/validate_state.py path/to/state.json
python scripts/validate_state.py path/to/current-state.json --previous-state path/to/previous-state.json
python scripts/validate_state.py --kind task-result path/to/task-result.json
```

Exit code `0` means the record passed the validator's implemented structural and cross-record consistency checks. Exit code `1` means invalid input or at least one validation error. Without `--previous-state`, transition integrity against a previous state is not assessed; the CLI reports that limitation.

**Important:** this validator checks persisted claims and relationships. It does not prove a worker executed, an artifact is semantically correct, an external effect occurred, a process stopped, or a filesystem lock is atomic. A pass is not a security certification.

### Run tests

Runtime code uses only the Python standard library. For core tests:

```bash
python -m unittest discover -s tests -p 'test_*.py' -v
python -m compileall -q scripts tests
```

For Draft 2020-12 schema-parity tests, install development-only dependencies first:

```bash
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -p 'test_*.py' -v
```

The runtime validator does not import `jsonschema` or `rfc3339-validator`.

## Acceptance and evidence

The full scenario catalogue is [`tests/acceptance-scenarios.md`](tests/acceptance-scenarios.md). Scenarios marked `AUTO_VALIDATOR` have executable mappings in [`tests/automated-acceptance-map.json`](tests/automated-acceptance-map.json). `BOTH` and `MANUAL_HOST` scenarios still require coordinator/host execution; passing unit tests do not mark them complete.

## Security and contribution

- Report suspected vulnerabilities privately using [`SECURITY.md`](SECURITY.md).
- Read [`CONTRIBUTING.md`](CONTRIBUTING.md) before proposing changes.
- Support boundaries and issue-reporting guidance are in [`SUPPORT.md`](SUPPORT.md).

## Governance and license

The project owner retains final authority over scope, licensing, repository settings, and release. This project is licensed under the [Apache License, Version 2.0](LICENSE). SPDX identifier: `Apache-2.0`. Copyright © 2026 Ritvik Raj. The license does not grant rights to project names or trademarks.

## Release status

This is a public pre-release, not a stable release or host-compatibility certification. Claude Code, Codex, and Antigravity CLI live compatibility tests remain NOT RUN. Gemini CLI is listed only as a legacy/enterprise profile where applicable. Do not infer host support from documentation or automated validator tests. See [`docs/PUBLISH_CHECKLIST.md`](docs/PUBLISH_CHECKLIST.md).