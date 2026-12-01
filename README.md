<p align="center">
  <img src="assets/loop-eye.png" alt="LOOP monochrome eye emblem" width="760">
</p>

<h1 align="center">LOOP</h1>

<p align="center">
  <strong>Complex work needs coordination. Completion needs evidence.</strong>
</p>

<p align="center">
  A portable orchestration skill for AI agents and tools.
</p>

<p align="center">
  <a href="https://github.com/lowlevelbtw/LOOP/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/lowlevelbtw/LOOP/ci.yml?branch=main&style=flat-square&label=CI" alt="CI status"></a>
  <img src="https://img.shields.io/badge/Agent%20Skills-open%20format-6c63ff?style=flat-square" alt="Agent Skills open format">
  <img src="https://img.shields.io/badge/license-Apache--2.0-blue?style=flat-square" alt="Apache 2.0 license">
  <img src="https://img.shields.io/badge/Python-3.11%E2%80%933.13-3776AB?style=flat-square" alt="Python 3.11 to 3.13 CI matrix">
  <img src="https://img.shields.io/badge/release-v0.3.1%20pre--release-orange?style=flat-square" alt="Version 0.3.1 public pre-release">
</p>

<div align="center">

> **“When you don't have money to invest, invest your time — until you have money to invest.”**
>
> — **𝐑𝐈𝐓𝐕𝐈𝐊**

</div>

---

## What is LOOP?

LOOP (**L**OCATE → **O**PERATE → **O**BSERVE → **P**ERFECT) is a portable Agent Skill for coordinating complex, multi-step work across AI agents and tools.

It gives one coordinator responsibility for the objective, task graph, permissions, persisted state, integration, and final verification. Work is broken into bounded tasks; delegation is optional and uses only capabilities the current host actually provides.

**No fictional tool calls. No unbounded agent loops. No “completed” without evidence.**

## The operating cycle

```mermaid
flowchart TD
    A[User objective] --> B[LOCATE<br/>Inspect workspace, scope, tools and permissions]
    B --> C[OPERATE<br/>Build a bounded task graph and execute safely]
    C --> D[OBSERVE<br/>Re-read persisted outputs and test claims]
    D --> E{Required criteria pass?}
    E -->|No, safe fix exists| F[PERFECT<br/>Make a narrow, reversible correction]
    F --> D
    E -->|Yes| G[Evidence-backed completion report]
    E -->|Blocked or uncertain| H[Stop honestly and report the next decision]
```

| Phase | Responsibility |
|---|---|
| **LOCATE** | Establish the objective, acceptance criteria, existing work, available capabilities, permissions and constraints. |
| **OPERATE** | Build a dependency-aware task graph, assign bounded work, and coordinate only real host-native tools or agents. |
| **OBSERVE** | Re-open persisted artifacts, inspect authoritative state, link evidence to claims and attempt to falsify results. |
| **PERFECT** | Apply minimal, guarded fixes; re-run affected checks; preserve user changes; stop when complete or unsafe to continue. |

## What makes it different?

- **One accountable coordinator.** Workers return results; they do not own global state or declare the run complete.
- **Sequential by default.** Parallel writes require proven independence and isolation. Unknown writers cause a write freeze and reconciliation.
- **Approval bound to the action.** Consequential actions require approval for the exact target, parameters, scope and intended effect.
- **Edit-specific recovery.** LOOP records pre-edit state and avoids blanket resets that could erase user work.
- **Evidence before status.** A worker's summary is a claim, not proof. Material outputs are re-read and checked against acceptance criteria.
- **Finite execution.** Task, tool, worker, retry and remediation budgets prevent endless loops.

## What LOOP is—and is not

LOOP is an instruction skill plus a Python standard-library validator for persisted run state. It is **not** a universal agent runtime, process supervisor, sandbox, distributed lock service, transaction manager, or proof that an external action occurred.

A skill cannot create host permissions, guarantee worker isolation, terminate a process, or make an external service transactional. Those capabilities must be discovered and tested in the actual environment. The validator checks persisted records and internal consistency; it does not establish external truth.

## Install

Install only the skill directory:

```bash
npx skills add lowlevelbtw/LOOP --skill loop-orchestrator
```

For manual installation, copy `loop-orchestrator/` into the host's skills directory using the instructions in [`loop-orchestrator/host-adapter-matrix.md`](loop-orchestrator/host-adapter-matrix.md). The skill entry point is [`loop-orchestrator/SKILL.md`](loop-orchestrator/SKILL.md).

## Use

Ask your agent to use `loop-orchestrator` for a multi-step objective that needs planning, controlled execution, verification and a clear completion gate. The host determines the exact skill discovery and invocation syntax; see the host matrix rather than assuming every client behaves identically.

To validate persisted state from the installed skill directory:

```bash
python scripts/validate_state.py path/to/state.json
python scripts/validate_state.py path/to/current-state.json --previous-state path/to/previous-state.json
python scripts/validate_state.py --kind task-result path/to/task-result.json
```

The validator uses only the Python standard library. For development and schema-parity checks, see [`loop-orchestrator/CONTRIBUTING.md`](loop-orchestrator/CONTRIBUTING.md).

## Tests and evidence

The acceptance catalogue contains **127 scenarios**, including `AUTO_VALIDATOR`, `BOTH` and `MANUAL_HOST` cases. Automated tests cover the validator and regression scenarios; manual/host cases are not counted as passing merely because unit tests pass.

GitHub Actions runs the test suite on Python **3.11, 3.12 and 3.13**. The host-specific compatibility matrix remains explicit about what has and has not been tested.

## Compatibility status

The public v0.3.1 pre-release has passed the independent implementation-candidate audit and repository CI. **Live host compatibility remains NOT RUN** for Claude Code, Codex CLI and Antigravity CLI; Gemini CLI is treated as a legacy/enterprise profile where applicable. Do not interpret documentation or CI success as host certification.

See [`loop-orchestrator/host-adapter-matrix.md`](loop-orchestrator/host-adapter-matrix.md) and [`loop-orchestrator/docs/CANDIDATE_STATUS.md`](loop-orchestrator/docs/CANDIDATE_STATUS.md).

## Repository layout

```text
LOOP/
├── assets/                  project artwork
├── loop-orchestrator/       install this directory as the skill
│   ├── SKILL.md
│   ├── references/
│   ├── schemas/
│   ├── scripts/
│   ├── tests/
│   └── docs/
├── .github/workflows/       CI automation
├── LICENSE
├── NOTICE
└── README.md
```

The repository root stays presentation-focused; implementation, tests and maintainer material live inside the installable skill directory.

## Contribute

Focused bug reports and pull requests are welcome. Include reproduction steps, exact host/version details, tests actually run and the evidence supporting the claim. Read [`loop-orchestrator/CONTRIBUTING.md`](loop-orchestrator/CONTRIBUTING.md) first. Never include secrets or private workspace data in public issues.

## License

Apache License 2.0. See [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE). Copyright © 2026 Ritvik Raj.

<p align="center"><strong>𝐑𝐈𝐓𝐕𝐈𝐊</strong></p>