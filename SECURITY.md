# Security Policy

## Supported Versions

Security fixes are applied to the latest released major version.

| Version | Supported |
|---|---|
| 1.x | Yes |
| < 1.0 | No |

## Reporting A Vulnerability

Use GitHub private vulnerability reporting for
`luquimbo/claude-code-for-codex`. Do not open a public issue when a report could
expose source code, credentials, authentication state, prompts, transcripts, or
session artifacts.

Include affected versions, operating system, synthetic reproduction steps, the
expected boundary, the actual behavior, and a suggested mitigation when known.
Never attach real credentials or private repository content.

## Text and document work

Chat mode passes the brief and explicitly selected UTF-8 documents to the local Claude CLI. Filesystem, shell, browser and MCP tools are disabled for these calls. This mode uses CLI controls. It does not provide OS-level isolation. Check text for sensitive data even when a filename passes the input filters. Use a private directory for `CODEX_HOME`.

## Git Reviewer Boundary

Reviewer sessions expose only `Read`, `Grep`, and `Glob`. Bash, edit, and write
tools are unavailable. The prepared packet is still sent to the configured
Claude provider. Users remain responsible for provider policy and tracked diffs
that may contain secrets.

## Git Executor Boundary

Executor sessions intentionally allow Claude to edit project files and run local
tools. They use permission mode `auto`, never bypass permission checks, deny
known direct forms of Git mutation commands, and verify the active branch,
`HEAD`, Git refs, and disappearance of pre-existing dirty paths afterward.
A run may remove paths it created itself if their content is unchanged since its last turn.
Content changes to paths that were already dirty are surfaced as warnings for
Codex verification because they can also be legitimate delegated edits.

This is not an operating-system sandbox. Claude Code runs on the user's machine,
inherits trusted project instructions and configured integrations, and can
modify the active checkout. Git deny patterns are defense in depth rather than a
complete command parser; alternate executable or shell forms may bypass an
individual pattern, and not every remote push is observable from local state.
Use execution only in trusted repositories, inspect all changes, and keep
external or production actions subject to explicit user authorization and
Claude's permission classifier.

On Windows, `.cmd` and `.bat` Claude launchers are rejected because Python may
invoke them through `cmd.exe`, where untrusted branch-derived arguments can cross
the intended argv boundary. Use a native executable or Python entry point.

## Stored Data

Prompts, raw output, readable results, session IDs, and Git snapshots are stored
outside the repository under `$CODEX_HOME/claude-code-for-codex/` by default and
use private filesystem permissions where supported. Diagnostics omit account
email, organization identifiers, credentials, and tokens.
