<p align="center">
  <img src="assets/loop-eye.png" alt="LOOP ASCII eye" width="560">
</p>

<h1 align="center">LOOP</h1>

<p align="center">
  <strong>Your agent says “done”. LOOP asks for proof.</strong>
</p>

<p align="center">
  Review the work. Keep what's good. Verify every fix.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/license-MIT-blue?style=flat-square" alt="MIT License">
  <img src="https://img.shields.io/badge/Python_helpers-3.8%2B-3776AB?style=flat-square" alt="Python 3.8 or later">
  <img src="https://img.shields.io/badge/local_tests-27%2F27-success?style=flat-square" alt="27 of 27 local tests passed">
</p>

---

## What is LOOP?

LOOP reviews work **after it exists**. Point it at a codebase, research, a document, a spreadsheet, a plan, a presentation, a prompt, or an automation.

It reads the actual work, records what's already solid, finds problems it can support with evidence, and helps make safe corrections.

**No invented defects. No pointless rewrites. No “verified” without proof.**

## The loop

1. **Inspect** the real artifact. Don't rely on the creator's summary.
2. **Preserve** verified strengths before changing anything.
3. **Challenge** claims and record findings with locations, evidence, and impact.
4. **Fix** narrowly. Save an undo path first; ask before risky actions.
5. **Verify** from the saved result. Try to break the fix. Run the relevant checks.
6. **Repeat or stop.** The completion gate decides—not confidence or vibes.

## What it can review

- **Build:** code, software, prompts, skills, and automations.
- **Research:** sources, factual claims, analysis, data, and spreadsheets.
- **Ship:** writing, strategy, presentations, education, and operations.

Use the checks that fit the task. LOOP doesn't manufacture findings just to fill a report.

## Install

```bash
npx skills add lowlevelbtw/LOOP --skill loop-audit
```

Or copy only the `loop-audit/` directory into your agent's skills folder.

## Invoke

- **Claude Code:** `/loop-audit` — `/loop` is already built in.
- **Gemini CLI:** run `/skills list`, then ask: `Use loop-audit to review this deliverable.`
- **Codex CLI:** `$loop-audit` or choose it with `/skills`.

Different hosts, different commands. No fake portability claims.

## When is a review complete?

`COMPLETED` means every material area was reviewed and accessible, material checks passed, and no unresolved Critical or High findings remain. Unresolved Medium findings need your explicit acceptance.

A material fix needs a fresh read from disk, a concrete falsification check, and relevant regression evidence. Otherwise it stays unverified.

The other outcomes are `INCOMPLETE` (work or evidence remains) and `BLOCKED` (permission, access, safety, or an external dependency stops progress).

## Optional helpers

The Python helpers use the standard library only (Python 3.8+). They are guardrails, not dependencies; the Markdown workflow still works without shell access.

```bash
python3 -m unittest project-docs/tests/test_helpers.py -v
python3 loop-audit/scripts/validate_gate.py --help
python3 loop-audit/scripts/snapshot_helper.py --help
sha256sum -c SHA256SUMS
```

Local unit tests: **27 passed**. Host-specific behavior still needs to be confirmed in Claude Code, Gemini CLI, and Codex; the instructions above are not a claim of live compatibility.

## Repo map

```text
LOOP/
├── assets/       logo
├── loop-audit/   install this skill
└── project-docs/ maintainer notes and acceptance tests
```

## License

MIT. See [`LICENSE`](LICENSE).

<p align="center"><sub>RITVIK</sub></p>
