import ast
import base64
import json
import os
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

APP_DIR = Path(__file__).parents[1] / "app"
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

import agent_tools
import app as app_module
import memory_manager
import model_router
from task_manager import TaskManager


# Minimal valid 1x1 PNG bytes for image/screenshot tests
_TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


class AppFunctionsAuditTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmpdir.name)
        self.client = app_module.app.test_client()
        self._prev_auto_mode = agent_tools.get_autonomous_mode()

    def tearDown(self):
        agent_tools.set_permission_callback(None)
        agent_tools.set_autonomous_mode(self._prev_auto_mode)
        agent_tools.reset_permission_scopes()
        self.tmpdir.cleanup()

    def test_tts_falls_back_to_windows_sapi_when_edge_tts_fails(self):
        tts_dir = self.tmp_path / "tts"
        tts_dir.mkdir(parents=True, exist_ok=True)
        failing_comm = MagicMock()
        failing_comm.save.side_effect = RuntimeError("403 Invalid response status")

        with patch.object(app_module, "TTS_AUDIO_DIR", str(tts_dir)), patch.object(
            app_module.edge_tts, "Communicate", return_value=failing_comm
        ):
            resp = self.client.post("/api/tts", json={"text": "System audit verified."})
            self.assertEqual(resp.status_code, 200, resp.get_data(as_text=True))
            data = resp.get_json()
            self.assertEqual(data.get("status"), "success")
            audio_url = data.get("audio_url", "")
            self.assertTrue(audio_url.endswith(".wav"), f"Expected SAPI5 .wav fallback, got {audio_url}")

            audio_resp = self.client.get(audio_url)
            self.assertEqual(audio_resp.status_code, 200)
            self.assertIn("audio/wav", audio_resp.mimetype)
            audio_bytes = audio_resp.get_data()
            self.assertTrue(audio_bytes.startswith(b"RIFF"))
            audio_resp.close()

    def test_voice_correct_spoken_command_preserves_normal_speech(self):
        preserved = [
            "Tell me a funny joke",
            "What is the main point of this?",
            "Summarize my meeting notes",
            "Explain this code",
            "Play lofi hip hop song",
            "Hey Ciel, explain this code please",
        ]
        for sentence in preserved:
            corrected = app_module.correct_spoken_command(sentence)
            self.assertNotIn("open thonny", corrected.lower(), f"Mangled: {sentence} -> {corrected}")
            self.assertNotIn("open paint", corrected.lower(), f"Mangled: {sentence} -> {corrected}")
            self.assertNotIn("open notepad", corrected.lower(), f"Mangled: {sentence} -> {corrected}")
            self.assertNotIn("open vscode", corrected.lower(), f"Mangled: {sentence} -> {corrected}")
            self.assertNotEqual(corrected.lower(), "open music", f"Mangled: {sentence} -> {corrected}")

        self.assertEqual(app_module.correct_spoken_command("Hey Ciel, open pint"), "open paint")
        self.assertEqual(app_module.correct_spoken_command("Hey Ciel, open rave"), "open brave")
        self.assertEqual(app_module.correct_spoken_command("focus mode"), "start focus mode")
        self.assertEqual(app_module.correct_spoken_command("Play lofi hip hop song"), "Play lofi hip hop song")

    def test_direct_command_router_fixes(self):
        with patch.object(agent_tools, "tool_computer_keyboard") as mock_kb:
            handled, res = agent_tools.handle_direct_command("write an email to my team")
            self.assertFalse(handled)
            self.assertEqual(res, "")
            mock_kb.assert_not_called()

        with patch.object(agent_tools, "tool_focus_window") as mock_focus:
            handled, res = agent_tools.handle_direct_command("focus on my work")
            self.assertFalse(handled)
            self.assertEqual(res, "")
            mock_focus.assert_not_called()

        with patch.object(agent_tools, "tool_launch_routine", return_value="[ROUTINE OK]") as mock_routine:
            for phrase in ("focus mode", "enable focus mode"):
                handled, res = agent_tools.handle_direct_command(phrase)
                self.assertTrue(handled, f"{phrase} should route directly")
                self.assertEqual(res, "[ROUTINE OK]")
            self.assertEqual(mock_routine.call_count, 2)

        with patch.object(agent_tools, "tool_analyze_screen", return_value="[VISION OK]") as mock_vision:
            for phrase in (
                "what's on my screen",
                "Take a screenshot of my screen and summarize what I am currently working on.",
            ):
                handled, res = agent_tools.handle_direct_command(phrase)
                self.assertTrue(handled, f"{phrase} should route to vision analysis")
                self.assertEqual(res, "[VISION OK]")
            self.assertEqual(mock_vision.call_count, 2)

    def test_keyboard_tool_survives_corner_cursor_failsafe(self):
        fake_pg = types.ModuleType("pyautogui")
        fake_pg.FAILSAFE = True
        observed_failsafe = []

        def fake_hotkey(*args):
            observed_failsafe.append(fake_pg.FAILSAFE)

        def fake_write(txt, interval=0.05):
            observed_failsafe.append(fake_pg.FAILSAFE)

        fake_pg.hotkey = fake_hotkey
        fake_pg.write = fake_write
        fake_pg.press = lambda *a, **kw: observed_failsafe.append(fake_pg.FAILSAFE)

        agent_tools.set_permission_callback(lambda action, detail: True)
        with patch.dict(sys.modules, {"pyautogui": fake_pg}):
            res = agent_tools.tool_computer_keyboard(action="type", text="hello")
        self.assertIn("[Report]", res)
        self.assertEqual(observed_failsafe, [False])
        self.assertTrue(fake_pg.FAILSAFE)

    def test_task_manager_exposes_message_and_result(self):
        tm = TaskManager(max_workers=1)
        task = tm.submit("demo", lambda: "Pipeline finished")
        deadline = time.time() + 5.0
        while time.time() < deadline:
            cur = tm.get_task(task.id)
            if cur and cur.status == "completed":
                break
            time.sleep(0.02)
        d = tm.get_task(task.id).to_dict()
        self.assertEqual(d["status"], "completed")
        self.assertEqual(d["message"], d["progress_message"])
        self.assertEqual(d["result"], "Pipeline finished")

    def test_generate_image_decodes_b64_into_ciel_static_images(self):
        img_dir = self.tmp_path / "static_images"
        desk_dir = self.tmp_path / "Desktop"
        mock_resp = MagicMock(status_code=200)
        mock_resp.json.return_value = {
            "status": "success",
            "filename": "test_art.png",
            "image_url": "/static/images/test_art.png",
            "image_b64": "data:image/png;base64," + base64.b64encode(_TINY_PNG).decode("ascii"),
        }
        with patch.object(agent_tools, "IMAGE_DIR", img_dir), patch(
            "requests.post", return_value=mock_resp
        ), patch("os.path.expanduser", return_value=str(desk_dir)):
            out = agent_tools.tool_generate_image("silver haired mage")
        self.assertIn("/static/images/test_art.png", out)
        self.assertTrue((img_dir / "test_art.png").is_file())
        self.assertEqual((img_dir / "test_art.png").read_bytes(), _TINY_PNG)

    def test_take_screenshot_writes_static_file_and_blocks_traversal(self):
        img_dir = self.tmp_path / "shots"
        fake_grab = MagicMock()
        fake_grab.save.side_effect = lambda buf, format="PNG": buf.write(_TINY_PNG)

        with patch.object(agent_tools, "IMAGE_DIR", img_dir), patch(
            "PIL.ImageGrab.grab", return_value=fake_grab
        ), patch.dict(sys.modules, {"mss": None}):
            out = agent_tools.tool_take_screenshot()
            self.assertIn('/static/images/screenshot_', out)
            self.assertNotIn("data:image/png;base64,", out)
            self.assertTrue(list(img_dir.glob("screenshot_*.png")))

            blocked = agent_tools.tool_take_screenshot(save_path="../outside.png")
            self.assertIn("[SECURITY BLOCK]", blocked)

    def test_executive_briefing_runs_without_workspace_nameerror(self):
        out = agent_tools.tool_executive_briefing()
        self.assertIn("Workspace (`Ciel`)", out)
        self.assertIn(f"All {len(agent_tools.TOOLS)} automation tools primed", out)

    def test_read_pdf_and_http_request_enforce_security_and_permissions(self):
        blocked_pdf = agent_tools.tool_read_pdf(r"C:\Windows\System32\drivers\etc\hosts.pdf")
        self.assertIn("[SECURITY BLOCK]", blocked_pdf)

        ws_pdf = Path(agent_tools.DEFAULT_WORKSPACE) / "_audit_test_dummy.pdf"
        agent_tools.set_autonomous_mode(False)
        try:
            ws_pdf.write_bytes(b"%PDF-1.4\n%EOF\n")
            agent_tools.set_permission_callback(lambda action, detail: False)
            denied_pdf = agent_tools.tool_read_pdf(str(ws_pdf))
            self.assertIn("[PERMISSION DENIED]", denied_pdf)
        finally:
            if ws_pdf.exists():
                ws_pdf.unlink()

        blocked_http = agent_tools.tool_http_request("http://127.0.0.1:5000/api/system/shutdown")
        self.assertIn("[SECURITY BLOCK]", blocked_http)

        agent_tools.set_autonomous_mode(False)
        agent_tools.set_permission_callback(lambda action, detail: False)
        with patch("security.socket.getaddrinfo", return_value=[(2, 1, 6, "", ("93.184.216.34", 0))]):
            denied_http = agent_tools.tool_http_request("https://example.com/status")
        self.assertIn("[PERMISSION DENIED]", denied_http)

    def test_memory_manager_atomic_crud_and_backup_recovery(self):
        mem_file = self.tmp_path / "memory.json"
        with patch.object(memory_manager, "MEMORY_FILE", mem_file):
            m1 = memory_manager.add_memory("Master prefers FastAPI for APIs", "preference")
            m2 = memory_manager.add_memory("Use dark azure Great Sage theme", "ui")
            self.assertIsNotNone(m1)
            self.assertIsNotNone(m2)
            hits = memory_manager.search_memories("Great Sage", limit=2)
            self.assertEqual(len(hits), 1)
            self.assertIn("Great Sage", hits[0]["fact"])

            # Simulate torn primary JSON write while .bak remains intact
            mem_file.write_text("{corrupt-json", encoding="utf-8")
            recovered = memory_manager.get_all_memories()
            self.assertEqual(len(recovered), 1)

        src = Path(agent_tools.__file__).read_text(encoding="utf-8")
        self.assertEqual(src.count("_direct_state = threading.local()"), 1)

    def test_launch_desktop_and_model_router_hardening(self):
        launcher_src = (APP_DIR / "launch_desktop.py").read_text(encoding="utf-8")
        self.assertIn('host="127.0.0.1"', launcher_src)
        self.assertNotIn('host="0.0.0.0"', launcher_src)
        self.assertNotIn('add_hotkey("alt+m"', launcher_src)

        mgr = model_router.BrainConfigManager(config_path=self.tmp_path / "brain_config.json")
        self.assertEqual(mgr.get_raw_config()["gemini_model"], "gemini-2.5-flash")


if __name__ == "__main__":
    unittest.main()
