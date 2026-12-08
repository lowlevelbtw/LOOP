# Changelog

## 0.4.0-dev — orchestration capability layer (development)

- Added a deterministic, side-effect-free READY-task scheduler with priority, dependency, concurrency-budget, resource-lock and write-freeze checks. It recommends task IDs; it does not dispatch workers or mutate canonical state.
- Added transparent specialist-skill recommendations from a host-discovered catalog. Recommendations include matched terms and never auto-load or invoke a skill.
- Added a conservative Git worktree helper with dry-run defaults, generated task branches, Git-common-directory storage, dirty/ignored-file refusal on removal, no force operations, and branch preservation.
- Added opt-in project-scoped memory in the Git common directory with mandatory user approval, non-sensitive confirmation, source evidence IDs, expiry, atomic writes and exclusive-create locking. Memory is plaintext and not synced.
- Hardened scheduler input validation: malformed worker records and unknown task/worker states now fail closed instead of being silently ignored.
- Bound managed-worktree removal to the exact expected `loop/<run-id>/<task-id>` branch; a clean but unrelated registered worktree at the same path is preserved.
- Added CLI-level checks for scheduler recommendations, specialist-skill recommendations, worktree dry-run and project-memory add/search/removal.
- Hardened project-memory parsing against duplicate JSON keys/IDs, malformed entries, mismatched project scopes and inconsistent timestamps.
- Rejected broken symlink parents in managed memory/worktree paths and added regression tests proving the helpers fail closed.
- Fixed dispatch batching so sequential tasks end the batch; consequential A2/A3 actions cannot be batched with other work or be marked parallel-eligible.
- Added strict scheduler argument/state typing and guards against duplicate active worktree identities.
- Added explicit per-entry project-memory revocation; invalid UTF-8 and future-dated memory records are rejected without modifying the source file.
- Added v0.4 development scope, capability reference, helper tests and acceptance mappings.
- This is a development branch, not a release candidate. Host compatibility remains NOT RUN.


## 0.3.1 — public pre-release

- Enforced append-only edit-journal resume checks, immutable edit baselines, legal edit-status transitions, and evidence-backed resolution of CONFLICT/UNKNOWN edits; VERIFIED and ROLLED_BACK edits are terminal.
- Prevented COMPLETED runs from retaining workers in SPAWN_REQUESTED or RUNNING states.
- Constrained evidence trust levels and required coordinator-observed or authoritative evidence for VERIFIED tasks and PASS criteria, including the latest successful attempt.
- Added 3 adversarial acceptance scenarios and 16 regression tests for audit findings V3-001–V3-003.
- Independent Gemini re-audit of the implementation candidate: PASS. The release packaging adds the owner-selected Apache-2.0 license and publication-status documentation; implementation, schemas, tests, and approved baselines are unchanged.
- Host validation remains NOT RUN; no host compatibility certification is claimed. See `docs/CANDIDATE_STATUS.md` for the low-severity audit observation and exact release boundaries.

## 0.3.0-dev — deep-integrity remediation candidate

- Hardened resume validation so objective contracts, task definitions, permissions, scopes, criteria, budget profiles, and persisted evidence cannot be silently widened or rewritten.
- Enforced legal, monotonic action-journal and worker-state transitions; terminal actions/workers cannot be resurrected or replayed.
- Bound evidence to the exact claim, task, attempt, action, and worker it supports.
- Required authoritative receipt/read-back/reconciliation and worker-termination evidence for corresponding terminal claims.
- Enforced worker write-scope containment and complete quarantine coverage for unresolved non-isolated writers.
- Added segment-aware scope-pattern inclusion and path-traversal rejection.
- Invalidated dependent task execution/verification when required dependencies are not VERIFIED.
- Added 32 deep-audit regression acceptance cases and automated test mappings.
- Added repository contributor/security/support documentation and CI workflow.
- No live host certification is claimed.


## 0.2.0-implementation-candidate — 2026-12-01

- Implemented `scripts/validate_state.py` using Python standard library only.
- Added strict duplicate-key JSON parsing and byte-exact LOOP canonical JSON/SHA-256 functions.
- Added schema-subset validation for run-state and worker task-result records.
- Added cross-record checks for IDs/references, dependency DAGs, task/run transitions, budgets, worker write freezes, edit baselines, approval binding, criterion evidence, and completion gates.
- Added machine-readable valid/invalid fixtures, CLI checks, canonicalization vector checks, and executable unittest suite.
- Added a manual validator fallback and implementation/limitations documentation.
- Added disclosed Stage 4 schema refinements linking actions to task permission ceilings, workers to isolation evidence, and stale-task reverification to explicit identity/revision checks.
- Host adapters remain descriptive; no host has been live-certified. Runtime/host orchestration is not represented as universally executable.
- This historical development snapshot was not a release; the project license was selected for v0.3.1.

## 0.1.0-spec-draft — 2026-11-30

- Initial specification package, later superseded by approved Stage 3 v0.2.

## v0.2 — Independent audit remediation

- Fixed development test dependency and optional date-time format-checker parity handling.
- Enforced approval expiration and approval-time ordering at the durable dispatch boundary.
- Scanned secret-reference values for raw credential patterns.
- Required isolated-worker evidence references to resolve to persisted evidence.
- Clarified and tested attempt-budget treatment for stale-task verification-only attempts.