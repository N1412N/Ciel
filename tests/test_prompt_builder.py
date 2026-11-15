import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

APP_DIR = Path(__file__).resolve().parent.parent / "app"
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

import prompt_builder


class TestPromptBuilder(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.profile_path = Path(self.tmpdir.name) / "user_profile.json"
        self.patcher = patch.object(prompt_builder, "PROFILE_FILE", self.profile_path)
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()
        self.tmpdir.cleanup()

    def test_load_and_save_profile_defaults_and_sanitization(self):
        prof = prompt_builder.load_profile()
        self.assertEqual(prof["user_name"], "Master")
        self.assertEqual(prof["default_mode"], "executive")
        self.assertEqual(prof["response_style"], "concise")

        saved = prompt_builder.save_profile({
            "user_name": "Boss",
            "preferred_browser": "Firefox",
            "default_mode": "operator",
            "response_style": "invalid_style",
            "custom_instructions": "Always explain tradeoffs briefly.",
        })
        self.assertEqual(saved["user_name"], "Boss")
        self.assertEqual(saved["preferred_browser"], "firefox")
        self.assertEqual(saved["default_mode"], "operator")
        self.assertEqual(saved["response_style"], "concise")
        self.assertEqual(saved["custom_instructions"], "Always explain tradeoffs briefly.")

        reloaded = prompt_builder.load_profile()
        self.assertEqual(reloaded["user_name"], "Boss")
        self.assertEqual(reloaded["default_mode"], "operator")

    def test_build_system_prompt_modes_and_voice(self):
        prompt_builder.save_profile({
            "user_name": "Boss",
            "custom_instructions": "Prefer Python 3.12.",
        })
        p = prompt_builder.build_system_prompt(
            user_msg="Check my tests",
            model_name="qwen2.5-coder:7b",
            agent_mode=True,
            agent_system_prompt="[TOOLS READY]",
            assistant_mode="operator",
            voice_mode=True,
            fallback_memories=[{"fact": "Uses Windows 11", "category": "system"}],
        )
        self.assertIn("Boss", p)
        self.assertIn("Prefer Python 3.12.", p)
        self.assertIn("[MODE: AUTONOMOUS WORKFLOW OPERATOR]", p)
        self.assertIn("[VOICE CONVERSATION ACTIVE]", p)
        self.assertIn("[TOOLS READY]", p)

    def test_build_system_prompt_model_grounding_and_agent_off(self):
        hermes_p = prompt_builder.build_system_prompt(
            user_msg="Open browser",
            model_name="hermes3:8b",
            agent_mode=True,
            agent_system_prompt="[TOOLS READY]",
        )
        self.assertIn("CRITICAL FORMAT RULE", hermes_p)
        self.assertIn("<tool_call>", hermes_p)

        small_p = prompt_builder.build_system_prompt(
            user_msg="Open browser",
            model_name="qwen2.5:1.5b",
            agent_mode=True,
            agent_system_prompt="[TOOLS READY]",
        )
        self.assertIn("Example tool call:", small_p)

        off_p = prompt_builder.build_system_prompt(
            user_msg="Hello",
            model_name="qwen2.5:7b",
            agent_mode=False,
            agent_system_prompt="[TOOLS READY]",
        )
        self.assertIn("[AGENT MODE: OFF]", off_p)
        self.assertNotIn("[TOOLS READY]", off_p)


class TestProfileApi(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.profile_path = Path(self.tmpdir.name) / "user_profile.json"
        self.patcher = patch.object(prompt_builder, "PROFILE_FILE", self.profile_path)
        self.patcher.start()
        import app as app_module
        self.client = app_module.app.test_client()

    def tearDown(self):
        self.patcher.stop()
        self.tmpdir.cleanup()

    def test_profile_get_and_post(self):
        res_get = self.client.get("/api/profile")
        self.assertEqual(res_get.status_code, 200)
        data_get = json.loads(res_get.data)
        self.assertEqual(data_get["status"], "success")
        self.assertIn("profile", data_get)

        res_post = self.client.post(
            "/api/profile",
            json={
                "user_name": "Alex",
                "default_mode": "study",
                "response_style": "detailed",
                "custom_instructions": "Be thorough.",
            },
        )
        self.assertEqual(res_post.status_code, 200)
        data_post = json.loads(res_post.data)
        self.assertEqual(data_post["profile"]["user_name"], "Alex")
        self.assertEqual(data_post["profile"]["default_mode"], "study")
        self.assertEqual(data_post["profile"]["response_style"], "detailed")


if __name__ == "__main__":
    unittest.main()
