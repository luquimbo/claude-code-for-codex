# CLI reference

For normal use, invoke a [skill from Codex](../README.md). The examples below document the commands that Codex runs. Replace `$PLUGIN` with the absolute directory of the installed plugin. Run the coordinator from the task directory.

## Coordinator

The preferred entrypoint in Codex is `scripts/coordinate.py`. The lower-level commands below remain available for compatibility. Run the coordinator from the Codex task folder (the worktree root for code), with a real `CODEX_THREAD_ID` supplied by Codex. It accepts a single JSON request on stdin. Model selection stays with the task. Never put credentials in the request.

```bash
python3 "$PLUGIN/scripts/coordinate.py" review --target HEAD --model claude-opus-5-5 --effort high <<'REQUEST'
{"task":"Review total()","context":"Zero is a valid total.","scope":"pricing.py only","acceptance":"Report concrete evidence for failing cases.","preserve":"Public function name"}
REQUEST
```

Use `execute` instead of `review` and omit `--target` for implementation. The returned JSON includes the complete response, the private run path, the turn and workspace identifiers, changed paths, touched pre-existing changes, warnings and state. Keep them private. `status --run "$RUN"` retrieves current state and output without invoking Claude. `feedback --run "$RUN"` takes `turn`, `workspace`, `source` (user or codex), `feedback` and optional `preserve`. It resumes the original role and Claude session.

`verify --run "$RUN"` records the matching `turn`, `workspace`, `verdict` (accepted, needs_changes or waiting_user), `inspection` and `checks`. Accepting a review requires one ordered triage decision with evidence per finding. If the checkout changed since the turn, inspect it and supply `changes_since`. See the [skill](../skills/delegate-claude/SKILL.md) for examples.

The runner compares Git-visible state and records evidence supplied by Codex. It cannot establish the truth of a test claim or inspect ignored outputs for you. Review generated media separately. Never treat a local decision as permission to publish or deploy. The CLI must confirm a Claude.ai subscription. Account capacity is only known from the response, and a usage limit stops the loop.

### Chat example

Outside a repository, or with `--chat` inside one, pass the source text in `context`. Use `files` only for explicitly selected materials.

```bash
python3 "$PLUGIN/scripts/coordinate.py" review --chat <<'REQUEST'
{"task":"Check the invitation","context":"The workshop lasts 45 minutes. The draft says one hour.","scope":"Only this text","acceptance":"List factual mismatches and quote the evidence."}
REQUEST
```

`files` accepts up to 20 separate UTF-8 files under the task directory, totaling at most 180,000 bytes. Allowed extensions are `.txt`, `.md`, `.markdown`, `.csv`, `.tsv`, `.srt`, `.vtt`, `.json`, `.html`, `.xml` and `.rst`. Prefer relative paths with forward slashes. Hidden paths and links are rejected. Review selected text for sensitive content before submitting it. When source bytes change, inspect the change and request a fresh turn with `changes_since`.

## Lower-level commands

The following Git examples run from the target checkout. Set `RUN` to the private artifact directory returned by the corresponding command. Only `watch` and `cancel` in this section also apply to chat-mode runs.

## Git review

Ask naturally:

> Review the work completed in this task with Claude.

The reviewer reconstructs the current-chat boundary, offers the model and effort
selector, runs Claude with only `Read`, `Grep`, and `Glob`, normalizes findings,
and requires Codex to verify each finding against the checkout. Restricted
mode, isolated MCP configuration and disabled hooks enforce the review tool
boundary. Supplied screenshots and existing components can guide visual review.

```bash
python3 "$PLUGIN/scripts/claudeforcodex.py" review \
  --repo "$PWD" \
  --target auto \
  --mode prompt \
  --model claude-opus-5-5 \
  --effort medium \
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
  --minimal-context \
  --model claude-opus-5-5 \
  --effort medium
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

One Claude invocation runs at a time across both workflows. Progress and raw events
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

For a resumed conversation, the plugin does not impose its new-session model
or effort defaults. Explicit flags and `CLAUDEFORCODEX_MODEL`/`CLAUDEFORCODEX_EFFORT`
still override them. Otherwise Claude restores its model and uses its effort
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
Keep parallelism low on resource-constrained machines.

## Configuration

| Variable | Purpose | Default |
|---|---|---|
| `CLAUDEFORCODEX_MODEL` | Model override for both workflows | `claude-opus-5-5` |
| `CLAUDEFORCODEX_EFFORT` | Effort override for both workflows | `medium` |
| `CLAUDEFORCODEX_CLAUDE_BIN` | Explicit Claude executable or Python wrapper | Auto-detected |
| `CODEX_HOME` | Root for private plugin artifacts | `~/.codex` |

Command-line model and effort values take precedence over environment variables.
The selected effort is also applied to the child process's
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
