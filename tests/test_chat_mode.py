"""Exercise the installed coordinator interface in ordinary directories with an offline Claude stub."""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

import test_claudeforcodex as base
import test_coordinate as loops

REQUEST = {
    "task": "Redactá una invitación",
    "context": "Taller de lectura, jueves a las 18.",
    "scope": "Un borrador en el chat",
    "acceptance": "Conservar el horario. Sin envío.",
}
FOLLOW = {"source": "codex", "feedback": "Acortá el título."}
DECISION = {"verdict": "accepted", "inspection": "Inspected draft", "checks": "Compared the source text"}


class ChatTest(unittest.TestCase):
    tearDown = base.ClaudeCodeForCodexTest.tearDown
    run_git = base.ClaudeCodeForCodexTest.run_git
    install_stub_claude = base.ClaudeCodeForCodexTest.install_stub_claude
    invoke = loops.CoordinationTest.invoke

    def setUp(self):
        base.ClaudeCodeForCodexTest.setUp(self)
        self.repo = self.root / "Mi chat"
        self.repo.mkdir()
        self.reset_cli()

    def reset_cli(self, **kwargs):
        self.env = self.install_stub_claude(**kwargs)
        self.env["CODEX_THREAD_ID"] = "chat-A"

    def raw(self, *args, ok=False):
        proc = subprocess.run(
            [sys.executable, "-B", str(loops.RUNNER), *args],
            input=json.dumps(REQUEST),
            capture_output=True,
            text=True,
            cwd=self.repo,
            env=self.env,
            timeout=40,
        )
        self.assertEqual(proc.returncode == 0, ok, proc.stdout + proc.stderr)
        return json.loads(proc.stdout)

    def test_native_defaults_and_feedback_in_both_roles(self):
        self.reset_cli(behavior="native-preferences")
        self.env.update(ANTHROPIC_MODEL="new-native-model", CLAUDE_CODE_EFFORT_LEVEL="new-native-level")
        for action in ("review", "execute"):
            initial = self.invoke(action, REQUEST)
            follow = self.invoke("feedback", FOLLOW, initial)
            for turn in (initial, follow):
                self.assertEqual(turn["model_source"], "claude-cli")
                self.assertEqual(turn["effort_source"], "claude-cli")
                self.assertIsNone(turn["model"])
                self.assertIsNone(turn["effort"])
                self.assertEqual(turn["session"], initial["session"])
                self.assertEqual(turn["handoff"]["mode"], "handoff")
                self.assertEqual(turn["handoff"]["messages"], 0)

    def test_independent_overrides_survive_followup(self):
        for flag, choice, omitted in (("--model", "new-release", "--effort"), ("--effort", "high", "--model")):
            initial = self.raw("execute", flag, choice, ok=True)
            follow = self.invoke("feedback", FOLLOW, initial)
            for turn in (initial, follow):
                argv = json.loads(Path(turn["turn_file"]).with_name("command.json").read_text())["argv"]
                self.assertEqual(argv[argv.index(flag) + 1], choice)
                self.assertNotIn(omitted, argv)
        self.env.update(CLAUDEFORCODEX_MODEL="intentional")
        self.assertEqual(self.invoke("review", REQUEST)["model"], "intentional")
        self.assertEqual(self.raw("review", "--model", "custom", ok=True)["model"], "custom")

    def test_shared_preference_and_explicit_full_conversation(self):
        self.assertEqual(self.raw("context", ok=True)["default_context"], "handoff")
        self.raw("context", "--default-context", "ask", ok=True)
        self.assertEqual(self.invoke("doctor")["default_context"], "ask")
        self.assertEqual(self.invoke("execute", REQUEST, ok=False)["failure"], "choose-context-mode")
        self.raw("context", "--default-context", "full", ok=True)
        self.assertEqual(self.invoke("review", REQUEST, ok=False)["failure"], "confirm-context-sharing")
        items = [
            {"role": "user", "text": "Primero A"},
            {"role": "assistant", "text": "Después B."},
            {"role": "user", "text": "Revisá B."},
        ]
        payload = dict(REQUEST, thread_id="chat-A", messages=items, complete=True, sharing_confirmed=True)
        for action in ("review", "execute"):
            result = self.invoke(action, payload)
            receipt = result["handoff"]
            self.assertEqual(receipt["mode"], "full")
            self.assertEqual(receipt["messages"], 3)
            request = (
                Path(result["turn_file"])
                .with_name("prompt.md")
                .read_text(encoding="utf-8")
                .split("Codex handoff (JSON)\n")[1]
            )
            self.assertEqual(json.loads(request)["messages"], items)
            self.assertNotIn("thread_id", request)
            self.assertEqual(receipt["bytes"], len(request.encode("utf-8")))
            self.assertEqual(self.invoke("status", run=result)["handoff"], receipt)
            blocked = self.invoke("feedback", dict(FOLLOW, context_mode="handoff"), result, ok=False)
            self.assertEqual(blocked["failure"], "context-change-requires-new-run")
        self.assertEqual(self.invoke("execute", dict(REQUEST, context_mode="handoff"))["handoff"]["mode"], "handoff")
        self.assertEqual(self.raw("context", ok=True)["default_context"], "full")
        self.assertEqual(list(self.repo.iterdir()), [])

    def test_reject_invalid_or_partial_context_before_launch(self):
        packet = dict(
            REQUEST,
            context_mode="full",
            thread_id="chat-A",
            sharing_confirmed=True,
            complete=True,
            messages=[{"role": "user", "text": "Hello"}],
        )
        for changes, reason in [
            ({"sharing_confirmed": "yes"}, "confirm-context-sharing"),
            ({"thread_id": "another"}, "thread-mismatch"),
            ({"complete": False}, "incomplete-conversation"),
            ({"context_mode": "handoff"}, "unexpected-transcript"),
            ({"context_mode": "other"}, "invalid-context-mode"),
            ({"messages": []}, "missing-messages"),
            ({"messages": [{"role": "system", "text": "Hidden"}]}, "invalid-conversation-message"),
            ({"messages": [{"role": "assistant", "text": "OK", "extra": 3}]}, "invalid-conversation-message"),
            ({"context": "é" * 91000}, "handoff-too-large"),
        ]:
            with self.subTest(reason=reason):
                self.assertEqual(self.invoke("execute", {**packet, **changes}, ok=False)["failure"], reason)
        self.assertFalse((Path(self.env["CODEX_HOME"]) / "claude-code-for-codex" / "executions").exists())

    def test_inline_review_approval_and_fresh_recheck(self):
        self.assertEqual(self.invoke("doctor")["workspace_type"], "chat")
        first = self.invoke("review", REQUEST)
        self.assertIsNone(first["head"])
        self.assertEqual(first["workflow"], "review")
        self.assertEqual(first["changed"], [])
        self.assertEqual(self.invoke("verify", DECISION, first, ok=False)["failure"], "triage-each-finding")
        verdict = {**DECISION, "triage": [{"verdict": "accepted", "evidence": "Compared with supplied facts"}]}
        self.assertEqual(self.invoke("verify", verdict, first)["state"], "accepted")
        self.reset_cli(behavior="review-empty")
        second = self.invoke("feedback", FOLLOW, first)
        self.assertEqual(second["session"], first["session"])
        self.assertEqual(second["output"]["findings"], [])
        self.assertNotEqual(second["turn"], first["turn"])
        self.assertEqual(second["state"], "awaiting_codex_review")
        self.assertEqual(list(self.repo.iterdir()), [])

    def test_only_named_files_and_chat_context(self):
        (self.repo / "mi texto.md").write_text("Única fuente.", encoding="utf-8")
        (self.repo / "other.txt").write_text("off limits")
        first = self.invoke("execute", {**REQUEST, "files": ["mi texto.md"]})
        self.assertEqual(first["workspace_type"], "chat")
        self.assertEqual(first["output"], "Borrador completo.")
        turn = Path(first["turn_file"])
        prompt = (turn.parent / "prompt.md").read_text()
        self.assertIn("Única fuente.", prompt)
        self.assertIn(REQUEST["context"], prompt)
        self.assertNotIn("off limits", prompt)
        if os.name != "nt":
            self.assertEqual(turn.stat().st_mode & 0o077, 0)
        self.invoke("verify", DECISION, first)
        second = self.invoke("feedback", {**FOLLOW, "source": "user", "preserve": "Taller de lectura"}, first)
        self.assertEqual(second["session"], first["session"])
        self.assertNotEqual(second["turn_file"], str(turn))
        self.assertIn("--resume", (Path(second["turn_file"]).parent / "command.json").read_text())
        self.assertTrue(turn.is_file())
        self.assertEqual(self.invoke("verify", DECISION, first, ok=False)["failure"], "stale-turn-or-workspace")
        self.assertFalse((self.repo / ".git").exists())

    def test_source_changes_require_a_new_turn(self):
        source = self.repo / "notes.txt"
        source.write_text("before")
        run = self.invoke("execute", {**REQUEST, "files": [source.name]})
        self.invoke("verify", DECISION, run)
        source.write_text("after")
        status = self.invoke("status", run=run)
        self.assertEqual(status["state"], "workspace_changed")
        self.assertEqual(self.invoke("verify", DECISION, status, ok=False)["failure"], "chat-input-recheck-required")
        self.assertEqual(self.invoke("feedback", FOLLOW, status, ok=False)["failure"], "missing-changes_since")
        updated = self.invoke("feedback", {**FOLLOW, "changes_since": "Changed notes"}, status)
        self.assertIn("after", (Path(updated["turn_file"]).parent / "prompt.md").read_text())
        self.assertEqual(self.invoke("verify", DECISION, updated)["state"], "accepted")

    def test_concurrent_modifications_are_blocked(self):
        (self.repo / "notes.txt").write_text("original")
        self.reset_cli(behavior="chat-mutation")
        run = self.invoke("execute", {**REQUEST, "files": ["notes.txt"]}, ok=False)
        self.assertEqual(run["failure"], "chat-input-changed")
        self.assertEqual(run["state"], "blocked")

    def test_deny_ambient_unsafe_and_oversize_sources(self):
        for name, content in [
            ("ok.md", b"text"),
            (".hidden.txt", b"text"),
            ("secret.json", b"{}"),
            ("big.md", b"x" * 180001),
            ("binary.md", b"\x00"),
            ("invalid.md", b"\xff"),
            ("unrelated.pdf", b"pdf"),
        ]:
            (self.repo / name).write_bytes(content)
        if os.name != "nt":
            (self.repo / "link.md").symlink_to(self.repo / "ok.md")
        os.link(self.repo / "ok.md", self.repo / "hard.md")
        for names in [
            ["../x.md"],
            ["nested:stream.md"],
            ["unwanted\nname.md"],
            [str(self.repo / "ok.md")],
            [".hidden.txt"],
            ["link.md"],
            ["hard.md"],
            ["secret.json"],
            ["big.md"],
            ["binary.md"],
            ["invalid.md"],
            ["unrelated.pdf"],
            [{"name": "ok.md"}],
            "ok.md",
        ]:
            with self.subTest(names=names):
                data = self.invoke("review", {**REQUEST, "files": names}, ok=False)
                self.assertEqual(data["state"], "blocked")
                self.assertNotIn("run", data)

    def test_portable_nested_utf8_document_and_draft(self):
        folder = self.repo / "notas"
        folder.mkdir()
        (folder / "taller.md").write_text("Miércoles a las 18. Café.", encoding="utf-8")
        run = self.invoke("execute", {**REQUEST, "files": ["notas/taller.md"]})
        prompt = Path(run["turn_file"]).with_name("prompt.md").read_text(encoding="utf-8")
        self.assertIn("Miércoles a las 18. Café.", prompt)

    def test_folder_and_thread_are_bound(self):
        run = self.invoke("execute", REQUEST)
        self.assertEqual(
            self.invoke("feedback", {**FOLLOW, "files": ["other.md"]}, run, ok=False)["failure"],
            "use-original-workspace-and-files",
        )
        self.env["CODEX_THREAD_ID"] = "other"
        self.assertEqual(self.invoke("feedback", FOLLOW, run, ok=False)["failure"], "thread-mismatch")
        self.env["CODEX_THREAD_ID"] = "chat-A"
        self.repo = self.root / "other" / self.repo.name
        self.repo.mkdir(parents=True)
        self.assertEqual(self.invoke("status", run=run, ok=False)["failure"], "worktree-mismatch")

    def test_no_fallback_from_git_checkout_or_target(self):
        self.assertEqual(self.raw("review", "--target", "HEAD")["failure"], "git-target-in-chat")
        self.run_git(self.repo, "init", "-b", "main")
        self.assertEqual(self.invoke("execute", REQUEST, ok=False)["failure"], "head-unavailable")
        self.assertEqual(self.raw("execute", "--chat", ok=True)["workspace_type"], "chat")
        self.repo = self.repo / "nested"
        self.repo.mkdir()
        self.assertEqual(self.invoke("execute", REQUEST, ok=False)["failure"], "run-from-active-worktree-root")

    def test_unexpected_tool_access_blocks_the_result(self):
        self.reset_cli(behavior="chat-tools")
        result = self.invoke("execute", REQUEST, ok=False)
        self.assertEqual(result["failure"], "unexpected-chat-tools")
        self.assertEqual(result["state"], "blocked")

    def test_isolation_and_auth_required(self):
        self.reset_cli(help_variant="no-safe-mode")
        self.assertEqual(self.invoke("execute", REQUEST, ok=False)["failure"], "chat-isolation-unsupported")
        self.reset_cli()
        self.env["ANTHROPIC_API_KEY"] = "fake-value"
        self.assertEqual(self.invoke("review", REQUEST, ok=False)["failure"], "subscription-route-overridden")
        self.env.pop("CODEX_THREAD_ID")
        self.assertEqual(self.invoke("execute", REQUEST, ok=False)["failure"], "codex-thread-required")

    def test_busy_and_quota_keep_the_chat_session(self):
        run = self.invoke("execute", REQUEST)
        lock = Path(self.env["CODEX_HOME"]) / "claude-code-for-codex" / "locks" / "model-invocation"
        lock.mkdir()
        busy = self.invoke("feedback", FOLLOW, run, ok=False)
        lock.rmdir()
        self.assertEqual(busy["rejected_feedback"]["failure"], "claude-busy")
        self.assertEqual((busy["turn"], busy["state"], busy["output"]), (run["turn"], run["state"], run["output"]))
        self.reset_cli(behavior="chat-spend")
        failed = self.invoke("feedback", FOLLOW, run, ok=False)
        self.assertEqual((failed["state"], failed["failure"]), ("recoverable", "claude-spend-limit"))
        self.reset_cli()
        self.assertIn("recovery-required", self.invoke("feedback", FOLLOW, failed, ok=False)["failure"])
        resumed = self.invoke("feedback", {**FOLLOW, "recovery": "Limit reset"}, failed)
        self.assertEqual(resumed["session"], run["session"])
        self.assertEqual(resumed["state"], "awaiting_codex_review")

    def test_concatenated_credentials_and_sensitive_folders(self):
        for name in ("credentialsbackup", "apitokenbackup", "mycredentials", "secretbackup", "passworddump"):
            self.assertTrue(loops.chat_mode.sensitive_name(name), name)
        with self.assertRaisesRegex(ValueError, "unsafe-chat-input"):
            loops.chat_mode.read_document(self.repo, "credentials/notes.txt", 100)

    def test_sensitive_names_match_words_not_fragments(self):
        check = loops.chat_mode.sensitive_name
        for name in ("design-tokens", "colorTokens", "secretaria", "tokenizer", "passwordless", "Plan 2026"):
            self.assertFalse(check(name), name)
        for name in (
            "secret", "client_secrets", "clientSecret", "access-token", "githubtoken", "tokens2", "API_KEY", "apiKey",
            "private_key", "service-account", "credentials", "design-tokens-secret", "passwords", "contraseña",
            "passwordlist", "tokendump",
            "secretnotes",
        ):  # fmt: skip
            self.assertTrue(check(name), name)
