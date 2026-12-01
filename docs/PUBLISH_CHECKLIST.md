# Publication Checklist

This checklist distinguishes the public v0.3.1 pre-release from later host-compatibility and stable-release claims.

## Public v0.3.1 pre-release

- [x] Owner selected Apache-2.0; complete canonical license text is in `LICENSE`.
- [x] Copyright attribution is recorded in `NOTICE`.
- [x] Exact implementation candidate passed Gemini independent re-audit; one Low observation (V31-001) is documented in `docs/CANDIDATE_STATUS.md`.
- [x] README, changelog, security-reporting route, support route, and host limitations are documented.
- [x] Creator QA recorded 127 unique acceptance scenarios and 49 executable validator mappings.
- [x] Owner designated the existing public repository `lowlevelbtw/LOOP` as the publication target and authorized replacing its current `main` tree with this Orchestrator skill.
- [x] Verify the new `main` commit and complete remote tree; 47 files are present and the former `loop-audit` / `project-docs` paths are absent from the current tree. Git history and other branches were not rewritten. Commit: `2a9f51661e1672d73c92b9dbe9dc5393f40a5de6`.
- [ ] Enable GitHub private vulnerability reporting in repository settings, then verify the reporting path described in `SECURITY.md`.
- [x] Confirm GitHub Actions CI passes on Python 3.11, 3.12, and 3.13 from the pushed commit.
- [ ] Create the `v0.3.1` GitHub pre-release from the verified commit and attach the matching release archive and checksum file.

## Host compatibility certification — separate, not required to publish this pre-release

- [ ] Test exact supported versions/configurations of Claude Code, Codex CLI, and Antigravity CLI. All currently remain NOT RUN.
- [ ] For each host, record skill discovery, tool permissions, delegation, persistence, cancellation, fallback behavior, acceptance IDs, artifacts, and limitations.
- [ ] Test Gemini CLI only where a supported legacy/enterprise environment is available; do not present it as the default Google consumer CLI.
- [ ] Update `host-adapter-matrix.md` only from reproduced evidence. Documentation alone is not a live test.

## Stable-release gate

- [ ] Resolve or explicitly carry forward V31-001 with a targeted change, regression coverage, and independent review.
- [ ] Complete host validation for every host that will be advertised as supported, or keep the support claims explicitly limited.
- [ ] Re-run all tests and regenerate the archive and SHA-256 manifest from the exact release tree.
- [ ] Owner approves the exact commit, tag, and stable-release claims.

## Release claims

The v0.3.1 public pre-release may be published with host tests marked NOT RUN. Do not describe it as stable, host-certified, a sandbox, a process supervisor, or proof that external actions occurred. The validator checks persisted records and consistency only.