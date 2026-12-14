# CLI reference

For normal use, invoke a [skill from Codex](../README.md). The examples below document the commands that Codex runs. Replace `$PLUGIN` with the absolute directory of the installed plugin. Run the coordinator from the task directory.

## Coordinator

The preferred entrypoint in Codex is `scripts/coordinate.py`. The lower-level commands below remain available for compatibility. Run the coordinator from the Codex task folder (the worktree root for code), with a real `CODEX_THREAD_ID` supplied by Codex. It accepts a single JSON request on stdin. Model selection stays with the task. Never put credentials in the request.

```bash
python3 "$PLUGIN/scripts/coordinate.py" review --target HEAD <<'REQUEST'
{"task":"Review total()","context":"Zero is a valid total.","scope":"pricing.py only","acceptance":"Report concrete evidence for failing cases.","preserve":"Public function name"}
REQUEST
```

Use `execute` instead of `review` and omit `--target` for implementation. The returned JSON includes the complete response, the private run path, the turn and workspace identifiers, changed paths, touched pre-existing changes, warnings and state. Keep them private. `status --run "$RUN"` retrieves current state and output without invoking Claude. `feedback --run "$RUN"` takes `turn`, `workspace`, `source` (user or codex), `feedback` and optional `preserve`, `changes_since`, `context`, `acceptance`, `evidence` and `recovery`. It resumes the original role and Claude session.

`verify --run "$RUN"` records the matching `turn`, `workspace`, `verdict` (accepted, needs_changes or waiting_user), `inspection` and `checks`. Accepting a review requires one ordered triage decision with evidence per finding. If the checkout changed since the turn, inspect it and supply `changes_since`. See the [skill](../skills/delegate-claude/SKILL.md) for examples.

The runner compares Git-visible state and records evidence supplied by Codex. It cannot establish the truth of a test claim or inspect ignored outputs for you. Review generated media separately. Never treat a local decision as permission to publish or deploy. The CLI must confirm a Claude.ai subscription. Account capacity is only known from the response, and a usage limit stops the loop.

### Results, failures and recovery

Every coordinated result includes `turn_summary`, `next_action` (`kind` and `detail`) and `sent` (field names and bytes for that turn). Requests with unrecognized fields fail with `unknown-fields: <names>` before Claude is called.

| Result | Meaning | Next step |
| --- | --- | --- |
| `rejected_feedback` | Claude never received the message, for example `claude-busy`. The previous turn is intact. | Follow its `next_action` and resend. |
| `state: recoverable` | A timeout, cancellation, quota, login or execution error interrupted the turn. | Inspect partial edits, run `status` and send feedback with `recovery`. |
| `state: blocked` | A protected condition changed or the session could not be confirmed. | Inspect. `recovery` does not override it. |

```json
{"turn": "<turn>", "workspace": "<workspace>", "source": "codex", "feedback": "Finish the remaining test", "recovery": "The limit reset. pricing.py has the partial edit, reviewed and safe to continue."}
```

`review` without `--target` compares with the default branch. It skips the remote copy of the current branch and fails with `empty-review-target` if there is nothing to review. `review_target` returns the base, its source, file count, truncation and omitted untracked files. To inspect existing code in a clean checkout pass `--target HEAD` and name the files in the brief.

### Continue after a commit

`continue-commit --run "$RUN"` takes `turn`, `workspace` (from a fresh `status`), `commit` (full hash), `approval` and `inspection`. The latest turn must have an `accepted` decision recorded by 1.5.0 or later. The commit must be the only child of the recorded HEAD on the same branch and contain accepted files with identical content. Nothing may be staged, and remaining changes must match the accepted state. The command updates private run metadata. It never commits or pushes. Other histories require a new run.

### Chat example

Outside a repository, or with `--chat` inside one, pass the source text in `context`. Use `files` only for explicitly selected materials.

```bash
python3 "$PLUGIN/scripts/coordinate.py" review --chat <<'REQUEST'
{"task":"Check the invitation","context":"The workshop lasts 45 minutes. The draft says one hour.","scope":"Only this text","acceptance":"List factual mismatches and quote the evidence."}
REQUEST
```

`files` accepts up to 20 separate UTF-8 files under the task directory, totaling at most 180,000 bytes. Allowed extensions are `.txt`, `.md`, `.markdown`, `.csv`, `.tsv`, `.srt`, `.vtt`, `.json`, `.html`, `.xml` and `.rst`. Prefer relative paths with forward slashes. Hidden paths and links are rejected. Review selected text for sensitive content before submitting it. When source bytes change, inspect the change and request a fresh turn with `changes_since`.

## Context

Ask either skill to save a preference or use these commands. They never contact Claude. The preference is shared by both skills for the current Codex home, stored in `$CODEX_HOME/claude-code-for-codex/context.json`. Use `handoff` to reset it.

```bash
python3 "$PLUGIN/scripts/coordinate.py" context
python3 "$PLUGIN/scripts/coordinate.py" context --default-context ask
```

The effective order is the request's `context_mode`, the saved choice, then `handoff`. The `doctor` result includes `default_context`. The following rules apply to new `execute` and `review` requests in either workspace.

- `handoff` sends the task-specific brief. Omit `messages` and all sharing fields.
- `ask` waits for a choice. A request without an explicit mode returns `choose-context-mode` before Claude is called.
- `selected` adds approved excerpts. `full` adds all visible user text and final assistant replies in order, and requires `"complete": true`. Both require `"sharing_confirmed": true` for the current task and `thread_id` matching the host's actual `CODEX_THREAD_ID`. The thread ID and attestations stay out of the handoff.
- Codex verifies the user's permission, message boundaries and sensitive material. The helper validates the submitted fields. It cannot check the transcript against Codex or redact it automatically. Compact or unavailable history must never be labeled complete. Never pass credentials, hidden instructions, tool traces or other threads. Attachments need separate authorization.
- The formatted JSON packet limit is 180,000 UTF-8 bytes, independent of the selected document limit and Git review material. The runner rejects an oversized packet before a model call. Use an approved narrower scope. A successful submission returns `handoff.mode`, `handoff.messages` and `handoff.bytes`. Feedback uses the existing session. Changing the context scope requires a new run.

For selected messages, start with a complete brief and add these fields using a JSON serializer. The placeholder below must be replaced with the real thread ID. Never use shell interpolation for transcript text.

```json
{
  "task": "Review the migration plan",
  "context": "The plan moves all traffic at once. The team approved a staged rollout.",
  "scope": "Compare the plan with the approved rollout. No edits.",
  "acceptance": "Identify the conflict and suggest a testable release gate.",
  "context_mode": "selected",
  "thread_id": "<current Codex thread ID>",
  "sharing_confirmed": true,
  "messages": [{"role": "user", "text": "Keep the pilot to five accounts."}]
}
```

For a one-task model or effort override, add only the requested flag to the first coordinator call. Model and effort default to `null` with source `claude-cli`. The optional `effective_model` comes from Claude's startup event. An omitted effort is not a claim about the effective level. Use [Claude Code's native settings](https://code.claude.com/docs/en/model-config) for saved preferences. Existing conversations retain their session settings.

## Lower-level commands

The following Git examples run from the target checkout. Set `RUN` to the private artifact directory returned by the corresponding command. Only `watch` and `cancel` in this section also apply to chat-mode runs.

## Git review

Ask naturally:

> Review the work completed in this task with Claude.

The reviewer uses the supplied scope, runs Claude with only `Read`, `Grep`, and `Glob`, normalizes findings,
and requires Codex to verify each finding against the checkout. Restricted
mode, isolated MCP configuration and disabled hooks enforce the review tool
boundary. Supplied screenshots and existing components can guide visual review.

```bash
python3 "$PLUGIN/scripts/claudeforcodex.py" review \
  --repo "$PWD" \
  --target auto \
  --mode prompt \
  --notes "Current task objective, files, commits, and validations"
```

## Git execution

> Have Claude implement and test this component on the current branch.

The executor records the active branch and HEAD, creates a Claude session UUID,
runs with permission mode `auto`, stores raw and readable output, snapshots the
checkout after execution, and lets Codex resume the same session.

```bash
python3 "$PLUGIN/scripts/claudeforcodex.py" execute \
  --repo "$PWD" \
  --task "Implement the requested component and run its tests." \
  --context "Decisions and constraints from the current Codex task." \
  --minimal-context
```

Continue the same Claude session:

```bash
python3 "$PLUGIN/scripts/claudeforcodex.py" execute-followup \
  "$RUN" \
  "Apply the user's clarification and rerun the focused tests."
```

Inspect its machine-readable state:

```bash
python3 "$PLUGIN/scripts/claudeforcodex.py" execution-status "$RUN"
```

### Watch the conversation in Codex

The runner reports the artifact directory on stderr as soon as it is ready.
Open the current chat's terminal and run the viewer with the actual directory.

```bash
python3 "$PLUGIN/scripts/claudeforcodex.py" watch "$RUN"
```

The viewer replays saved messages, displays live progress and exits when the
invocation ends. It reads the worker's private artifacts. For coordinator sessions use `feedback --run` to send revisions. For legacy Git sessions use `execute-followup` or reviewer `followup`. Closing the viewer leaves the worker running.

The Codex skill uses the host's supported terminal controls. Some hosts expose
terminal opening and reading without a command-launch operation. In that case,
the skill supplies the exact command for the user to paste. A visible terminal
association must be verified on that host.

Stop an invocation while preserving its partial work with the following command.

```bash
python3 "$PLUGIN/scripts/claudeforcodex.py" cancel "$RUN"
```

Each checkout allows one Claude invocation at a time across both workflows. Progress and raw events
are written incrementally, keeping the conversation recoverable after an error.
Completion requires a successful terminal result from the expected session.

### Design and media delegation

Include the approved components, screenshots, states and acceptance criteria
for frontend work. For video, include media paths, the edit instructions,
reference style, output format and required tools. Claude edits, then Codex
checks the diff and the delivered artifacts. Existing designs and the user's
environment restrictions are part of the delegated context.

### Continue an existing Desktop or CLI conversation

Stop the existing writer and verify its repository worktree/lease before using
the same local Claude Code transcript from Codex. A Desktop sidebar title is
not proof of the current working directory. The last conversation message must
record the same directory as `--repo`, and its recorded branch must still match.

```bash
python3 "$PLUGIN/scripts/claudeforcodex.py" execute \
  --repo /absolute/path/to/existing/worktree \
  --resume /absolute/path/to/session.jsonl \
  --task "Recover the current objective and pending decisions. Do not edit files." \
  --context "The current Codex instruction and its authorization boundary."
```

`--resume` also accepts a session UUID, resolved uniquely under the current
`CLAUDE_CONFIG_DIR/projects` (default `~/.claude/projects`). Ambiguous IDs,
invalid transcripts, and workspace/branch mismatches stop before a model call.
The plugin passes the original transcript to Claude; it does not convert or
copy history. Claude restores the context it saved, including any compaction.
Tools, MCP servers, and environment settings from Desktop still need checking.

For a resumed conversation, explicit flags and `CLAUDEFORCODEX_MODEL`/`CLAUDEFORCODEX_EFFORT`
override native preferences. Otherwise Claude restores its model and uses its effort
configuration. Subsequent `execute-followup` calls retain the same transcript.
Output must confirm the expected session ID before being marked successful.

Authentication remains Claude Code's responsibility. Use `claude auth logout`
and `claude auth login` to change the subscription account while keeping the
same local configuration/history. Verify `claude auth status` before running;
API keys or other credential overrides may select different billing. The plugin
does not log in, store credentials, or synchronize accounts. Changing
`CLAUDE_CONFIG_DIR` between follow-ups is rejected.

Execution locks serialize this plugin's writers by session and checkout across
artifact directories. They do not lock Desktop or another coding tool. After a
crash, a leftover lock under `$CODEX_HOME/claude-code-for-codex/locks` fails closed;
check that its writer has stopped before removing that exact lock directory.
Different Git worktrees can run at the same time, including linked worktrees of
one repository. Runs in the same checkout or Claude session stay exclusive, and
chat-only runs go one at a time. A busy run fails with `claude-busy` or
`execution-busy`. It is not queued. A commit or fetch in one worktree can add a
`refs-changed` warning to a run in another.

Update every Codex session to 1.6.0 before running in parallel. Earlier versions
use a global `model-invocation` lock and ignore the new ones. If that directory
exists, 1.6.0 refuses every run until you verify its writer has stopped.
Keep parallelism low on resource-constrained machines.

## Configuration

| Variable | Purpose | Default |
|---|---|---|
| `CLAUDEFORCODEX_MODEL` | Model override for both workflows | Unset |
| `CLAUDEFORCODEX_EFFORT` | Effort override for both workflows | Unset |
| `CLAUDEFORCODEX_CLAUDE_BIN` | Explicit Claude executable or Python wrapper | Auto-detected |
| `CODEX_HOME` | Root for private plugin artifacts | `~/.codex` |

Command-line model and effort values take precedence over environment variables.
Only an explicit effort override is also applied to the child process's
`CLAUDE_CODE_EFFORT_LEVEL`, which Claude prioritizes over its command-line flag.
Authentication diagnostics check the Claude.ai subscription route and report
credential or provider overrides using their names only.

`execute --minimal-context` loads the built-in tools while suppressing the
inherited MCP servers and skill/command catalog for that invocation. Permission
settings, hooks and repository instructions still apply. The skill selects this
mode for bounded new tasks using native file/shell tools. Existing CLI callers
retain inherited integrations by default. Follow-ups keep their stored mode,
and `--no-minimal-context` enables configured integrations for a task that needs
them. Include specific relevant skill/reference files in the task context.

## Artifacts

Review sessions default to:

```text
$CODEX_HOME/claude-code-for-codex/reviews/<repo>/<review-id>/
```

Execution sessions default to:

```text
$CODEX_HOME/claude-code-for-codex/executions/<repo>/<execution-id>/
```

Execution artifacts include `meta.json`, `doctor.json`, `prompt.md`, command
metadata, raw JSONL/stdout/stderr, `progress.json`, `conversation.log`, `result.md`, before/after Git snapshots,
`execution-summary.md`, follow-ups, and `blocked.md` when applicable. Files are
private where the operating system supports POSIX permissions.
