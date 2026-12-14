# Releasing

1. Update `PLUGIN_VERSION` in `scripts/claudeforcodex.py`.
2. Update `.codex-plugin/plugin.json` with the same SemVer value.
3. Move changelog entries from `Unreleased` into the dated release.
4. Run tests and static checks on a clean tree.
5. Validate and package both skills with the skill-creator utilities. Both need `skills/shared/coordination.md` and `scripts/`, so install the whole plugin rather than a standalone `.skill` file.
6. Validate local marketplace installation in an isolated `CODEX_HOME`.
7. Commit with `chore(release): prepare vX.Y.Z`.
8. Create an annotated `vX.Y.Z` tag.
9. Push the commit and tag only after explicit maintainer approval.
10. Create a GitHub release from the matching changelog section.

Release checks:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_*.py' -v
uvx ruff check --no-cache scripts tests
uvx ruff format --no-cache --check scripts tests
uvx bandit -q -r scripts
python3 -m json.tool .codex-plugin/plugin.json >/dev/null
python3 -m json.tool .agents/plugins/marketplace.json >/dev/null
python3 ~/.agents/skills/skill-creator/scripts/quick_validate.py skills/delegate-claude
python3 ~/.agents/skills/skill-creator/scripts/quick_validate.py skills/review-claude
```
