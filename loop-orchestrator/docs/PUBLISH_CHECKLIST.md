# Publication and release checklist

## Public v0.3.1 pre-release

- [x] Owner selected Apache-2.0; full license and attribution are included.
- [x] Exact implementation candidate passed Gemini independent re-audit; Low observation V31-001 is documented in `CANDIDATE_STATUS.md`.
- [x] The public `main` branch contains the Orchestrator as the only active product tree.
- [x] Root README uses a presentation-focused landing page; implementation lives in `loop-orchestrator/`.
- [x] GitHub Actions CI passes on Python 3.11, 3.12 and 3.13.
- [ ] Create the `v0.3.1` GitHub tag and pre-release from the exact verified commit; attach the package archive and checksum.
- [ ] Enable GitHub private vulnerability reporting and verify the route in `SECURITY.md`.

## Host compatibility — separate from publishing the public pre-release

- [ ] Test exact supported versions/configurations of Claude Code, Codex CLI and Antigravity CLI. All remain NOT RUN.
- [ ] For each host, record skill discovery, tool permissions, delegation, persistence, cancellation, fallback behavior, acceptance IDs, artifacts and limitations.
- [ ] Test Gemini CLI only where a supported legacy/enterprise environment is available.
- [ ] Update `host-adapter-matrix.md` only from reproduced evidence.

## Stable-release gate

- [ ] Resolve or explicitly carry forward V31-001 with a targeted change, regression coverage and independent review.
- [ ] Complete host validation for every host advertised as supported, or keep claims explicitly limited.
- [ ] Re-run all tests and regenerate the archive and SHA-256 manifest from the exact release tree.
- [ ] Owner approves the exact commit, tag and stable-release claims.

## Release claims

The v0.3.1 public pre-release may exist with host tests marked NOT RUN. Do not describe it as stable or host-certified, a sandbox, a process supervisor, or proof that external actions occurred. The validator checks persisted records and consistency only.