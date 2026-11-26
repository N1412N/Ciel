import json
import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

APP_DIR = Path(__file__).parents[1] / "app"
sys.path.insert(0, str(APP_DIR))

import agent_tools
import automation_workflows
import browser_agent
import personal_connectors
import workflow_scheduler
from app import app


class AutomationWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.auto_file = Path(self.tmpdir.name) / "automations.json"
        self.sched_file = Path(self.tmpdir.name) / "schedules.json"
        self.p_auto = patch.object(automation_workflows, "AUTOMATIONS_FILE", self.auto_file)
        self.p_sched = patch.object(workflow_scheduler, "SCHEDULES_FILE", self.sched_file)
        self.p_auto.start()
        self.p_sched.start()
        self.client = app.test_client()

    def tearDown(self):
        self.p_auto.stop()
        self.p_sched.stop()
        self.tmpdir.cleanup()

    def test_load_add_and_delete_automations_and_steps(self):
        initial = automation_workflows.load_automations()
        ids = {item["id"] for item in initial}
        self.assertIn("canva-deck", ids)
        self.assertIn("morning-briefing-pipeline", ids)
        self.assertIn("gmail-triage", ids)

        created = automation_workflows.add_automation(
            name="Morning Canva Deck",
            prompt="create a canva presentation about solar energy",
            steps=["calculate 2+2", "focus mode"],
            category="pipeline",
        )
        self.assertTrue(created["id"].startswith("auto_"))
        self.assertEqual(len(created["steps"]), 2)
        self.assertFalse(automation_workflows.delete_automation("canva-deck"))
        self.assertTrue(automation_workflows.delete_automation(created["id"]))

    def test_automations_http_api_and_pipeline_run(self):
        get_resp = self.client.get("/api/automations")
        self.assertEqual(get_resp.status_code, 200)
        self.assertIn("automations", get_resp.get_json())

        post_resp = self.client.post(
            "/api/automations",
            json={
                "name": "Daily Math + Brief",
                "prompt": "",
                "steps": [
                    {"type": "tool", "tool": "calculate", "args": {"expression": "6 * 7"}},
                    {"type": "prompt", "prompt": "echo {{prev}}"},
                ],
            },
        )
        self.assertEqual(post_resp.status_code, 200)
        created = post_resp.get_json()["automation"]
        self.assertEqual(created["category"], "pipeline")

        run_resp = self.client.post(f"/api/automations/{created['id']}/run", json={"topic": "Q4"})
        self.assertEqual(run_resp.status_code, 202)
        self.assertIn("task_id", run_resp.get_json())

        self.assertEqual(self.client.delete(f"/api/automations/{created['id']}").status_code, 200)

    def test_pipeline_execution_chains_prev_output(self):
        wf = {
            "id": "chain_test",
            "name": "Chain Test",
            "steps": [
                {"type": "tool", "tool": "calculate", "args": {"expression": "10 + 15"}},
                {"type": "prompt", "prompt": "Summary: {{prev}}"},
            ],
        }
        res = workflow_scheduler.run_automation_pipeline(
            wf,
            prompt_executor=lambda p: f"EXECUTED[{p}]",
        )
        self.assertEqual(res["status"], "success")
        self.assertEqual(res["steps_completed"], 2)
        self.assertIn("25", res["final_output"])

    def test_scheduler_lifecycle_and_due_logic(self):
        sched = workflow_scheduler.add_schedule("focus-mode", frequency="weekdays", time_of_day="08:30")
        self.assertTrue(sched["enabled"])

        # Monday 08:31 -> due; Saturday 08:31 -> not due; same Monday 09:00 after running -> not due
        mon_due = datetime(2026, 11, 23, 8, 31)
        sat = datetime(2026, 11, 21, 9, 0)
        self.assertTrue(workflow_scheduler.is_schedule_due(sched, now=mon_due))
        self.assertFalse(workflow_scheduler.is_schedule_due(sched, now=sat))

        ran = []
        scheduler = workflow_scheduler.WorkflowScheduler()
        triggered = scheduler.tick_once(now=mon_due, runner=lambda item, wf: ran.append(wf["id"]))
        self.assertEqual(triggered, [sched["id"]])
        self.assertEqual(ran, ["focus-mode"])

        # Should not fire a second time on same day
        self.assertEqual(scheduler.tick_once(now=datetime(2026, 11, 23, 9, 0), runner=lambda i, w: ran.append("dup")), [])

        # HTTP schedule endpoints
        api_list = self.client.get("/api/schedules")
        self.assertEqual(api_list.status_code, 200)
        self.assertEqual(len(api_list.get_json()["schedules"]), 1)
        tog = self.client.post(f"/api/schedules/{sched['id']}/toggle")
        self.assertFalse(tog.get_json()["schedule"]["enabled"])
        self.assertEqual(self.client.delete(f"/api/schedules/{sched['id']}").status_code, 200)

    def test_pruned_coding_tools_and_added_connectors(self):
        for removed in ("apply_patch", "sql_query", "git_operation", "run_python", "ecc_consult", "ecc_agent_run"):
            self.assertNotIn(removed, agent_tools.TOOLS)
        for added in ("create_canva_presentation", "check_gmail_inbox", "check_google_calendar", "create_google_doc", "run_automation_pipeline", "schedule_automation"):
            self.assertIn(added, agent_tools.TOOLS)

    def test_hybrid_canva_outline_and_login_preflight(self):
        with patch("requests.post", side_effect=OSError("offline")):
            outline = browser_agent.generate_canva_outline("Clean Tech", num_slides=4, style="minimal")
            self.assertEqual(len(outline["slides"]), 4)
            self.assertIn("Clean Tech", outline["formatted"])

            out_resp = self.client.post("/api/canva/outline", json={"topic": "Green Grid", "num_slides": 4})
            self.assertEqual(out_resp.status_code, 200)
            self.assertEqual(len(out_resp.get_json()["outline"]["slides"]), 4)

        with patch("requests.post", side_effect=OSError("offline")), patch.object(
            browser_agent, "_playwright_canva_preflight", return_value={"ok": False, "login_required": True, "url": "https://www.canva.com/login"}
        ):
            res = browser_agent.run_canva_presentation_task("Clean Tech", num_slides=4)
        self.assertTrue(res.get("login_required"))
        self.assertEqual(res.get("status"), "partial")
        self.assertIn("outline", res)

    def test_vision_fallback_helper(self):
        mock_resp = MagicMock(status_code=200)
        mock_resp.json.return_value = {"response": "Create blank Presentation button at center."}
        with patch("requests.post", return_value=mock_resp):
            ans = browser_agent.describe_screenshot_with_vision(b"fake-png", "Where is create?")
        self.assertIn("Create blank Presentation", ans)

    def test_personal_connectors_ics_gdoc_and_direct_routing(self):
        ics_file = Path(self.tmpdir.name) / "work.ics"
        ics_file.write_text(
            "BEGIN:VCALENDAR\n"
            "BEGIN:VEVENT\n"
            "SUMMARY:Product Demo Review\n"
            "DTSTART:20261125T100000\n"
            "LOCATION:Room B\n"
            "END:VEVENT\n"
            "END:VCALENDAR\n",
            encoding="utf-8",
        )
        events = personal_connectors.parse_local_ics_events(
            ics_paths=[ics_file], days_ahead=2, now=datetime(2026, 11, 25, 8, 0)
        )
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["summary"], "Product Demo Review")

        with patch("browser_agent.run_browser_task", return_value={"status": "success", "result": "https://docs.google.com/document/d/demo"}):
            with patch.object(personal_connectors.config.paths, "chats_dir", Path(self.tmpdir.name)):
                out = personal_connectors.create_google_doc_from_notes("Weekly Notes", "Bullet 1\nBullet 2")
        self.assertIn("GOOGLE DOC CREATED", out)
        self.assertTrue(list((Path(self.tmpdir.name) / "exported_docs").glob("Weekly_Notes_*.md")))

        status_resp = self.client.get("/api/connectors/status")
        self.assertEqual(status_resp.status_code, 200)
        self.assertIn("connectors", status_resp.get_json())

        with patch.object(agent_tools, "tool_check_gmail_inbox", return_value="[GMAIL OK]") as mock_gmail:
            handled, res = agent_tools.handle_direct_command("summarize my unread emails")
            self.assertTrue(handled)
            self.assertEqual(res, "[GMAIL OK]")
            mock_gmail.assert_called_once()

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
        self.assertIn("Ciel Image Generator is not running", out)
        self.assertIn("CielImage\\start_image_app.bat", out)


if __name__ == "__main__":
    unittest.main()
