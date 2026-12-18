"""Offline CLI integration, using the same Git fixtures and stub executable as the core suite."""

import json
import os
import subprocess
import sys
import time
import unittest
import uuid
from pathlib import Path

import test_claudeforcodex as base

sys.path.insert(0, str(base.PLUGIN_ROOT / "scripts"))
import chat_mode  # noqa: E402, F401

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
FOLLOW = {"source": "codex", "feedback": "Adjust the result"}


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

    def test_brief_status_is_read_only_and_keeps_warnings(self):
        self.start()
        for action in ("execute", "review"):
            run = self.invoke(action, REQUEST)
            cmd = [sys.executable, "-B", str(RUNNER), "status", "--run", run["run"], "--brief"]
            brief = json.loads(subprocess.check_output(cmd, cwd=self.repo, env=self.env))
            full = self.invoke("status", run=run)
            for key in ("state", "turn", "workspace", "warnings", "failure", "workflow"):
                self.assertEqual(brief[key], full[key])
            self.assertTrue(brief["output_available"])
            self.assertEqual(brief["changed_count"], len(full["changed"]))
            self.assertEqual(run["output"], full["output"])
            for key in ("output", "session", "handoff", "changed", "last_good"):
                self.assertNotIn(key, brief)

    def test_brief_rejects_execution(self):
        proc = subprocess.run([sys.executable, "-B", str(RUNNER), "execute", "--brief"], capture_output=True)
        self.assertEqual(proc.returncode, 2)
        self.assertIn(b"--brief requires status", proc.stderr)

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

    def use(self, behavior="ok"):
        self.env = self.install_stub_claude(behavior=behavior)
        self.env["CODEX_THREAD_ID"] = "chat-a"

    def rejected_while_busy(self, run):
        meta_before = core.load_json(Path(run["run"]) / "meta.json")
        lock = Path(self.env["CODEX_HOME"]) / core.PLUGIN_ID / "locks" / "model-invocation"
        lock.mkdir()
        try:
            return meta_before, self.invoke("feedback", FOLLOW, run, ok=False)
        finally:
            lock.rmdir()

    def test_busy_checkout_reports_wait_without_starting(self):
        self.start()
        with core.execution_lock(self.repo, str(uuid.uuid4())):
            blocked = self.invoke("execute", REQUEST, ok=False)
        self.assertEqual(blocked["failure"], "execution-busy")
        self.assertEqual(blocked["next_action"]["kind"], "wait")
        self.assertFalse((self.repo / "invocation.json").exists())

    def test_busy_feedback_preserves_last_turn_in_both_git_roles(self):
        self.start()
        (self.repo / "README.md").write_text("Review this")
        for action in ("execute", "review"):
            with self.subTest(action=action):
                run = self.invoke(action, REQUEST)
                before, busy = self.rejected_while_busy(run)
                self.assertEqual(busy["rejected_feedback"]["failure"], "claude-busy")
                self.assertEqual(busy["rejected_feedback"]["next_action"]["kind"], "wait")
                for key in ("turn", "state", "output", "workspace", "sent"):
                    self.assertEqual(busy[key], run[key])
                after = core.load_json(Path(run["run"]) / "meta.json")
                for key in ("invocation_id", "status", "last_stdout", "raw_stdout"):
                    self.assertEqual(after[key], before[key])
                again = self.invoke("feedback", FOLLOW, run)
                self.assertEqual(again["session"], run["session"])
                self.assertNotEqual(again["turn"], run["turn"])

    def test_quota_failure_needs_explicit_recovery_in_same_session(self):
        self.start()
        run = self.invoke("execute", REQUEST)
        self.use("json-spend")
        failed = self.invoke("feedback", FOLLOW, run, ok=False)
        self.assertEqual((failed["state"], failed["failure"]), ("recoverable", "claude-spend-limit"))
        self.assertEqual(failed["next_action"]["kind"], "quota")
        self.assertEqual(failed["last_good"]["turn"], run["turn"])
        self.use()
        for action, body in (("feedback", FOLLOW), ("verify", VERDICT)):
            blocked = self.invoke(action, body, failed, ok=False)
            self.assertEqual(blocked["failure"], "recovery-required: claude-spend-limit")
        stale = self.invoke("feedback", {**FOLLOW, "recovery": "Checked"}, run, ok=False)
        self.assertEqual(stale["failure"], "stale-turn-or-workspace")
        resumed = self.invoke("feedback", {**FOLLOW, "recovery": "Limit reset. No partial edits."}, failed)
        self.assertEqual(resumed["session"], run["session"])
        self.assertEqual(resumed["state"], "awaiting_codex_review")
        self.assertIn("recovery", resumed["sent"]["fields"])
        self.assertEqual(
            self.invoke("feedback", {**FOLLOW, "recovery": "x"}, resumed, ok=False)["failure"], "recovery-not-needed"
        )

    def test_recovery_never_bypasses_invariants(self):
        self.start()
        run = self.invoke("execute", REQUEST)
        self.use("json-spend")
        failed = self.invoke("feedback", FOLLOW, run, ok=False)
        recovery = {**FOLLOW, "recovery": "Checked"}
        self.use()
        self.env["CODEX_THREAD_ID"] = "other"
        self.assertEqual(self.invoke("feedback", recovery, failed, ok=False)["failure"], "thread-mismatch")
        self.env["CODEX_THREAD_ID"] = "chat-a"
        self.run_git(self.repo, "checkout", "-b", "elsewhere")
        self.assertEqual(self.invoke("feedback", recovery, failed, ok=False)["failure"], "branch-mismatch")
        self.run_git(self.repo, "checkout", "stage")
        self.run_git(self.repo, "add", "delegated.txt")
        self.assertEqual(self.invoke("feedback", recovery, failed, ok=False)["failure"], "index-changed-since")

    def test_invariant_wins_over_recoverable_error(self):
        self.start()
        run = self.invoke("execute", REQUEST)
        self.use("stage-spend")
        failed = self.invoke("feedback", FOLLOW, run, ok=False)
        self.assertEqual((failed["state"], failed["failure"]), ("blocked", "index-changed"))
        meta = {"stream_failure_class": "head-changed"}
        self.assertEqual(core.settled_failure(meta, "claude-timeout"), "head-changed")

    def test_first_turn_without_a_session_is_not_recoverable(self):
        self.start(behavior="spend")
        failed = self.invoke("execute", REQUEST, ok=False)
        self.assertEqual((failed["state"], failed["failure"]), ("blocked", "claude-spend-limit"))

    def test_claude_can_undo_its_own_changes(self):
        self.start(behavior="edit-readme")
        run = self.invoke("execute", REQUEST)
        self.use("undo")
        undone = self.invoke("feedback", FOLLOW, run)
        self.assertEqual(undone["state"], "awaiting_codex_review")
        self.assertTrue({"delegated.txt", "README.md"} <= set(undone["changed"]))
        self.assertFalse((self.repo / "delegated.txt").exists())

    def test_undo_still_blocks_on_foreign_content(self):
        self.start(behavior="edit-readme")
        run = self.invoke("execute", REQUEST)
        (self.repo / "README.md").write_text("User edit after the turn")
        current = self.invoke("status", run=run)
        self.use("undo")
        blocked = self.invoke("feedback", {**FOLLOW, "changes_since": "User edit"}, current, ok=False)
        self.assertEqual(blocked["failure"], "preexisting-changes-removed")
        self.assertEqual(blocked["state"], "blocked")

    def test_file_added_between_turns_never_becomes_removable(self):
        meta = {"owned_paths": {"a.txt": "1", "b.txt": "2"}}
        before = {"dirty_fingerprints": {"a.txt": "1", "b.txt": "edited", "user.txt": "3"}}
        self.assertEqual(core.unchanged_owned_paths(meta, before), ["a.txt"])

    def test_unknown_fields_are_named_before_any_call(self):
        self.start()
        run = self.invoke("execute", REQUEST)
        (self.repo / "invocation.json").unlink()
        run = self.invoke("status", run=run)
        note = {"changes_since": "Removed the probe file"}
        for action, body, field in (
            ("execute", {**REQUEST, "decisions": "B"}, "decisions"),
            ("review", {**REQUEST, "constraints": "B"}, "constraints"),
            ("feedback", {**FOLLOW, **note, "presrve": "B"}, "presrve"),
            ("verify", {**VERDICT, **note, "notes": "B"}, "notes"),
        ):
            with self.subTest(action=action):
                error = self.invoke(action, body, run if action in ("feedback", "verify") else None, ok=False)
                self.assertEqual(error["failure"], "unknown-fields: " + field)
                self.assertEqual(error["next_action"]["kind"], "fix_request")
        self.assertFalse((self.repo / "invocation.json").exists())
        extras = {"context": "Option B rejected", "acceptance": "Zero returns 0", "evidence": "total([0])"}
        update = self.invoke("feedback", {**FOLLOW, **note, **extras}, run)
        log = (Path(run["run"]) / "conversation.log").read_text()
        for key, value in extras.items():
            self.assertIn(key, update["sent"]["fields"])
            self.assertIn(value, log)
        self.assertEqual(update["handoff"], run["handoff"])

    def test_denied_tool_is_a_warning_without_private_input(self):
        self.start(behavior="denied")
        run = self.invoke("execute", REQUEST)
        self.assertEqual(run["state"], "awaiting_codex_review")
        self.assertEqual(run["warnings"][0]["warning_class"], "permission-denied")
        self.assertNotIn("PRIVATE_INPUT", json.dumps(run))
        self.use()
        self.assertEqual(self.invoke("feedback", FOLLOW, run)["warnings"], [])

    def test_pushed_branch_uses_default_base_or_fails(self):
        self.start()
        remote = self.root / "remote.git"
        subprocess.run(["git", "init", "--bare", str(remote)], check=True, capture_output=True)
        self.run_git(self.repo, "remote", "add", "origin", str(remote))
        self.run_git(self.repo, "push", "origin", "stage")
        self.run_git(self.repo, "checkout", "-b", "feature")
        self.run_git(self.repo, "push", "-u", "origin", "feature")
        empty = self.invoke("review", REQUEST, ok=False)
        self.assertEqual(empty["failure"], "empty-review-target")
        self.assertEqual(empty["next_action"]["kind"], "choose_target")
        (self.repo / "README.md").write_text("feature work")
        self.run_git(self.repo, "commit", "-am", "feature")
        self.run_git(self.repo, "push")
        run = self.invoke("review", REQUEST)
        self.assertEqual(run["review_target"]["target"], "stage")
        self.assertEqual(run["review_target"]["files"], 1)
        self.assertIn("feature work", (Path(run["run"]) / "context.md").read_text())

    def test_truncated_packet_is_reported(self):
        self.start()
        (self.repo / "README.md").write_text("long line\n" * 30000)
        (self.repo / "debug.log").write_text("skipped")
        run = self.invoke("review", REQUEST)
        self.assertTrue(run["review_target"]["diff_truncated"])
        self.assertEqual(run["review_target"]["skipped_untracked"], 1)
        self.assertIn("partial-review-packet", [item["warning_class"] for item in run["warnings"]])

    def accepted_run(self):
        self.start()
        (self.repo / "notes.txt").write_text("uncommitted user notes")
        run = self.invoke("execute", REQUEST)
        return self.invoke("verify", VERDICT, run)

    def commit(self, *paths):
        self.run_git(self.repo, "add", *paths)
        self.run_git(self.repo, "commit", "-m", "approved")
        return core.git_text(self.repo, "rev-parse", "HEAD")

    def test_approved_commit_continues_the_same_session(self):
        run = self.accepted_run()
        sha = self.commit("delegated.txt", "invocation.json")
        current = self.invoke("status", run=run)
        self.assertEqual(current["failure"], "head-mismatch")
        self.assertEqual(current["next_action"]["kind"], "commit")
        body = {"commit": sha, "inspection": "Compared the commit with the accepted files"}
        self.assertEqual(self.invoke("continue-commit", body, current, ok=False)["failure"], "missing-approval")
        body["approval"] = "User: commit it"
        moved = self.invoke("continue-commit", body, current)
        self.assertEqual((moved["state"], moved["head"]), ("committed", sha))
        follow = self.invoke("feedback", FOLLOW, moved)
        self.assertEqual(follow["session"], run["session"])
        self.assertEqual(follow["state"], "awaiting_codex_review")
        self.assertEqual((self.repo / "notes.txt").read_text(), "uncommitted user notes")

    def test_commit_continuation_rejects_gitlinks(self):
        run = self.accepted_run()
        parent = run["head"]
        self.run_git(self.repo, "update-index", "--add", "--cacheinfo", f"160000,{parent},nested")
        sha = self.commit("delegated.txt")
        current = self.invoke("status", run=run)
        body = {"commit": sha, "inspection": "Reviewed", "approval": "Approved"}
        self.assertEqual(self.invoke("continue-commit", body, current, ok=False)["failure"], "commit-content-mismatch")

    def test_commit_continuation_rejects_anything_else(self):
        run = self.accepted_run()
        body = {"inspection": "Checked", "approval": "User: commit it"}

        def attempt(commit):
            return self.invoke("continue-commit", {**body, "commit": commit}, self.invoke("status", run=run), ok=False)[
                "failure"
            ]

        base_sha = core.git_text(self.repo, "rev-parse", "HEAD")
        self.assertEqual(attempt(base_sha), "commit-mismatch")
        (self.repo / "delegated.txt").write_text("changed after acceptance")
        sha = self.commit("delegated.txt")
        self.assertEqual(attempt(sha), "commit-content-mismatch")
        sha = self.commit("invocation.json")
        self.assertEqual(attempt(sha), "commit-parent-mismatch")

    def test_commit_continuation_requires_acceptance(self):
        self.start()
        run = self.invoke("execute", REQUEST)
        sha = self.commit("delegated.txt")
        body = {"inspection": "Checked", "approval": "User: commit it", "commit": sha}
        current = self.invoke("status", run=run)
        self.assertEqual(
            self.invoke("continue-commit", body, current, ok=False)["failure"], "accepted-decision-required"
        )

    def test_reviewer_prompts_state_the_deliverable(self):
        self.start()
        (self.repo / "README.md").write_text("Review this")
        run = self.invoke("review", REQUEST)
        self.invoke("feedback", FOLLOW, run)
        self.assertIn(core.REVIEW_DELIVERY, (Path(run["run"]) / "prompt.md").read_text())
        self.assertEqual((Path(run["run"]) / "conversation.log").read_text().count(core.REVIEW_DELIVERY), 2)

    def test_turn_summary_is_one_line(self):
        self.start()
        run = self.invoke("execute", REQUEST)
        self.assertNotIn("\n", run["turn_summary"])
        for part in ("sent: task", run["session"][:8], "delegated.txt", "next: verify"):
            self.assertIn(part, run["turn_summary"])

    def test_reviewer_and_login_recovery_keep_the_session(self):
        self.start()
        (self.repo / "README.md").write_text("Review this")
        for action, behavior, failure in (
            ("review", "spend", "claude-spend-limit"),
            ("execute", "json-auth", "claude-auth"),
        ):
            with self.subTest(action=action):
                self.use()
                run = self.invoke(action, REQUEST)
                self.use(behavior)
                failed = self.invoke("feedback", FOLLOW, run, ok=False)
                self.assertEqual((failed["state"], failed["failure"]), ("recoverable", failure))
                self.use()
                resumed = self.invoke("feedback", {**FOLLOW, "recovery": "Cause resolved"}, failed)
                self.assertEqual(resumed["session"], run["session"])
                self.assertEqual(resumed["state"], "awaiting_codex_review")

    @unittest.skipIf(os.name == "nt", "POSIX signal delivery")
    def test_interrupted_preflight_releases_locks(self):
        self.start(auth_variant="slow")
        locks = Path(self.env["CODEX_HOME"]) / core.PLUGIN_ID / "locks"
        with subprocess.Popen(
            [sys.executable, "-B", str(RUNNER), "execute"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            cwd=self.repo,
            env=self.env,
        ) as proc:
            proc.stdin.write(json.dumps(REQUEST))
            proc.stdin.close()
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline and not (locks.is_dir() and any(locks.iterdir())):
                time.sleep(0.02)
            self.assertTrue(any(locks.iterdir()))
            proc.terminate()
            output = json.loads(proc.stdout.read())
        self.assertEqual(proc.returncode, 130)
        self.assertEqual(output["failure"], "claude-cancelled")
        self.assertEqual(list(locks.iterdir()), [])

    def test_failure_actions_do_not_mislead(self):
        sys.path.insert(0, str(RUNNER.parent))
        import coordinate

        self.assertNotIn("recovery", coordinate.next_action("claude-spend-limit", "blocked")["detail"])
        self.assertEqual(coordinate.next_action("invalid-stream-tail")["kind"], "new_run")
        self.assertEqual(coordinate.next_action("unexpected-chat-tools")["kind"], "inspect")
