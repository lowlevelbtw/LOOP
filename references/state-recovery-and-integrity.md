# LOOP Reference — State, Recovery, and Integrity

## 1. Canonical run-state record

Default path: `.loop-orchestrator/runs/<run-id>/state.json`; evidence files reside under `evidence/`. Do not reuse `.loop/`. Use durable state only for meaningful multi-step work. If persistence is unavailable, disclose that safe resumption is not guaranteed.

Required top-level fields:

| Field | Purpose |
|---|---|
| `schema_version` | Integer contract version; unsupported newer version fails closed |
| `run_id` | Unique run identifier |
| `state_revision` | Monotonic revision for stale-write detection |
| `created_at`, `updated_at` | ISO 8601 timestamps with timezone |
| `objective_contract` | Objective, required/optional criteria, scope, constraints, approvals and stops |
| `run_status`, `status_reason` | Canonical current run lifecycle |
| `workspace_identity` | Project path/URI plus repository/revision identifiers when available |
| `environment_snapshot` | Relevant non-secret environment facts |
| `capability_snapshot` | Observed tool/agent/storage/permission capabilities |
| `budget_profile`, `budget_usage` | Finite limits and counters |
| `tasks[]` | DAG nodes and current statuses |
| `attempts[]` | Actual execution attempts |
| `workers[]` | Delegation lifecycle and result refs |
| `actions[]` | External and consequential action journal |
| `edits[]` | Workspace edit baselines and rollback ownership |
| `approvals[]` | Approval identity, digest, target, environment, limits, scope and validity |
| `evidence[]` | Claim-scoped evidence/provenance |
| `criterion_results[]` | Sole authoritative mutable acceptance result per criterion; one result per definition |
| `write_freeze` | Null when no quarantine is active; otherwise the active/released write-freeze and quarantine record |
| `checkpoints[]` | Recoverable saved-state records |
| `open_risks[]` | Unresolved risks/uncertainties |
| `pending_user_input` | Concrete question/decision when run is NEEDS_USER |

The `required_criteria[]` and `optional_criteria[]` arrays inside `objective_contract` are immutable definitions only and MUST NOT contain `status` or `evidence_ids`. `criterion_results[]` is the only mutable source of criterion status/evidence. It MUST have exactly one record for every criterion definition, with no duplicate or orphan criterion IDs. The validator MUST reject any duplicate, missing, or orphan result rather than selecting a winner.

`budget_usage` MUST contain exactly these counters: `tasks_created`, `tool_invocations`, `worker_invocations`, `perfect_cycles`, `unproductive_cycles`, `peak_concurrent_write_workers`, `peak_concurrent_read_workers`, and `max_delegation_depth_observed`. These map one-to-one to the matching `max_*` limits in `budget_profile` (`tasks_created`→`max_tasks`; `tool_invocations`→`max_tool_invocations`; `worker_invocations`→`max_worker_invocations`; `perfect_cycles`→`max_perfect_cycles`; `unproductive_cycles`→`max_unproductive_cycles`; peak worker counters→their `max_concurrent_*_workers`; observed delegation depth→`max_delegation_depth`). All values are non-negative integers. Unknown keys are invalid. Per-task attempts are counted from task attempt records and checked against `max_attempts_per_task`.

`write_freeze` is `null` when no quarantine is active. Otherwise it is an object with `status` (`ACTIVE`, `QUARANTINED`, or `RELEASED`), affected `scope[]`, `reason`, `worker_invocation_ids[]`, `created_at`, nullable `reconciled_at`, nullable `decision`, and `evidence_ids[]`. A non-isolated unknown write-capable worker requires a non-null record with status ACTIVE or QUARANTINED. The coordinator MUST NOT release the freeze until termination or isolation and workspace reconciliation are evidenced.

Never persist raw access tokens, passwords, private keys, cookies or other credentials. Do not serialize environment dumps wholesale. Redact captured logs before persistence and sharing. Store a secret-reference ID only where required to identify the configured credential source; never include the credential value.

## 2. State validation rules

The future `scripts/validate_state.py` MUST use Python standard library only and validate:

- JSON parse success and supported `schema_version`.
- Required top-level and nested fields; primitive types and allowed enums.
- Unique run/task/attempt/worker/action/edit/approval/evidence/criterion IDs.
- All referenced IDs exist and have compatible type.
- DAG is acyclic; required dependencies do not self-reference.
- Task/run/attempt/worker/action/edit/acceptance states are valid.
- Criterion definitions contain no mutable status/evidence; `criterion_results[]` has exactly one result per definition and no duplicate/missing/orphan IDs.
- Worker `spawned_at` is null for `NOT_REQUESTED` and `SPAWN_REJECTED`; other states follow host-confirmed spawn evidence.
- Task `permission_class` and `verification_plan` are present; task permissions do not exceed the approved run/action gates.
- Action root summaries equal `canonical_manifest`; `idempotency_class`, `journal_revision`, and nullable `reconciliation_decision` are present. Approval target/environment/limits match the approved manifest.
- Edit `attempt_id` references an existing attempt; `target_existed`, preimage baseline, post-edit hash, and ownership fields are coherent.
- Canonical `budget_usage` keys exist exactly once and do not exceed their corresponding `budget_profile` limits.
- Legal transitions where previous-state data is supplied.
- Required dependencies, readiness, and completion invariants.
- COMPLETED has every required criterion PASS, all required tasks VERIFIED, no stale/unknown worker/uncertain action/edit conflict, and no open approval gate.
- APPROVED action manifest digest equals the exact pending dispatch manifest digest before dispatch.
- Unknown worker on non-isolated shared workspace carries a write-freeze/quarantine record.
- Edit record has a preimage baseline before mutation and a post-edit hash after mutation.
- No forbidden credential-like values are present in known secret fields; this is a hygiene check, not a perfect secret detector.

Validator limitations: it validates recorded structure and cross-field consistency. It cannot prove a tool ran, a worker stopped, a file is correct, a lock is atomic, or an external system changed. Those require runtime evidence and host tests.

The JSON Schemas are descriptive/interchange contracts. The validator MUST NOT import `jsonschema` or call the network. If Python is unavailable, perform manual checks and report `validator_not_run`; do not claim validation occurred.

## 3. Locking and concurrent resume

Only the coordinator writes canonical state. Workers return results; they do not write `state.json`.

Where a local filesystem exposes documented atomic exclusive-create behavior, create a run lock with `O_CREAT | O_EXCL` or the platform equivalent. Lock record fields: run ID, unique owner token, session/process identity where meaningful, creation timestamp, and claimed state revision.

Before each state mutation, re-read lock and confirm the owner token matches. Release only if the token still matches. A lock owned by another active session means stop. Do not break stale locks automatically unless owner death/expiry is reliably established.

Network/cloud-synced/virtualized filesystems and host file APIs may not offer reliable atomic semantics. In those environments, protection is best-effort only: require one-session operational discipline, stop on ambiguous active ownership, and disclose the limitation. Do not claim distributed locking.

Use temp file + atomic replacement only when the host's filesystem semantics support it. Include `state_revision`, compare before replacement where conditional writes are available, and preserve a prior valid checkpoint. Never overwrite malformed state with empty state. Preserve the damaged bytes and attempt recovery read-only or ask the user.

## 4. Resume procedure

1. Locate the run state and existing lock/owner marker.
2. Acquire the supported exclusive lock; otherwise fail closed on ambiguous ownership.
3. Parse state, check schema version, IDs, graph, enums and cross-field invariants.
4. Preserve a backup before any explicit migration. Reject unsupported newer schema versions.
5. Re-inspect actual workspace files and relevant external targets. Compare current revisions/hashes with recorded values.
6. Reconcile each action in DISPATCH_REQUESTED/OUTCOME_UNKNOWN and each attempt/worker in TIMED_OUT/INTERRUPTED/UNKNOWN_WORKER_STATE.
7. Reconcile edit journals and any possible concurrent modifications.
8. Re-discover current host capabilities and permission controls.
9. Revalidate approvals, payload digests, revocation and expiry.
10. Recompute stale descendants and task readiness.
11. Resume only work whose dependencies, authorization, write ownership and budgets are valid.
12. Record evidence and every reconciliation decision.

Never blindly retry non-idempotent actions, unknown workers, or edits whose current ownership cannot be established.

## 5. Workspace edit journal

An edit record must be persisted before the first write and include:

- `edit_id`, `run_id`, `task_id`, and required `attempt_id`;
- canonical path/resource and intended patch/scope;
- required boolean `target_existed` (true if the target existed before this edit);
- pre-edit content hash and protected snapshot or exact reversible patch;
- required `intended_change`, nullable `intended_patch_ref`, Git repository identity and base revision, index/worktree state relevant to target when available;
- ownership/concurrency state and timestamp;
- required nullable `post_edit_hash` (null before the write, populated after it) and patch after write;
- edit status, required `ownership_state`, and `evidence_ids[]`.

Statuses: `PREPARED`, `WRITE_APPLIED`, `VERIFIED`, `ROLLBACK_REQUESTED`, `ROLLED_BACK`, `CONFLICT`, `UNKNOWN`.

Resume transitions are constrained as follows: `PREPARED → WRITE_APPLIED | CONFLICT | UNKNOWN`; `WRITE_APPLIED → VERIFIED | ROLLBACK_REQUESTED | CONFLICT | UNKNOWN`; `ROLLBACK_REQUESTED → ROLLED_BACK | CONFLICT | UNKNOWN`; `CONFLICT → ROLLBACK_REQUESTED | UNKNOWN`; and `UNKNOWN → WRITE_APPLIED | VERIFIED | ROLLBACK_REQUESTED | ROLLED_BACK | CONFLICT`. A transition out of `CONFLICT` or `UNKNOWN` requires newly persisted evidence bound to the same task and attempt. `VERIFIED` and `ROLLED_BACK` are terminal; a later corrective action must use a new edit record rather than rewriting the completed history. Across resume, edit identity, run/task/attempt binding, target identity, existence baseline, pre-edit hash, preimage reference, creation time, intended change/patch, repository identity, and base revision are immutable. A recorded post-edit hash may be populated once but cannot later be rewritten or cleared. Edit records and their evidence references are append-only.

Immediately before write, re-read target and compare with baseline. This is optimistic conflict detection, not atomic lock. If target changed, abort and reconcile. If concurrent writes cannot be ruled out, use isolated worktree/workspace or host-enforced exclusive ownership. If neither exists, do not mutate shared target in place.

### 5.1 Rollback algorithm

1. Identify exactly which LOOP attempt/edit is being reversed.
2. Re-read current target and compare to LOOP-recorded post-edit hash/result.
3. If identical and patch ownership is unambiguous, reverse only LOOP-owned hunks or restore preimage.
4. For LOOP-created files, remove only if current bytes still match the recorded creation and no later owner changed it.
5. If current hash differs, hunks overlap, or ownership is ambiguous, do not overwrite/delete. Preserve current target and baseline, mark CONFLICT/UNKNOWN, and request reconciliation.
6. Never use broad `reset --hard`, blanket checkout/restore, or whole-worktree deletion as an automatic rollback.

A test regression after an edit is evidence to diagnose, not blanket permission to restore every file. Snapshot material may contain sensitive project data; keep it within the same authorized workspace boundary and do not send it to workers unnecessarily.

## 6. Action journal and external side effects

Action statuses:

`INTENT_RECORDED`, `APPROVAL_PENDING`, `APPROVED`, `REJECTED`, `DISPATCH_REQUESTED`, `DISPATCH_RECEIPT_RECORDED`, `OUTCOME_UNKNOWN`, `READBACK_CONFIRMED`, `READBACK_ABSENT`, `READBACK_INCONCLUSIVE`, `RECONCILED`.

Each approval record MUST include `bound_target`, `bound_environment`, and `bound_limits` in addition to the action ID, manifest digest, status, and validity timestamps. Those explicit fields MUST agree with the canonical manifest; digest verification remains authoritative.

An action record contains `action_id`, operation, target, environment, effect, scope, a required `canonical_manifest` object (operation, target, environment, effect, scope, redacted parameters, limits, and secret-reference IDs), `manifest_digest`, root `secret_reference_ids[]`, action class, required `idempotency_class` (`IDEMPOTENT`, `NON_IDEMPOTENT`, `UNKNOWN`, or `NOT_APPLICABLE`), required monotonic `journal_revision`, approval reference, timestamps, host receipt/correlation ID, read-back evidence, result, and required nullable `reconciliation_decision`. If idempotency is not established by authoritative host/API documentation, use `UNKNOWN`; do not assume it. Root action summary fields MUST match the corresponding canonical-manifest fields exactly; the validator MUST reject drift. Raw credential values MUST NOT appear in the manifest, root summary, or persisted state.

### 6.1 Canonical manifest serialization (V1)

The manifest digest MUST be reproducible byte-for-byte across hosts. Apply the following LOOP canonicalization algorithm to the already redacted manifest before hashing:

1. Accept JSON objects/arrays with strings, booleans, null, and signed integers in the interoperable safe range `[-9007199254740991, 9007199254740991]`. Reject floating-point values, exponent notation, non-finite values, duplicate object keys, and unpaired Unicode surrogates. Represent decimal or monetary values as normalized base-10 strings with an explicit unit/currency where relevant.
2. Preserve array order. Sort every object's keys by the UTF-8 byte sequence of the key.
3. Encode strings as UTF-8 without a BOM. Do not Unicode-normalize strings. Escape `\` as `\\`, `"` as `\"`, and every control code point U+0000–U+001F as lowercase `\u00xx`; do not escape `/` or other Unicode scalar values.
4. Emit `true`, `false`, and `null` in lowercase; emit integers in minimal base-10 form (no leading plus or leading zero; negative zero is `0`). Emit no whitespace outside strings.
5. Compute SHA-256 over the exact UTF-8 bytes; store 64 lowercase hexadecimal characters.

A conformance vector is: the manifest object `{"target":"channel:staging","operation":"publish","environment":"staging","effect":"publish","scope":["channel:staging"],"action_class":"A2","parameters":{"draft_id":"D-17"},"limits":{"max_items":10},"secret_reference_ids":["secret-ref:channel-token"]}` canonicalizes to:

```text
{"action_class":"A2","effect":"publish","environment":"staging","limits":{"max_items":10},"operation":"publish","parameters":{"draft_id":"D-17"},"scope":["channel:staging"],"secret_reference_ids":["secret-ref:channel-token"],"target":"channel:staging"}
```

Expected SHA-256: `a6a820de2f03238a77f5734486a9f4481e14acd653737954b3ec80f7146ff0cc`. Reordering object keys MUST preserve the digest; reordering array elements MUST change it. The digest manifest contains secret-reference IDs only, never secret values.

Protocol:

1. Validate scope, capability, action class, host permission, and current user authorization.
2. Persist `INTENT_RECORDED` and exact canonical manifest.
3. For A2/A3, request approval for this exact digest and store approval identity, timestamp, expiration/validity, target and limits. Rejection stops the action.
4. Immediately before `DISPATCH_REQUESTED`, re-read pending action and approval; reconstruct exact arguments; recompute digest; check expiry/revocation/target/environment/scope. Any drift returns to APPROVAL_PENDING.
5. Persist `DISPATCH_REQUESTED` before host invocation and set `dispatch_requested_at` to the timezone-aware timestamp of that durable journal transition. For A2/A3, the approval MUST be APPROVED at that instant; `approved_at` MUST be no later than `dispatch_requested_at`, and a non-null `expires_at` MUST be later than it. While an action remains `DISPATCH_REQUESTED`, the approval must also remain unexpired at `state.updated_at`; after dispatch, reconciliation checks validity at the recorded dispatch time rather than invalidating a completed historical dispatch merely because the approval later expired.
6. Invoke actual host tool; persist receipt/result if received.
7. Read back actual target and record CONFIRMED/ABSENT/INCONCLUSIVE.
8. If crash or response loss occurs after dispatch request, classify OUTCOME_UNKNOWN and inspect target before retry.
9. Retry only if non-occurrence is established or documented idempotent semantics make retry safe.

Do not claim exactly-once delivery or automatic rollback across external services. If outcome cannot be established, pause for user direction.

## 7. Schema evolution

`schema_version` is required. A state file from a newer unsupported version is incompatible and must not be guessed. Migrations must be explicit, backed up, versioned, and validated. Preserve unknown fields when safe; reject unknown enum values rather than coercing them into success. A migration must not silently drop evidence, approval digests, worker state, edit baselines, or uncertainty records.