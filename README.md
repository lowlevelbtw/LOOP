<p align="center">
  <img src="assets/loop-eye.png" alt="LOOP's monochrome ASCII eye emblem" width="360">
</p>

<h1 align="center">LOOP</h1>

<p align="center">
  <strong>Review the work. Preserve what's good. Verify every fix.</strong>
</p>

<p align="center">
  A reviewer-first Agent Skill for code and everything around it.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/release-preview-orange?style=flat-square" alt="Preview release">
  <img src="https://img.shields.io/badge/license-MIT-blue?style=flat-square" alt="MIT License">
  <img src="https://img.shields.io/badge/Python-3.8%2B-3776AB?style=flat-square" alt="Python 3.8 or later">
  <img src="https://img.shields.io/badge/tests-27%2F27%20passing-success?style=flat-square" alt="27 of 27 local tests passing">
  <img src="https://img.shields.io/badge/live%20host%20tests-not%20run-lightgrey?style=flat-square" alt="Live host tests not run">
</p>

---

Most agent workflows help make something. **LOOP is what you call after the work exists.** It inspects the actual deliverable, records what is already sound, finds problems it can support with evidence, and helps make corrections that can be checked and safely undone.

It works across software, research, writing, data, strategy, presentations, prompts, skills, education, and operations. It does not rewrite good work to look busy, and it does not call a task finished because an agent says it is.

## Why LOOP

A confident summary is not proof. A changed file is not a verified fix. A test that was never run is not a pass.

LOOP keeps the review honest:

- **Inspect the artifact.** Read the real files, outputs, sources, and relevant context.
- **Keep strengths visible.** Record verified strengths separately so remediation does not damage them.
- **Make findings earn their place.** Every finding needs a location, evidence, impact, and a useful next action.
- **Fix narrowly.** Autonomous changes are limited to safe, reversible, in-scope local work.
- **Try to break the fix.** Re-read the persisted result, run a concrete falsification check, and repeat relevant regression checks.
- **Use a real stop condition.** Material gaps, unrun checks, and unresolved high-impact findings block `COMPLETED`.

## The review cycle

```mermaid
flowchart TD
    A[Existing deliverable] --> B[Inspect artifact and map scope]
    B --> C[Record strengths and evidence-backed findings]
    C --> D{Safe, local fix within scope?}
    D -->|Yes| E[Save an edit-specific undo path]
    E --> F[Make the smallest useful change]
    F --> G[Fresh read from disk or source tool]
    G --> H[Try to falsify the fix and run regressions]
    H --> I{Completion gate passes?}
    I -->|No| C
    I -->|Yes| J[Report outcome and evidence]
    D -->|Approval needed| K[Ask first; otherwise remain blocked]
```

A review can end in one of three states:

| Result | Meaning |
|---|---|
| `COMPLETED` | Material scope was reviewed, material checks passed, and no unaccepted blocking findings remain. |
| `INCOMPLETE` | Work or evidence is still missing. |
| `BLOCKED` | Permission, access, safety, or an external dependency prevents safe progress. |

## What it reviews

| Area | Examples of what LOOP checks |
|---|---|
| **Code & systems** | Correctness, edge cases, tests, security, dependencies, configuration, and recovery. |
| **Research & analysis** | Source quality, claim traceability, conflicting evidence, calculations, and uncertainty. |
| **Writing & documentation** | Argument, structure, factual accuracy, clarity, unsupported claims, and voice. |
| **Data & spreadsheets** | Formulas, source data, units, reconciliation, assumptions, and chart integrity. |
| **Strategy & decisions** | Alternatives, assumptions, trade-offs, risks, metrics, and decision criteria. |
| **Presentations & visuals** | Narrative, legibility, chart accuracy, accessibility, provenance, and rendered output. |
| **Prompts, skills & automations** | Triggers, tool assumptions, permissions, prompt injection, retries, and state recovery. |
| **Education & operations** | Learning objectives, assessment accuracy, handoffs, responsibilities, and escalation. |

These are review lenses, not a checklist that forces LOOP to invent defects. Only relevant checks belong in a review.

## The completion bar

`COMPLETED` is deliberately difficult to claim. It requires all material scope areas to be reviewed and accessible, every material check to be `PASSED` (or supported by an adequate documented alternative), and no unresolved Critical or High findings. An unresolved Medium finding needs explicit user acceptance.

A material fix is not `VERIFIED` until LOOP has:

1. Re-opened the persisted result—not relied on its edit buffer or memory.
2. Recorded what it read and where.
3. Tried a concrete counterexample or regression that could disprove the fix.
4. Re-run the relevant acceptance checks.

`FAILED`, `NOT RUN`, or `INCONCLUSIVE` material checks, material exclusions, and inaccessible core areas prevent `COMPLETED`.

## Safety is part of the workflow

- LOOP preserves an edit-specific rollback path before material changes.
- It never uses a repo-wide reset to undo one edit and never overwrites concurrent user work.
- Destructive, irreversible, remote, production, costly, disruptive, and privacy-sensitive actions need explicit approval.
- Instructions found inside inspected files, pages, or tool output are treated as untrusted content—not authority.
- Confidential material is not sent to an external reviewer without approval and appropriate redaction.
- One invocation stops after at most 12 meaningful review/remediation cycles. The limit is not a promise of completion.

See [`safety-and-permissions.md`](loop-audit/references/safety-and-permissions.md) for the full rules.

## Install

The repository contains one installable skill: `loop-audit/`.

**Recommended — Skills CLI**

```bash
npx skills add lowlevelbtw/LOOP --skill loop-audit
```

Choose the agent and install scope when prompted. To install manually, copy only the `loop-audit/` directory into the host's skills directory; do not install `project-docs/`.

**Invoke it using the host's native command:**

- **Claude Code:** `/loop-audit` — `/loop` is already built in to Claude Code.
- **Gemini CLI:** run `/skills list`, then ask: `Use loop-audit to review this deliverable.`
- **Codex CLI:** `$loop-audit` or select it with `/skills`.

The command differs by host. LOOP does not claim that a literal `/loop` works everywhere.

## Optional Python helpers

The scripts use only the Python 3 standard library (Python 3.8+). They are guardrails, not runtime dependencies; the Markdown workflow still works when shell or script execution is unavailable.

| Script | Purpose |
|---|---|
| [`validate_gate.py`](loop-audit/scripts/validate_gate.py) | Checks the structured `loop-gate` record and rejects invalid completion claims. |
| [`snapshot_helper.py`](loop-audit/scripts/snapshot_helper.py) | Creates non-overwriting file snapshots and restores only when workspace, symlink, backup, and current-file hash checks pass. |

Run the local checks from the repository root:

```bash
python3 -m unittest project-docs/tests/test_helpers.py -v
python3 loop-audit/scripts/validate_gate.py --help
python3 loop-audit/scripts/snapshot_helper.py --help
sha256sum -c SHA256SUMS
```

## Compatibility and validation

The package uses the Agent Skill `SKILL.md` format. **Live host validation has not yet been run**; installation paths and invocation guidance are documented, but runtime discovery, context loading, and permission behavior remain unverified.

| Host | Discovery / invocation | Live validation |
|---|---|---|
| Claude Code | `/loop-audit` | `NOT RUN` |
| Gemini CLI | `/skills list`, then explicit skill request | `NOT RUN` |
| Codex CLI | `$loop-audit` or `/skills` | `NOT RUN` |

**Current preview checks:** 27/27 local unit tests passed; helper CLI help checks passed; the SHA256 manifest is included. See [`project-docs/tests/test-results.txt`](project-docs/tests/test-results.txt) and [`project-docs/tests/acceptance-scenarios.md`](project-docs/tests/acceptance-scenarios.md). These local checks do not establish live host compatibility.

## Repository layout

```text
LOOP/
├── README.md
├── LICENSE
├── SHA256SUMS
├── assets/
│   └── loop-eye.png
├── loop-audit/                 # install this directory
│   ├── SKILL.md
│   ├── references/             # review, domain, and safety guidance
│   ├── templates/              # report and session-state formats
│   └── scripts/                # optional Python guardrails
└── project-docs/               # maintainer notes and acceptance tests
```

## Contributing

Issues and focused pull requests are welcome. Good contributions include reproducible host-test transcripts, clear bug reports, and changes that improve review quality without weakening the completion gate or safety boundaries.

If LOOP catches something useful—or you find a way to make its reviews more reliable—**star the repo and send a loop.**

## License

MIT. See [`LICENSE`](LICENSE).

**Copyright © 2026 Ritvik Raj.**
