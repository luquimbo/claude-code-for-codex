# Claude Code for Codex

[![CI](https://github.com/luquimbo/claude-code-for-codex/actions/workflows/ci.yml/badge.svg)](https://github.com/luquimbo/claude-code-for-codex/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](https://www.python.org/)

[Español](README.es.md) · [CLI reference](docs/cli.md) · [Security](SECURITY.md)

Ask Claude Code for a second opinion or delegate a task **without leaving your Codex conversation**. Codex builds a brief from the relevant chat context, checks the result and takes your feedback back to the same Claude session.

| Skill | Try it in Codex |
| --- | --- |
| `$review-claude` | Check this proposal against the terms we agreed on. Quote each discrepancy. Leave the draft untouched. |
| `$delegate-claude` | Fix the zero-total bug in this checkout. Keep the public API, add a regression test and have Codex check the diff. |

## Install

You need Codex with plugin support, Python 3.10+, Git for installation and a local Claude Code CLI signed in to a supported Claude.ai subscription. The plugin uses Python's standard library. Claude calls use your subscription allowance and are subject to its limits.

```bash
claude auth status
codex plugin marketplace add luquimbo/claude-code-for-codex --ref main
codex plugin add claude-code-for-codex@claude-code-for-codex
```

Open a new local Codex chat and type `$review-claude` or `$delegate-claude`. If you need to sign in, run `claude auth login --claudeai` in your own terminal. On Windows, use a native Claude executable or a Python entry point.

## Try it without a repository

Paste this into a chat in an ordinary folder.

> `$review-claude` Our workshop lasts 45 minutes. The invitation says “Join us for a full hour.” Check the duration against the approved facts.

Expect one discrepancy. Now try the other role.

> `$delegate-claude` Write a corrected invitation in under 40 words. Keep “Save your spot” as the last line. Return a draft only.

Ask for a refinement in the same chat.

> Change just the subject line. Keep the body exactly as written.

Codex checks the new answer against the previous one. Review and delegation have separate Claude sessions. Each can resume its own conversation.

## What Claude can do

| Mode | Material and access | What Codex checks |
| --- | --- | --- |
| Text in a chat | A focused brief and optional selected text files. Shell, file and MCP tools disabled. | The answer against the source facts and protected wording. Changed inputs need another pass. |
| Git review | A review packet and read-only `Read`, `Grep` and `Glob` tools. | Each finding against the checkout and any unexpected file changes. |
| Git implementation | Claude runs with `auto` permissions in the current checkout. It can edit files and run commands. | Branch, HEAD, index, overlapping edits, scope and relevant tests. |

For writing inside a repository, ask Codex to use **chat mode**. For code work, start from the worktree root. Use trusted checkouts and inspect the result. Git checks detect common changes after execution. They cannot prevent every write or external action. A successful response grants no authority to publish, push or deploy.

Codex tasks in different Git worktrees can use Claude at the same time. Each checkout runs one Claude task at a time, and so do chat-only tasks as a group. Update all open Codex sessions to 1.6.0 first.

## Choose the context

Both skills work for development, architecture, testing, design, research, strategy, analysis, writing and other tasks. Codex builds one brief with the goal, decisions, latest corrections, current state, evidence, scope and acceptance checks. For development this includes the checkout, branch, relevant files and tests already run.

| Choice | Try it in Codex |
| --- | --- |
| Detailed brief (`handoff`, default) | `$delegate-claude Implement the agreed validation. Explain why we ruled out the other two approaches.` |
| Selected messages (`selected`) | `$review-claude Check this proposal. Include only my two messages about accessibility requirements.` |
| Full conversation (`full`) | `$delegate-claude Include the entire visible conversation in this chat and draft a migration plan.` |
| Ask each time (`ask`) | `Remember to ask me how much context to send for each new task, in both skills.` |

Choose once or ask Codex to remember a preference for both skills. To reset, say “Always use a detailed handoff.” Sharing messages requires explicit permission for the task, even with a saved preference. Full means visible user text and final assistant replies in the current thread. Attachments, secrets, internal instructions, tool traces and other chats are excluded. If history is unavailable or the brief exceeds 180,000 bytes, Codex offers a narrower scope. The plugin never reads the Codex conversation database. [Details and limits](docs/cli.md#context).

## Model and follow-ups

Both skills use your Claude Code settings by default. New tasks follow changes to your CLI preferences without a plugin update. Ask for a one-off override or ask Codex to help change your saved preferences through [`/model` and `/effort`](https://code.claude.com/docs/en/model-config). An explicit `CLAUDEFORCODEX_MODEL` or `CLAUDEFORCODEX_EFFORT` takes precedence over native settings. Feedback stays in the original session.

Use `coordinate.py status --run PATH --brief` for a recovery checkpoint. Inspect full status before accepting any work.
Both workflows prefer completion notifications and progressively longer waits. If an update is interrupted, recover the existing run before starting another. Codex still checks the complete result.

## Privacy and troubleshooting

The selected context goes to Claude through your local CLI. Review packets can include code, diffs, recent commit subjects and untracked text. Keep credentials and unrelated private material out of the brief. Prompts, raw responses and session metadata are stored under `$CODEX_HOME/claude-code-for-codex/` (by default `~/.codex/claude-code-for-codex/`). Treat this directory as sensitive.

| Symptom | Next step |
| --- | --- |
| Skills missing | Run `codex plugin list --marketplace claude-code-for-codex` and open a new local chat. |
| Authentication blocked | Check `claude auth status`. The plugin rejects API-key and provider overrides. |
| Missing isolation controls | Update the Claude CLI and ask Codex to run the coordinator's `doctor` command. |
| Source changed mid-review | Inspect the changed file and request a new review of the current version. |
| Quota exhausted, timeout or cancelled | Resolve the cause and ask Codex to resume. It inspects partial edits and continues in the same Claude session. The plugin never retries or switches accounts by itself. |
| Claude is busy in another chat | Wait and resend. The previous result stays valid. |
| Nothing to review | Name a base branch or the files to inspect. |
| Commit made after approval | Ask Codex to continue from that commit. It checks the parent and content, then keeps the same session. |

## Project

[CLI and configuration](docs/cli.md) · [Architecture](docs/architecture.md) · [Contributing](CONTRIBUTING.md) · [Changelog](CHANGELOG.md)

Independent community plugin. Maintained by [@luquimbo](https://github.com/luquimbo). [MIT license](LICENSE).
