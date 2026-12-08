# LOOP Orchestrator — Skill Package

This directory is the installable `loop-orchestrator` Agent Skill. Its entry point is [`SKILL.md`](SKILL.md).

LOOP coordinates complex work through LOCATE → OPERATE → OBSERVE → PERFECT. It uses one coordinator, bounded task planning, optional host-native delegation, guarded workspace edits, persisted-state validation, evidence-based verification and finite stop rules.

## What's new in v0.4 development

The `orchestrator-v0.4-dev` branch adds an optional capability layer:

- Deterministic READY-task selection with dependency, priority, concurrency, resource-lock and write-freeze checks.
- Specialist-skill recommendations from a catalog of skills actually available in the host. Recommendations are not auto-loaded or invoked.
- Conservative Git worktree management for task isolation. Mutations are dry-run by default; dirty worktrees cannot be removed by the helper.
- Opt-in project-scoped memory with source evidence IDs, explicit approval, expiry and an explicit per-entry removal command. Memory is local plaintext under the Git common directory, not encrypted or synced.

These are helpers and protocols, not a daemon, agent launcher, or host compatibility certification. See [`references/scheduling-routing-and-memory.md`](references/scheduling-routing-and-memory.md).

### How the v0.4 layer fits together

```mermaid
flowchart TD
    U[User objective] --> C[Single LOOP coordinator]
    C --> P[Task plan and persisted run state]
    P --> S[Deterministic READY-task selector]
    I[Discovered installed-skill inventory] --> R[Transparent skill recommendations]
    S --> C
    R --> C
    C --> H{Host can actually delegate?}
    H -->|No| Q[Sequential coordinator execution]
    H -->|Yes| W[Host-native workers]
    T[Optional Git worktree helper] --> W
    W --> O[Worker results and saved artifacts]
    Q --> O
    O --> V[OBSERVE: re-open and verify evidence]
    M[Opt-in project memory] --> C
    V --> D{Required criteria pass?}
    D -->|No, safe correction| F[PERFECT: focused correction]
    F --> V
    D -->|Yes| X[Evidence-backed completion report]
    D -->|Blocked or uncertain| B[Report blocker or uncertainty]
    V --> P
```

The selector only recommends which READY tasks may be dispatched. The coordinator still invokes real host tools, records receipts and owns state changes. Skill routing only suggests skills from an inventory the host actually exposes. Worktrees provide separate Git working directories, but the host must enforce that a worker stays inside its assigned workspace. Project memory is local, opt-in and separate from run state.

## Package contents

- `SKILL.md` — portable entry point and non-negotiable invariants.
- `references/` — execution model, state recovery, evidence, permissions, scheduling, routing, worktrees and memory.
- `schemas/` — descriptive Draft 2020-12 state and task-result schemas.
- `scripts/validate_state.py` — standard-library-only persisted-state validator.
- `scripts/orchestration_planner.py` — deterministic scheduler and skill-router recommendations; no dispatch side effects.
- `scripts/worktree_manager.py` — conservative Git worktree helper; dry-run by default.
- `scripts/project_memory.py` — opt-in project memory with evidence references and expiry.
- `tests/` — unit tests, fixtures, acceptance catalogue and automated mappings.
- `docs/` — candidate status, publication checklist, v0.4 development scope and approved design baselines.
- `host-adapter-matrix.md` — documented host profiles and live-test status.

## Install

From the repository root:

```bash
npx skills add lowlevelbtw/LOOP --skill loop-orchestrator
```

Or copy this directory into the target host's skills folder. Host-specific locations and limitations are documented in [`host-adapter-matrix.md`](host-adapter-matrix.md).

## Validate and run helpers

Run from this directory:

```bash
python scripts/validate_state.py path/to/state.json
python scripts/orchestration_planner.py schedule path/to/state.json
python scripts/orchestration_planner.py route-skills path/to/task.json path/to/available-skills.json
python scripts/worktree_manager.py list
python scripts/project_memory.py search --project-id PROJECT-01 --query "relevant words"
python scripts/project_memory.py remove --project-id PROJECT-01 --memory-id mem-<entry-id> --user-approved
```

The planner does not launch workers or alter run state. Worktree mutations and memory writes require explicit flags. Read the relevant reference before using these helpers.

## Test

```bash
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -p 'test_*.py' -v
python -m compileall -q scripts tests
```

The runtime validator and new orchestration helpers use only Python's standard library. Development dependencies are for Draft 2020-12 schema-parity tests.

## Status

Version `0.4.0-dev` is under development on branch `orchestrator-v0.4-dev`. It is not a release candidate. The v0.3.1 public pre-release remains the stable public baseline until the v0.4 changes complete independent review and owner approval. Host compatibility tests remain NOT RUN.

The validator is not a sandbox, process supervisor, transaction manager, or proof of external truth. The planner does not dispatch agents. Worktree isolation must be enforced by the host. Project memory is plaintext and opt-in.

## License

Apache License 2.0. See [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE).