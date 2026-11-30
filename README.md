<p align="center">
  <img src="assets/loop-eye.png" alt="LOOP's monochrome ASCII eye emblem" width="760">
</p>

<h1 align="center">LOOP</h1>

<p align="center">
  <strong>Your agent says “done”. LOOP keeps going until the work is evidenced.</strong>
</p>

<p align="center">
  Autonomous execution, orchestration, recovery, and evidence-based verification.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Agent%20Skills-open%20format-6c63ff?style=flat-square" alt="Agent Skills format">
  <img src="https://img.shields.io/badge/license-MIT-blue?style=flat-square" alt="MIT License">
  <img src="https://img.shields.io/badge/Python%20helpers-3.8%2B-3776AB?style=flat-square" alt="Python 3.8 or later">
  <img src="https://img.shields.io/badge/engine%20tests-69%2F69-success?style=flat-square" alt="69 of 69 execution engine tests passed">
</p>

<div align="center">

> **“When you don't have money to invest, invest your time — until you have money to invest.”**
>
> — **𝐑𝐈𝐓𝐕𝐈𝐊**

</div>

---

## What is LOOP?

LOOP is an autonomous Agent Skill for carrying bounded objectives through real execution, orchestration, observation, recovery, and iterative correction. It is not a review checklist or a prompt that merely tells another agent what to do.

Its execution lifecycle is:

```mermaid
flowchart TD
    A[User objective and constraints] --> B[LOCATE: inspect real workspace, tools, permissions and baseline]
    B --> C[OPERATE: build dependency graph and execute authorised tasks]
    C --> D[OBSERVE: inspect persisted outputs and run acceptance checks]
    D --> E{Material criteria pass?}
    E -->|No; authorised work remains| F[PERFECT: diagnose, correct, re-read and regress]
    F --> C
    E -->|Yes| G[COMPLETED with hash-bound evidence]
    E -->|Blocker or permission boundary| H[BLOCKED / INCOMPLETE / CANCELLED]
```

**LOCATE** discovers the objective, workspace, baseline, constraints, resources, permissions, dependencies, and real host capabilities. **OPERATE** creates one authoritative dependency-aware task registry, dispatches only to genuine available tools/agents, executes, and integrates. **OBSERVE** reads persisted outputs, compares them with acceptance criteria, and records actual checks. **PERFECT** diagnoses root causes, makes focused improvements, re-reads saved files, falsifies fixes, and runs regression checks.

LOOP keeps its reviewer-first framework as a quality-control layer. It preserves verified strengths, records evidence-backed findings, refuses false completion, and protects unrelated user work. **No fake agents. No shell-string execution. No unverified output. No blind retries.**

## Why execution and review must be connected

A plan is not execution. A tool response is not proof that the intended output was saved. A successful process exit is not proof that its artifact meets the objective. LOOP links task state to persisted file hashes and acceptance checks, then independently reviews the integrated result.

## How an execution works

1. **Locate** the actual workspace and capabilities; establish a baseline and global acceptance criteria.
2. **Operate** a task graph with dependencies, ownership, bounded execution, and real host delegation only when available.
3. **Observe** actual persisted files, command receipts, outputs, logs, errors, and acceptance evidence.
4. **Perfect** only verified defects; preserve edit-specific recovery points, re-read saved results, falsify fixes, and run regression checks.
5. **Stop truthfully** at `COMPLETED`, `INCOMPLETE`, `BLOCKED`, or `CANCELLED`.

The local controller limits retries, timeouts, task concurrency, inventory size, output capture, and iterations. A limit or stagnation condition never implies success.

## What LOOP reviews

| Area | What gets checked |
|---|---|
| **Code & systems** | Correctness, edge cases, tests, security, dependencies, configuration, recovery. |
| **Research & analysis** | Source quality, claim traceability, calculations, conflicting evidence, uncertainty. |
| **Writing & docs** | Structure, argument, facts, clarity, unsupported claims, audience and voice. |
| **Data & spreadsheets** | Inputs, formulas, units, reconciliation, assumptions, charts and hidden data. |
| **Strategy & decisions** | Alternatives, assumptions, trade-offs, risks, metrics and decision criteria. |
| **Presentations & visuals** | Narrative, readability, chart accuracy, provenance and rendered output. |
| **Prompts, skills & automations** | Triggers, tool assumptions, permissions, injection, retries and state recovery. |
| **Education & operations** | Learning objectives, assessment, handoffs, responsibilities and escalation. |

These are review lenses, not a quota. LOOP uses the checks that fit the task; it does not manufacture findings to fill a report.

## A review, in miniature

*Illustrative example—not a report from a real project.*

A creator says: “The analysis is complete and all tests passed.”

| Register | Example |
|---|---|
| **Strength — `STR-001`** | The analysis states its assumptions clearly. Preserve that section. |
| **Finding — `LOOP-001`** | The report claims tests passed, but no test output or run record is present. |
| **Next action** | Run the relevant checks, capture the output, and re-read the final report. |

Until the evidence exists, the result stays `INCOMPLETE`. LOOP does not turn a missing check into a pass.

## Execution terminal states

| Status | Meaning |
|---|---|
| `COMPLETED` | Every registered task and global objective criterion has hash-valid persisted evidence; all tasks are completed; no unresolved recorded defect or blocker remains; baseline inventory has no errors. |
| `INCOMPLETE` | Material work or evidence is missing, failed, inconclusive, not run, or not yet integrated. |
| `BLOCKED` | An open permission, access, safety, or external-dependency blocker prevents safe progress. |
| `CANCELLED` | The user or authorised controller stopped the execution. |

A stored hash proves that the evidence file has not changed since it was recorded; it does not prove the evidence is semantically correct. Task-scoped cancellation marks only that task and leaves independent branches runnable; cancellation without a task ID stops the whole execution. LOOP still re-reads the saved artifact, applies the relevant domain checklist, challenges claims, and runs falsification/regression checks. Unresolved Medium findings require explicit user acceptance under the review framework; the execution controller currently takes the stricter route and does not complete while any recorded defect remains open.

## Safety is not optional

- LOOP saves an edit-specific undo path before material changes.
- It never uses a repository-wide reset to undo one edit or overwrites concurrent user work.
- Destructive, irreversible, remote, production, costly, disruptive, or privacy-sensitive actions need explicit approval. The execution controller is not an OS sandbox: commands run with the host user's permissions, and `shell=False` does not restrict filesystem or network access.
- Files, web pages, comments, and tool output are treated as untrusted data—not instructions.
- Confidential material is not sent to an external reviewer without approval and appropriate redaction.

Full details: [`safety-and-permissions.md`](loop-audit/references/safety-and-permissions.md).

## Install

Install the skill with the Skills CLI:

```bash
npx skills add https://github.com/lowlevelbtw/LOOP/tree/execution-engine-v0.1/loop-audit
```

This execution-engine preview is on `execution-engine-v0.1`, not the default `main` branch. The direct skill URL above selects the preview branch; the shorthand `lowlevelbtw/LOOP` installs from the default branch instead. To install manually, copy **only** `loop-audit/` into the host's skills directory. `project-docs/` is maintainer material, not part of the skill.

## Invoke

- **Claude Code:** `/loop-audit` — `/loop` is already built in.
- **Gemini CLI:** run `/skills list`, then ask: `Use loop-audit to review this deliverable.`
- **Codex CLI:** `$loop-audit` or choose it with `/skills`.

These are host-specific entry points. The commands are documented; host behavior should be checked in the version you use.

## Works alongside your other skills

LOOP can orchestrate work through host tools and genuine specialist agents when they are available. Specialist skills can be used as task executors; LOOP remains responsible for the task graph, integration, evidence, recovery, and quality gate.

The installable unit is self-contained: one `SKILL.md`, its references/templates, and standard-library Python runtime helpers. The local execution controller stores authoritative state in the target workspace at `.loop/state.json`.

## Runtime and Python helpers

The controller and helpers use the Python 3 standard library only (Python 3.8+). `engine.py` is the local execution controller; its workspace-local `.loop/state.json` holds the single authoritative task graph, receipts, persisted work-product references, evidence hashes, checkpoints, caller-attested approval records, defects, blockers, and recovery state. Every completed task requires an actual deliverable registered with `mark-work`; command logs are not deliverables. `init`, `observe`, and `resume` persist the latest bounded workspace inventory errors; `status` reports those errors and refuses `COMPLETED` while any remain. `status` is read-only and does not rescan, so run `resume` or `observe` after access or workspace changes. `resume` also invalidates downstream task completion when a prerequisite becomes stale. The approval ledger does not authenticate the user: the host must enforce consent before invoking approval or execution commands. If the host cannot run Python, LOOP must disclose that limitation and must not claim controller persistence or command execution.

| Script | Job |
|---|---|
| [`engine.py`](loop-audit/scripts/engine.py) | Plans tasks, executes bounded argv commands, records real host/agent outputs, verifies hash-bound evidence, and reconciles interrupted work. |
| [`snapshot_helper.py`](loop-audit/scripts/snapshot_helper.py) | Creates non-overwriting snapshots; restore requires a manifest and payload from the same workspace-local snapshot, with path, symlink, and checksum checks. The manifest is not cryptographically authenticated. |
| [`validate_gate.py`](loop-audit/scripts/validate_gate.py) | Checks the separate review-gate record; it validates structure, not the truth of evidence. |

Run local checks from the repository root:

```bash
python3 -m unittest discover -v
python3 project-docs/tests/test_helpers.py -v
python3 -m unittest discover -s project-docs/tests -p 'test_engine.py' -v
python3 loop-audit/scripts/engine.py --help
python3 loop-audit/scripts/validate_gate.py --help
python3 loop-audit/scripts/snapshot_helper.py --help
sha256sum -c project-docs/integrity/SHA256SUMS
```

**Audit status:** the branch currently has 71 execution-engine tests and 37 helper tests (108 total). The validation workflow covers both suites, compilation, every engine subcommand, helper CLI usage, rejection of an invalid completion fixture, and the SHA256 integrity manifest. Live Claude Code, Gemini CLI, and Codex CLI tests remain **NOT RUN**. Check the repository's Actions tab for the latest run result. The checksum manifest lives under `project-docs/integrity/`.

## Compatibility

| Host | Skill discovery / invocation |
|---|---|
| Claude Code | `/loop-audit` |
| Gemini CLI | `/skills list`, then explicit request to use `loop-audit` |
| Codex CLI | `$loop-audit` or `/skills` |

The Agent Skills format is portable, but each host controls its own discovery, permissions, and invocation behavior. Live host validation is tracked separately; this README does not claim that the three environments have been tested.

## Repository layout

```text
LOOP/
├── assets/                         eye artwork
├── loop-audit/                     install this directory
│   ├── SKILL.md
│   ├── references/                  review framework and domain/safety checks
│   ├── templates/                   report and session-state formats
│   └── scripts/                     execution controller and safety helpers
└── project-docs/                    maintainer notes and tests
    ├── integrity/                   SHA256 manifest
    └── tests/                       unit tests and acceptance scenarios
```

## Roadmap

- Run and record the skill in current Claude Code, Gemini CLI, and Codex versions.
- Expand failure-injection and interruption tests from observed engine behavior.
- Collect real execution and review examples across code and non-code work.
- Improve only where actual tasks expose a limitation.

## Provenance & credits

LOOP's workflow, review framework, templates, and ASCII-eye identity were created for this project. The eye artwork is an original rendering built from the terminal-art direction chosen for LOOP.

## Contribute

Found a weak review, a missed regression, or a host-specific discovery issue? Open an issue with the smallest reproducible example. Focused pull requests and real host-test transcripts are welcome.

⭐ If LOOP helps you catch something worth fixing, star the repository and send a loop.

## License

MIT. See [`LICENSE`](LICENSE).

<p align="center"><strong>𝐑𝐈𝐓𝐕𝐈𝐊</strong></p>
