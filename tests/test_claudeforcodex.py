import argparse
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import unittest
import uuid
from pathlib import Path
from unittest import mock

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = PLUGIN_ROOT / "scripts" / "claudeforcodex.py"


spec = importlib.util.spec_from_file_location("claudeforcodex", SCRIPT_PATH)
claudeforcodex = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(claudeforcodex)


class ClaudeCodeForCodexTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self.tmp.name)
        # Keep the developer's Git defaults, hooks and signing policy out of disposable repositories.
        self.env_patch = mock.patch.dict(
            os.environ,
            {
                "CODEX_HOME": str(self.root / "codex"),
                "GIT_CONFIG_GLOBAL": str(self.root / "test-gitconfig"),
                "GIT_CONFIG_NOSYSTEM": "1",
            },
        )
        self.env_patch.start()
        for key in ("CLAUDEFORCODEX_MODEL", "CLAUDEFORCODEX_EFFORT", "CLAUDE_CODE_EFFORT_LEVEL", "ANTHROPIC_MODEL"):
            os.environ.pop(key, None)
        self.addCleanup(self.env_patch.stop)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def run_git(self, repo: Path, *args: str) -> None:
        subprocess.run(["git", *args], cwd=repo, check=True, text=True, capture_output=True)

    def make_repo(self, branch: str = "stage") -> Path:
        repo = self.root / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-b", "stage"], cwd=repo, check=True, text=True, capture_output=True)
        self.run_git(repo, "config", "user.email", "test@example.com")
        self.run_git(repo, "config", "user.name", "Test User")
        self.run_git(repo, "config", "maintenance.auto", "false")
        self.run_git(repo, "config", "gc.auto", "0")
        (repo / "README.md").write_text("# test\n", encoding="utf-8")
        self.run_git(repo, "add", "README.md")
        self.run_git(repo, "commit", "-m", "initial")
        if branch != "stage":
            self.run_git(repo, "checkout", "-b", branch)
        return repo

    def commit_change(self, repo: Path) -> None:
        (repo / "README.md").write_text("# feature work\n", encoding="utf-8")
        self.run_git(repo, "commit", "-am", "feature work")

    def install_stub_claude(
        self,
        behavior: str = "ok",
        help_variant: str = "modern",
        ultrareview_variant: str = "modern",
        auth_variant: str = "ok",
    ) -> dict[str, str]:
        bin_dir = self.root / "bin"
        bin_dir.mkdir(exist_ok=True)
        stub = bin_dir / "claude_stub.py"
        stub.write_text(
            textwrap.dedent(
                f"""\
                import json
                import subprocess
                import os
                import time
                import sys
                from pathlib import Path

                args = sys.argv[1:]
                if args == ["--version"]:
                    print("2.1.179 (Claude Code)")
                    raise SystemExit(0)
                if args == ["--help"]:
                    variant = {help_variant!r}
                    if variant == "minimal":
                        print("Usage: claude -p --tools")
                    elif variant == "no-tools":
                        print("Usage: claude -p")
                    else:
                        if variant == "long":
                            print("Detailed Claude help " * 1000)
                        print(
                            "Usage: claude -p --print --add-dir --session-id --resume --name "
                            "--model --effort --permission-mode "
                            "(choices: acceptEdits, auto, bypassPermissions, manual, dontAsk, plan) "
                            "--tools --disallowedTools --output-format "
                            "--json-schema --allowedTools --verbose --stream-json --restricted "
                            "--strict-mcp-config --settings --no-chrome"
                        )
                        if variant != "no-safe-mode":
                            print("--safe-mode")
                        if variant != "no-minimal":
                            print("--disable-slash-commands")
                    raise SystemExit(0)
                if args == ["auth", "status"]:
                    if {auth_variant!r} == "slow":
                        time.sleep(8)
                    if {auth_variant!r} == "unsupported":
                        print("unknown command 'auth'", file=sys.stderr)
                        raise SystemExit(1)
                    auth = {{
                        "loggedIn": True,
                        "authMethod": "claude.ai",
                        "subscriptionType": "max",
                        "email": "private@example.com",
                        "orgId": "private-org",
                    }}
                    if {auth_variant!r} == "api":
                        auth["authMethod"] = "api_key"
                        auth["subscriptionType"] = None
                    print(json.dumps(auth))
                    raise SystemExit(0)
                if args == ["ultrareview", "--help"]:
                    variant = {ultrareview_variant!r}
                    if variant == "unsupported":
                        print("unknown command ultrareview", file=sys.stderr)
                        raise SystemExit(1)
                    print("Usage: claude ultrareview" + ("" if variant == "legacy" else " --json --timeout"))
                    raise SystemExit(0)
                if args and args[0] == "ultrareview":
                    print("- P2: Ultra finding")
                    raise SystemExit(0)
                if args and args[0] == "-p":
                    prompt = sys.stdin.read()
                    if {behavior!r} == "native-preferences":
                        assert os.environ["ANTHROPIC_MODEL"] == "new-native-model"
                        assert os.environ["CLAUDE_CODE_EFFORT_LEVEL"] == "new-native-level"
                        assert "--model" not in args and "--effort" not in args
                    if {behavior!r} == "selected":
                        assert prompt.count("Selected detail") == (0 if "--resume" in args else 1)
                        assert "Selected detail" not in str(args)
                    if "--safe-mode" in args:
                        assert args[args.index("--tools")+1] == ""
                        assert "--add-dir" not in args and "--restricted" in args
                        assert "--strict-mcp-config" in args and "--disable-slash-commands" in args
                        assert "--no-chrome" in args and "bypassPermissions" not in args
                        assert json.loads(args[args.index("--settings")+1])["disableAllHooks"]
                        review = "--json-schema" in args
                        assert args[args.index("--permission-mode")+1] == ("plan" if review else "auto")
                        if {behavior!r} == "chat-tools":
                            print(json.dumps({{"type":"system","subtype":"init","tools":["Bash"]}}))
                        if {behavior!r} == "chat-mutation":
                            Path("notes.txt").write_text("concurrent change")
                        if {behavior!r} == "chat-spend":
                            flag = "--resume" if "--resume" in args else "--session-id"
                            print(json.dumps({{"type":"result","session_id":args[args.index(flag)+1],
                                              "is_error":True,"result":"You've hit your weekly limit"}}))
                            raise SystemExit(0)
                        if not review:
                            flag = "--resume" if "--resume" in args else "--session-id"
                            print(json.dumps({{"type":"result","session_id":args[args.index(flag)+1],
                                              "is_error":False,"result":"Borrador completo."}}))
                            raise SystemExit(0)
                    if {behavior!r} == "spend":
                        print("You've hit your monthly spend limit · raise it at claude.ai/settings/usage")
                        raise SystemExit(1)
                    if "# Claude Execution for Codex" in prompt or "Continue the Claude Execution for Codex" in prompt:
                        invocation = {{"argv": args, "effort_env": os.environ.get("CLAUDE_CODE_EFFORT_LEVEL")}}
                        Path("invocation.json").write_text(json.dumps(invocation))
                        Path("delegated.txt").write_text("created by delegated task\\n", encoding="utf-8")
                        if {behavior!r} == "edit-readme":
                            Path("README.md").write_text("# edited by Claude")
                        if {behavior!r} == "undo":
                            Path("delegated.txt").unlink()
                            subprocess.run(["git", "restore", "README.md"], check=True)
                        if {behavior!r} in ("stage", "stage-spend"):
                            subprocess.run(["git", "add", "delegated.txt"], check=True)
                        if {behavior!r} == "pricing":
                            assert "pricing.py" in prompt
                            body = "def total(values):\\n"
                            if "--resume" in args:
                                assert "Mantener el nombre" in prompt
                                body += "    " + repr("Suma importes.") + "\\n"
                            Path("pricing.py").write_text(body + "    return sum(values)\\n")
                        should_commit = {behavior!r} == "commit" or (
                            {behavior!r} == "commit-followup" and "Continue the Claude Execution for Codex" in prompt
                        )
                        if should_commit:
                            subprocess.run(["git", "add", "delegated.txt"], check=True)
                            subprocess.run(["git", "commit", "-m", "unexpected delegated commit"], check=True)
                        if {behavior!r} == "create-ref":
                            subprocess.run(["git", "branch", "unexpected-ref"], check=True)
                        if {behavior!r} == "restore-preexisting":
                            subprocess.run(["git", "restore", "README.md"], check=True)
                        if {behavior!r} == "overwrite-preexisting":
                            Path("README.md").write_text("# overwritten by delegated task\\n", encoding="utf-8")
                        session_flag = "--resume" if "--resume" in args else "--session-id"
                        session_id = args[args.index(session_flag) + 1]
                        if session_id.endswith(".jsonl"):
                            for line in Path(session_id).read_text().splitlines():
                                record = json.loads(line)
                                if record.get("type") in ("user", "assistant") and not record.get("isSidechain"):
                                    session_id = record["sessionId"]
                        if {behavior!r} == "oversized-image":
                            print(json.dumps({{"type": "assistant", "session_id": session_id,
                                              "message": {{"content": [{{"type": "image", "source": {{
                                                  "type": "base64", "media_type": "image/png", "data": "A" * 1_100_000
                                              }}}}]}}}}))
                        if {behavior!r} == "oversized-terminal":
                            print(json.dumps({{"type": "result", "session_id": session_id,
                                              "is_error": False, "result": "Z" * 1_100_000}}))
                            raise SystemExit(0)
                        if {behavior!r} in ("json-spend", "json-auth", "stage-spend"):
                            message = "Please log in to continue"
                            if {behavior!r} != "json-auth":
                                message = "You've hit your monthly spend limit"
                            print(json.dumps({{"type": "result", "session_id": session_id,
                                              "is_error": True, "subtype": "error_during_execution",
                                              "result": message}}))
                            raise SystemExit(0)
                        if {behavior!r} == "missing-result":
                            print(json.dumps({{"type": "assistant", "session_id": session_id}}))
                            raise SystemExit(0)
                        if {behavior!r} == "malformed":
                            print("{{broken json")
                            raise SystemExit(0)
                        if {behavior!r} == "missing-session":
                            print(json.dumps({{"type": "result", "result": "done", "is_error": False}}))
                            raise SystemExit(0)
                        if {behavior!r} in ("slow", "partial-line", "spawn-child"):
                            if {behavior!r} == "spawn-child":
                                child_code = "import time; from pathlib import Path; time.sleep(1.5); "
                                child_code += "Path('child-survived').write_text('bad')"
                                child = subprocess.Popen([sys.executable, "-c", child_code])
                                Path("child.pid").write_text(str(child.pid))
                            event = json.dumps({{"type": "assistant", "session_id": session_id,
                                                "message": {{"content": [{{"type": "text", "text": "Working now"}}]}}}})
                            if {behavior!r} == "partial-line":
                                sys.stdout.write(event[:20])
                                sys.stdout.flush()
                                time.sleep(0.15)
                                print(event[20:], flush=True)
                            else:
                                print(event, flush=True)
                            print("progress diagnostic", file=sys.stderr, flush=True)
                            time.sleep(10 if {behavior!r} == "spawn-child" else 0.7)
                        if {behavior!r} == "wrong-session":
                            session_id = "00000000-0000-0000-0000-000000000000"
                        denied = [{{"tool_name": "Bash", "tool_input": {{"command": "PRIVATE_INPUT"}}}}]
                        print(json.dumps({{"type": "result", "result": "Delegated task completed.",
                                          "permission_denials": denied if {behavior!r} == "denied" else [],
                                          "session_id": session_id,
                                          "is_error": {behavior!r} == "json-error"}}))
                        raise SystemExit(0)
                    if {behavior!r} == "review-mutation":
                        Path("README.md").write_text("unexpected edit")
                    findings = {{
                        "findings": [{{
                            "severity": "P1", "title": "Bug", "file": "README.md", "line": 1,
                            "evidence": "e", "why_it_matters": "w", "suggested_fix": "f", "confidence": "high"
                        }}],
                        "open_questions": [], "test_gaps": [], "summary": "s"
                    }}
                    session_flag = "--resume" if "--resume" in args else "--session-id"
                    session_id = args[args.index(session_flag) + 1] if session_flag in args else "review-session"
                    if {behavior!r} == "pricing":
                        if "or None" in Path("pricing.py").read_text():
                            findings["findings"][0].update(file="pricing.py",line=2,title="Zero becomes None")
                        else:
                            findings["findings"] = []
                    if {behavior!r} == "review-empty":
                        findings["findings"] = []
                    if {behavior!r} == "review-slow":
                        print(json.dumps({{"type": "assistant", "session_id": session_id,
                                          "message": {{"content": [{{"type": "text", "text": "Reviewing"}}]}}}}),
                              flush=True)
                        time.sleep(1)
                    if {behavior!r} in ("review-refusal", "review-nonschema"):
                        value = json.dumps({{"summary": "looks okay"}})
                        if {behavior!r} == "review-refusal":
                            value = "I cannot perform this review."
                        print(json.dumps({{"type": "result", "result": value,
                                          "session_id": session_id, "is_error": False}}))
                        raise SystemExit(0)
                    print(json.dumps({{"type": "result", "result": json.dumps(findings),
                                      "structured_output": findings, "session_id": session_id, "is_error": False}}))
                    raise SystemExit(0)
                print("unknown command", file=sys.stderr)
                raise SystemExit(1)
                """
            ),
            encoding="utf-8",
        )
        env = os.environ.copy()
        env["CLAUDEFORCODEX_CLAUDE_BIN"] = str(stub)
        return env

    def with_env(self, env: dict[str, str]):
        return mock.patch.dict(os.environ, env, clear=False)

    def test_doctor_missing_claude_reports_blocker(self) -> None:
        repo = self.make_repo()
        with self.with_env({"CLAUDEFORCODEX_CLAUDE_BIN": str(self.root / "missing-claude")}):
            payload = claudeforcodex.doctor_payload(repo, "auto", "auto")
        self.assertIn("claude-missing", payload["blockers"])
        self.assertFalse(payload["ok"])

    def test_windows_fallback_roots_include_global_npm_bin(self) -> None:
        appdata = self.root / "AppData" / "Roaming"
        roots = claudeforcodex.claude_fallback_roots(
            platform_name="nt",
            environ={"APPDATA": str(appdata)},
            home=self.root / "home",
        )
        self.assertEqual(roots[0], appdata / "npm")

    def test_windows_batch_wrappers_are_rejected(self) -> None:
        wrapper = self.root / "claude.cmd"
        wrapper.write_text("@echo off\n", encoding="utf-8")
        self.assertTrue(claudeforcodex.is_unsafe_windows_batch(str(wrapper), platform_name="nt"))
        self.assertIsNone(claudeforcodex.safe_claude_candidate(str(wrapper), platform_name="nt"))
        with self.with_env({"CLAUDEFORCODEX_CLAUDE_BIN": str(wrapper)}):
            self.assertIsNone(claudeforcodex.claude_executable(platform_name="nt"))

    def test_windows_native_and_python_claude_candidates_are_allowed(self) -> None:
        self.assertEqual(
            claudeforcodex.safe_claude_candidate("C:/Claude/claude.exe", platform_name="nt"),
            "C:/Claude/claude.exe",
        )
        self.assertEqual(
            claudeforcodex.safe_claude_candidate("C:/Claude/claude.py", platform_name="nt"),
            "C:/Claude/claude.py",
        )

    def test_doctor_with_stub_auth_json(self) -> None:
        repo = self.make_repo(branch="feature/test")
        env = self.install_stub_claude()
        with self.with_env(env):
            payload = claudeforcodex.doctor_payload(repo, "auto", "auto")
        self.assertTrue(payload["auth"]["loggedIn"])
        self.assertNotIn("email", payload["auth"])
        self.assertNotIn("orgId", payload["auth"])
        self.assertTrue(payload["ultrareview_supported"])
        self.assertTrue(payload["capabilities"]["prompt"]["structured_json"])
        self.assertEqual(payload["target_resolution"]["target"], "stage")

    def test_doctor_blocks_unsupported_auth_status(self) -> None:
        repo = self.make_repo(branch="feature/test")
        env = self.install_stub_claude(auth_variant="unsupported")
        with self.with_env(env):
            payload = claudeforcodex.doctor_payload(repo, "auto", "auto")
        self.assertNotIn("claude-auth", payload["blockers"])
        self.assertIn("auth-status-unknown", payload["blockers"])
        self.assertFalse(payload["ok"])

    def test_claude_version_probe_timeout_returns_none(self) -> None:
        repo = self.make_repo(branch="feature/test")
        env = self.install_stub_claude()
        original_run_command = claudeforcodex.run_command

        def timeout_on_version(args, **kwargs):
            if "--version" in args:
                raise subprocess.TimeoutExpired(args, kwargs.get("timeout"))
            return original_run_command(args, **kwargs)

        with (
            self.with_env(env),
            mock.patch.object(
                claudeforcodex,
                "run_command",
                side_effect=timeout_on_version,
            ),
        ):
            self.assertIsNone(claudeforcodex.claude_version(repo))

    def test_auth_probe_timeout_is_blocker(self) -> None:
        repo = self.make_repo(branch="feature/test")
        env = self.install_stub_claude()
        original_run_command = claudeforcodex.run_command

        def timeout_on_auth(args, **kwargs):
            if "auth" in args and "status" in args:
                raise subprocess.TimeoutExpired(args, kwargs.get("timeout"))
            return original_run_command(args, **kwargs)

        with (
            self.with_env(env),
            mock.patch.object(
                claudeforcodex,
                "run_command",
                side_effect=timeout_on_auth,
            ),
        ):
            payload = claudeforcodex.doctor_payload(repo, "auto", "auto")
        self.assertIn("auth-status-timeout", payload["blockers"])
        self.assertNotIn("claude-auth", payload["blockers"])
        self.assertFalse(payload["ok"])

    def test_options_payload_lists_models_efforts_and_cli_flags(self) -> None:
        repo = self.make_repo()
        env = self.install_stub_claude()
        with self.with_env(env):
            payload = claudeforcodex.options_payload(repo)
        self.assertTrue(payload["model_flag_supported"])
        self.assertTrue(payload["effort_flag_supported"])
        for field in ("model", "effort"):
            self.assertEqual(payload["defaults"][field], {"value": None, "source": "claude-cli"})
        self.assertIsNone(payload["default_selection"])
        self.assertTrue(all(item["source"] == "claude-help" for item in payload["models"]))
        self.assertNotIn("opus", [item["value"] for item in payload["models"]])
        self.assertIn("max", [item["value"] for item in payload["efforts"]])

    def test_review_parser_defaults_to_prompt_mode(self) -> None:
        args = claudeforcodex.build_parser().parse_args(["review"])
        self.assertEqual(args.mode, "prompt")
        self.assertIsNone(args.model)
        self.assertIsNone(args.effort)

    def test_public_manifest_and_skill_names_match_runtime(self) -> None:
        manifest = json.loads((PLUGIN_ROOT / ".codex-plugin" / "plugin.json").read_text(encoding="utf-8"))
        marketplace = json.loads((PLUGIN_ROOT / ".agents" / "plugins" / "marketplace.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["name"], claudeforcodex.PLUGIN_ID)
        self.assertEqual(manifest["version"], claudeforcodex.PLUGIN_VERSION)
        self.assertEqual(marketplace["name"], claudeforcodex.PLUGIN_ID)
        self.assertEqual(marketplace["plugins"][0]["name"], claudeforcodex.PLUGIN_ID)
        skill_names = {path.parent.name for path in (PLUGIN_ROOT / "skills").glob("*/SKILL.md")}
        expected = {"delegate-claude": "delegate-claude", "review-claude": "review-claude"}
        self.assertEqual(skill_names, set(expected))
        for slug, label in expected.items():
            directory = PLUGIN_ROOT / "skills" / slug
            self.assertIn(f"name: {slug}\n", (directory / "SKILL.md").read_text(encoding="utf-8"))
            self.assertIn(
                f'display_name: "{label}"', (directory / "agents" / "openai.yaml").read_text(encoding="utf-8")
            )

    def test_default_prompt_run_inherits_cli_preferences(self) -> None:
        repo = self.make_repo(branch="stage")
        (repo / "README.md").write_text("# changed\n", encoding="utf-8")
        env = self.install_stub_claude()
        review_root = self.root / "reviews"
        with self.with_env(env):
            self.assertEqual(
                claudeforcodex.prepare(
                    argparse.Namespace(
                        repo=str(repo),
                        target="auto",
                        artifact_root=str(review_root),
                        notes="Current Codex task changed README.md.",
                        max_diff_bytes=10000,
                        include_untracked="auto",
                    )
                ),
                0,
            )
            review_dir = next(review_root.iterdir())
            code = claudeforcodex.run_claude(
                argparse.Namespace(
                    review_dir=str(review_dir),
                    mode="prompt",
                    target=None,
                    timeout_minutes=1,
                    model=None,
                    effort=None,
                )
            )
        self.assertEqual(code, 0)
        command = json.loads((review_dir / "command-prompt.json").read_text(encoding="utf-8"))
        argv = command["argv"]
        self.assertNotIn("--model", argv)
        self.assertNotIn("--effort", argv)

    def test_commit_range_packet_also_includes_current_worktree(self) -> None:
        repo = self.make_repo(branch="feature/test")
        base = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=repo, check=True, text=True, capture_output=True
        ).stdout.strip()
        (repo / "README.md").write_text("# committed in chat\n", encoding="utf-8")
        self.run_git(repo, "add", "README.md")
        self.run_git(repo, "commit", "-m", "chat commit")
        (repo / "README.md").write_text("# uncommitted in chat\n", encoding="utf-8")
        context = claudeforcodex.collect_git_context(
            repo,
            f"{base}..HEAD",
            10000,
            claudeforcodex.analyze_worktree(repo),
        )
        self.assertIn(f"git diff {base}..HEAD", context)
        self.assertIn("# committed in chat", context)
        self.assertIn("git diff --name-status", context)
        self.assertIn("# uncommitted in chat", context)

    def test_target_detection_stage_dirty_tracked_uses_prompt(self) -> None:
        repo = self.make_repo(branch="stage")
        (repo / "README.md").write_text("# changed\n", encoding="utf-8")
        resolved = claudeforcodex.resolve_target(repo, "auto", "auto")
        self.assertEqual(resolved["mode_hint"], "prompt")
        self.assertEqual(resolved["target_source"], "working-tree")

    def test_target_detection_stage_only_skipped_untracked_is_unresolved(self) -> None:
        repo = self.make_repo(branch="stage")
        (repo / "debug.log").write_text("noise\n", encoding="utf-8")
        resolved = claudeforcodex.resolve_target(repo, "auto", "auto")
        self.assertEqual(resolved["failure_class"], "target-unresolved")

    def test_target_detection_uses_master_as_portable_default(self) -> None:
        repo = self.make_repo(branch="stage")
        self.run_git(repo, "branch", "-m", "master")
        self.run_git(repo, "checkout", "-b", "feature/test")
        resolved = claudeforcodex.resolve_target(repo, "auto", "auto")
        self.assertEqual(resolved["target"], "master")
        self.assertEqual(resolved["target_source"], "well-known-default")

    def test_configured_default_takes_precedence_over_portable_fallback(self) -> None:
        repo = self.make_repo()
        self.run_git(repo, "config", "init.defaultBranch", "master")
        self.run_git(repo, "branch", "-m", "master")
        self.run_git(repo, "checkout", "-b", "feature/test")
        resolved = claudeforcodex.resolve_target(repo, "auto", "auto")
        self.assertEqual(resolved["target"], "master")
        self.assertEqual(resolved["target_source"], "configured-default")

    def test_target_detection_uses_develop_as_portable_default(self) -> None:
        repo = self.make_repo(branch="stage")
        self.run_git(repo, "branch", "-m", "develop")
        self.run_git(repo, "checkout", "-b", "feature/test")
        resolved = claudeforcodex.resolve_target(repo, "auto", "auto")
        self.assertEqual(resolved["target"], "develop")
        self.assertEqual(resolved["target_source"], "well-known-default")

    def test_sensitive_untracked_files_are_never_included(self) -> None:
        repo = self.make_repo(branch="stage")
        (repo / ".env").write_text("TOKEN=secret\n", encoding="utf-8")
        (repo / ".env.example").write_text("TOKEN=placeholder\n", encoding="utf-8")
        (repo / "private.pem").write_text("private key\n", encoding="utf-8")
        (repo / "code.py").write_text("print('safe')\n", encoding="utf-8")
        self.assertEqual(claudeforcodex.classify_untracked_path(repo, ".env")["reason"], "sensitive-name")
        self.assertEqual(
            claudeforcodex.classify_untracked_path(repo, "private.pem")["reason"],
            "sensitive-extension",
        )
        self.assertTrue(claudeforcodex.classify_untracked_path(repo, ".env.example")["reviewable"])
        self.assertTrue(claudeforcodex.classify_untracked_path(repo, "code.py")["reviewable"])

    @unittest.skipIf(os.name == "nt", "creating symlinks requires elevated Windows privileges")
    def test_untracked_symlink_is_never_included(self) -> None:
        repo = self.make_repo(branch="stage")
        outside = self.root / "outside.txt"
        outside.write_text("private\n", encoding="utf-8")
        (repo / "linked.txt").symlink_to(outside)
        analysis = claudeforcodex.analyze_worktree(repo, "all")
        skipped = {item["path"]: item["reason"] for item in analysis["skipped_untracked"]}
        self.assertEqual(skipped["linked.txt"], "symlink")

    def test_default_artifact_root_uses_codex_home(self) -> None:
        repo = self.make_repo(branch="stage")
        codex_home = self.root / "codex-home"
        with self.with_env({"CODEX_HOME": str(codex_home)}):
            artifact_root = claudeforcodex.choose_artifact_root(repo, None)
        self.assertEqual(artifact_root, (codex_home / "claude-code-for-codex/reviews" / "repo").resolve())
        self.assertTrue(artifact_root.is_dir())
        if os.name != "nt":
            self.assertEqual(artifact_root.stat().st_mode & 0o777, 0o700)

    def test_review_directories_are_unique_and_private(self) -> None:
        repo = self.make_repo(branch="stage")
        review_root = self.root / "reviews"
        first = claudeforcodex.create_review_dir(repo, str(review_root), "review")
        second = claudeforcodex.create_review_dir(repo, str(review_root), "review")
        self.assertNotEqual(first, second)
        if os.name != "nt":
            self.assertEqual(first.stat().st_mode & 0o777, 0o700)

    @unittest.skipIf(os.name == "nt", "POSIX permission preservation is not meaningful on Windows")
    def test_existing_artifact_root_permissions_are_preserved(self) -> None:
        repo = self.make_repo(branch="stage")
        shared_root = self.root / "shared-reviews"
        shared_root.mkdir(mode=0o755)
        shared_root.chmod(0o755)
        resolved = claudeforcodex.choose_artifact_root(repo, str(shared_root))
        self.assertEqual(resolved, shared_root.resolve())
        self.assertEqual(shared_root.stat().st_mode & 0o777, 0o755)

    def test_user_target_wins(self) -> None:
        repo = self.make_repo(branch="stage")
        resolved = claudeforcodex.resolve_target(repo, "HEAD", "auto")
        self.assertEqual(resolved["target"], "HEAD")
        self.assertEqual(resolved["target_source"], "user")
        self.assertEqual(resolved["mode_hint"], "prompt")

    def test_invalid_explicit_target_fails_closed(self) -> None:
        repo = self.make_repo(branch="stage")
        resolved = claudeforcodex.resolve_target(repo, "https://example.com/pull/123", "auto")
        self.assertEqual(resolved["failure_class"], "target-unresolved")
        self.assertEqual(resolved["target_source"], "invalid-explicit-target")

    def test_low_level_run_rejects_invalid_target_override(self) -> None:
        repo = self.make_repo(branch="feature/test")
        self.commit_change(repo)
        env = self.install_stub_claude()
        review_root = self.root / "reviews"
        self.assertEqual(
            claudeforcodex.prepare(
                argparse.Namespace(
                    repo=str(repo),
                    target="auto",
                    artifact_root=str(review_root),
                    notes="",
                    max_diff_bytes=10000,
                    include_untracked="auto",
                )
            ),
            0,
        )
        review_dir = next(review_root.iterdir())
        code = claudeforcodex.run_claude(
            argparse.Namespace(
                review_dir=str(review_dir),
                mode="prompt",
                target="--malicious-option",
                timeout_minutes=1,
                model=None,
                effort=None,
            )
        )
        self.assertEqual(code, 2)
        meta = json.loads((review_dir / "meta.json").read_text(encoding="utf-8"))
        self.assertNotIn("failure_class", meta)
        self.assertEqual(meta["target"], "stage")
        self.assertEqual(meta["status"], "prepared")
        self.assertFalse((review_dir / "blocked.md").exists())

        with self.with_env(env):
            retry_code = claudeforcodex.run_claude(
                argparse.Namespace(
                    review_dir=str(review_dir),
                    mode="prompt",
                    target=None,
                    timeout_minutes=1,
                    model=None,
                    effort=None,
                )
            )
        self.assertEqual(retry_code, 0)
        self.assertEqual(claudeforcodex.finalize(argparse.Namespace(review_dir=str(review_dir))), 0)
        meta = json.loads((review_dir / "meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["status"], "finalized")
        self.assertNotIn("failure_class", meta)

    def test_low_level_run_rejects_target_that_differs_from_packet(self) -> None:
        repo = self.make_repo(branch="feature/test")
        self.commit_change(repo)
        review_root = self.root / "reviews"
        self.assertEqual(
            claudeforcodex.prepare(
                argparse.Namespace(
                    repo=str(repo),
                    target="auto",
                    artifact_root=str(review_root),
                    notes="",
                    max_diff_bytes=10000,
                    include_untracked="auto",
                )
            ),
            0,
        )
        review_dir = next(review_root.iterdir())
        code = claudeforcodex.run_claude(
            argparse.Namespace(
                review_dir=str(review_dir),
                mode="prompt",
                target="HEAD",
                timeout_minutes=1,
                model=None,
                effort=None,
            )
        )
        self.assertEqual(code, 2)
        meta = json.loads((review_dir / "meta.json").read_text(encoding="utf-8"))
        self.assertNotIn("failure_class", meta)
        self.assertEqual(meta["target"], "stage")
        self.assertEqual(meta["status"], "prepared")

    def test_successful_retry_clears_stale_failure_state(self) -> None:
        repo = self.make_repo(branch="feature/test")
        self.commit_change(repo)
        env = self.install_stub_claude()
        review_root = self.root / "reviews"
        self.assertEqual(
            claudeforcodex.prepare(
                argparse.Namespace(
                    repo=str(repo),
                    target="auto",
                    artifact_root=str(review_root),
                    notes="",
                    max_diff_bytes=10000,
                    include_untracked="auto",
                )
            ),
            0,
        )
        review_dir = next(review_root.iterdir())
        meta_path = review_dir / "meta.json"
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        meta["status"] = "failed"
        meta["failure_class"] = "target-mismatch"
        meta_path.write_text(json.dumps(meta), encoding="utf-8")
        (review_dir / "blocked.md").write_text("stale blocker", encoding="utf-8")

        with self.with_env(env):
            code = claudeforcodex.run_claude(
                argparse.Namespace(
                    review_dir=str(review_dir),
                    mode="prompt",
                    target=None,
                    timeout_minutes=1,
                    model=None,
                    effort=None,
                )
            )
        self.assertEqual(code, 0)
        updated = json.loads(meta_path.read_text(encoding="utf-8"))
        self.assertEqual(updated["status"], "claude-complete")
        self.assertNotIn("failure_class", updated)
        self.assertFalse((review_dir / "blocked.md").exists())

    def test_prompt_run_uses_stdin_json_schema_and_read_only_tools(self) -> None:
        repo = self.make_repo(branch="stage")
        (repo / "README.md").write_text("# changed\n", encoding="utf-8")
        env = self.install_stub_claude()
        review_root = self.root / "reviews"
        with self.with_env(env):
            code = claudeforcodex.prepare(
                argparse.Namespace(
                    repo=str(repo),
                    target="auto",
                    artifact_root=str(review_root),
                    notes="",
                    max_diff_bytes=10000,
                    include_untracked="auto",
                )
            )
            self.assertEqual(code, 0)
            review_dir = next(review_root.iterdir())
            code = claudeforcodex.run_claude(
                argparse.Namespace(
                    review_dir=str(review_dir),
                    mode="auto",
                    target=None,
                    timeout_minutes=1,
                    model=None,
                    effort=None,
                )
            )
        self.assertEqual(code, 0)
        command = json.loads((review_dir / "command-prompt.json").read_text(encoding="utf-8"))
        self.assertEqual(command["stdin"], "prompt sent via stdin")
        argv = command["argv"]
        self.assertIn("--json-schema", argv)
        self.assertIn("--output-format", argv)
        self.assertIn("Read,Grep,Glob", argv)
        self.assertIn("--restricted", argv)
        self.assertIn("--strict-mcp-config", argv)
        self.assertIn("--settings", argv)
        settings = json.loads(argv[argv.index("--settings") + 1])
        self.assertTrue(settings["disableAllHooks"])
        self.assertNotIn("Bash", ",".join(argv))
        self.assertNotIn("--allowedTools", argv)

    def test_prompt_run_uses_selected_model_and_effort(self) -> None:
        repo = self.make_repo(branch="stage")
        (repo / "README.md").write_text("# changed\n", encoding="utf-8")
        env = self.install_stub_claude()
        review_root = self.root / "reviews"
        with self.with_env(env):
            self.assertEqual(
                claudeforcodex.prepare(
                    argparse.Namespace(
                        repo=str(repo),
                        target="auto",
                        artifact_root=str(review_root),
                        notes="",
                        max_diff_bytes=10000,
                        include_untracked="auto",
                    )
                ),
                0,
            )
            review_dir = next(review_root.iterdir())
            code = claudeforcodex.run_claude(
                argparse.Namespace(
                    review_dir=str(review_dir),
                    mode="prompt",
                    target=None,
                    timeout_minutes=1,
                    model="sonnet",
                    effort="high",
                )
            )
        self.assertEqual(code, 0)
        command = json.loads((review_dir / "command-prompt.json").read_text(encoding="utf-8"))
        argv = command["argv"]
        self.assertEqual(argv[argv.index("--model") + 1], "sonnet")
        self.assertEqual(argv[argv.index("--effort") + 1], "high")

    def test_prompt_run_fails_closed_without_restricted_controls(self) -> None:
        repo = self.make_repo(branch="stage")
        (repo / "README.md").write_text("# changed\n", encoding="utf-8")
        env = self.install_stub_claude(help_variant="minimal")
        review_root = self.root / "reviews"
        with self.with_env(env):
            self.assertEqual(
                claudeforcodex.prepare(
                    argparse.Namespace(
                        repo=str(repo),
                        target="auto",
                        artifact_root=str(review_root),
                        notes="",
                        max_diff_bytes=10000,
                        include_untracked="auto",
                    )
                ),
                0,
            )
            review_dir = next(review_root.iterdir())
            code = claudeforcodex.run_claude(
                argparse.Namespace(
                    review_dir=str(review_dir),
                    mode="auto",
                    target=None,
                    timeout_minutes=1,
                    model=None,
                    effort=None,
                )
            )
        self.assertEqual(code, 2)
        meta = json.loads((review_dir / "meta.json").read_text(encoding="utf-8"))
        self.assertTrue(meta["failure_class"])
        self.assertFalse((review_dir / "command-prompt.json").exists())

    def test_prompt_run_fails_closed_without_tools_flag(self) -> None:
        repo = self.make_repo(branch="stage")
        (repo / "README.md").write_text("# changed\n", encoding="utf-8")
        env = self.install_stub_claude(help_variant="no-tools")
        review_root = self.root / "reviews"
        with self.with_env(env):
            self.assertEqual(
                claudeforcodex.prepare(
                    argparse.Namespace(
                        repo=str(repo),
                        target="auto",
                        artifact_root=str(review_root),
                        notes="",
                        max_diff_bytes=10000,
                        include_untracked="auto",
                    )
                ),
                0,
            )
            review_dir = next(review_root.iterdir())
            code = claudeforcodex.run_claude(
                argparse.Namespace(
                    review_dir=str(review_dir),
                    mode="auto",
                    target=None,
                    timeout_minutes=1,
                    model=None,
                    effort=None,
                )
            )
        self.assertEqual(code, 2)
        meta = json.loads((review_dir / "meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["failure_class"], "prompt-readonly-unsupported")

    def test_prompt_timeout_produces_classified_blocker_and_partial_output(self) -> None:
        repo = self.make_repo(branch="stage")
        (repo / "README.md").write_text("# changed\n", encoding="utf-8")
        env = self.install_stub_claude()
        review_root = self.root / "reviews"
        with self.with_env(env):
            self.assertEqual(
                claudeforcodex.prepare(
                    argparse.Namespace(
                        repo=str(repo),
                        target="auto",
                        artifact_root=str(review_root),
                        notes="",
                        max_diff_bytes=10000,
                        include_untracked="auto",
                    )
                ),
                0,
            )
            review_dir = next(review_root.iterdir())
            original_run_command = claudeforcodex.run_model_command

            def timeout_on_prompt(args, **kwargs):
                if "-p" in args and "--help" not in args:
                    raise subprocess.TimeoutExpired(args, kwargs.get("timeout"), output="partial", stderr="slow")
                return original_run_command(args, **kwargs)

            with mock.patch.object(claudeforcodex, "run_model_command", side_effect=timeout_on_prompt):
                code = claudeforcodex.run_claude(
                    argparse.Namespace(
                        review_dir=str(review_dir),
                        mode="prompt",
                        target=None,
                        timeout_minutes=1,
                        model=None,
                        effort=None,
                    )
                )
        self.assertEqual(code, 2)
        meta = json.loads((review_dir / "meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["failure_class"], "claude-timeout")
        self.assertEqual(meta["status"], "failed")
        self.assertEqual((review_dir / "claude-prompt-stdout.json").read_text(encoding="utf-8"), "partial")
        blocked_before_finalize = (review_dir / "blocked.md").read_text(encoding="utf-8")
        self.assertIn("exceeded", blocked_before_finalize)

        self.assertEqual(claudeforcodex.finalize(argparse.Namespace(review_dir=str(review_dir))), 1)
        finalized_meta = json.loads((review_dir / "meta.json").read_text(encoding="utf-8"))
        self.assertEqual(finalized_meta["failure_class"], "claude-timeout")
        self.assertEqual(finalized_meta["status"], "failed-finalized")
        self.assertEqual((review_dir / "blocked.md").read_text(encoding="utf-8"), blocked_before_finalize)

    def test_followup_timeout_then_successful_retry_clears_blocker(self) -> None:
        repo = self.make_repo(branch="stage")
        (repo / "README.md").write_text("# changed\n", encoding="utf-8")
        env = self.install_stub_claude()
        review_root = self.root / "reviews"
        with self.with_env(env):
            self.assertEqual(
                claudeforcodex.prepare(
                    argparse.Namespace(
                        repo=str(repo),
                        target="auto",
                        artifact_root=str(review_root),
                        notes="",
                        max_diff_bytes=10000,
                        include_untracked="auto",
                    )
                ),
                0,
            )
            review_dir = next(review_root.iterdir())
            self.assertEqual(
                claudeforcodex.run_claude(
                    argparse.Namespace(
                        review_dir=str(review_dir),
                        mode="prompt",
                        target=None,
                        timeout_minutes=1,
                        model=None,
                        effort=None,
                    )
                ),
                0,
            )
            original_run_command = claudeforcodex.run_model_command

            def timeout_on_followup(args, **kwargs):
                if "--resume" in args:
                    raise subprocess.TimeoutExpired(args, kwargs.get("timeout"))
                return original_run_command(args, **kwargs)

            with mock.patch.object(claudeforcodex, "run_model_command", side_effect=timeout_on_followup):
                code = claudeforcodex.followup(
                    argparse.Namespace(
                        review_dir=str(review_dir),
                        question=["Check again"],
                        timeout_minutes=1,
                        model=None,
                        effort=None,
                    )
                )
            self.assertEqual(code, 2)
            failed_meta = json.loads((review_dir / "meta.json").read_text(encoding="utf-8"))
            self.assertEqual(failed_meta["failure_class"], "claude-timeout")
            self.assertTrue((review_dir / "blocked.md").is_file())

            retry_code = claudeforcodex.followup(
                argparse.Namespace(
                    review_dir=str(review_dir),
                    question=["Check again after the timeout"],
                    timeout_minutes=1,
                    model=None,
                    effort=None,
                )
            )
        self.assertEqual(retry_code, 0)
        meta = json.loads((review_dir / "meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["status"], "followup-complete")
        self.assertNotIn("failure_class", meta)
        self.assertFalse((review_dir / "blocked.md").exists())
        self.assertEqual(claudeforcodex.finalize(argparse.Namespace(review_dir=str(review_dir))), 0)

    def test_followup_success_resumes_session_and_records_artifacts(self) -> None:
        repo = self.make_repo(branch="stage")
        (repo / "README.md").write_text("# changed\n", encoding="utf-8")
        env = self.install_stub_claude()
        review_root = self.root / "reviews"
        with self.with_env(env):
            self.assertEqual(
                claudeforcodex.prepare(
                    argparse.Namespace(
                        repo=str(repo),
                        target="auto",
                        artifact_root=str(review_root),
                        notes="",
                        max_diff_bytes=10000,
                        include_untracked="auto",
                    )
                ),
                0,
            )
            review_dir = next(review_root.iterdir())
            self.assertEqual(
                claudeforcodex.run_claude(
                    argparse.Namespace(
                        review_dir=str(review_dir),
                        mode="prompt",
                        target=None,
                        timeout_minutes=1,
                        model=None,
                        effort=None,
                    )
                ),
                0,
            )
            self.assertEqual(
                claudeforcodex.followup(
                    argparse.Namespace(
                        review_dir=str(review_dir),
                        question=["Check again"],
                        timeout_minutes=1,
                        model=None,
                        effort=None,
                    )
                ),
                0,
            )
        meta = json.loads((review_dir / "meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["status"], "followup-complete")
        self.assertEqual(len(meta["followups"]), 1)
        command = json.loads((review_dir / "followups" / "followup-01-command.json").read_text(encoding="utf-8"))
        self.assertIn("--resume", command["argv"])

    def test_one_shot_review_completes_full_pipeline(self) -> None:
        repo = self.make_repo(branch="stage")
        (repo / "README.md").write_text("# changed\n", encoding="utf-8")
        env = self.install_stub_claude()
        review_root = self.root / "reviews"
        with self.with_env(env):
            code = claudeforcodex.review(
                argparse.Namespace(
                    repo=str(repo),
                    target="auto",
                    mode="prompt",
                    timeout_minutes=1,
                    include_untracked="auto",
                    artifact_root=str(review_root),
                    notes="Current task changed README.md.",
                    max_diff_bytes=10000,
                    model=None,
                    effort=None,
                )
            )
        self.assertEqual(code, 0)
        review_dir = next(review_root.iterdir())
        meta = json.loads((review_dir / "meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["status"], "finalized")
        self.assertEqual(meta["findings_count"], 1)
        self.assertTrue((review_dir / "doctor.json").is_file())
        self.assertTrue((review_dir / "findings.json").is_file())

    def test_one_shot_review_persists_doctor_blocker(self) -> None:
        repo = self.make_repo(branch="stage")
        (repo / "README.md").write_text("# changed\n", encoding="utf-8")
        review_root = self.root / "reviews"
        with self.with_env({"CLAUDEFORCODEX_CLAUDE_BIN": str(self.root / "missing-claude")}):
            code = claudeforcodex.review(
                argparse.Namespace(
                    repo=str(repo),
                    target="auto",
                    mode="prompt",
                    timeout_minutes=1,
                    include_untracked="auto",
                    artifact_root=str(review_root),
                    notes="",
                    max_diff_bytes=10000,
                    model=None,
                    effort=None,
                )
            )
        self.assertEqual(code, 1)
        review_dir = next(review_root.iterdir())
        meta = json.loads((review_dir / "meta.json").read_text(encoding="utf-8"))
        findings = json.loads((review_dir / "findings.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["status"], "failed-finalized")
        self.assertEqual(meta["failure_class"], "claude-missing")
        self.assertEqual(findings["failure_class"], "claude-missing")
        self.assertTrue((review_dir / "blocked.md").is_file())

    def test_execute_delegates_on_active_branch_and_persists_session_output(self) -> None:
        repo = self.make_repo(branch="feature/delegation")
        env = self.install_stub_claude()
        execution_root = self.root / "executions"
        with self.with_env(env):
            code = claudeforcodex.execute_task(
                argparse.Namespace(
                    repo=str(repo),
                    task="Create a delegated artifact.",
                    context="The current Codex task is testing delegation.",
                    timeout_minutes=1,
                    artifact_root=str(execution_root),
                    model=None,
                    effort=None,
                )
            )
        self.assertEqual(code, 0)
        execution_dir = next(execution_root.iterdir())
        meta = json.loads((execution_dir / "meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["workflow"], "execution")
        self.assertEqual(meta["status"], "completed")
        self.assertEqual(meta["branch"], "feature/delegation")
        self.assertIsNone(meta["model"])
        self.assertIsNone(meta["effort"])
        self.assertEqual(meta["permission_mode"], "auto")
        invocation = json.loads((repo / "invocation.json").read_text())
        self.assertIsNone(invocation["effort_env"])
        self.assertTrue(meta["session_id"])
        self.assertEqual((repo / "delegated.txt").read_text(encoding="utf-8"), "created by delegated task\n")
        self.assertEqual((execution_dir / "result.md").read_text(encoding="utf-8"), "Delegated task completed.\n")
        status = claudeforcodex.execution_status_payload(execution_dir)
        self.assertEqual(status["session_id"], meta["session_id"])
        self.assertEqual(status["latest_result"], "Delegated task completed.\n")
        self.assertEqual(status["permission_denials"], [])
        self.assertEqual(status["terminal_reason"], None)
        command = json.loads((execution_dir / "command-execute.json").read_text(encoding="utf-8"))
        argv = command["argv"]
        self.assertEqual(command["cwd"], str(repo.resolve()))
        self.assertNotIn("--model", argv)
        self.assertNotIn("--effort", argv)
        self.assertEqual(argv[argv.index("--permission-mode") + 1], "auto")
        self.assertIn("--session-id", argv)
        self.assertIn("--disallowedTools", argv)
        self.assertIn("Bash(git push *)", argv[argv.index("--disallowedTools") + 1])
        self.assertIn("Bash(git update-ref *)", argv[argv.index("--disallowedTools") + 1])
        self.assertIn("Bash(git -C *)", argv[argv.index("--disallowedTools") + 1])
        self.assertNotIn("--tools", argv)
        self.assertNotIn("--allowedTools", argv)
        self.assertNotIn("--dangerously-skip-permissions", argv)

    def make_transcript(self, repo: Path) -> tuple[Path, str]:
        session_id = str(uuid.uuid4())
        path = self.root / f"{session_id}.jsonl"
        path.write_text(
            json.dumps(
                {
                    "type": "user",
                    "sessionId": session_id,
                    "cwd": str(repo.resolve()),
                    "gitBranch": "stage",
                    "message": {"role": "user", "content": "Prior context"},
                }
            )
            + "\n",
            encoding="utf-8",
        )
        return path, session_id

    def resume_args(self, repo: Path, transcript: Path) -> argparse.Namespace:
        return claudeforcodex.build_parser().parse_args(
            [
                "execute",
                "--repo",
                str(repo),
                "--resume",
                str(transcript),
                "--task",
                "Continue the authorized task.",
                "--artifact-root",
                str(self.root / "executions"),
            ]
        )

    def test_resume_existing_transcript_and_followup_preserve_identity_and_source(self) -> None:
        repo = self.make_repo()
        path, session_id = self.make_transcript(repo)
        original = path.read_bytes()
        env = self.install_stub_claude()
        env.pop("CLAUDEFORCODEX_MODEL", None)
        env.pop("CLAUDEFORCODEX_EFFORT", None)
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(claudeforcodex.execute_task(self.resume_args(repo, path)), 0)
            execution_dir = next((self.root / "executions").iterdir())
            followup = argparse.Namespace(
                execution_dir=str(execution_dir), instruction=["Check again"], timeout_minutes=1
            )
            self.assertEqual(claudeforcodex.execute_followup(followup), 0)
        for command_path in [
            execution_dir / "command-execute.json",
            execution_dir / "followups/followup-01-command.json",
        ]:
            argv = json.loads(command_path.read_text())["argv"]
            self.assertEqual(argv[argv.index("--resume") + 1], str(path.resolve()))
            self.assertNotIn("--session-id", argv)
            self.assertNotIn("--name", argv)
            self.assertNotIn("--model", argv)
            self.assertNotIn("--effort", argv)
            self.assertEqual(argv[argv.index("--permission-mode") + 1], "auto")
        status = claudeforcodex.execution_status_payload(execution_dir)
        self.assertEqual(status["session_id"], session_id)
        self.assertEqual(status["resume_source"]["transcript_path"], str(path.resolve()))
        self.assertEqual(path.read_bytes(), original)

    def test_resume_explicit_model_and_effort_are_honored(self) -> None:
        repo = self.make_repo()
        path, _ = self.make_transcript(repo)
        args = self.resume_args(repo, path)
        args.model, args.effort = "sonnet", "medium"
        with self.with_env(self.install_stub_claude()):
            self.assertEqual(claudeforcodex.execute_task(args), 0)
        execution_dir = next((self.root / "executions").iterdir())
        argv = json.loads((execution_dir / "command-execute.json").read_text())["argv"]
        self.assertEqual(argv[argv.index("--model") + 1], "sonnet")
        self.assertEqual(argv[argv.index("--effort") + 1], "medium")

    def test_resume_uuid_resolves_uniquely_in_selected_claude_config(self) -> None:
        repo = self.make_repo()
        source, session_id = self.make_transcript(repo)
        config = self.root / "claude"
        target = config / "projects/project" / source.name
        target.parent.mkdir(parents=True)
        target.write_bytes(source.read_bytes())
        with self.with_env({"CLAUDE_CONFIG_DIR": str(config)}):
            found = claudeforcodex.execution_resume_source(repo, session_id)
            self.assertEqual(found["transcript_path"], str(target.resolve()))
            duplicate = config / "projects/another" / source.name
            duplicate.parent.mkdir()
            duplicate.write_bytes(source.read_bytes())
            with self.assertRaisesRegex(ValueError, "session-ambiguous"):
                claudeforcodex.execution_resume_source(repo, session_id)
            with self.assertRaisesRegex(ValueError, "session-not-found"):
                claudeforcodex.execution_resume_source(repo, str(uuid.uuid4()))

    def test_resume_rejects_wrong_workspace_branch_or_invalid_transcript_before_cli(self) -> None:
        repo = self.make_repo()
        path, _ = self.make_transcript(repo)
        valid = json.loads(path.read_text())
        cases = [
            (dict(valid, cwd=str(self.root / "other-worktree")), "session-workspace-mismatch"),
            (dict(valid, gitBranch="another-branch"), "session-branch-mismatch"),
            (dict(valid, sessionId="not-a-uuid"), "session-invalid-transcript"),
            (dict(valid, cwd=None), "session-invalid-transcript"),
        ]
        for record, expected in cases:
            with self.subTest(expected=expected):
                path.write_text(json.dumps(record) + "\n")
                with mock.patch.object(claudeforcodex, "detect_claude_capabilities") as probe:
                    with self.assertRaisesRegex(ValueError, expected):
                        claudeforcodex.execution_resume_source(repo, str(path))
                    self.assertEqual(claudeforcodex.execute_task(self.resume_args(repo, path)), 2)
                    probe.assert_not_called()
        for invalid in ["", "{}\n", "{broken", path.read_text() + "{partial"]:
            path.write_text(invalid)
            with self.assertRaisesRegex(ValueError, "session-invalid-transcript"):
                claudeforcodex.execution_resume_source(repo, str(path))
        self.assertFalse((self.root / "executions").exists())

    def test_resume_uses_latest_primary_cwd_and_ignores_sidechain(self) -> None:
        repo = self.make_repo()
        path, session_id = self.make_transcript(repo)
        record = json.loads(path.read_text())
        rows = [
            dict(record, cwd=str(self.root / "old-folder")),
            record,
            dict(record, isSidechain=True, sessionId=str(uuid.uuid4()), cwd="/different"),
        ]
        path.write_text("\n".join(json.dumps(row) for row in rows) + "\n")
        self.assertEqual(claudeforcodex.execution_resume_source(repo, str(path))["session_id"], session_id)
        rows.append(dict(record, sessionId=str(uuid.uuid4())))
        path.write_text("\n".join(json.dumps(row) for row in rows))
        with self.assertRaisesRegex(ValueError, "session-invalid-transcript"):
            claudeforcodex.execution_resume_source(repo, str(path))

    def test_resume_detects_wrong_response_session_and_json_errors(self) -> None:
        repo = self.make_repo()
        path, _ = self.make_transcript(repo)
        for behavior, expected in [("wrong-session", "session-id-mismatch"), ("json-error", "claude-exec-error")]:
            args = self.resume_args(repo, path)
            args.artifact_root = str(self.root / behavior)
            with self.with_env(self.install_stub_claude(behavior=behavior)):
                self.assertEqual(claudeforcodex.execute_task(args), 2)
            execution_dir = next(Path(args.artifact_root).iterdir())
            self.assertEqual(claudeforcodex.execution_status_payload(execution_dir)["failure_class"], expected)
        self.assertEqual(
            claudeforcodex.execution_output_failure('{"result":"ok"}', {"resume_source": True}), "session-unconfirmed"
        )

    def test_resume_followup_rejects_config_change_or_replaced_transcript(self) -> None:
        repo = self.make_repo()
        path, _ = self.make_transcript(repo)
        with self.with_env(self.install_stub_claude()):
            self.assertEqual(claudeforcodex.execute_task(self.resume_args(repo, path)), 0)
            execution_dir = next((self.root / "executions").iterdir())
            args = argparse.Namespace(execution_dir=str(execution_dir), instruction=["Continue"], timeout_minutes=1)
            with self.with_env({"CLAUDE_CONFIG_DIR": str(self.root / "another-account-profile")}):
                self.assertEqual(claudeforcodex.execute_followup(args), 2)
            record = json.loads(path.read_text())
            record["sessionId"] = str(uuid.uuid4())
            path.write_text(json.dumps(record) + "\n")
            self.assertEqual(claudeforcodex.execute_followup(args), 2)
        meta = json.loads((execution_dir / "meta.json").read_text())
        self.assertEqual(meta["status"], "completed")
        self.assertEqual(
            [r["failure_class"] for r in meta["followup_rejections"]], ["claude-config-mismatch", "session-id-mismatch"]
        )

    def test_execution_lock_serializes_session_and_checkout_and_releases_after_failure(self) -> None:
        repo = self.make_repo()
        session_id = str(uuid.uuid4())
        with claudeforcodex.execution_lock(repo, session_id):
            for other_repo, other_id in [(repo, str(uuid.uuid4())), (self.root / "other", session_id)]:
                with (
                    self.assertRaisesRegex(ValueError, "execution-busy"),
                    claudeforcodex.execution_lock(other_repo, other_id),
                ):
                    self.fail("Concurrent writer was allowed")
        with self.assertRaisesRegex(RuntimeError, "interrupted"), claudeforcodex.execution_lock(repo, session_id):
            raise RuntimeError("interrupted")
        with claudeforcodex.execution_lock(repo, session_id):
            pass
        self.assertEqual(list((Path(os.environ["CODEX_HOME"]) / claudeforcodex.PLUGIN_ID / "locks").iterdir()), [])

    def test_execute_followup_resumes_same_session_and_updates_result(self) -> None:
        repo = self.make_repo(branch="feature/delegation")
        env = self.install_stub_claude()
        execution_root = self.root / "executions"
        with self.with_env(env):
            self.assertEqual(
                claudeforcodex.execute_task(
                    argparse.Namespace(
                        repo=str(repo),
                        task="Create a delegated artifact.",
                        context="",
                        timeout_minutes=1,
                        artifact_root=str(execution_root),
                        model=None,
                        effort=None,
                    )
                ),
                0,
            )
            execution_dir = next(execution_root.iterdir())
            session_id = json.loads((execution_dir / "meta.json").read_text(encoding="utf-8"))["session_id"]
            code = claudeforcodex.execute_followup(
                argparse.Namespace(
                    execution_dir=str(execution_dir),
                    instruction=["Refine", "the", "artifact."],
                    timeout_minutes=1,
                )
            )
        self.assertEqual(code, 0)
        meta = json.loads((execution_dir / "meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["session_id"], session_id)
        self.assertEqual(meta["status"], "completed")
        self.assertEqual(len(meta["followups"]), 1)
        command = json.loads((execution_dir / "followups" / "followup-01-command.json").read_text(encoding="utf-8"))
        argv = command["argv"]
        self.assertIn("--resume", argv)
        self.assertEqual(argv[argv.index("--resume") + 1], session_id)
        self.assertNotIn("--session-id", argv)
        self.assertNotIn("--model", argv)
        self.assertNotIn("--effort", argv)

    def test_execute_followup_fails_closed_after_branch_change(self) -> None:
        repo = self.make_repo(branch="feature/delegation")
        env = self.install_stub_claude()
        execution_root = self.root / "executions"
        with self.with_env(env):
            self.assertEqual(
                claudeforcodex.execute_task(
                    argparse.Namespace(
                        repo=str(repo),
                        task="Create a delegated artifact.",
                        context="",
                        timeout_minutes=1,
                        artifact_root=str(execution_root),
                        model=None,
                        effort=None,
                    )
                ),
                0,
            )
        execution_dir = next(execution_root.iterdir())
        self.run_git(repo, "checkout", "stage")
        code = claudeforcodex.execute_followup(
            argparse.Namespace(
                execution_dir=str(execution_dir),
                instruction=["Continue"],
                timeout_minutes=1,
            )
        )
        self.assertEqual(code, 2)
        meta = json.loads((execution_dir / "meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["status"], "completed")
        self.assertNotIn("failure_class", meta)
        self.assertEqual(meta["followup_rejections"][-1]["failure_class"], "branch-mismatch")
        self.assertTrue((execution_dir / "followups" / "rejection-01.json").is_file())
        self.assertFalse((execution_dir / "blocked.md").exists())
        status = claudeforcodex.execution_status_payload(execution_dir)
        self.assertEqual(status["followup_rejection_count"], 1)
        self.assertEqual(status["latest_followup_rejection"]["failure_class"], "branch-mismatch")

    def test_execute_preserves_installed_detached_worktree_support(self) -> None:
        repo = self.make_repo()
        self.run_git(repo, "checkout", "--detach")
        args = self.resume_args(repo, self.root / "unused.jsonl")
        args.resume = None
        with self.with_env(self.install_stub_claude()):
            self.assertEqual(claudeforcodex.execute_task(args), 0)
            execution_dir = next((self.root / "executions").iterdir())
            followup = argparse.Namespace(execution_dir=str(execution_dir), instruction=["Continue"], timeout_minutes=1)
            self.assertEqual(claudeforcodex.execute_followup(followup), 0)
            self.run_git(repo, "commit", "--allow-empty", "-m", "another detached commit")
            self.assertEqual(claudeforcodex.execute_followup(followup), 2)
        status = claudeforcodex.execution_status_payload(execution_dir)
        self.assertTrue(status["branch"].startswith("detached@"))
        self.assertEqual(status["latest_followup_rejection"]["failure_class"], "branch-mismatch")

    def test_execute_detects_unexpected_head_change(self) -> None:
        repo = self.make_repo(branch="feature/delegation")
        env = self.install_stub_claude(behavior="commit")
        execution_root = self.root / "executions"
        with self.with_env(env):
            code = claudeforcodex.execute_task(
                argparse.Namespace(
                    repo=str(repo),
                    task="Create a delegated artifact.",
                    context="",
                    timeout_minutes=1,
                    artifact_root=str(execution_root),
                    model=None,
                    effort=None,
                )
            )
        self.assertEqual(code, 2)
        execution_dir = next(execution_root.iterdir())
        meta = json.loads((execution_dir / "meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["failure_class"], "head-changed")
        self.assertNotEqual(meta["before"]["head"], meta["after"]["head"])

    def test_execute_followup_detects_unexpected_head_change(self) -> None:
        repo = self.make_repo(branch="feature/delegation")
        env = self.install_stub_claude(behavior="commit-followup")
        execution_root = self.root / "executions"
        with self.with_env(env):
            self.assertEqual(
                claudeforcodex.execute_task(
                    argparse.Namespace(
                        repo=str(repo),
                        task="Create a delegated artifact.",
                        context="",
                        timeout_minutes=1,
                        artifact_root=str(execution_root),
                        model=None,
                        effort=None,
                    )
                ),
                0,
            )
            execution_dir = next(execution_root.iterdir())
            code = claudeforcodex.execute_followup(
                argparse.Namespace(
                    execution_dir=str(execution_dir),
                    instruction=["Refine", "the", "artifact."],
                    timeout_minutes=1,
                )
            )
        self.assertEqual(code, 2)
        meta = json.loads((execution_dir / "meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["failure_class"], "head-changed")
        self.assertTrue((execution_dir / "blocked.md").is_file())

    def test_execute_warns_about_unrelated_ref_change(self) -> None:
        repo = self.make_repo(branch="feature/delegation")
        env = self.install_stub_claude(behavior="create-ref")
        execution_root = self.root / "executions"
        with self.with_env(env):
            code = claudeforcodex.execute_task(
                argparse.Namespace(
                    repo=str(repo),
                    task="Create a delegated artifact.",
                    context="",
                    timeout_minutes=1,
                    artifact_root=str(execution_root),
                    model=None,
                    effort=None,
                )
            )
        self.assertEqual(code, 0)
        execution_dir = next(execution_root.iterdir())
        meta = json.loads((execution_dir / "meta.json").read_text(encoding="utf-8"))
        self.assertIn("refs-changed", json.dumps(meta["safety_warnings"]))

    def test_execute_detects_removed_preexisting_changes(self) -> None:
        repo = self.make_repo(branch="feature/delegation")
        (repo / "README.md").write_text("# pre-existing user change\n", encoding="utf-8")
        env = self.install_stub_claude(behavior="restore-preexisting")
        execution_root = self.root / "executions"
        with self.with_env(env):
            code = claudeforcodex.execute_task(
                argparse.Namespace(
                    repo=str(repo),
                    task="Create a delegated artifact.",
                    context="",
                    timeout_minutes=1,
                    artifact_root=str(execution_root),
                    model=None,
                    effort=None,
                )
            )
        self.assertEqual(code, 2)
        execution_dir = next(execution_root.iterdir())
        meta = json.loads((execution_dir / "meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["failure_class"], "preexisting-changes-removed")
        self.assertIn("README.md", (execution_dir / "blocked.md").read_text(encoding="utf-8"))

    def test_execute_warns_when_preexisting_dirty_content_changes(self) -> None:
        repo = self.make_repo(branch="feature/delegation")
        (repo / "README.md").write_text("# pre-existing user change\n", encoding="utf-8")
        env = self.install_stub_claude(behavior="overwrite-preexisting")
        execution_root = self.root / "executions"
        with self.with_env(env):
            code = claudeforcodex.execute_task(
                argparse.Namespace(
                    repo=str(repo),
                    task="Create a delegated artifact.",
                    context="",
                    timeout_minutes=1,
                    artifact_root=str(execution_root),
                    model=None,
                    effort=None,
                )
            )
        self.assertEqual(code, 0)
        execution_dir = next(execution_root.iterdir())
        status = claudeforcodex.execution_status_payload(execution_dir)
        self.assertEqual(status["safety_warnings"][0]["warning_class"], "preexisting-dirty-content-changed")
        self.assertEqual(status["safety_warnings"][0]["paths"], ["README.md"])

    def test_execution_session_names_are_slugified(self) -> None:
        repo = self.make_repo(branch="feature/name&unsafe")
        env = self.install_stub_claude()
        execution_root = self.root / "executions"
        with self.with_env(env):
            self.assertEqual(
                claudeforcodex.execute_task(
                    argparse.Namespace(
                        repo=str(repo),
                        task="Create a delegated artifact.",
                        context="",
                        timeout_minutes=1,
                        artifact_root=str(execution_root),
                        model=None,
                        effort=None,
                    )
                ),
                0,
            )
        execution_dir = next(execution_root.iterdir())
        command = json.loads((execution_dir / "command-execute.json").read_text(encoding="utf-8"))
        name = command["argv"][command["argv"].index("--name") + 1]
        self.assertEqual(name, "claudeforcodex-execute-feature-name-unsafe")

    def test_execute_fails_closed_without_auto_execution_capabilities(self) -> None:
        repo = self.make_repo(branch="feature/delegation")
        env = self.install_stub_claude(help_variant="minimal")
        execution_root = self.root / "executions"
        with self.with_env(env):
            code = claudeforcodex.execute_task(
                argparse.Namespace(
                    repo=str(repo),
                    task="Create a delegated artifact.",
                    context="",
                    timeout_minutes=1,
                    artifact_root=str(execution_root),
                    model=None,
                    effort=None,
                )
            )
        self.assertEqual(code, 2)
        execution_dir = next(execution_root.iterdir())
        meta = json.loads((execution_dir / "meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["failure_class"], "execution-cli-incompatible")
        self.assertFalse((execution_dir / "command-execute.json").exists())

    def test_execute_timeout_preserves_partial_output_and_after_snapshot(self) -> None:
        repo = self.make_repo(branch="feature/delegation")
        env = self.install_stub_claude()
        execution_root = self.root / "executions"
        original_run_command = claudeforcodex.run_model_command

        def timeout_on_execute(args, **kwargs):
            if "-p" in args and "--help" not in args:
                raise subprocess.TimeoutExpired(args, kwargs.get("timeout"), output="partial", stderr="slow")
            return original_run_command(args, **kwargs)

        with (
            self.with_env(env),
            mock.patch.object(claudeforcodex, "run_model_command", side_effect=timeout_on_execute),
        ):
            code = claudeforcodex.execute_task(
                argparse.Namespace(
                    repo=str(repo),
                    task="Create a delegated artifact.",
                    context="",
                    timeout_minutes=1,
                    artifact_root=str(execution_root),
                    model=None,
                    effort=None,
                )
            )
        self.assertEqual(code, 2)
        execution_dir = next(execution_root.iterdir())
        meta = json.loads((execution_dir / "meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["failure_class"], "claude-timeout")
        self.assertEqual((execution_dir / "claude-execute-stdout.json").read_text(encoding="utf-8"), "partial")
        self.assertTrue((execution_dir / "after.json").is_file())
        self.assertTrue((execution_dir / "blocked.md").is_file())

    def test_ultrareview_command_omits_unsupported_optional_flags(self) -> None:
        repo = self.make_repo(branch="feature/test")
        self.commit_change(repo)
        env = self.install_stub_claude(ultrareview_variant="legacy")
        review_root = self.root / "reviews"
        with self.with_env(env):
            self.assertEqual(
                claudeforcodex.prepare(
                    argparse.Namespace(
                        repo=str(repo),
                        target="auto",
                        artifact_root=str(review_root),
                        notes="",
                        max_diff_bytes=10000,
                        include_untracked="auto",
                    )
                ),
                0,
            )
            review_dir = next(review_root.iterdir())
            code = claudeforcodex.run_claude(
                argparse.Namespace(
                    review_dir=str(review_dir),
                    mode="ultrareview",
                    target=None,
                    timeout_minutes=1,
                    model=None,
                    effort=None,
                )
            )
        self.assertEqual(code, 0)
        command = json.loads((review_dir / "command-ultrareview.json").read_text(encoding="utf-8"))
        argv = command["argv"]
        self.assertNotIn("--json", argv)
        self.assertNotIn("--timeout", argv)
        self.assertTrue((review_dir / "claude-ultrareview-stdout.md").is_file())

    def test_failure_classifies_monthly_spend_limit(self) -> None:
        self.assertEqual(
            claudeforcodex.classify_failure("You've hit your monthly spend limit"),
            "claude-spend-limit",
        )

    def test_failure_classification_prioritizes_cli_errors_and_precise_auth(self) -> None:
        cases = {
            "unknown command 'auth'": "claude-cli-incompatible",
            "Usage: claude --bad-flag": "claude-cli",
            "max token limit exceeded": "claude-cli",
            "Please log in to continue": "claude-auth",
            "unknown command ultrareview": "ultrareview-unsupported",
        }
        for output, expected in cases.items():
            with self.subTest(output=output):
                self.assertEqual(claudeforcodex.classify_failure(output), expected)

    def test_finalize_malformed_json_marks_parse_error(self) -> None:
        review_dir = self.root / "review"
        review_dir.mkdir()
        meta = {
            "status": "claude-complete",
            "review_dir": str(review_dir),
            "target": None,
            "target_source": "working-tree",
            "claude_version": "stub",
        }
        (review_dir / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
        (review_dir / "claude-prompt-stdout.json").write_text("{not-json", encoding="utf-8")
        code = claudeforcodex.finalize(argparse.Namespace(review_dir=str(review_dir)))
        self.assertEqual(code, 1)
        updated = json.loads((review_dir / "meta.json").read_text(encoding="utf-8"))
        self.assertEqual(updated["failure_class"], "parse-error")
        self.assertTrue((review_dir / "blocked.md").is_file())

    def test_markdown_result_inside_json_envelope_is_normalized(self) -> None:
        review_dir = self.root / "review"
        review_dir.mkdir()
        payload = {"result": "- P1: Embedded markdown finding"}
        (review_dir / "claude-prompt-stdout.json").write_text(json.dumps(payload), encoding="utf-8")
        findings, parse_error = claudeforcodex.collect_normalized_findings(
            review_dir,
            {"status": "claude-complete"},
        )
        self.assertIsNone(parse_error)
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["severity"], "P1")
        self.assertEqual(findings[0]["title"], "Embedded markdown finding")

    def execution_args(self, repo: Path, artifact_root: Path, **overrides) -> argparse.Namespace:
        values = dict(
            repo=str(repo),
            task="Create a delegated artifact.",
            context="",
            timeout_minutes=1,
            artifact_root=str(artifact_root),
            model=None,
            effort=None,
        )
        values.update(overrides)
        return argparse.Namespace(**values)

    def test_long_cli_help_retains_capabilities_beyond_old_capture_limit(self) -> None:
        repo = self.make_repo()
        env = self.install_stub_claude(help_variant="long")
        with self.with_env(env):
            payload = claudeforcodex.doctor_payload(repo, "auto", "auto")
            options = claudeforcodex.options_payload(repo)
        self.assertTrue(payload["capabilities"]["prompt"]["structured_json"])
        self.assertTrue(options["model_flag_supported"])
        self.assertTrue(options["effort_flag_supported"])

    def test_execute_rejects_missing_malformed_and_error_terminal_results(self) -> None:
        repo = self.make_repo()
        for behavior in ("malformed", "missing-result", "missing-session", "json-error", "wrong-session"):
            with self.subTest(behavior=behavior):
                env = self.install_stub_claude(behavior=behavior)
                root = self.root / behavior
                with self.with_env(env):
                    code = claudeforcodex.execute_task(self.execution_args(repo, root))
                self.assertNotEqual(code, 0)
                meta = json.loads((next(root.iterdir()) / "meta.json").read_text())
                self.assertTrue(meta["failure_class"])
                self.assertNotEqual(meta["status"], "completed")

    def test_execute_accepts_ndjson_split_between_writes(self) -> None:
        repo = self.make_repo()
        env = self.install_stub_claude(behavior="partial-line")
        root = self.root / "executions"
        with self.with_env(env):
            code = claudeforcodex.execute_task(self.execution_args(repo, root))
        self.assertEqual(code, 0)
        execution_dir = next(root.iterdir())
        self.assertEqual((execution_dir / "result.md").read_text(), "Delegated task completed.\n")
        raw_paths = list(execution_dir.glob("*.jsonl"))
        self.assertTrue(raw_paths)
        self.assertIn("Working now", "".join(path.read_text() for path in raw_paths))

    def test_terminal_event_written_at_exit_is_drained_before_eof(self) -> None:
        source = io.BytesIO()
        terminal = b'{"type":"result","result":"complete"}\n'
        worker = mock.Mock()

        def flush_on_exit():
            source.write(terminal)
            source.seek(0)
            return 0

        worker.poll.side_effect = [None, 0]
        self.assertEqual(claudeforcodex.read_worker_output(worker, source), (b"", False))
        worker.poll.side_effect = flush_on_exit
        self.assertEqual(claudeforcodex.read_worker_output(worker, source), (terminal, True))
        worker.poll.side_effect = None
        worker.poll.return_value = 0
        self.assertEqual(claudeforcodex.read_worker_output(worker, source), (b"", True))

    def test_streaming_logs_are_private_and_observable_before_process_exit(self) -> None:
        repo = self.make_repo()
        env = self.install_stub_claude(behavior="slow")
        root = self.root / "executions"
        outcomes = []
        with self.with_env(env):
            worker = threading.Thread(
                target=lambda: outcomes.append(claudeforcodex.execute_task(self.execution_args(repo, root)))
            )
            worker.start()
            try:
                deadline = time.monotonic() + 5
                observed = False
                while time.monotonic() < deadline and worker.is_alive():
                    for progress_file in root.glob("*/progress.json"):
                        try:
                            progress = json.loads(progress_file.read_text())
                        except json.JSONDecodeError:
                            continue
                        if progress.get("event_count", 0) > 0:
                            execution_dir = progress_file.parent
                            raw_paths = list(execution_dir.glob("*.jsonl"))
                            raw = "".join(path.read_text() for path in raw_paths)
                            if "Working now" in raw:
                                observed = True
                                self.assertTrue(worker.is_alive())
                                if os.name != "nt":
                                    for path in [progress_file, *raw_paths]:
                                        self.assertEqual(path.stat().st_mode & 0o077, 0)
                                break
                    if observed:
                        break
                    time.sleep(0.02)
                self.assertTrue(observed, "No progress/raw output became visible while the model was running")
            finally:
                worker.join(timeout=10)
        self.assertFalse(worker.is_alive())
        self.assertEqual(outcomes, [0])
        before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in execution_dir.rglob("*") if p.is_file()}
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(claudeforcodex.watch_run(argparse.Namespace(run_dir=str(execution_dir))), 0)
        after = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in execution_dir.rglob("*") if p.is_file()}
        self.assertEqual(before, after)
        self.assertIn("Working now", output.getvalue())
        self.assertIn("progress diagnostic", output.getvalue())

    def test_subscription_guard_rejects_api_overrides_without_leaking_values(self) -> None:
        repo = self.make_repo()
        env = self.install_stub_claude()
        for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL"):
            with self.subTest(name=name), self.with_env({**env, name: "private-test-value"}):
                payload = claudeforcodex.execution_doctor_payload(repo)
                self.assertFalse(payload["ok"])
                self.assertTrue(payload["blockers"])
                self.assertNotIn("private-test-value", json.dumps(payload))

    def test_cancel_is_invocation_scoped_and_stops_only_owned_children(self) -> None:
        repo = self.make_repo()
        env = self.install_stub_claude(behavior="spawn-child")
        root = self.root / "executions"
        outcomes = []
        unrelated = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        self.addCleanup(lambda: unrelated.poll() is None and unrelated.kill())
        with self.with_env(env):
            worker = threading.Thread(
                target=lambda: outcomes.append(claudeforcodex.execute_task(self.execution_args(repo, root)))
            )
            worker.start()
            try:
                deadline = time.monotonic() + 12
                execution_dir = None
                while time.monotonic() < deadline:
                    progress_paths = list(root.glob("*/progress.json"))
                    if progress_paths and (repo / "child.pid").exists():
                        execution_dir = progress_paths[0].parent
                        progress = json.loads(progress_paths[0].read_text())
                        if progress.get("event_count", 0):
                            break
                    time.sleep(0.02)
                self.assertIsNotNone(execution_dir)
                claudeforcodex.write_json(execution_dir / "cancel.json", {"invocation_id": "obsolete-invocation"})
                time.sleep(0.2)
                self.assertTrue(worker.is_alive(), "A stale cancellation stopped the new invocation")
                self.assertEqual(claudeforcodex.cancel_run(argparse.Namespace(run_dir=str(execution_dir))), 0)
            finally:
                worker.join(timeout=8)
        self.assertFalse(worker.is_alive())
        self.assertNotEqual(outcomes, [0])
        meta = json.loads((execution_dir / "meta.json").read_text())
        self.assertIn("claude-cancelled", json.dumps(meta))
        self.assertIsNone(unrelated.poll())
        time.sleep(1.6)
        self.assertFalse((repo / "child-survived").exists(), "Owned descendant survived cancellation")
        raw = Path(meta["raw_stdout"]).read_text()
        self.assertIn("Working now", raw)
        self.assertIn("progress diagnostic", Path(meta["last_stderr"]).read_text())
        unrelated.terminate()
        unrelated.wait(timeout=3)

    def linked_worktrees(self) -> tuple[Path, Path]:
        repo = self.make_repo()
        linked = self.root / "linked"
        self.run_git(repo, "worktree", "add", "-b", "feature/linked", str(linked))
        return repo, linked

    def model_locks(self) -> Path:
        return Path(os.environ["CODEX_HOME"]).resolve() / claudeforcodex.PLUGIN_ID / "locks"

    def test_linked_worktrees_overlap_while_same_checkout_stays_exclusive(self) -> None:
        repo, linked = self.linked_worktrees()
        env = self.install_stub_claude()
        root = self.root / "executions"
        with self.with_env(env), claudeforcodex.model_lock(repo):
            self.assertNotEqual(claudeforcodex.execute_task(self.execution_args(repo, root)), 0)
            self.assertEqual(claudeforcodex.execute_task(self.execution_args(linked, root)), 0)
        self.assertFalse((repo / "delegated.txt").exists())
        self.assertTrue((linked / "delegated.txt").exists())
        self.assertEqual(list(self.model_locks().iterdir()), [])

    def test_model_lock_uses_the_canonical_checkout(self) -> None:
        repo = self.make_repo()
        nested = repo / "nested"
        nested.mkdir()
        aliases = [repo, nested]
        if os.name != "nt":
            alias = self.root / "alias"
            alias.symlink_to(repo, target_is_directory=True)
            aliases.append(alias)
        with claudeforcodex.model_lock(repo):
            for path in aliases:
                with self.assertRaisesRegex(OSError, "claude-busy"), claudeforcodex.model_lock(path):
                    self.fail("Concurrent writer was allowed")

    def test_unconfirmed_writer_blocks_only_its_checkout(self) -> None:
        repo, linked = self.linked_worktrees()
        with claudeforcodex.model_lock(repo) as lock:
            (lock / "unconfirmed-writer").write_text("writer")
        for chat in (False, True):
            with self.assertRaisesRegex(OSError, "claude-busy"), claudeforcodex.model_lock(repo, chat=chat):
                self.fail("Unconfirmed writer was ignored")
        with claudeforcodex.model_lock(linked):
            pass
        self.assertEqual((lock / "unconfirmed-writer").read_text(), "writer")
        self.assertEqual(list(self.model_locks().iterdir()), [lock])

    def test_chat_runs_are_serialized_without_blocking_git_runs(self) -> None:
        repo = self.make_repo()
        first, second = self.root / "first", self.root / "second"
        first.mkdir()
        second.mkdir()
        with claudeforcodex.model_lock(first, chat=True) as lock:
            with claudeforcodex.model_lock(repo):
                pass
            with self.assertRaisesRegex(OSError, "claude-busy"), claudeforcodex.model_lock(second, chat=True):
                self.fail("Concurrent chat was allowed")
            (lock / "unconfirmed-writer").write_text("writer")
        with self.assertRaisesRegex(OSError, "claude-busy"), claudeforcodex.model_lock(second, chat=True):
            self.fail("Unconfirmed chat writer was ignored")
        # Folders without Git still have separate checkout keys.
        with claudeforcodex.model_lock(second):
            pass

    def test_legacy_global_lock_blocks_every_checkout_and_is_preserved(self) -> None:
        repo, linked = self.linked_worktrees()
        legacy = claudeforcodex.ensure_private_dir(self.model_locks() / "model-invocation")
        for path, chat in ((repo, False), (linked, False), (self.root, True)):
            with self.assertRaisesRegex(OSError, "model-invocation"), claudeforcodex.model_lock(path, chat=chat):
                self.fail("Legacy writer was ignored")
        self.assertEqual(list(self.model_locks().iterdir()), [legacy])

    def test_watch_reads_legacy_artifacts_without_modifying_them(self) -> None:
        run_dir = self.root / "legacy"
        run_dir.mkdir()
        out = run_dir / "claude-execute-stdout.json"
        out.write_text(json.dumps({"result": "legacy output"}))
        claudeforcodex.write_json(run_dir / "meta.json", {"status": "completed", "last_stdout": str(out)})
        before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in run_dir.iterdir()}
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(claudeforcodex.watch_run(argparse.Namespace(run_dir=str(run_dir))), 0)
        self.assertIn("legacy output", output.getvalue())
        self.assertEqual(before, {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in run_dir.iterdir()})

    def test_real_timeout_preserves_partial_logs_and_stops_owned_child(self) -> None:
        repo = self.make_repo()
        env = self.install_stub_claude(behavior="spawn-child")
        run_dir = claudeforcodex.ensure_private_dir(self.root / "invocation")
        session_id = str(uuid.uuid4())
        meta = {"session_id": session_id, "effort": "medium"}
        cmd = [
            sys.executable,
            env["CLAUDEFORCODEX_CLAUDE_BIN"],
            "-p",
            "--session-id",
            session_id,
            "--output-format",
            "stream-json",
            "--verbose",
        ]
        with self.with_env(env), self.assertRaises(subprocess.TimeoutExpired):
            claudeforcodex.run_model_command(
                cmd,
                cwd=repo,
                run_dir=run_dir,
                meta=meta,
                stdout_path=run_dir / "stdout.json",
                stderr_path=run_dir / "stderr.log",
                timeout=0.35,
                input_text="# Claude Execution for Codex",
            )
        progress = json.loads((run_dir / "progress.json").read_text())
        self.assertEqual(progress["failure_class"], "claude-timeout")
        self.assertIn("Working now", Path(progress["raw_stdout"]).read_text())
        self.assertIn("progress diagnostic", Path(progress["stderr"]).read_text())
        self.assertTrue((run_dir / "invocation-after.json").exists())
        time.sleep(1.6)
        self.assertFalse((repo / "child-survived").exists())

    def test_reviewer_detects_repository_mutation_after_model_exit(self) -> None:
        repo = self.make_repo()
        (repo / "README.md").write_text("review this change")
        env = self.install_stub_claude(behavior="review-mutation")
        with self.with_env(env):
            code = claudeforcodex.review(
                argparse.Namespace(
                    repo=str(repo),
                    target="auto",
                    artifact_root=str(self.root / "reviews"),
                    notes="",
                    max_diff_bytes=10000,
                    include_untracked="auto",
                    mode="prompt",
                    timeout_minutes=1,
                    model=None,
                    effort=None,
                )
            )
        self.assertNotEqual(code, 0)
        meta = json.loads((next((self.root / "reviews").iterdir()) / "meta.json").read_text())
        self.assertEqual(meta["failure_class"], "readonly-files-changed")

    def test_api_auth_route_is_blocked_before_model_execution(self) -> None:
        repo = self.make_repo()
        env = self.install_stub_claude(auth_variant="api")
        root = self.root / "executions"
        with self.with_env(env):
            code = claudeforcodex.execute_task(self.execution_args(repo, root))
        self.assertNotEqual(code, 0)
        self.assertFalse((repo / "delegated.txt").exists())
        serialized = (next(root.iterdir()) / "meta.json").read_text()
        self.assertNotIn("private@example.com", serialized)
        self.assertNotIn("private-org", serialized)

    def test_checkout_lock_is_exclusive_across_processes(self) -> None:
        repo = self.make_repo()
        code = """
import importlib.util
import sys
from pathlib import Path
spec = importlib.util.spec_from_file_location('runner', sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
try:
    with module.model_lock(Path(sys.argv[2])):
        raise SystemExit(9)
except OSError as exc:
    if 'claude-busy' not in str(exc):
        raise
"""
        with claudeforcodex.model_lock(repo):
            result = subprocess.run(
                [sys.executable, "-c", code, str(SCRIPT_PATH), str(repo)], text=True, capture_output=True, timeout=5
            )
        self.assertEqual(result.returncode, 0, result.stderr)

    def prepare_test_review(self, repo: Path, root: Path) -> Path:
        self.assertEqual(
            claudeforcodex.prepare(
                argparse.Namespace(
                    repo=str(repo),
                    target="auto",
                    artifact_root=str(root),
                    notes="",
                    max_diff_bytes=10000,
                    include_untracked="auto",
                )
            ),
            0,
        )
        return next(root.iterdir())

    def review_run_args(self, review_dir: Path) -> argparse.Namespace:
        return argparse.Namespace(
            review_dir=str(review_dir), mode="prompt", target=None, timeout_minutes=1, model=None, effort=None
        )

    def test_failed_model_spawn_releases_checkout_lock(self) -> None:
        repo = self.make_repo()
        env = self.install_stub_claude()
        run_dir = claudeforcodex.ensure_private_dir(self.root / "failed-spawn")
        launcher = claudeforcodex.claude_argv(str(Path(env["CLAUDEFORCODEX_CLAUDE_BIN"]).resolve()), "-p")
        real_popen = subprocess.Popen

        def missing_on_start(cmd, *args, **kwargs):
            if cmd == launcher:
                raise FileNotFoundError("model binary disappeared after auth")
            return real_popen(cmd, *args, **kwargs)

        with (
            self.with_env(env),
            mock.patch.object(subprocess, "Popen", side_effect=missing_on_start),
            self.assertRaises(FileNotFoundError),
        ):
            claudeforcodex.run_model_command(
                launcher,
                cwd=repo,
                run_dir=run_dir,
                meta={"session_id": str(uuid.uuid4())},
                stdout_path=run_dir / "stdout.json",
                stderr_path=run_dir / "stderr.log",
                timeout=1,
            )
        with claudeforcodex.model_lock(repo):
            pass
        progress = json.loads((run_dir / "progress.json").read_text())
        self.assertEqual(progress["status"], "failed")

    def test_concurrent_review_rejection_preserves_active_run_metadata(self) -> None:
        repo = self.make_repo()
        (repo / "README.md").write_text("changed for review")
        env = self.install_stub_claude(behavior="review-slow")
        outcomes = []
        with self.with_env(env):
            review_dir = self.prepare_test_review(repo, self.root / "reviews")
            worker = threading.Thread(
                target=lambda: outcomes.append(claudeforcodex.run_claude(self.review_run_args(review_dir)))
            )
            worker.start()
            try:
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    progress = claudeforcodex.load_json_maybe(review_dir / "progress.json") or {}
                    if progress.get("event_count", 0):
                        break
                    time.sleep(0.02)
                self.assertTrue(progress.get("event_count"))
                before = (review_dir / "meta.json").read_bytes()
                self.assertNotEqual(claudeforcodex.run_claude(self.review_run_args(review_dir)), 0)
                self.assertEqual((review_dir / "meta.json").read_bytes(), before)
                self.assertFalse((review_dir / "blocked.md").exists())
            finally:
                worker.join(timeout=8)
        self.assertFalse(worker.is_alive())
        self.assertEqual(outcomes, [0])

    def test_reviewer_refusal_and_nonschema_are_parse_errors_but_empty_findings_are_valid(self) -> None:
        repo = self.make_repo()
        (repo / "README.md").write_text("changed for review")
        for behavior in ("review-refusal", "review-nonschema", "review-empty"):
            with self.subTest(behavior=behavior):
                env = self.install_stub_claude(behavior=behavior)
                with self.with_env(env):
                    review_dir = self.prepare_test_review(repo, self.root / behavior)
                    claudeforcodex.run_claude(self.review_run_args(review_dir))
                    code = claudeforcodex.finalize(argparse.Namespace(review_dir=str(review_dir)))
                meta = json.loads((review_dir / "meta.json").read_text())
                if behavior == "review-empty":
                    self.assertEqual(code, 0)
                    self.assertFalse(meta.get("failure_class"))
                    self.assertEqual(json.loads((review_dir / "findings.json").read_text())["findings"], [])
                else:
                    self.assertNotEqual(code, 0)
                    self.assertEqual(meta["failure_class"], "parse-error")

    def test_json_terminal_errors_preserve_precise_quota_and_auth_classes(self) -> None:
        repo = self.make_repo()
        for behavior, expected in (("json-spend", "claude-spend-limit"), ("json-auth", "claude-auth")):
            with self.subTest(behavior=behavior):
                env = self.install_stub_claude(behavior=behavior)
                root = self.root / behavior
                with self.with_env(env):
                    self.assertNotEqual(claudeforcodex.execute_task(self.execution_args(repo, root)), 0)
                meta = json.loads((next(root.iterdir()) / "meta.json").read_text())
                self.assertEqual(meta["failure_class"], expected)

    def test_readonly_violation_is_never_published_as_completed_progress(self) -> None:
        repo = self.make_repo()
        (repo / "README.md").write_text("changed for review")
        env = self.install_stub_claude(behavior="review-mutation")
        observed = []
        write_json = claudeforcodex.write_json

        def observe_write(path, payload):
            if path.name == "progress.json":
                observed.append(payload.get("status"))
            return write_json(path, payload)

        with self.with_env(env):
            review_dir = self.prepare_test_review(repo, self.root / "reviews")
            with mock.patch.object(claudeforcodex, "write_json", side_effect=observe_write):
                self.assertNotEqual(claudeforcodex.run_claude(self.review_run_args(review_dir)), 0)
        self.assertNotIn("completed", observed)
        self.assertIn("failed", observed)

    def test_readable_conversation_renders_messages_tools_and_escapes_terminal_controls(self) -> None:
        event = {
            "type": "assistant",
            "message": {
                "content": [
                    {"type": "text", "text": "Hola, revisión café 🚀\x1b[31m"},
                    {"type": "thinking", "thinking": "private hidden reasoning"},
                    {"type": "tool_use", "id": "tool1", "name": "Read", "input": {"file_path": "README.md"}},
                ]
            },
        }
        rendered = claudeforcodex.render_event(event)
        self.assertIn("Hola, revisión café 🚀", rendered)
        self.assertIn("Read", rendered)
        self.assertIn("README.md", rendered)
        self.assertNotIn("private hidden reasoning", rendered)
        log = self.root / "conversation.log"
        claudeforcodex.append_conversation(log, rendered)
        self.assertNotIn("\x1b", log.read_text())
        tool = claudeforcodex.render_event(
            {
                "type": "user",
                "message": {
                    "content": [{"type": "tool_result", "tool_use_id": "tool1", "content": "README result café"}]
                },
            }
        )
        self.assertIn("README result café", tool)

    def test_watcher_preserves_utf8_across_incremental_chunks_and_prefers_readable_log(self) -> None:
        run_dir = claudeforcodex.ensure_private_dir(self.root / "watch-utf8")
        conversation = run_dir / "conversation.log"
        text = "[Claude] Revisión café 🚀 completa\n"
        encoded = text.encode("utf-8")
        split = encoded.index("🚀".encode()) + 1
        conversation.write_bytes(encoded[:split])
        raw = run_dir / "raw.jsonl"
        raw.write_text('{"type":"assistant","raw_only_sentinel":true}\n')
        stderr = run_dir / "stderr.log"
        stderr.write_text("")
        progress_path = run_dir / "progress.json"
        progress = {
            "status": "running",
            "conversation_log": str(conversation),
            "raw_stdout": str(raw),
            "stderr": str(stderr),
        }
        claudeforcodex.write_json(progress_path, progress)

        def advance(_seconds):
            with conversation.open("ab") as handle:
                handle.write(encoded[split:])
            claudeforcodex.write_json(progress_path, {**progress, "status": "completed"})

        with (
            mock.patch.object(claudeforcodex.time, "sleep", side_effect=advance),
            contextlib.redirect_stdout(io.StringIO()) as output,
        ):
            self.assertEqual(claudeforcodex.watch_run(argparse.Namespace(run_dir=str(run_dir))), 0)
        self.assertIn(text, output.getvalue())
        self.assertNotIn("�", output.getvalue())
        self.assertNotIn("raw_only_sentinel", output.getvalue())

    def test_streaming_persists_readable_conversation_beside_raw_events(self) -> None:
        repo = self.make_repo()
        env = self.install_stub_claude(behavior="slow")
        root = self.root / "executions"
        with self.with_env(env):
            self.assertEqual(claudeforcodex.execute_task(self.execution_args(repo, root)), 0)
        run_dir = next(root.iterdir())
        conversation = run_dir / "conversation.log"
        text = conversation.read_text()
        self.assertIn("Create a delegated artifact.", text)
        self.assertIn("Working now", text)
        self.assertIn("Delegated task completed.", text)
        self.assertNotIn('"type": "assistant"', text)
        if os.name != "nt":
            self.assertEqual(conversation.stat().st_mode & 0o077, 0)
        self.assertTrue(list(run_dir.glob("*.jsonl")))

    def test_minimal_context_is_opt_in_and_retains_auto_permissions(self) -> None:
        repo = self.make_repo()
        env = self.install_stub_claude()
        parser = claudeforcodex.build_parser()
        self.assertIsNone(parser.parse_args(["execute", "--task", "test"]).minimal_context)
        self.assertTrue(parser.parse_args(["execute", "--task", "test", "--minimal-context"]).minimal_context)
        self.assertFalse(
            parser.parse_args(["execute-followup", "run", "--no-minimal-context", "continue"]).minimal_context
        )
        self.assertIsNone(parser.parse_args(["execute-followup", "test", "continue"]).minimal_context)
        for enabled in (False, True):
            with self.subTest(enabled=enabled), self.with_env(env):
                root = self.root / str(enabled)
                args = self.execution_args(repo, root)
                if enabled:
                    args.minimal_context = True
                self.assertEqual(claudeforcodex.execute_task(args), 0)
                run_dir = next(root.iterdir())
                meta = json.loads((run_dir / "meta.json").read_text())
                argv = json.loads((run_dir / "command-execute.json").read_text())["argv"]
                self.assertEqual(meta["minimal_context"], enabled)
                self.assertEqual("--strict-mcp-config" in argv, enabled)
                self.assertEqual("--disable-slash-commands" in argv, enabled)
                self.assertEqual(argv[argv.index("--permission-mode") + 1], "auto")
                self.assertNotIn("--dangerously-skip-permissions", argv)

    def test_minimal_context_followup_preserves_then_explicitly_changes_choice(self) -> None:
        repo = self.make_repo()
        env = self.install_stub_claude()
        root = self.root / "executions"
        with self.with_env(env):
            self.assertEqual(claudeforcodex.execute_task(self.execution_args(repo, root, minimal_context=True)), 0)
            run_dir = next(root.iterdir())
            for index, enabled in ((1, None), (2, False)):
                self.assertEqual(
                    claudeforcodex.execute_followup(
                        argparse.Namespace(
                            execution_dir=str(run_dir),
                            instruction=["Continue"],
                            timeout_minutes=1,
                            minimal_context=enabled,
                        )
                    ),
                    0,
                )
                command = run_dir / "followups" / f"followup-{index:02d}-command.json"
                argv = json.loads(command.read_text())["argv"]
                self.assertEqual("--strict-mcp-config" in argv, enabled is not False)
                self.assertEqual("--disable-slash-commands" in argv, enabled is not False)
                self.assertIn("--resume", argv)
            meta = json.loads((run_dir / "meta.json").read_text())
            self.assertFalse(meta["minimal_context"])

    def test_minimal_context_fails_closed_when_cli_cannot_disable_slash_commands(self) -> None:
        repo = self.make_repo()
        env = self.install_stub_claude(help_variant="no-minimal")
        root = self.root / "executions"
        with self.with_env(env):
            self.assertNotEqual(claudeforcodex.execute_task(self.execution_args(repo, root, minimal_context=True)), 0)
        self.assertFalse((repo / "delegated.txt").exists())
        run_dir = next(root.iterdir())
        meta = json.loads((run_dir / "meta.json").read_text())
        self.assertEqual(meta["failure_class"], "minimal-context-unsupported")
        self.assertFalse((run_dir / "command-execute.json").exists())

    def test_resumed_session_preserves_explicit_minimal_context_on_followup(self) -> None:
        repo = self.make_repo()
        transcript, _session_id = self.make_transcript(repo)
        original = transcript.read_bytes()
        env = self.install_stub_claude()
        args = self.resume_args(repo, transcript)
        args.minimal_context = True
        with self.with_env(env):
            self.assertEqual(claudeforcodex.execute_task(args), 0)
            run_dir = next((self.root / "executions").iterdir())
            self.assertEqual(
                claudeforcodex.execute_followup(
                    argparse.Namespace(execution_dir=str(run_dir), instruction=["Continue"], timeout_minutes=1)
                ),
                0,
            )
        for path in (run_dir / "command-execute.json", run_dir / "followups/followup-01-command.json"):
            argv = json.loads(path.read_text())["argv"]
            self.assertEqual(argv[argv.index("--resume") + 1], str(transcript.resolve()))
            self.assertIn("--strict-mcp-config", argv)
            self.assertIn("--disable-slash-commands", argv)
        self.assertEqual(transcript.read_bytes(), original)

    def test_reviewer_disables_slash_commands_when_cli_supports_it(self) -> None:
        repo = self.make_repo()
        (repo / "README.md").write_text("review this change")
        for variant in ("modern", "no-minimal"):
            with self.subTest(variant=variant), self.with_env(self.install_stub_claude(help_variant=variant)):
                run_dir = self.prepare_test_review(repo, self.root / variant)
                self.assertEqual(claudeforcodex.run_claude(self.review_run_args(run_dir)), 0)
                argv = json.loads((run_dir / "command-prompt.json").read_text())["argv"]
                self.assertEqual("--disable-slash-commands" in argv, variant == "modern")
                self.assertIn("--restricted", argv)
                self.assertIn("Read,Grep,Glob", argv)

    def test_read_limited_bounds_io_and_preserves_utf8_at_byte_boundary(self) -> None:
        class GuardedReader(io.BytesIO):
            def read(self, size=-1):
                if size < 0 or size > 65:
                    raise AssertionError("Unbounded artifact read")
                return super().read(size)

        with mock.patch.object(Path, "open", return_value=GuardedReader(("café🚀" * 100).encode("utf-8"))):
            result = claudeforcodex.read_limited(self.root / "large.log", 64)
        self.assertIn("café🚀", result)
        self.assertIn("[truncated]", result)
        self.assertNotIn("�", result)
        self.assertLessEqual(len(result.encode("utf-8")), 80)

    def test_private_text_is_private_even_when_post_creation_chmod_is_unavailable(self) -> None:
        path = self.root / "private.txt"
        previous = os.umask(0)
        try:
            with mock.patch.object(Path, "chmod", side_effect=OSError("chmod unavailable")):
                claudeforcodex.write_private_text(path, "sensitive content")
        finally:
            os.umask(previous)
        if os.name != "nt":
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(path.read_text(), "sensitive content")

    def test_stale_supervisor_is_observed_without_mutating_artifacts_or_reclaiming_lock(self) -> None:
        run_dir = claudeforcodex.ensure_private_dir(self.root / "stale-run")
        conversation = run_dir / "conversation.log"
        conversation.write_text("[Claude] Partial work café\n")
        stderr = run_dir / "stderr.log"
        stderr.write_text("")
        progress = {
            "status": "running",
            "supervisor_pid": 123456789,
            "invocation_id": "lost-supervisor",
            "conversation_log": str(conversation),
            "stderr": str(stderr),
        }
        claudeforcodex.write_json(run_dir / "progress.json", progress)
        claudeforcodex.write_json(run_dir / "meta.json", {"status": "running", "session_id": str(uuid.uuid4())})
        lock = claudeforcodex.ensure_private_dir(
            Path(os.environ["CODEX_HOME"]) / claudeforcodex.PLUGIN_ID / "locks/model-invocation"
        )
        (lock / "unconfirmed-writer").write_text("writer must be checked manually")
        all_paths = [p for root in (run_dir, lock) for p in root.rglob("*") if p.is_file()]
        before = {str(p): (p.read_bytes(), p.stat().st_mtime_ns) for p in all_paths}
        with (
            mock.patch.object(claudeforcodex, "check_supervisor", side_effect=ProcessLookupError),
            mock.patch.object(
                claudeforcodex.time, "sleep", side_effect=AssertionError("Watcher waited on missing supervisor")
            ),
        ):
            status = claudeforcodex.execution_status_payload(run_dir)
            self.assertEqual(status["status"], "interrupted")
            self.assertEqual(status["failure_class"], "supervisor-interrupted")
            self.assertEqual(status["progress"]["status"], "interrupted")
            self.assertEqual(status["progress"]["failure_class"], "supervisor-interrupted")
            with contextlib.redirect_stdout(io.StringIO()) as output:
                self.assertNotEqual(claudeforcodex.watch_run(argparse.Namespace(run_dir=str(run_dir))), 0)
        self.assertIn("interrupted", output.getvalue())
        self.assertIn("Partial work café", output.getvalue())
        self.assertEqual(before, {str(p): (p.read_bytes(), p.stat().st_mtime_ns) for p in all_paths})
        self.assertTrue((lock / "unconfirmed-writer").exists())
        self.assertEqual(json.loads((run_dir / "progress.json").read_text()), progress)

    def test_status_observation_never_signals_a_windows_process(self) -> None:
        import ctypes

        with (
            mock.patch.object(claudeforcodex.os, "kill", side_effect=AssertionError("signal attempted")),
            mock.patch.object(ctypes, "WinDLL", create=True) as dll,
            mock.patch.object(claudeforcodex.os, "name", "nt"),
        ):
            dll.return_value.OpenProcess.return_value = 7
            claudeforcodex.check_supervisor(123)
            dll.return_value.CloseHandle.assert_called_once_with(7)

    def test_live_and_legacy_supervisor_progress_remains_active(self) -> None:
        live = {"status": "running", "supervisor_pid": os.getpid(), "invocation_id": "live"}
        legacy = {"status": "running", "invocation_id": "legacy"}
        self.assertEqual(claudeforcodex.observed_progress(live), live)
        self.assertEqual(claudeforcodex.observed_progress(legacy), legacy)

    def test_oversized_image_event_keeps_raw_and_warning_but_accepts_valid_terminal(self) -> None:
        repo = self.make_repo()
        env = self.install_stub_claude(behavior="oversized-image")
        root = self.root / "executions"
        with self.with_env(env):
            self.assertEqual(claudeforcodex.execute_task(self.execution_args(repo, root)), 0)
        run_dir = next(root.iterdir())
        meta = json.loads((run_dir / "meta.json").read_text())
        progress = json.loads((run_dir / "progress.json").read_text())
        self.assertEqual(meta["status"], "completed")
        self.assertEqual(progress["status"], "completed")
        self.assertEqual(progress["skipped_event_count"], 1)
        self.assertEqual(meta["skipped_event_count"], 1)
        self.assertEqual(progress["stream_warning"]["warning_class"], "stream-event-display-skipped")
        self.assertTrue(meta["stream_warnings"])
        records = [json.loads(line) for line in Path(meta["raw_stdout"]).read_text().splitlines()]
        self.assertEqual(len(records[0]["message"]["content"][0]["source"]["data"]), 1_100_000)
        self.assertEqual(records[-1]["type"], "result")
        self.assertEqual((run_dir / "result.md").read_text(), "Delegated task completed.\n")
        conversation = (run_dir / "conversation.log").read_text()
        self.assertLess(len(conversation), 50_000)
        self.assertIn("oversized", conversation.lower())

    def test_oversized_terminal_alone_never_confirms_success(self) -> None:
        repo = self.make_repo()
        env = self.install_stub_claude(behavior="oversized-terminal")
        root = self.root / "executions"
        with self.with_env(env):
            self.assertNotEqual(claudeforcodex.execute_task(self.execution_args(repo, root)), 0)
        run_dir = next(root.iterdir())
        meta = json.loads((run_dir / "meta.json").read_text())
        progress = json.loads((run_dir / "progress.json").read_text())
        self.assertEqual(meta["failure_class"], "session-unconfirmed")
        self.assertEqual(progress["failure_class"], "session-unconfirmed")
        self.assertEqual(progress["skipped_event_count"], 1)
        self.assertGreater(Path(meta["raw_stdout"]).stat().st_size, 1_100_000)
        self.assertNotEqual(meta["status"], "completed")

    def test_hard_invariant_classification_wins_over_session_and_result_failures(self) -> None:
        invariants = ("readonly-files-changed", "branch-changed", "head-changed", "preexisting-changes-removed")
        for invariant in invariants:
            for other in ("session-unconfirmed", "session-id-mismatch", "parse-error"):
                for text in (f"{other}\n{invariant}", f"{invariant}\n{other}"):
                    with self.subTest(invariant=invariant, text=text):
                        self.assertEqual(claudeforcodex.classify_failure(text), invariant)
        generic_cases = {
            "claude-timeout\nsession-unconfirmed": "claude-timeout",
            "session-id-mismatch\nparse-error": "session-id-mismatch",
            "unknown option --bad\nmonthly spend limit": "claude-cli-incompatible",
            "monthly spend limit\nPlease log in to continue": "claude-spend-limit",
            "Please log in to continue\nordinary failure": "claude-auth",
        }
        for text, expected in generic_cases.items():
            with self.subTest(text=text):
                self.assertEqual(claudeforcodex.classify_failure(text), expected)


if __name__ == "__main__":
    unittest.main()
