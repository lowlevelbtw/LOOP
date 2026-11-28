# LOOP

LOOP (`loop-audit`) independently reviews existing work, preserves what is sound, and helps make safe, evidence-backed corrections across code and non-code projects.

## Install

Copy only `loop-audit/` into your agent's skills directory:

- **Claude Code:** `~/.claude/skills/loop-audit/` — invoke `/loop-audit` (`/loop` is built in).
- **Gemini CLI:** `~/.gemini/skills/loop-audit/` — run `/skills list`, then ask Gemini to use `loop-audit`.
- **Codex CLI:** `~/.agents/skills/loop-audit/` — invoke `$loop-audit` or select it with `/skills`.

## Preview status

**Preview release — local unit tests passed (27/27); live Claude Code, Gemini CLI, and Codex CLI validation is still NOT RUN.** No live host compatibility claim is made.

See [`project-docs/README.md`](project-docs/README.md) for script usage, manual tests, and validation details.

## License

MIT. See [`LICENSE`](LICENSE).

**Copyright © 2026 Ritvik Raj.**
