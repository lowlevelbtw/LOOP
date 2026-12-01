# Release Status — v0.3.1

**State:** public v0.3.1 source tree published on `main` at commit `2a9f51661e1672d73c92b9dbe9dc5393f40a5de6`. A GitHub Release/tag is still pending. This is not a stable release and is not host-certified.

## Implementation and independent audit

The v0.3.1 implementation candidate was independently re-audited by Gemini with a **PASS** verdict. The audit reported no unresolved Critical, High, or Medium findings in its reviewed scope. The previous findings DA-001–DA-009 and V3-001–V3-003 were reported fixed. The exact audited source archive SHA-256 was:

`1ee61da307c9aa2d3c92e2c1ffc5b0caf0b73916b4ca1374babeaf23a2fec2eb`

The public tree preserves the validator, schemas, runtime instructions, tests, fixtures, and approved Stage 2/3 baseline documents from the candidate. Only release metadata, licensing, and publication documentation were added or adjusted.

## Known low-severity observation

Gemini recorded one Low observation, V31-001: `edit.ownership_state` is not constrained by the schema and may be mutable across resume. The audit reported that this did not bypass the VERIFIED/COMPLETED gates or pre-edit hash protection in the reviewed implementation. This release package documents the observation without changing the audited implementation. It remains a known limitation for a subsequent narrowly scoped change and regression test.

## Verification snapshot

- Creator QA on the source candidate: 152/152 tests in the normal and no-RFC3339 modes; 149 passed and 3 optional schema-parity tests skipped under `python -S` in that environment.
- Gemini independent audit: reported 152/152 tests passing across its three tested modes in its environment.
- Creator QA: both Draft 2020-12 schemas, frontmatter, compile check, 8 valid CLI fixtures, and 4 invalid CLI fixtures passed.
- Acceptance catalogue: 127 unique scenarios; 49 `AUTO_VALIDATOR` mappings.
- Approved Stage 2 architecture v0.4 and Stage 3 specification v0.2 baselines remain byte-for-byte unchanged.

These are validator and artifact checks. They do not certify live host behavior.

## Host compatibility

Live host tests remain **NOT RUN** for Claude Code, Codex CLI, Antigravity CLI, and the legacy/enterprise Gemini CLI profile. The host matrix is a test plan, not a compatibility certificate. Do not claim a host is supported until its exact version/configuration has been tested and evidence recorded.

## Product boundary

LOOP Orchestrator is an instruction skill plus a persisted-state consistency validator. It is not an agent launcher, process terminator, sandbox, transaction manager, or proof of external truth. Host permissions, isolation, cancellation, and external side effects remain host/environment responsibilities.

## License

Apache License, Version 2.0 (`Apache-2.0`). See the root `LICENSE` and `NOTICE` files.