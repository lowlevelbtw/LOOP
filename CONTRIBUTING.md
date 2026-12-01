# Contributing to LOOP

Thank you for considering a contribution. This project prioritizes evidence discipline, safe recovery, narrow changes, and honest capability claims.

## Before changing code

1. Read `SKILL.md` and the relevant reference documents.
2. Reproduce the reported issue against the current branch.
3. Identify the smallest complete change. Preserve approved Stage 2/3 baselines and unrelated behavior.
4. Add a regression test and, where relevant, an acceptance-scenario mapping.
5. Update documentation only where the behavior or public contract changes.

## Development

- Runtime validator: Python standard library only.
- Development test dependencies: `requirements-dev.txt`.
- Tests: `python -m unittest discover -s tests -p 'test_*.py' -v`.
- Syntax check: `python -m compileall -q scripts tests`.
- Schema files use JSON Schema Draft 2020-12.

Do not add network access, subprocess execution, or third-party imports to `scripts/validate_state.py` without a separately reviewed architecture change.

## Pull requests

Include: problem statement, reproduction steps, minimal diff summary, tests run with exact commands/results, affected acceptance IDs, migration/compatibility impact, and known limitations. Never claim a live host test unless it was run on the named host version and configuration.

Do not include real credentials, private state files, user data, or secret-bearing logs in issues, fixtures, or pull requests. Use synthetic fixtures.