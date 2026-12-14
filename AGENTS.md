# Claude Code for Codex Agent Guide

This repository contains a public Codex plugin with two Claude Code workflows:
read-only review and bounded execution in a Git checkout or an ordinary chat folder.

## Read Order

1. `README.md`
2. `docs/architecture.md`
3. `skills/delegate-claude/SKILL.md` and `skills/review-claude/SKILL.md`
4. `scripts/coordinate.py`, `scripts/chat_mode.py` and `scripts/claudeforcodex.py`
5. The offline tests in `tests/`

## Shared Contracts

- Keep the runtime Python standard-library only and compatible with Python 3.10+.
- Detect Claude CLI capabilities at runtime; do not gate behavior on version strings.
- Never silently substitute a requested model, effort, target, repository, or branch.
- Treat prompts, transcripts, session IDs, repository state, and output as sensitive.
- Never persist identifying Claude authentication metadata or credentials.
- Preserve specific failure classes, partial output, and private artifacts.
- Use subprocess argv arrays with shell execution disabled.

## Chat Contract

- Accept only the brief and explicit documents in ordinary folders. Keep CLI tools disabled.
- Bind feedback to the same thread, source list, configuration directory and Claude session.
- Recheck changed inputs before recording acceptance. Preserve the original files.

## Reviewer Contract

- Keep Claude strictly read-only and fail closed if safe tool controls are unavailable.
- Expose only `Read`, `Grep`, and `Glob`; never expose Bash or write/edit tools.
- Never auto-include secret-like untracked files, credentials, keys, or symlinks.
- Require Codex to verify every finding against the live checkout.

## Git Executor Contract

- Use Claude permission mode `auto`; never use bypass permissions.
- Work in the active checkout and branch. Fail closed across branch changes.
- Treat Git controls as defense in depth: maintain direct mutation deny patterns, preserve prompt and permission boundaries, and verify branch, `HEAD`, refs, and pre-existing dirty paths after execution.
- Reject Windows `.cmd` and `.bat` Claude launchers; use native or Python entry points.
- Preserve pre-existing user changes and Codex authorization boundaries.
- Persist the Claude session ID, raw output, readable result, before/after state, follow-ups, and transient follow-up rejections.
- Surface content changes to pre-existing dirty paths as safety warnings instead of hard failures.
- Require Codex to inspect the live result before declaring completion.

## Verification

Run before committing:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_*.py' -v
uvx ruff check --no-cache scripts tests
uvx ruff format --no-cache --check scripts tests
uvx bandit -q -r scripts
python3 -m json.tool .codex-plugin/plugin.json >/dev/null
python3 -m json.tool .agents/plugins/marketplace.json >/dev/null
```

Test the oldest supported Python version when platform or runtime behavior changes.

## Change Management

- Add regression tests for behavior, permissions, branch invariants, and failure classes.
- Update the unified skill and public docs when their workflow changes.
- Update `CHANGELOG.md` for user-visible changes.
- Keep `PLUGIN_VERSION` and `.codex-plugin/plugin.json` aligned.
- Validate and package the unified skill with the skill-creator utilities.
- Use Conventional Commits.
- Do not commit generated session artifacts, packaged `.skill` files, caches, credentials, or private code.
