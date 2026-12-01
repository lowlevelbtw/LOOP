<p align="center">
  <img src="assets/loop-eye.png" alt="LOOP eye emblem" width="760">
</p>

<h1 align="center">LOOP</h1>

<p align="center">
  <strong>Complex work needs coordination. Completion needs evidence.</strong>
</p>

<p align="center">
  A practical orchestration skill for AI agents and tools.
</p>

<p align="center">
  <a href="https://github.com/lowlevelbtw/LOOP/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/lowlevelbtw/LOOP/ci.yml?branch=main&style=flat-square&label=CI" alt="CI status"></a>
  <img src="https://img.shields.io/badge/Agent%20Skills-open%20format-6c63ff?style=flat-square" alt="Agent Skills open format">
  <img src="https://img.shields.io/badge/license-Apache--2.0-blue?style=flat-square" alt="Apache 2.0 license">
  <img src="https://img.shields.io/badge/Python-3.11%E2%80%933.13-3776AB?style=flat-square" alt="Python 3.11 to 3.13 CI matrix">
  <img src="https://img.shields.io/badge/release-v0.3.1%20pre--release-orange?style=flat-square" alt="Version 0.3.1 public pre-release">
</p>

<div align="center">

> **“When you don't have money to invest, invest your time until you have money to invest.”**
>
> — Ritvik

</div>

---

## What is LOOP?

LOOP stands for **LOCATE, OPERATE, OBSERVE and PERFECT**. It is a skill that helps an AI agent manage work that has several steps, dependencies and things that need to be checked before the job can be called finished.

The idea is straightforward: understand the task before acting, make a workable plan, keep track of what happens, and check the actual results. One coordinator stays responsible for the overall job. It can delegate smaller tasks when the host supports that, but it remains responsible for bringing the work together and checking the outcome.

LOOP is designed to work with the tools an agent already has. It does not pretend that a host can do something it cannot.

## How it works

The diagram shows the full cycle. LOOP does not simply move forward and stop: it checks the saved result, corrects what it can safely correct, and checks again. When the result is good enough, it reports the evidence. When it cannot proceed safely, it says why.

```mermaid
flowchart TD
    A[User objective] --> B[LOCATE<br/>Inspect workspace, scope, tools and permissions]
    B --> C[OPERATE<br/>Build a bounded task graph and carry out the work]
    C --> D[OBSERVE<br/>Re-open saved outputs and check the evidence]
    D --> E{Do the results meet the requirements?}
    E -->|Not yet, safe correction available| F[PERFECT<br/>Make a focused, reversible fix]
    F --> D
    E -->|Yes| G[Report what was completed and verified]
    E -->|Blocked or uncertain| H[Explain the blocker and what is needed next]
```

| Stage | What happens |
|---|---|
| **LOCATE** | Understand the objective, inspect the workspace and check which tools and permissions are available. |
| **OPERATE** | Break the work into manageable tasks, respect dependencies and carry out the plan within the agreed scope. |
| **OBSERVE** | Open saved results, compare them with the requirements and gather evidence. |
| **PERFECT** | Correct what needs attention without disturbing unrelated work, then check the result again. |

## The principles behind it

**Keep one coordinator accountable.** Delegated workers can help with individual tasks, but they do not own the overall plan or decide that the whole job is complete.

**Do not rush into parallel work.** Tasks should run in parallel only when their dependencies and write boundaries are understood. If another worker might be changing the same workspace, LOOP takes the safer route and pauses affected writes until the situation is clear.

**Get approval for consequential actions.** Approval must cover the actual action, including its target and important parameters. A general instruction is not permission to make unrelated changes.

**Protect existing work.** Before changing a file, LOOP records the state it is about to change. It avoids broad resets or rollbacks that could erase work belonging to the user or another contributor.

**Check the result, not just the report.** A worker saying that something worked is useful information, but it is not proof. Important outputs must be opened again and checked against the task requirements.

**Know when to stop.** Runs have limits on tasks, tool calls, retries and correction cycles. If progress is blocked or the result cannot be verified, LOOP should say so instead of continuing indefinitely.

## What LOOP can and cannot do

LOOP is an instruction skill with a Python validator for checking saved run-state records. It can help an agent plan work, coordinate available tools, keep a record of decisions and check whether its saved state is internally consistent.

It is not an agent runtime, a sandbox, a process manager or a distributed locking service. It cannot grant permissions, guarantee that two agents are isolated, stop a process just by asking it to stop, or prove that an external service carried out an action. Those things depend on the host and environment.

The validator has a similarly specific job: it checks the records it is given. A successful validation does not prove that an external action happened or that an output is correct in the real world.

## Install

Install the skill with the Skills CLI:

    npx skills add lowlevelbtw/LOOP --skill loop-orchestrator

For a manual installation, copy the loop-orchestrator/ directory into the skills location used by your agent. The skill starts from [SKILL.md](loop-orchestrator/SKILL.md). Host-specific notes are in the [adapter matrix](loop-orchestrator/host-adapter-matrix.md).

The exact installation location and activation command depend on the host. Check its instructions rather than assuming every agent handles skills in the same way.

## Run the validator

From inside the installed loop-orchestrator directory, run:

    python scripts/validate_state.py path/to/state.json
    python scripts/validate_state.py path/to/current-state.json --previous-state path/to/previous-state.json
    python scripts/validate_state.py --kind task-result path/to/task-result.json

The validator uses Python's standard library. It checks the structure and consistency of saved state. When you provide a previous state, it can also check the recorded transitions. Without one, it cannot verify the history of those transitions.

For development setup and the full test commands, see [CONTRIBUTING.md](loop-orchestrator/CONTRIBUTING.md).

## Tests and compatibility

The project includes 127 acceptance scenarios. Some are covered by the automated validator tests; others need a real coordinator or host to carry them out. A scenario is not considered tested just because a related unit test passes.

GitHub Actions runs the automated checks on Python 3.11, 3.12 and 3.13.

The v0.3.1 implementation candidate passed an independent review, and the repository's automated checks are passing. Live compatibility testing with Claude Code, Codex CLI and Antigravity CLI has not yet been completed. Gemini CLI is listed only as a legacy or enterprise profile where relevant.

That distinction matters: passing the code tests does not mean every host integration has been tested. The [host adapter matrix](loop-orchestrator/host-adapter-matrix.md) records the current status.

## Repository layout

    LOOP/
    ├── assets/                  project artwork
    ├── loop-orchestrator/       installable skill and its source
    │   ├── SKILL.md
    │   ├── references/
    │   ├── schemas/
    │   ├── scripts/
    │   ├── tests/
    │   └── docs/
    ├── .github/workflows/       automated checks
    ├── LICENSE
    ├── NOTICE
    └── README.md

The repository root is kept small so the project is easy to browse. The skill, its tests and its supporting documentation live together in loop-orchestrator/.

## Contributing

Bug reports and focused pull requests are welcome. If you report a problem, include the steps needed to reproduce it, the host and version involved, the checks you actually ran and what those checks showed.

Please read [CONTRIBUTING.md](loop-orchestrator/CONTRIBUTING.md) before opening a pull request. Do not post passwords, API keys, private files or other sensitive workspace information in public issues.

## License

LOOP is licensed under the Apache License, Version 2.0. Read [LICENSE](LICENSE) and [NOTICE](NOTICE) for the full terms and attribution.

Copyright © 2026 Ritvik Raj.
