# Changelog

All notable changes to this project are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project follows [Semantic Versioning](https://semver.org/).

## Unreleased

### Changed

- Add an opt-in brief status response for recovery without replaying the worker output.
- Both skills now recommend completion events, longer waits and recovery of the existing run to avoid duplicate work.

## 1.6.0 — 2026-12-14

### Added

- Delegations and reviews in different Git worktrees can run at the same time.

### Changed

- The model lock covers one checkout instead of the whole `CODEX_HOME`. The same checkout and the same Claude session remain exclusive. Chat-only runs still run one at a time.
- A lock retained for an unconfirmed writer blocks only its checkout. If the run was chat-only, it also blocks other chat-only runs.
- A `model-invocation` lock left by an earlier version blocks every run until its writer is verified. Earlier versions do not recognize the new locks, so update every Codex session before running in parallel.

## 1.5.0 — 2026-12-14

### Added

- Resume the same Claude session after a timeout, cancellation, quota, login or execution error. Feedback needs an explicit `recovery` note and passes the usual thread, branch, HEAD and index checks.
- `continue-commit` moves an accepted run to one approved commit after verifying its parent and content.
- Each result includes a one-line `turn_summary`, a concrete `next_action` and a `sent` receipt for that turn. Reviews report the resolved target, file count, truncation and omitted files.
- Feedback accepts `context`, `acceptance` and `evidence`.

### Changed

- The coordinator rejects unknown JSON fields and names them before calling Claude.
- A successful turn with denied tool calls is now a warning for Codex to check.
- Automatic review skips the remote copy of the current branch. It fails with `empty-review-target` if the base leaves no changes.
- Reviewer prompts state that the structured report is the deliverable, with no plan file or plan approval.
- Both skills read their common rules from `skills/shared/coordination.md`.

### Fixed

- Feedback sent while another run holds the Claude lock keeps the previous turn intact.
- Claude can remove or revert its own uncommitted changes in a later turn. Earlier user changes and files edited between turns stay protected.
- Timeouts and quota errors no longer hide a changed branch, HEAD, index or protected file from the same turn.
- Chat files such as `design-tokens.json` and `secretaria.md` are accepted. Credential names remain blocked.
- Interrupting preflight or finalization releases the plugin's locks.

## 1.4.0 — 2026-12-14

### Added

- Both skills support a detailed handoff, selected messages, full visible conversation or a prompt on each new task. A shared preference can be saved or overridden per task.
- Explicit scope, thread and completeness checks before sharing messages. Private handoff receipts show mode, message count and byte count.
- Examples and verification guidance for software development, analysis and general tasks in English and Spanish.

### Changed

- New tasks inherit Claude Code model and effort preferences. The mandatory menu and pinned model are gone. Explicit overrides still work independently.
- Both skills offer help changing Claude Code preferences. Feedback resumes the same session without resending the chat.

## 1.3.0 — 2026-12-14

First public distribution. Earlier entries describe local development versions.

### Added

- Add an opt-in brief status response for recovery without replaying the worker output.
- Both skills now support non-Git chats, explicit text inputs, same-session feedback and independent verification. Use `--chat` inside a checkout for text-only work.

- Two selector entries, **review-claude** for independent inspection and **delegate-claude** for implementation and feedback.

- A chat coordinator for scoped review, implementation, same-session feedback and separate Codex decisions. It reports file overlaps and invalidates stale decisions when the checkout changes.
- Offline integration tests for review, implementation, feedback, user preferences, approval and failure paths.

### Changed

- Subscription mode now requires a confirmed Claude.ai subscription and recognizes weekly limits.
- Follow-ups check thread, checkout and HEAD. The runner detects staged changes and excludes common credential filenames from tracked patches.
- Review follow-ups replace the current findings, preserving earlier raw output and readable responses for audit.

### Fixed

- Drain the final Claude event after process exit, including when the writer finishes during an empty read. This prevents intermittent false reports of unconfirmed sessions.

- Query supervisor status safely on Windows and support nested UTF-8 documents with portable relative paths.
- Detect interrupted supervisors in the coordinator and test marketplace identity, versions and both skill entry points.

## 1.2.0 - 2026-11-17

### Changed

- Consolidated execution and review into the single `delegate-to-claude` skill, including continuation, model selection and the chat terminal viewer.
- Replaced the `claudeforcodex-execute` and `claudeforcodex-reviewer` skill entrypoints. Existing CLI commands and saved execution/review sessions remain supported.

## 1.1.0 - 2026-11-17

### Added

- Incremental private Claude event logs, a readable conversation viewer, invocation status and cooperative cancellation.
- A shared one-invocation lock across execution and review, with owned process cleanup.
- Numbered model and lettered effort menus, with Opus 5.5 Medium as the default for new tasks.
- Opt-in minimal context for bounded tasks, with inherited integrations available when needed.
- Read-only interrupted-supervisor detection and bounded artifact reads.

- `execute --resume` adopts an existing local Claude Code conversation by UUID or absolute transcript path, with explicit worktree/branch validation and session-ID verification.
- Session and checkout locks prevent concurrent plugin executor calls; interrupted locks fail closed.
- Follow-ups retain the source transcript and configuration directory while allowing a normal CLI account switch in that directory.

### Fixed

- File-backed CLI diagnostics preserve complete help output.
- Structured terminal results must confirm the expected session and a successful outcome.
- Follow-ups retain selected model and effort, including the child-process effort environment.
- Reviewer tools, MCP configuration and hooks are isolated using current CLI controls.
- Concurrent changes to unrelated Git refs produce inspection warnings.

- Resuming existing conversations no longer applies the plugin's new-session model and effort defaults.
- Executor JSON error responses and mismatched session IDs are not reported as successful.
- Aligned executor skill model guidance with runtime defaults.

## 1.0.1 - 2026-07-11

### Fixed

- Preserved one-shot review doctor blockers through finalization.
- Kept rejected execution follow-ups separate from prior successful session state.
- Discovered review bases from upstream, `origin/HEAD`, configured defaults, and common branch conventions.
- Rejected unsafe Windows `.cmd` and `.bat` Claude launchers and sanitized Claude session names.

### Security

- Expanded direct Git mutation deny patterns and added post-run verification of branch, `HEAD`, refs, and removed pre-existing dirty paths.
- Added hash-based warnings when delegated work changes content that was already dirty before execution.
- Clarified that execution controls are defense in depth rather than an operating-system sandbox or complete command parser.

## 1.0.0 - 2026-07-11

### Added

- Added `claudeforcodex-execute` for arbitrary Fable task delegation on the active Git branch.
- Added resumable Claude execution sessions with private raw output, readable results, before/after Git snapshots, and machine-readable status.
- Added Claude `auto` permission-mode capability detection and explicit denial of branch-changing, destructive, commit, and push Git commands.
- Added execution regression coverage for active-branch operation, session resumption, output handoff, and branch mismatch.

### Changed

- Renamed the plugin to `claude-code-for-codex` with the public name Claude Code for Codex.
- Renamed the reviewer skill to `claudeforcodex-reviewer`.
- Renamed the shared runner to `scripts/claudeforcodex.py`.
- Moved private artifacts under `$CODEX_HOME/claude-code-for-codex/`.
- Renamed public configuration variables to `CLAUDEFORCODEX_MODEL`, `CLAUDEFORCODEX_EFFORT`, and `CLAUDEFORCODEX_CLAUDE_BIN`.

### Breaking

- Installation now uses `claude-code-for-codex@claude-code-for-codex`; the previous `claude-reviewer` plugin ID and reviewer skill name are replaced.

## 0.5.3 - 2026-07-11

### Fixed

- Cleared stale failure metadata and blocker artifacts after a successful follow-up retry, matching primary review retries.

## 0.5.2 - 2026-07-11

### Fixed

- Preserved specific subprocess failure classes and blocker details when finalization encounters partial non-JSON output.
- Kept rejected low-level target overrides transient so a valid prepared packet remains reusable.
- Cleared stale failure metadata and blocker artifacts after a successful retry.

## 0.5.1 - 2026-07-11

### Fixed

- Removed Bash from Claude review sessions so degraded CLI capability paths remain strictly read-only.
- Classified review and follow-up timeouts while preserving partial output and blocked artifacts.
- Reordered and narrowed CLI failure heuristics to avoid false auth and spend-limit diagnoses.
- Normalized Markdown findings embedded in JSON result envelopes.
- Preserved permissions on pre-existing explicit artifact roots while protecting plugin-created directories.
- Rejected invalid or mismatched low-level `run --target` overrides.
- Added the standard `%APPDATA%\\npm` Claude CLI fallback on Windows.

### Added

- Regression coverage for every Fable review finding, successful follow-ups, and the one-shot review pipeline.

## 0.5.0 - 2026-07-11

### Added

- Git-backed Codex marketplace metadata for public installation.
- Cross-platform Python test stub and CI coverage for Linux, macOS, and Windows.
- Public contribution, security, architecture, and release documentation.
- Private artifact permissions and a portable Claude executable resolver.

### Changed

- Review artifacts now default to `$CODEX_HOME/claude-reviews/` instead of the reviewed repository.
- Explicit targets must resolve to local Git refs or ranges before a review can start.
- Standard repository context no longer includes `MEMORY.md` or `LEARNINGS.md` automatically.

### Security

- Secret-like untracked files, credentials, private keys, and symlinks are excluded even when all untracked files are requested.
- Authentication diagnostics retain capability status without persisting account email or organization identifiers.
- Review directories and artifacts use private filesystem permissions where supported.

## 0.4.0 - 2026-07-11

### Added

- Pinned `claude-fable-5` and `high` defaults with explicit user confirmation.
- Current-task review scoping across commit ranges and working-tree changes.
- Codex Desktop fallback discovery for common Claude CLI installation paths.

### Fixed

- Python 3.14 test cleanup race.
- Source and installed marketplace cache drift.

## 0.3.0 - 2026-07-04

### Added

- Runtime model and effort discovery.
- Capability-based Claude CLI detection and read-only prompt execution.
