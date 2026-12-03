# LOOP Host Adapter Matrix

This matrix is a capability plan, not a compatibility certificate. Documentation establishes only that a host has a feature; it does not prove LOOP works end-to-end in that host. Every status below remains **LIVE_TESTED: NOT RUN** until exact-version test evidence is recorded.

| Host profile | Documented surface | Adapter behaviors to verify | Caveat | Current status |
|---|---|---|---|---|
| Generic Agent Skills host | Portable `SKILL.md` plus references/scripts | Skill discovery, file and command tools, persistence, approval, delegation, cancellation, read-back | No universal runtime or permission API exists; discover actual capabilities in-session | Generic fallback design only; not live-tested |
| Claude Code | Skills are filesystem-based; personal path `~/.claude/skills/`, project path `.claude/skills/` | Skill discovery, tool inventory, subagents, permission mode, workspace state, cancellation and checkpoints | A prompt or checkpoint does not prove isolation or rollback of remote effects | DOCUMENTED; live test NOT RUN |
| OpenAI Codex CLI | Skills can be installed/discovered through Codex skill mechanisms; project/user skill locations vary by product version | Skill discovery, agent/tool invocation, sandbox and approval mode, workspace isolation, state persistence and cancellation | Instructions do not grant permissions; verify current installation mechanism and exact product version | DOCUMENTED; live test NOT RUN |
| Google Antigravity CLI | Current Google terminal agent platform; retains Agent Skills, hooks, subagents and extensions/plugins | Skill discovery/import, policy/permission model, subagent lifecycle, asynchronous task handling, state persistence and cancellation | Feature parity with prior Gemini CLI is not assumed; test each required capability directly | DOCUMENTED; live test NOT RUN |
| Google Gemini CLI (legacy/enterprise) | Remains available for supported enterprise and API-key use cases; individual/free consumer access transitioned to Antigravity CLI on 18 June 2026 | Only test where the user actually has a supported Gemini CLI installation/authentication path | Do not present Gemini CLI as the default current Google consumer CLI | LEGACY PROFILE; live test NOT RUN |

## Installation/discovery notes

- **Claude Code:** install the skill folder at `~/.claude/skills/loop-orchestrator/` (user) or `.claude/skills/loop-orchestrator/` (project). See the [official Claude Agent Skills overview](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview).
- **Codex:** install at `.agents/skills/loop-orchestrator/` (project) or `~/.agents/skills/loop-orchestrator/` (user), following the current Codex skill installation workflow. See [OpenAI's skills guide](https://developers.openai.com/api/docs/guides/tools-skills) and [Codex CLI installation reference](https://developers.openai.com/api/reference/cli).
- **Antigravity CLI:** install at `<workspace-root>/.agents/skills/loop-orchestrator/` (workspace) or `~/.gemini/config/skills/loop-orchestrator/` (global). Additional CLI-specific paths are documented by Google. The interactive CLI supports `/skills reload`. See [official Antigravity skill locations](https://antigravity.google/docs/skills) and [Google's transition announcement](https://developers.googleblog.com/an-important-update-transitioning-gemini-cli-to-antigravity-cli/).
- **Gemini CLI:** treat only as a legacy/enterprise or supported API-key profile; Google says individual/free consumer access transitioned to Antigravity CLI on 18 June 2026. Confirm account and product availability before any live test.

## Required adapter test record

For each exact environment, record:

- host product, version/build, client surface, operating environment;
- skill installation/discovery path and activation behavior;
- actual tool identifiers and permissions;
- delegation spawn/result method, recursion limits and concurrency behavior;
- per-worker write isolation evidence (host-enforced or not enforced);
- timeout/cancellation semantics and how termination is confirmed;
- persistence path, lock/atomicity support and resume behavior;
- Python availability and exact validator command/exit code;
- external approval/read-back behavior, tested without production impact;
- acceptance IDs, artifacts, hashes, operator, date and limitations.

Only mark a capability LIVE_TESTED when reproduced. Unknown or untested capabilities use the generic sequential fallback. A failed adapter test must not be concealed by a documentation-based pass.

## Official documentation references

- [Claude Agent Skills overview](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview)
- [OpenAI skills guide](https://developers.openai.com/api/docs/guides/tools-skills)
- [Codex CLI installation reference](https://developers.openai.com/api/reference/cli)
- [Google Antigravity Agent Skills locations](https://antigravity.google/docs/skills)
- [Google announcement transitioning Gemini CLI to Antigravity CLI](https://developers.googleblog.com/an-important-update-transitioning-gemini-cli-to-antigravity-cli/)

These are documentation references only; they do not replace host-specific live acceptance evidence.

## v0.4 optional capability test gates

The following are new capabilities to discover and test separately in each exact host/environment. All are **NOT TESTED** until reproduced with evidence.

| Capability | Required evidence before enabling | Safe fallback |
|---|---|---|
| Native specialist-skill inventory | Actual installed-skill listing, metadata source, version and activation behavior | Do not route or load; continue with LOOP alone |
| Native parallel worker dispatch | Real spawn/result mechanism, concurrency limits and cancellation behavior | One coordinator, sequential execution |
| Host-enforced worktree isolation | Git version, worktree add/list/status behavior, workspace boundary enforcement and proof that agents cannot write outside assigned worktrees | No parallel writes; use sequential shared workspace |
| Project memory storage | Writable Git common directory, permission behavior, exclusive-create lock semantics and explicit owner approval | No persistent memory; use only current run state |
| Scheduler recommendation | Reproducible task-state fixture, matching IDs, budget/freeze behavior and no dispatch side effects | Coordinator performs manual READY-queue selection |

The optional helper scripts do not certify these host behaviors. In particular, a successful git worktree add test proves a worktree was created; it does not prove that the agent host confines an agent to it.
