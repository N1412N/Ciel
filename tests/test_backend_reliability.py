import json
import sys
import threading
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

APP_DIR = Path(__file__).parents[1] / "app"
sys.path.insert(0, str(APP_DIR))

import agent_tools
import app as ciel_app
import chat_engine
import workflow_scheduler


class _FakeStreamResponse:
    def __init__(self, lines, status_code=200):
        self.status_code = status_code
        self._lines = lines
        self.text = ""
        self.closed = False

    def iter_lines(self):
        for line in self._lines:
            yield line

    def close(self):
        self.closed = True


class BackendReliabilityTests(unittest.TestCase):
    def test_detect_fallback_intent_no_prose_hijack_but_keeps_explicit_intents(self):
        self.assertEqual(
            agent_tools.detect_fallback_intent(
                "Lighting shapes contrast and depth in a scene.",
                "what role does lighting play in design?",
            ),
            [],
        )
        self.assertEqual(
            agent_tools.detect_fallback_intent(
                "Starting with step 1: open calculator or paint on your screen.",
                "how should I structure a weekly budget?",
            ),
            [],
        )

        play_matches = agent_tools.detect_fallback_intent("", "play lofi beats")
        self.assertTrue(play_matches)
        draw_matches = agent_tools.detect_fallback_intent("", "draw a cat")
        self.assertTrue(draw_matches)

    def test_build_cloud_messages_preserves_multimodal_images(self):
        msgs = [
            {"role": "system", "content": "Be helpful."},
            {"role": "user", "content": "Describe this image", "images": ["YWJjMTIz"]},
        ]
        cloud = chat_engine.build_cloud_messages(msgs)
        self.assertEqual(cloud[0], {"role": "system", "content": "Be helpful."})
        user_content = cloud[1]["content"]
        self.assertIsInstance(user_content, list)
        self.assertEqual(user_content[0], {"type": "text", "text": "Describe this image"})
        self.assertEqual(
            user_content[1],
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,YWJjMTIz"}},
        )

    def test_stream_chat_response_single_done_across_two_step_tool_loop(self):
        step1_payload = (
            b'{"message": {"role": "assistant", "content": "```tool\\n{\\"tool\\": \\"calculate\\", \\"args\\": {\\"expression\\": \\"6 * 7\\"}}\\n```", "thinking": ""}, "done": true}'
        )
        step2_payload = (
            b'{"message": {"role": "assistant", "content": "The answer is 42.", "thinking": ""}, "done": true}'
        )

        fake_responses = [
            _FakeStreamResponse([step1_payload]),
            _FakeStreamResponse([step2_payload]),
        ]
        brain_mgr = MagicMock()
        brain_mgr.get_raw_config.return_value = {"fallback_to_ollama": False}

        with patch.object(chat_engine.requests, "post", side_effect=fake_responses) as mock_post:
            events_raw = list(
                chat_engine.stream_chat_response(
                    final_msgs=[{"role": "user", "content": "what is 6 * 7"}],
                    user_last="what is 6 * 7",
                    model="qwen2.5:7b",
                    provider="ollama",
                    routed_label="Local (qwen2.5:7b)",
                    agent_mode=True,
                    is_ndjson=False,
                    ollama_api_url="http://127.0.0.1:11434",
                    abort_event=threading.Event(),
                    stream_lock=threading.Lock(),
                    set_active_stream=lambda _: None,
                    brain_manager=brain_mgr,
                    agent_tools_module=agent_tools,
                )
            )

        self.assertEqual(mock_post.call_count, 2)
        payloads = []
        for chunk in events_raw:
            self.assertTrue(chunk.startswith("data: "))
            payloads.append(json.loads(chunk[len("data: "):].strip()))

        done_events = [p for p in payloads if p.get("done") is True]
        self.assertEqual(len(done_events), 1)
        self.assertIs(done_events[0], payloads[-1])

        tool_events = [p for p in payloads if p.get("tool_name") == "calculate"]
        self.assertEqual(len(tool_events), 1)
        self.assertIn("42", tool_events[0].get("tool_result", ""))
        self.assertTrue(any("The answer is 42." in p.get("content", "") for p in payloads))

    def test_extract_user_memories_filters_assistant_and_stopwords(self):
        facts = []
        chat_engine.extract_user_memories("I am ready and trying right now", facts.append)
        self.assertEqual(facts, [])

        with patch.object(ciel_app, "add_memory_fact", side_effect=facts.append):
            ciel_app._auto_extract_memories(
                "I am working here",
                "My name is BotAssistant and I prefer spreadsheets.",
            )
        self.assertEqual(facts, [])

        chat_engine.extract_user_memories("My name is Alex and I prefer dark mode.", facts.append)
        self.assertIn("Master's name is Alex", facts)
        self.assertIn("Master prefers dark mode", facts)

    def test_dead_coding_tools_removed_and_system_prompt_has_personal_tools(self):
        removed = (
            "tool_apply_patch",
            "tool_sql_query",
            "tool_git_operation",
            "tool_ecc_consult",
            "tool_ecc_agent_run",
            "tool_run_python",
        )
        for fn_name in removed:
            self.assertFalse(hasattr(agent_tools, fn_name), f"{fn_name} should be removed")

        for tool_name in (
            "create_canva_presentation",
            "check_gmail_inbox",
            "check_google_calendar",
            "schedule_automation",
        ):
            self.assertIn(tool_name, agent_tools.SYSTEM_PROMPT)

    def test_workflow_pipeline_runs_preauthorized_without_ui_prompt(self):
        prompt_calls = []

        def _deny_ui_callback(action, description):
            prompt_calls.append((action, description))
            return False

        old_cb = agent_tools._permission_callback
        agent_tools.set_permission_callback(_deny_ui_callback)
        try:
            def _exec(prompt_text):
                allowed = agent_tools.request_permission("background_step", prompt_text)
                return "ALLOWED" if allowed else "DENIED"

            res = workflow_scheduler.run_automation_pipeline(
                workflow={"id": "wf-preauth", "name": "Preauth Check", "prompt": "Summarize weekly notes"},
                prompt_executor=_exec,
            )
        finally:
            agent_tools.set_permission_callback(old_cb)

        self.assertEqual(res["final_output"], "ALLOWED")
        self.assertEqual(prompt_calls, [])


if __name__ == "__main__":
    unittest.main()
