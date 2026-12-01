# LOOP Orchestrator — Skill Package

This directory is the installable `loop-orchestrator` Agent Skill. Its entry point is [`SKILL.md`](SKILL.md).

LOOP coordinates complex work through LOCATE → OPERATE → OBSERVE → PERFECT. It uses one coordinator, bounded task planning, optional host-native delegation, guarded workspace edits, persisted-state validation, evidence-based verification and finite stop rules.

## Package contents

- `SKILL.md` — portable entry point and non-negotiable invariants.
- `references/` — execution model, state recovery, evidence, permissions and host behavior.
- `schemas/` — descriptive Draft 2020-12 state and task-result schemas.
- `scripts/validate_state.py` — standard-library-only persisted-state validator.
- `tests/` — unit tests, fixtures, acceptance catalogue and executable acceptance map.
- `docs/` — candidate status, publication checklist and approved design baselines.
- `host-adapter-matrix.md` — documented host profiles and live-test status.

## Install

From the repository root:

```bash
npx skills add lowlevelbtw/LOOP --skill loop-orchestrator
```

Or copy this directory into the target host's skills folder. Host-specific locations and limitations are documented in [`host-adapter-matrix.md`](host-adapter-matrix.md).

## Validate

Run from this directory:

```bash
python scripts/validate_state.py path/to/state.json
python scripts/validate_state.py path/to/current-state.json --previous-state path/to/previous-state.json
python scripts/validate_state.py --kind task-result path/to/task-result.json
```

The validator checks persisted record structure and consistency. It does not prove that workers executed, external effects occurred, or processes stopped.

## Test

```bash
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -p 'test_*.py' -v
python -m compileall -q scripts tests
```

The runtime validator itself uses only Python's standard library. The development dependencies are for Draft 2020-12 schema-parity tests.

## Status

Version `0.3.1` is a public pre-release. The implementation candidate passed an independent Gemini re-audit and repository CI. Host compatibility tests remain NOT RUN; see [`docs/CANDIDATE_STATUS.md`](docs/CANDIDATE_STATUS.md).

The validator is not a sandbox, process supervisor, transaction manager, or proof of external truth. Host permissions and execution capabilities remain authoritative.

## License

Apache License 2.0. See [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE).