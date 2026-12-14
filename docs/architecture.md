# Architecture

Claude Code for Codex has two public layers.

1. `skills/delegate-claude/SKILL.md` handles implementation. `skills/review-claude/SKILL.md` handles independent read-only checks. Both require Codex verification and share `skills/shared/coordination.md`.
2. `scripts/claudeforcodex.py` owns CLI discovery, private artifacts, subprocess supervision and workflow commands.

The runtime uses the Python standard library and supports Python 3.10+.

## Chat folders

`scripts/chat_mode.py` handles ordinary directories and explicit `--chat` requests. A Git worktree with no HEAD or a nested directory stays subject to Git checks by default. A chat run binds to the resolved directory, Codex thread, CLI configuration, Claude session and explicit source list. It uses the shared supervisor with a fingerprint of the selected documents in place of Git state. A turn stores its own brief, command metadata, raw events and readable result. Private records are stored under the user's Codex home.

Both chat roles disable shell, file access tools, hooks, slash commands, browser and MCP integrations for the assignment. Safe mode and subscription authentication are required. Claude returns text or a structured assessment. The supervisor rejects unexpected tools reported in the CLI startup event. This is CLI-level isolation. No operating system sandbox is implied. Changed source bytes invalidate approval. Fresh feedback with an explanation is required to review an updated source. Codex owns any authorized materialization of the result.

## Coordinated turns

`scripts/coordinate.py` is the chat-facing entrypoint. It calls the existing supervisor in process and passes a scoped brief on stdin. A Git run binds to the current Git root, checkout, initial HEAD and Codex thread. Feedback and verification require the last invocation ID and the fingerprint of the observed Git state. The shared execution lock serializes decisions and feedback with other plugin writers. Third-party writers still require coordination.

`awaiting_codex_review` means the worker finished. A decision stores Codex's inspection and checks under `decisions/`, keyed by turn. A further turn requires a fresh inspection. A changed checkout invalidates a stale decision. Unstaged changes can be reviewed again with a new fingerprint and an explicit explanation. Branch, HEAD or index mismatches block continuation. A review's latest structured reply replaces previous findings, including an empty list. Earlier raw replies remain private and available.

Execution may modify dirty files. The report identifies these overlaps for independent inspection. Index checks compare tracked stage entries before and after each call. Shell denials, Git fingerprints and a prompt contract are defense in depth. They cannot prevent arbitrary shell effects, capture ignored assets or prove who made concurrent changes. The coordinator never runs an instruction extracted from Claude output.

Authentication requires a positive login and a recognized Claude.ai subscription, both in diagnostics and before launch. Provider or token overrides, uncertain authentication and failed probes block dispatch. Weekly exhaustion is reported using `claude-spend-limit`. Never auto-retry a quota failure.

A launch checks continuity and authentication and takes the checkout's model lock before changing the run. A refusal at that stage is recorded separately and leaves the last turn as it was. Timeouts, cancellations, quota, login and execution errors after launch produce `recoverable` if the session was observed and branch, HEAD, index and protected files are intact. A violation always takes precedence over the transient error.

The run stores fingerprints of paths that first became dirty during its own turns. Claude may later remove those paths while their content still matches the end of its previous turn. Paths that were dirty earlier, or were edited between turns, stay protected. A concurrent writer that creates a file during a turn cannot be told apart from Claude.

`continue-commit` replaces the baseline only for one direct child commit whose files match the content recorded with the accepted decision. `continuity_error` itself has no exception for changed HEADs.

Plan mode stays active for reviewers as a read-only control. The prompt clarifies that the structured report is the deliverable, because some CLI versions add planning instructions to that mode.

## Task Selection And Context

The coordinator omits model and effort flags unless the user supplies a task override or an explicit plugin environment override. Unset fields are null. Native settings stay under Claude Code's control, including for future models. Explicit effort also sets `CLAUDE_CODE_EFFORT_LEVEL` only for the child process. Follow-ups keep any recorded overrides and otherwise let the CLI resume its session.

The [context preference](cli.md#context) selects a handoff, selected messages, full conversation or a choice on each new task. The coordinator accepts user and assistant messages only with an explicit sharing attestation and the matching thread identifier. It requires an additional completeness attestation for full history. Codex must verify consent, coverage and redaction. The Python runner cannot query the host transcript or determine what was omitted. It passes the JSON once on stdin and records mode, message count and encoded size in a private `handoff.json`. Feedback reuses the session without replaying the transcript.

Codex supplies the objective, decisions, authorized scope, relevant paths,
references and acceptance criteria. Design work includes existing components
and approved visuals. Media work includes inputs, edit instructions, required
tools and deliverable formats. Codex checks the result and sends corrections to
the same Claude session.

The execution workflow uses `--minimal-context` for bounded new tasks that need
built-in tools. This opt-in CLI flag passes `--strict-mcp-config` and
`--disable-slash-commands`, reducing inherited tool/skill catalog overhead.
Permission settings, hooks and repository instructions continue to apply.
Existing CLI callers and adopted sessions retain their integration behavior by
default. Follow-ups store the selected mode and accept an explicit change.

## Process Supervision

Short CLI diagnostics capture stdout and stderr in temporary regular files.
Capability detection uses complete live help output.

Model calls share a file-backed supervisor. It passes the prompt through a
file, writes raw output and stderr from process startup, processes bounded
stream-json events and publishes atomic progress. The final result is
normalized into the existing JSON artifact format for downstream readers.

Each invocation has a unique identifier, private logs, before/after snapshots
and a terminal state. New and resumed print-mode calls require a complete
successful result envelope confirming the expected Claude session ID. Review
results also require the expected findings structure. Partial output remains
available after failure, timeout or interruption.

A model lock keyed by the resolved worktree root serializes both workflows in one
checkout across artifact directories under the same `CODEX_HOME`. Linked worktrees
have different roots, so their runs can overlap. Chat-only runs also take a shared
chat lock and run one at a time. Session and checkout locks protect decisions and
feedback. These locks complement the repository's existing leases.

A `model-invocation` directory from a version before 1.6.0 blocks every run. Its
writer could be in any checkout. Earlier versions do not check the new locks.

Cleanup targets the worker's owned process group. An unconfirmed writer retains
its lock for inspection, which leaves other checkouts available. On Windows, cancellation uses `taskkill /T` while the
owned parent remains live. Normal-exit descendant cleanup needs validation on
Windows before making the same process-tree claim as on POSIX.

Progress records the supervisor PID. Status and watch project an interrupted
state when the operating system proves that supervisor is absent. They retain
the artifacts and locks so an orphaned Claude writer can be inspected before
recovery.

## Visible Conversation

`watch <run-dir>` reads the saved conversation and progress in bounded chunks.
It sanitizes terminal control characters, handles split UTF-8 sequences and
exits on a terminal invocation state. The viewer can be reopened independently
of the worker. `cancel <run-dir>` records an invocation-scoped request consumed
by the supervising process, which preserves the partial output.

Codex opens the current chat's terminal through supported host tools. The skill
uses a supported command launch or verified attachment when available. Hosts
that expose only terminal opening and reading require the user to paste the
provided viewer command. A managed subprocess ID or Claude session UUID alone
cannot establish the app-terminal binding.

## Review Flow

The reviewer prepares a packet for the current task's local ref, commit range
or working-tree changes. It excludes secret-like untracked files, symlinks,
large binaries and generated caches.

Prompt review requires runtime support for restricted mode, strict MCP
configuration, disabled hooks and the fixed `Read,Grep,Glob` tool set. Managed
policy continues to apply. Before/after fingerprints detect repository writes.
A missing control, invalid result or changed repository produces a failure.
Codex verifies findings against the live files and supplied visual evidence.

Existing review preparation, follow-up, normalization and triage artifacts
remain available. The skill selects prompt review to apply the explicit
model, effort and tool controls. The older low-level ultrareview command keeps
its CLI-dependent behavior.

## Execution Flow

Execution records the active checkout and HEAD, sends a bounded task with
Claude `auto` permissions and retains its explicit session UUID. It supports
detached HEAD at its starting commit. Known direct Git mutations remain denied,
and the prompt carries the user's authorization and repository constraints.

After every invocation, checks protect the current branch, HEAD and pre-existing
dirty paths, except unchanged paths the run itself created. Content changes on previously dirty paths require Codex inspection.
Other Git ref movements produce a warning because multiple worktrees share refs.
These checks complement Claude permissions and subsequent Codex verification.

## Continuity And Authentication

`execute --resume` validates a UUID or explicit local transcript against its
latest main-session working directory and branch. Follow-ups retain that
transcript, configuration directory and task selection. Original session model
and effort settings are preserved when adopting a conversation without explicit
overrides. Prior session instructions remain historical context.

Claude Code owns subscription login. The plugin checks Claude.ai authentication
and reports conflicting credential or provider overrides using names only.
It stores the configuration directory and session identity privately. The user
can change accounts with native CLI logout/login between invocations and then
resume the same local session. Availability of a model or integration is checked
against the active account. Sandbox credential-access failures require checking
the permitted host context before concluding that the user is logged out.

## Private Artifacts And Compatibility

Execution and review artifacts live below
`$CODEX_HOME/claude-code-for-codex/{executions,reviews}` by default. Plugin-owned
directories use `0700` and files use `0600` where supported.

Artifacts include metadata, prompts, diagnostic reports, raw JSONL, stderr,
normalized JSON, readable results, conversation logs, progress, snapshots and
follow-ups. Logs remain local and private. Authentication diagnostics retain
only allowlisted status fields.

Existing command names and success-path stdout remain compatible. The artifact
directory is announced early on stderr. Legacy saved results remain readable.
The status and viewer commands expose bounded output for Codex inspection.
