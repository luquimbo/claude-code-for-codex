"""Review the plugin package Codex installs. No network or account access needed."""

import json
import unittest

import test_claudeforcodex as base

ROOT = base.PLUGIN_ROOT


class DistributionTest(unittest.TestCase):
    def test_marketplace_identity_and_version(self):
        manifest = json.loads((ROOT / ".codex-plugin/plugin.json").read_text(encoding="utf-8"))
        market = json.loads((ROOT / ".agents/plugins/marketplace.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["version"], base.claudeforcodex.PLUGIN_VERSION)
        self.assertEqual(manifest["name"], base.claudeforcodex.PLUGIN_ID)
        self.assertEqual(market["name"], manifest["name"])
        self.assertEqual(len(market["plugins"]), 1)
        entry = market["plugins"][0]
        self.assertEqual(entry["name"], manifest["name"])
        self.assertEqual(entry["source"], {"source": "local", "path": "."})

    def test_shared_guidance_lives_in_one_place(self):
        guide = (ROOT / "skills/shared/coordination.md").read_text(encoding="utf-8")
        for concept in ("recovery", "rejected_feedback", "continue-commit", "sharing_confirmed", "180,000"):
            self.assertIn(concept, guide)
        skills = [
            (ROOT / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
            for name in ("delegate-claude", "review-claude")
        ]
        headings = [line for line in guide.splitlines() if line.startswith("## ")]
        for text in skills:
            self.assertFalse([line for line in headings if line in text.splitlines()])
        paragraphs = [{line for line in text.splitlines() if len(line) > 200} for text in skills]
        common = paragraphs[0] & paragraphs[1]
        self.assertEqual([line[:60] for line in common if "shared/coordination.md" not in line], [])

    def test_both_skill_entrypoints_and_prompts(self):
        manifest = json.loads((ROOT / ".codex-plugin/plugin.json").read_text(encoding="utf-8"))
        skills = ROOT / manifest["skills"]
        self.assertEqual(sorted(p.parent.name for p in skills.glob("*/SKILL.md")), ["delegate-claude", "review-claude"])
        for name in ("delegate-claude", "review-claude"):
            instructions = (skills / name / "SKILL.md").read_text(encoding="utf-8")
            interface = (skills / name / "agents/openai.yaml").read_text(encoding="utf-8")
            self.assertTrue(instructions.startswith(f"---\nname: {name}\n"))
            self.assertIn("scripts/coordinate.py", instructions)
            self.assertIn("--chat", instructions)
            self.assertIn("../shared/coordination.md", instructions)
            for concept in (
                "handoff",
                "selected",
                "full",
                "ask",
                "sharing_confirmed",
                "/model",
                "/effort",
                "development",
            ):
                self.assertIn(concept, instructions)
            self.assertNotIn("--model claude-", instructions)
            self.assertNotIn("--effort high", instructions)
            self.assertIn(f'display_name: "{name}"', interface)
            self.assertIn("$" + name, interface)
