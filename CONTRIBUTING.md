# Contributing

Thank you for helping improve Claude Code for Codex.

## Development Setup

Requirements:

- Python 3.10 or newer
- Git
- `uv` for reproducible, isolated developer tools

To try your checkout, install its local marketplace in a separate Codex profile. Keep test credentials and real conversation artifacts out of the checkout.

```bash
codex plugin marketplace add "$PWD"
codex plugin add claude-code-for-codex@claude-code-for-codex
```

Run the offline suite from the repository root. It uses a synthetic Claude executable and disposable repositories.

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_*.py' -v
uvx ruff check --no-cache scripts tests
uvx ruff format --no-cache --check scripts tests
uvx bandit -q -r scripts
```

The runtime itself must remain standard-library only. Development tools may be
fetched with `uvx`; do not add runtime dependencies without a strong portability
reason.

## Design Rules

- Keep reviewer sessions read-only and fail closed if the installed CLI cannot enforce that boundary.
- Keep executor sessions on permission mode `auto`, deny dangerous Git state transitions, and never expose a bypass-permissions path.
- Detect CLI capabilities at runtime. Do not gate behavior on a hard-coded Claude CLI version.
- Never silently substitute a requested model, effort, target, repository, branch, or task scope.
- Treat review and execution artifacts as sensitive.
- Verify every normalized Claude finding against the live checkout before presenting it as actionable.
- Verify delegated output and filesystem changes before presenting execution as complete.
- Add regression tests for behavior, permission boundaries, session resumption, and failure classes.

## Pull Requests

Keep pull requests focused. Include:

- the user-visible behavior change;
- tests for the success and failure paths;
- documentation and changelog updates when the contract changes;
- confirmation that tests, Ruff, and Bandit pass.

Do not include credentials, real session artifacts, customer code, or local Codex state.

## Commit Messages

Use Conventional Commits, for example:

```text
feat(scope): support explicit commit ranges
fix(security): exclude untracked credential files
docs: clarify marketplace installation
```
