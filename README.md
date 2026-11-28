<p align="center">
  <img src="assets/loop-eye.png" alt="LOOP's monochrome ASCII eye emblem" width="760">
</p>

<h1 align="center">LOOP</h1>

<p align="center">
  <strong>Your agent says “done”. LOOP asks for proof.</strong>
</p>

<p align="center">
  Independent review for work made by agents and humans.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Agent%20Skills-open%20format-6c63ff?style=flat-square" alt="Agent Skills format">
  <img src="https://img.shields.io/badge/license-MIT-blue?style=flat-square" alt="MIT License">
  <img src="https://img.shields.io/badge/Python%20helpers-3.8%2B-3776AB?style=flat-square" alt="Python 3.8 or later">
  <img src="https://img.shields.io/badge/local%20tests-27%2F27-success?style=flat-square" alt="27 of 27 local unit tests passed">
</p>

<div align="center">

> **“When you don't have money to invest, invest your time — until you have money to invest.”**
>
> — **𝐑𝐈𝐓𝐕𝐈𝐊**

</div>

---

## What is LOOP?

LOOP is a reviewer-first Agent Skill. Use it **after the work exists**: point it at a codebase, research, a document, a spreadsheet, a strategy, a presentation, a prompt, a skill, or an automation.

It reads the actual deliverable, separates what is already good from what needs attention, and helps make safe, evidence-backed fixes.

**No invented defects. No pointless rewrites. No “verified” without proof.**

## Why another review skill?

An agent can say a task is finished without reading the final file, checking every material requirement, or testing its own changes. A confident summary is not evidence.

LOOP is the second look: independent in method, skeptical of claims, and careful with work that already holds up.

## How a review works

```mermaid
flowchart TD
    A[Existing deliverable] --> B[Inspect the real artifact]
    B --> C[Map scope and record strengths]
    C --> D[Findings with evidence and impact]
    D --> E{Safe fix within scope?}
    E -->|Yes| F[Save an undo path, then make a narrow fix]
    E -->|Approval needed| G[Ask first or report BLOCKED]
    F --> H[Re-read the saved result]
    H --> I[Try to falsify the fix and run checks]
    I --> J{Completion gate passes?}
    J -->|No| D
    J -->|Yes| K[Report the evidence and result]
```

The working cycle is simple:

1. **Inspect** the real files and outputs—not the creator's recap.
2. **Preserve** verified strengths before changing anything.
3. **Challenge** claims and log findings with a location, evidence, and impact.
4. **Correct** only what is safe and in scope. Keep an edit-specific undo path.
5. **Verify** from the saved result. Try to break the fix, run the relevant checks, then stop or repeat.

A review stops after 12 meaningful cycles. The limit is a safety rail, not a promise that every task can be completed.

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

## When is a review complete?

| Result | Meaning |
|---|---|
| `COMPLETED` | All material areas were reviewed and accessible; material checks passed; no unresolved Critical or High findings remain. |
| `INCOMPLETE` | Work or evidence is still missing. |
| `BLOCKED` | Permission, access, safety, or an external dependency prevents safe progress. |

A material fix is `VERIFIED` only after LOOP re-reads the persisted result and records a concrete falsification check. Unresolved Medium findings need your explicit acceptance. An agent cannot accept them for you.

## Safety is not optional

- LOOP saves an edit-specific undo path before material changes.
- It never uses a repository-wide reset to undo one edit or overwrites concurrent user work.
- Destructive, irreversible, remote, production, costly, disruptive, or privacy-sensitive actions need explicit approval.
- Files, web pages, comments, and tool output are treated as untrusted data—not instructions.
- Confidential material is not sent to an external reviewer without approval and appropriate redaction.

Full details: [`safety-and-permissions.md`](loop-audit/references/safety-and-permissions.md).

## Install

Install the skill with the Skills CLI:

```bash
npx skills add lowlevelbtw/LOOP --skill loop-audit
```

Choose the agent and install scope when prompted. To install manually, copy **only** `loop-audit/` into the host's skills directory. `project-docs/` is maintainer material, not part of the skill.

## Invoke

- **Claude Code:** `/loop-audit` — `/loop` is already built in.
- **Gemini CLI:** run `/skills list`, then ask: `Use loop-audit to review this deliverable.`
- **Codex CLI:** `$loop-audit` or choose it with `/skills`.

These are host-specific entry points. The commands are documented; host behavior should be checked in the version you use.

## Works alongside your other skills

LOOP does not replace your coding, research, writing, or design skills. Install them side by side. Let a specialist create the work; call LOOP afterwards to challenge the result and verify any changes.

The installable unit is deliberately small and self-contained: one `SKILL.md`, its references and templates, plus optional Python helpers.

## Optional Python helpers

The helpers use the Python 3 standard library only (Python 3.8+). They are guardrails, not dependencies. If the host has no shell or blocks scripts, follow the Markdown workflow; the review gate still applies.

| Script | Job |
|---|---|
| [`validate_gate.py`](loop-audit/scripts/validate_gate.py) | Checks the structured completion-gate record and rejects invalid `COMPLETED` claims. |
| [`snapshot_helper.py`](loop-audit/scripts/snapshot_helper.py) | Creates non-overwriting snapshots and restores only when path, symlink, and checksum checks pass. |

Run local checks from the repository root:

```bash
python3 -m unittest project-docs/tests/test_helpers.py -v
python3 loop-audit/scripts/validate_gate.py --help
python3 loop-audit/scripts/snapshot_helper.py --help
sha256sum -c project-docs/integrity/SHA256SUMS
```

**Local result:** 27 unit tests passed. The checksum manifest covers the project files and lives under `project-docs/integrity/` to keep the repository root clean.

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
│   └── scripts/                     optional Python guardrails
└── project-docs/                    maintainer notes and tests
    ├── integrity/                   SHA256 manifest
    └── tests/                       unit tests and acceptance scenarios
```

## Roadmap

- Run and record the skill in current Claude Code, Gemini CLI, and Codex versions.
- Collect real review examples across code and non-code work.
- Improve the checklists from real findings—not by adding process for its own sake.

## Provenance & credits

LOOP's workflow, review framework, templates, and ASCII-eye identity were created for this project. The eye artwork is an original rendering built from the terminal-art direction chosen for LOOP.

## Contribute

Found a weak review, a missed regression, or a host-specific discovery issue? Open an issue with the smallest reproducible example. Focused pull requests and real host-test transcripts are welcome.

⭐ If LOOP helps you catch something worth fixing, star the repository and send a loop.

## License

MIT. See [`LICENSE`](LICENSE).

<p align="center"><strong>𝐑𝐈𝐓𝐕𝐈𝐊</strong></p>
