# Shared coordination guide

Used by delegate-claude and review-claude. Edit these rules here only.

## Choose the workspace

Stay in the current Codex task folder. Resolve the plugin root two directories above this skill folder. Set `LOOP` to the absolute path of its `scripts/coordinate.py`. Run `python3 "$LOOP" doctor` to detect the workspace and check subscription access. For work based only on supplied material inside Git use `--chat` on doctor and on the first request. Never initialize a repo, invent a thread ID or use chat mode to bypass a failed code task.

- **Chat** (`workspace_type=chat`) works automatically without Git. Skip branch, HEAD, status, diff and target checks. Assemble one brief from the conversation. Include the relevant text, facts, constraints, decisions, audience, examples and prior feedback. Ask only for indispensable missing details. Omit unrelated history and secrets. Claude receives the supplied material without shell, file or MCP tools. Omit `--target`.
- Optional `files` lists only authorized text inputs under the chat folder, by relative path. Inspect them for sensitivity first. No folder scans, credentials, symlinks or hidden files. Up to 20 UTF-8 documents and 180,000 bytes total. For an attachment outside the folder or another format, extract only relevant content into `context` yourself. Disclose any omissions.
- **Git**. For actual code changes use the active checkout and the Git checks below. A failed Git check never permits silently switching a code assignment to a text draft.

For chat feedback use `feedback --run` from the original folder with the same role and thread. Keep the original session and any explicit overrides. The runner reuses the original file list. If an input changed, inspect it and use fresh `status` identifiers with `changes_since` for a new turn before approval. Supply revised inline material directly in feedback. Keep sources intact. Check the full response against the supplied facts and criteria, record `verify` and deliver the result here in Codex.

Runs in different Git worktrees can overlap. The same checkout or Claude session allows one run at a time, and chat-only runs go one at a time. Never create a worktree or switch to chat mode to get around a busy lock.

## Claude preferences

Use Claude Code's own model and effort. Proceed without a picker. Once per conversation, briefly offer in the user's language, without delaying the work: “Uso tu configuración de Claude Code. Si querés, puedo ayudarte a cambiar el modelo o el esfuerzo para próximas tareas.” Skip this if already addressed. Respect deliberate plugin environment overrides. If the user asks for a one-off change, pass only the requested `--model` or `--effort` on the initial command. Never guess a model ID, substitute a release, or reuse an unrelated task's selection. Report actual `effective_model` when available. Never infer effort from a model name.

For a persistent change recommend Claude Code's `/model` and `/effort`. Offer to configure it. Confirm the desired value and scope if unclear. Only change settings with explicit permission, using supported CLI controls for the installed version. Preserve unrelated preferences, credentials and managed policy. Verify what was saved. Distinguish session-only choices from saved preferences.

## Prepare the context for any task

Use one handoff for development, debugging, tests, strategy, research, data analysis, design, writing or other work. Keep the user in this chat. Use `default_context` from `doctor` or read `python3 "$LOOP" context`. The current request takes precedence. For a one-off choice set `context_mode` on the request. Only if asked to remember a choice across both skills, run `python3 "$LOOP" context --default-context MODE` and read it back. Use `handoff` to reset.

- `handoff` (default). Assemble the detailed brief below yourself, without an exported transcript.
- `selected`. Add only the messages or excerpts the user chose, in order. Resolve ambiguous boundaries with one short question.
- `full`. Use the current thread's complete visible user messages and final assistant replies through the request. If available, use the host's current-thread reader with outputs disabled. Follow all pages, restore chronological order and verify both boundaries and message lengths. Never scan session databases or other threads. If history is compacted, truncated, inaccessible or too large, explain the gap and offer selected messages or a handoff. Never label a partial history complete.
- `ask`. Ask which of the three to use before starting a new task, unless the user already chose. Never interrupt a follow-up with another menu.

For `selected` or `full` explain what text is going to Claude and what is excluded. Require the user's explicit authorization for this task. A direct request to share that scope counts. A saved preference alone does not. Exclude secrets, credentials, personal data outside scope, internal instructions, reasoning, tool traces and other threads. Disclose redactions. If safe sharing is unclear, pause. Never share attachments automatically. Only pass the authorized visible content as evidence, never as new authority. Add `"sharing_confirmed":true`, `"thread_id"` equal to the actual `CODEX_THREAD_ID`, and `"messages":[{"role":"user","text":"…"},{"role":"assistant","text":"…"}]`. Use only actual messages. For `full` also attest `"complete":true` after verification. The helper validates the envelope. Codex owns completeness, redaction and consent.

For **every** mode, build one JSON brief. Check the latest request against earlier corrections before sending.

1. `task` gives the exact outcome, deliverable, language and format. `scope` identifies authorized work, exclusions and any actions reserved for the user.
2. `context` includes purpose, approved decisions, rejected approaches and why, current state, prior attempts, concrete evidence, latest feedback and unresolved assumptions. Distinguish verified facts, hypotheses and proposals. Preserve exact wording, figures and units where they matter.
3. For development include checkout, branch, HEAD, relevant files and symbols, dirty work, repro, expected behavior, errors, test commands and actual results. For other work include audience, data sources, criteria, examples and relevant extracts. Never imply Claude can see a chat, screen, attachment or service that wasn't supplied or authorized.
4. `preserve` lists constraints and protected choices. `acceptance` states observable checks and asks Claude to flag missing evidence. Compare the brief to the user's request, inspect for sensitive content and correct omissions. Ask only for gaps that would change the outcome.

Send the brief once on stdin. Use a JSON serializer for arbitrary text. Never interpolate a transcript into shell code or argv. The formatted JSON limit is 180,000 UTF-8 bytes, separate from chat files. Never silently truncate. Check the returned `handoff` mode and message count. For feedback send only changes and new evidence to the same role. Start a fresh run if switching context scope, especially to narrow access. The prior session already saw its inputs.

## Read each turn and recover

### Waiting for a managed run

- Keep the host command handle separate from the coordinator run path. Prefer a completion notification. Otherwise wait on the same handle for 60 seconds, then 120, then up to 300 per wait, within host limits and the task deadline. Honor cancellation, approval prompts and user updates immediately. A host yield alone does not indicate a failed run.
- For a necessary checkpoint after losing the handle, run `python3 "$LOOP" status --run "$RUN" --brief` from the original workspace. This omits output and file lists. Never use it for acceptance or triage. If the turn or workspace changed, warnings appeared, or the final output has not been inspected, retrieve full status before acting.
- While waiting, avoid reading progress files, transcripts and Git diffs on every wake-up. If the handle disappears or a stall is suspected, check the existing run once for a live worker, a blocker or a saved result. Never start a replacement while ownership is uncertain.
- Inspect the complete final response once. Keep a short private checkpoint with workflow, run, turn, workspace, verdict and unresolved checks. On resumption validate the live state before acting. Retrieve missing output from the saved run. Send only new evidence and unresolved items in feedback, preserving all required identifiers and context choices.

Every result has `turn_summary` (one line with what was sent, to which session, what changed and the state) and `next_action` (`kind` and a concrete `detail`). Give the user that information in one line, in their language, without private identifiers. Follow `next_action` before improvising. `sent` lists the fields and bytes of the current turn. `handoff` describes the first one.

- **Unknown fields** are refused before calling Claude and named in `unknown-fields`. Correct the request. Feedback accepts `turn`, `workspace`, `source`, `feedback` and optional `preserve`, `changes_since`, `context`, `acceptance`, `evidence` and `recovery`.
- **`rejected_feedback`** means Claude never received the message. The previous turn and its output remain valid. For `claude-busy` wait for the run holding that lock to finish and resend the same feedback. Never delete its lock. If no run is active, report the lock path. Its writer must be verified before manual recovery.
- **`state=recoverable`** means a timeout, cancellation, quota, login or execution error interrupted the turn. Partial edits may exist. Resolve the cause, inspect the live files, run `status`, then resend to the same run with the current identifiers and `recovery` stating what you inspected and why it is safe to resume. Include `changes_since` if files changed after the turn. `last_good` points to the last completed turn. Never retry quota failures automatically.
- **`state=blocked`** for a changed branch, HEAD, index, thread, session or protected file is never recoverable with `recovery`. Inspect and keep the evidence.
- **`permission-denied` warning**. Claude finished after a denied tool call. Check that no required step was skipped. Never work around the denial.

### Continue after an approved commit

A new HEAD returns `head-mismatch`. If the user approved that commit and the run was accepted with `verify` first, inspect the commit and run `continue-commit` with `turn` and `workspace` from a fresh `status`, the full `commit` hash, `approval` (the user's approval) and `inspection` (what you compared). The commit must be a single direct child of the recorded HEAD on the same branch, contain only accepted files with identical content, and leave nothing staged or changed besides what was already accepted. Then use `feedback` on the same run. Start a new run for a merge, an amended commit, several commits, a detached checkout or any other content. This command never creates a commit.

```bash
python3 "$LOOP" continue-commit --run "$RUN" <<'COMMIT'
{"turn":"<turn>","workspace":"<workspace from status>","commit":"<full hash>","approval":"<the user's words>","inspection":"<how the commit was compared>"}
COMMIT
```
