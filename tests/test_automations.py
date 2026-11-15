import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

APP_DIR = Path(__file__).parents[1] / "app"
sys.path.insert(0, str(APP_DIR))

import agent_tools
import automation_workflows
import browser_agent
from app import app


class AutomationWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.auto_file = Path(self.tmpdir.name) / "automations.json"
        self.patcher = patch.object(automation_workflows, "AUTOMATIONS_FILE", self.auto_file)
        self.patcher.start()
        self.client = app.test_client()

    def tearDown(self):
        self.patcher.stop()
        self.tmpdir.cleanup()

    def test_load_add_and_delete_automations(self):
        initial = automation_workflows.load_automations()
        ids = {item["id"] for item in initial}
        self.assertIn("canva-deck", ids)
        self.assertIn("focus-mode", ids)

        created = automation_workflows.add_automation(
            name="Morning Canva Deck",
            prompt="create a canva presentation about solar energy",
            description="Builds an 8-slide Canva deck.",
            category="web",
        )
        self.assertTrue(created["id"].startswith("auto_"))
        self.assertFalse(created["builtin"])

        # Built-in automations cannot be deleted
        self.assertFalse(automation_workflows.delete_automation("canva-deck"))
        # Custom automation can be deleted
        self.assertTrue(automation_workflows.delete_automation(created["id"]))
        remaining_ids = {item["id"] for item in automation_workflows.load_automations()}
        self.assertNotIn(created["id"], remaining_ids)

    def test_automations_http_api_lifecycle(self):
        get_resp = self.client.get("/api/automations")
        self.assertEqual(get_resp.status_code, 200)
        self.assertIn("automations", get_resp.get_json())

        post_resp = self.client.post(
            "/api/automations",
            json={
                "name": "Daily Briefing",
                "prompt": "summarize my screen and open focus mode",
                "category": "desktop",
            },
        )
        self.assertEqual(post_resp.status_code, 200)
        created = post_resp.get_json()["automation"]

        del_builtin = self.client.delete("/api/automations/canva-deck")
        self.assertEqual(del_builtin.status_code, 404)

        del_custom = self.client.delete(f"/api/automations/{created['id']}")
        self.assertEqual(del_custom.status_code, 200)

    def test_canva_prompt_builder_and_tool_registration(self):
        prompt = browser_agent.build_canva_presentation_prompt(
            topic="Renewable Energy",
            num_slides=25,
            style="minimal dark",
        )
        self.assertIn("https://www.canva.com/create/presentations/", prompt)
        self.assertIn("Renewable Energy", prompt)
        self.assertIn("20-slide", prompt)  # clamped to max 20
        self.assertIn("minimal dark", prompt)

        self.assertIn("create_canva_presentation", agent_tools.TOOLS)
        self.assertNotIn("generate_primitive_art", agent_tools.TOOLS)

    def test_canva_direct_command_routes_to_canva_tool(self):
        with patch.object(
            agent_tools,
            "tool_create_canva_presentation",
            return_value="[CANVA OK] Mock presentation created",
        ) as mock_canva:
            handled, result = agent_tools.handle_direct_command(
                "create a presentation about Space Exploration in canva"
            )
            self.assertTrue(handled)
            self.assertEqual(result, "[CANVA OK] Mock presentation created")
            mock_canva.assert_called_once()
            _, kwargs = mock_canva.call_args
            topic_val = kwargs.get("topic", "").lower()
            self.assertIn("space exploration", topic_val)
            self.assertNotIn("canva", topic_val)

    def test_generate_image_reports_when_studio_offline(self):
        with patch.dict(os.environ, {"CIEL_STUDIO_URL": "http://127.0.0.1:59999"}), patch(
            "requests.post", side_effect=OSError("connection refused")
        ):
            out = agent_tools.tool_generate_image("cyberpunk skyline")
        self.assertIn("Ciel Creative Studio is not running", out)
        self.assertIn("CielStudio\\start_studio.bat", out)


if __name__ == "__main__":
    unittest.main()
