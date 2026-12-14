"""Offline CLI integration, using the same Git fixtures and stub executable as the core suite."""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

import test_claudeforcodex as base

core = base.claudeforcodex
RUNNER = base.PLUGIN_ROOT / "scripts" / "coordinate.py"
REQUEST = {
    "task": "Fix the layout",
    "context": "Feedback from the current chat: keep the blue button.",
    "scope": "Card component only",
    "acceptance": "No text overflow",
    "preserve": "Exact CTA",
}
VERDICT = {
    "verdict": "accepted",
    "inspection": "Compared live diff against scope",
    "checks": "Verified fixture contents",
}


class CoordinationTest(unittest.TestCase):
    setUp = base.ClaudeCodeForCodexTest.setUp
    tearDown = base.ClaudeCodeForCodexTest.tearDown
    make_repo = base.ClaudeCodeForCodexTest.make_repo
    run_git = base.ClaudeCodeForCodexTest.run_git
    install_stub_claude = base.ClaudeCodeForCodexTest.install_stub_claude

    def start(self, **kwargs):
        self.repo = self.make_repo()
        self.env = self.install_stub_claude(**kwargs)
        self.env["CODEX_THREAD_ID"] = "chat-a"

    def invoke(self, action, body=None, run=None, *, ok=True):
        args = [sys.executable, "-B", str(RUNNER), action]
        if run:
            args += ["--run", run["run"]]
        payload = dict(body or {})
        if run:
            for key in ("turn", "workspace"):
                payload.setdefault(key, run.get(key))
        proc = subprocess.run(
            args, input=json.dumps(payload), capture_output=True, text=True, cwd=self.repo, env=self.env, timeout=40
        )
        self.assertEqual(proc.returncode == 0, ok, proc.stderr + proc.stdout)
        return json.loads(proc.stdout)

    def test_selected_messages_in_both_git_roles_once(self):
        self.start(behavior="selected")
        payload = dict(
            REQUEST,
            context_mode="selected",
            thread_id="chat-a",
            sharing_confirmed=True,
            messages=[{"role": "user", "text": "Selected detail"}],
        )
        for action in ("execute", "review"):
            first = self.invoke(action, payload)
            self.assertEqual(first["handoff"]["mode"], "selected")
            self.assertEqual(first["handoff"]["messages"], 1)
            self.assertIn("Selected detail", (Path(first["run"]) / "prompt.md").read_text())
            self.assertEqual(first["workspace_type"], "git")
            second = self.invoke("feedback", {"source": "codex", "feedback": "Check again"}, first)
            self.assertEqual(second["session"], first["session"])

    def test_git_respects_native_settings(self):
        self.start(behavior="native-preferences")
        self.env.update(ANTHROPIC_MODEL="new-native-model", CLAUDE_CODE_EFFORT_LEVEL="new-native-level")
        for action in ("execute", "review"):
            first = self.invoke(action, REQUEST)
            second = self.invoke("feedback", {"source": "user", "feedback": "Recheck"}, first)
            for report in (first, second):
                self.assertIsNone(report["model"])
                self.assertIsNone(report["effort"])

    def test_execution_feedback_preserves_user_preferences_and_invalidates_approval(self):
        self.start()
        initial = self.invoke("execute", REQUEST)
        self.assertEqual(initial["state"], "awaiting_codex_review")
        self.assertIn("delegated.txt", initial["changed"])
        path = Path(initial["run"])
        self.assertIn(REQUEST["context"], (path / "prompt.md").read_text())
        self.assertNotIn(REQUEST["context"], (self.repo / "invocation.json").read_text())
        self.assertEqual(self.invoke("verify", VERDICT, initial)["state"], "accepted")
        self.assertEqual(self.invoke("status", run=initial)["state"], "accepted")
        update = self.invoke(
            "feedback", {"source": "user", "feedback": "Make it smaller", "preserve": "Keep my CTA"}, initial
        )
        self.assertEqual(update["session"], initial["session"])
        self.assertNotEqual(update["turn"], initial["turn"])
        self.assertIn("--resume", (self.repo / "invocation.json").read_text())
        self.assertEqual(update["state"], "awaiting_codex_review")
        self.assertIn("Keep my CTA", (path / "conversation.log").read_text())
        self.assertIn("stale-turn", self.invoke("verify", VERDICT, initial, ok=False)["failure"])
        self.assertEqual(len(list((path / "decisions").glob("*.json"))), 1)
        if os.name != "nt":
            self.assertEqual((path / "result.md").stat().st_mode & 0o077, 0)

    def test_changed_worktree_must_be_inspected_again(self):
        self.start()
        run = self.invoke("execute", REQUEST)
        self.invoke("verify", VERDICT, run)
        (self.repo / "delegated.txt").write_text("Edit from Codex")
        self.assertEqual(self.invoke("verify", VERDICT, run, ok=False)["failure"], "stale-turn-or-workspace")
        current = self.invoke("status", run=run)
        self.assertEqual(current["state"], "workspace_changed")
        self.assertEqual(current["changes_since"], ["delegated.txt"])
        self.assertEqual(self.invoke("verify", VERDICT, current, ok=False)["failure"], "missing-changes_since")
        self.assertEqual(
            self.invoke("verify", {**VERDICT, "changes_since": "Reviewed Codex edit"}, current)["state"], "accepted"
        )

    def test_current_review_supersedes_resolved_findings(self):
        self.start()
        (self.repo / "README.md").write_text("Review this")
        first = self.invoke("review", REQUEST)
        self.assertEqual(len(first["output"]["findings"]), 1)
        self.assertEqual(self.invoke("verify", VERDICT, first, ok=False)["failure"], "triage-each-finding")
        decision = {**VERDICT, "triage": [{"verdict": "accepted", "evidence": "README.md line 1"}]}
        self.invoke("verify", decision, first)
        self.env.update(self.install_stub_claude(behavior="review-empty"))
        self.env["CODEX_THREAD_ID"] = "chat-a"
        reply = self.invoke("feedback", {"source": "codex", "feedback": "Check the current state"}, first)
        self.assertEqual(reply["session"], first["session"])
        self.assertEqual(reply["output"]["findings"], [])
        self.assertEqual(json.loads((Path(reply["run"]) / "findings.json").read_text())["findings"], [])
        self.assertEqual(reply["changed"], [])

    def test_thread_checkout_and_head_are_bound(self):
        self.start()
        initial = self.invoke("execute", REQUEST)
        self.env["CODEX_THREAD_ID"] = "different"
        self.assertEqual(self.invoke("status", run=initial, ok=False)["failure"], "thread-mismatch")
        self.env["CODEX_THREAD_ID"] = "chat-a"
        self.run_git(self.repo, "commit", "--allow-empty", "-m", "new head")
        denial = self.invoke("feedback", {"source": "codex", "feedback": "stale"}, initial, ok=False)
        self.assertEqual(denial["failure"], "head-mismatch")
        self.assertFalse((Path(initial["run"]) / "followups").exists())
        self.env["GIT_DIR"] = str(self.repo / ".git")
        self.assertEqual(self.invoke("execute", REQUEST, ok=False)["failure"], "git-checkout-overridden")

    def test_block_index_mutation(self):
        self.start(behavior="stage")
        result = self.invoke("execute", REQUEST, ok=False)
        self.assertEqual(result["failure"], "index-changed")
        self.assertEqual(result["state"], "blocked")
        self.assertIn("delegated.txt", core.git_text(self.repo, "diff", "--cached", "--name-only"))

    def test_reject_incomplete_and_overridden_requests(self):
        self.start()
        self.assertEqual(self.invoke("execute", {"task": "fix"}, ok=False)["failure"], "missing-context")
        self.env["ANTHROPIC_API_KEY"] = "test-only"
        blocked = self.invoke("execute", REQUEST, ok=False)
        self.assertEqual(blocked["failure"], "subscription-route-overridden")
        self.assertFalse((self.repo / "invocation.json").exists())

    def test_tracked_patch_hides_credentials(self):
        self.start()
        (self.repo / "nested").mkdir()
        for key in (".env", "nested/.env.local", "nested/prod.key", "credentials.json"):
            (self.repo / key).write_text("SECRET_MARKER")
        (self.repo / "README.md").write_text("READABLE_MARKER")
        self.run_git(self.repo, "add", "-A")
        data = core.collect_git_context(self.repo, None, 10000)
        self.assertNotIn("SECRET_MARKER", data)
        self.assertIn("READABLE_MARKER", data)

    def test_weekly_limit_and_subscription_fail_closed(self):
        self.assertEqual(core.classify_failure("You've hit your weekly limit · resets 10pm"), "claude-spend-limit")
        self.assertEqual(core.classify_failure('{"api_error":"usage_limit_reached"}'), "claude-spend-limit")
        self.assertEqual(core.subscription_blocker(None), "subscription-unconfirmed")
        self.assertEqual(core.subscription_blocker({"loggedIn": False}), "claude-auth")
        self.assertEqual(
            core.subscription_blocker({"loggedIn": True, "authMethod": "claude.ai"}), "subscription-unconfirmed"
        )
        self.assertIsNone(
            core.subscription_blocker({"loggedIn": True, "authMethod": "claude.ai", "subscriptionType": "max"})
        )

    def test_no_implicit_chat(self):
        self.start()
        self.env.pop("CODEX_THREAD_ID", None)
        self.assertEqual(self.invoke("execute", REQUEST, ok=False)["failure"], "codex-thread-required")

    def test_read_only_rechecks_existing_files(self):
        self.start(behavior="review-mutation")
        (self.repo / "README.md").write_text("Before")
        res = self.invoke("review", REQUEST, ok=False)
        self.assertEqual(res["failure"], "readonly-files-changed")
        self.assertEqual(res["touched_existing"], ["README.md"])

    def test_separate_reviewer_and_executor_complete_loop(self):
        self.start(behavior="pricing")
        source = self.repo / "pricing.py"
        source.write_text("def total(values):\n    return sum(values) or None\n")
        ask = {**REQUEST, "task": "Inspect pricing.py", "scope": "pricing.py", "acceptance": "Preserve zero"}
        review = self.invoke("review", ask)
        self.assertEqual(review["output"]["findings"][0]["file"], "pricing.py")
        self.assertIn("or None", source.read_text())
        execution = self.invoke("execute", {**ask, "task": "Fix pricing.py"})
        self.assertNotEqual(review["session"], execution["session"])
        self.assertIn("pricing.py", execution["touched_existing"])
        self.assertNotIn("or None", source.read_text())
        follow = self.invoke(
            "feedback",
            {"source": "user", "feedback": "Docstring Suma importes.", "preserve": "Mantener el nombre"},
            execution,
        )
        self.assertEqual(follow["session"], execution["session"])
        self.assertIn("Suma importes.", source.read_text())
        subprocess.run(
            [
                sys.executable,
                "-B",
                "-c",
                "from pricing import total;assert [total(v) for v in ([],[0],[1,-1],[2,3])]==[0,0,0,5]",
            ],
            cwd=self.repo,
            check=True,
        )
        latest = self.invoke("status", run=review)
        recheck = self.invoke(
            "feedback",
            {
                "source": "codex",
                "feedback": "Recheck pricing.py",
                "changes_since": "Executor fixed zero and added docstring.",
            },
            latest,
        )
        self.assertEqual(recheck["session"], review["session"])
        self.assertEqual(recheck["output"]["findings"], [])
        acceptance = {**VERDICT, "checks": "Four cases passed, reviewer found no outstanding findings"}
        self.assertEqual(self.invoke("verify", acceptance, follow)["state"], "accepted")
