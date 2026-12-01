# LOOP Reference — Execution and Task Model

**Normative companion to `SKILL.md`.** The requirements in this file are mandatory unless explicitly marked optional.

## 1. Objective contract

Before a tracked run, persist the objective contract with:

| Field | Type | Rule |
|---|---|---|
| `objective_id` | string | Unique within run |
| `objective` | string | Observable end outcome, not a vague activity |
| `required_criteria` | array | Immutable criterion definitions only: ID, claim, method, required evidence types; no mutable status/evidence fields |
| `optional_criteria` | array | Immutable, explicitly non-blocking criterion definitions; no mutable status/evidence fields |
| `scope_in` / `scope_out` | string arrays | Concrete resources, paths, systems, actions or domains |
| `constraints` | array | Preserve user-provided limits and requirements |
| `approval_gates` | array | Action class, target, effect, scope, consequence, approval state |
| `verification_strategy` | object/array | Maps each required criterion to an observable check |
| `stop_conditions` | array | Explicit run stop triggers |
| `budget_profile` | object | Finite limits before execution |

A criterion definition record is (immutable; it MUST NOT contain `status` or `evidence_ids`):

```json
{
  "criterion_id": "C-001",
  "claim": "The requested output exists at the agreed path and opens successfully.",
  "required": true,
  "verification_method": "Re-open the persisted output and parse it with the intended reader.",
  "required_evidence_types": ["artifact_inspection", "acceptance_check"]
}
```

Criterion IDs MUST remain stable after planning. If a criterion changes materially, record a new revision and invalidate evidence that no longer supports it. Never silently weaken acceptance criteria to force completion. Mutable status and evidence references MUST exist only in top-level `criterion_results[]`, with exactly one result record per defined criterion; the validator MUST reject missing, duplicate, or orphan records and MUST NOT use a definition/result precedence rule.

## 2. Task graph

A task is a bounded unit of work that produces an inspectable result. Required fields:

```json
{
  "task_id": "T-001",
  "title": "Inspect current project state",
  "objective": "Identify current project files, user changes and execution constraints.",
  "status": "PLANNED",
  "required_dependencies": [],
  "optional_dependencies": [],
  "owner": {"type": "coordinator", "id": "coordinator"},
  "execution_mode": "sequential",
  "read_scope": ["project-root/**"],
  "write_scope": [],
  "required_capabilities": ["file_read", "file_search"],
  "permission_class": "A0",
  "deliverables": [],
  "acceptance_criteria": ["C-001"],
  "verification_plan": {
    "method": "Re-open the persisted deliverable and inspect it against C-001.",
    "required_evidence_types": ["artifact_inspection", "acceptance_check"],
    "persisted_artifact_readback": true,
    "falsification_method": "Attempt to identify a concrete failure of C-001."
  },
  "attempt_ids": [],
  "max_attempts": 2,
  "source_revisions": [],
  "evidence_ids": [],
  "open_risks": []
}
```

A task MUST have exactly one accountable owner. `permission_class` is the maximum action class permitted within the task scope (`A0` read-only, `A1` scoped local write, `A2` external/shared side effect, `A3` destructive/high-impact); it does not grant authority and does not replace the action-specific approval gate. `verification_plan` MUST identify the check method, evidence types, persisted read-back requirement, and criterion-appropriate falsification method. Ownership transfer requires a recorded reassignment event. A task MUST NOT be assigned to a named agent unless that agent was actually invoked by the host. Tool execution can be task ownership only when it is a bounded workflow the coordinator directly controls; it does not create a separate agent.

### 2.1 Dependency semantics

- Required dependency: dependent task remains PLANNED until predecessor VERIFIED.
- Optional dependency: may be skipped only if marked optional in the objective/task contract; record why.
- FAILED/BLOCKED/UNCERTAIN/CANCELLED/STALE predecessor never satisfies a required dependency.
- Task graph MUST be acyclic. A self-edge or cycle is invalid.
- A dependency may be considered satisfied only from current VERIFIED state, not from an earlier attempt or worker claim.

### 2.2 Task state enum and transitions

| From | Allowed next states | Notes |
|---|---|---|
| PLANNED | READY, BLOCKED, CANCELLED | READY requires dependencies, capabilities, permission and owner |
| READY | RUNNING, BLOCKED, CANCELLED | Execution begins only after gates |
| RUNNING | AWAITING_VERIFICATION, BLOCKED, FAILED, UNCERTAIN, CANCELLED | An attempt ends before acceptance |
| AWAITING_VERIFICATION | VERIFIED, READY, BLOCKED, FAILED, UNCERTAIN | READY means a correction/re-execution is needed |
| VERIFIED | STALE | Only on evidence-invalidating input/assumption/environment change |
| STALE | READY, AWAITING_VERIFICATION, BLOCKED, UNCERTAIN, CANCELLED | Direct verification-only path is narrowly constrained below |
| BLOCKED | READY, CANCELLED | Only after blocker rechecked and resolved |
| FAILED | READY | Only a recorded, budgeted retry; otherwise terminal for this run |
| UNCERTAIN | READY, BLOCKED, CANCELLED | Only after reconciliation makes next action safe |
| CANCELLED | none | Terminal; do not silently revive |

Illegal transitions MUST be rejected by the validator when prior state is available. An invalid transition found in persisted state is a state-integrity defect; do not silently coerce it.

### 2.3 S2-R01 — stale result: reverify or rerun

`STALE → AWAITING_VERIFICATION` is allowed only when the artifact remains byte-identical to the last accepted output (or the authoritative artifact identity check is equivalently strong), the production inputs/assumptions did not change in a way requiring regeneration, and only the validity of prior verification evidence/criterion needs rechecking. Record `reverification_reason`, `artifact_identity_check`, `source_revision_check`, and a new verification attempt.

`STALE → READY` is mandatory when the artifact, its producing inputs, an upstream output, or a substantive production assumption may have changed. Execute again before verification. If unclear, rerun or stop as UNCERTAIN/BLOCKED; do not choose the shortcut.

Both paths must re-open the persisted artifact, compare it to current criteria, and attempt falsification before VERIFIED. A stale task cannot be used as a required dependency.

### 2.4 Transitive invalidation algorithm

When a task's output, assumption, criterion, or environment dependency changes:

1. Identify directly dependent tasks whose evidence references the changed source.
2. Traverse descendants in topological order.
3. For every currently VERIFIED affected task, record an invalidation event and transition to STALE.
4. Repeat transitively only along dependency/evidence relationships that actually depend on the changed source.
5. Leave unrelated tasks VERIFIED.
6. Recompute readiness; no descendant becomes READY until its required dependencies are again VERIFIED.

Record cause, changed source ID/revision, invalidation timestamp, affected task IDs, and invalidating actor.

## 3. Run state machine

| Status | Meaning | Allowed exit / trigger |
|---|---|---|
| INITIALIZING | Establishing run identity, objective, capability snapshot | ACTIVE, NEEDS_USER, BLOCKED, FAILED, CANCELLED |
| ACTIVE | Authorized planning/execution is possible | PAUSED, NEEDS_USER, BLOCKED, COMPLETED, PARTIAL, FAILED, UNCERTAIN, CANCELLED |
| PAUSED | Deliberate suspension; no pending user question or external blocker | ACTIVE on explicit resume/defined trigger; CANCELLED |
| NEEDS_USER | Concrete answer/decision/approval required | ACTIVE or another recomputed status after user response; CANCELLED |
| BLOCKED | Named external condition/capability prevents progress; no in-run question pending | ACTIVE after external condition is rechecked and resolved; PARTIAL, FAILED, UNCERTAIN, CANCELLED as evidence dictates |
| COMPLETED | All required completion gates passed | Terminal |
| PARTIAL | Some useful verified output; required outcome unmet; no current wait state | ACTIVE only on explicit resume with refreshed scope/budget; otherwise terminal report state |
| FAILED | Terminal run failure after permitted attempts | Terminal; new run required |
| UNCERTAIN | Actual state/live writer cannot be established safely | ACTIVE/BLOCKED/PARTIAL/FAILED/CANCELLED only after reconciliation or explicit stop decision |
| CANCELLED | User explicitly cancelled | Terminal |

Do not use PAUSED, NEEDS_USER and BLOCKED interchangeably. A refusal/denial of approval is recorded and the resulting run state is recomputed; it is not treated as implicit authorization.

## 4. Attempt and worker lifecycles

### Attempt status

`STARTED`, `SUCCEEDED`, `FAILED`, `TIMED_OUT`, `INTERRUPTED`, `UNKNOWN`.

An attempt records `attempt_id`, `task_id`, `ordinal`, start/end timestamps, actual actor/tool, inputs/revisions, outputs, error/exit result, budget consumed, and evidence IDs.

### Worker orchestration status

`NOT_REQUESTED`, `SPAWN_REQUESTED`, `RUNNING`, `RESULT_RECEIVED`, `SPAWN_REJECTED`, `TIMED_OUT`, `CANCEL_REQUESTED`, `CANCELLED`, `UNKNOWN_WORKER_STATE`.

Worker state is separate from task state and attempt state. `spawned_at` is null until the host confirms an actual worker spawn; it MUST remain null for `NOT_REQUESTED` and `SPAWN_REJECTED`. A timed-out task may have an unknown live worker. A result from a cancelled/timed-out worker is marked late and must be reconciled before use.

### Worker contract/result

A worker input includes task ID, purpose, exact scope, context references, dependencies, allowed/prohibited actions, available tools, permission constraints, expected artifacts, verification evidence requirements, time/cost limits, and return format.

A worker result uses `schemas/task-result.schema.json` and MUST contain:

- task ID and worker invocation ID;
- outcome: `completed`, `partial`, `blocked`, `failed`, or `uncertain`;
- actions actually performed;
- artifacts created/modified with canonical path/URI and hashes where available;
- evidence records and provenance;
- assumptions, limitations and unresolved issues;
- late-result indicator if applicable;
- recommended next step.

The coordinator checks whether the worker was actually invoked, confirms artifacts exist, re-opens outputs, evaluates criteria, and owns the canonical status decision.

## 5. Delegation and parallelism

Only one delegation level is allowed. A worker must never be asked to spawn another worker through LOOP. Delegation eligibility is conjunctive: actual host mechanism, bounded task, sufficient context, safe permissions, result collection, and positive value over coordination overhead.

Parallel execution requires independent DAG nodes, disjoint or genuinely isolated write scopes, no hidden ordering constraints, available host concurrency, and explicit integration. If any condition is unknown, run sequentially. When cancellation/containment cannot be established, shared-workspace writes MUST NOT be delegated. Read-only parallel investigation may be used where permitted.

## 6. Budget defaults

| Resource | Default per run | Rule |
|---|---:|---|
| Tasks | 40 | Larger plans need recorded rationale |
| Tool invocations | 120 | Count actual invocations, not prose/planning |
| Worker invocations | 8 | Failed spawns count |
| Delegation depth | 1 | Fixed V1 invariant |
| Concurrent write-capable workers | 1 | Only in isolated/enforced scope; otherwise 0 on shared workspace |
| Concurrent read-only workers | 3 | Host limits may be lower |
| Attempts per task | 2 | Initial + one retry |
| PERFECT remediation cycles | 3 | Stop after max |
| Consecutive unproductive cycles | 2 | Stop/reassess |

The `budget_usage` object uses exactly these canonical counters: `tasks_created`, `tool_invocations`, `worker_invocations`, `perfect_cycles`, `unproductive_cycles`, `peak_concurrent_write_workers`, `peak_concurrent_read_workers`, and `max_delegation_depth_observed`. They map respectively to `max_tasks`, `max_tool_invocations`, `max_worker_invocations`, `max_perfect_cycles`, `max_unproductive_cycles`, `max_concurrent_write_workers`, `max_concurrent_read_workers`, and `max_delegation_depth` in `budget_profile`. Each current counter or observed maximum MUST be a non-negative integer; unrecognized counter names MUST be rejected. Attempts-per-task are checked by counting that task’s attempt records against `max_attempts_per_task`, not by a global counter. This count includes verification-only attempts used by the guarded `STALE → AWAITING_VERIFICATION` path. That path is allowed only when the required new verification attempt fits both the task `max_attempts` and run `max_attempts_per_task` limits. If the limit is exhausted, do not create an over-budget attempt or silently raise a limit; keep the task BLOCKED/UNCERTAIN until the owner explicitly authorizes a documented budget revision, or rerun only when a valid budget remains.

Budget changes are recorded before work. Material increases to scope, cost, or risk require user approval. If the host has lower hard limits, those take precedence. If the host cannot enforce counters, the coordinator maintains counters and stops issuing actions at the limit.

## 7. Progress and stagnation

Progress must be evidenced by at least one of: task status transition, criterion result change, resolved blocker, new evidence, accepted artifact revision, or validated output. Repeated invocations producing no new evidence are not progress. Two consecutive unproductive PERFECT cycles trigger stop/reassessment and a report; do not loop indefinitely.