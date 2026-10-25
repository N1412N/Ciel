"""
browser_agent.py - Autonomous Web Operator for Ciel Assistant
Integrates browser-use and playwright to autonomously navigate websites,
extract data, fill forms, and execute complex web tasks.
"""

import os
import sys
import asyncio
import logging
from typing import Dict, Any, Optional

log = logging.getLogger("ciel.browser")


def is_browser_use_available() -> bool:
    try:
        import browser_use
        import playwright
        return True
    except ImportError:
        return False


def _get_browser_llm():
    """
    Instantiates the most capable available LLM for browser-use.
    Priority: OpenAI -> Gemini -> Anthropic -> local Ollama.
    """
    from browser_use import ChatOpenAI, ChatGoogle, ChatAnthropic, ChatOllama

    openai_key = os.environ.get("OPENAI_API_KEY")
    if openai_key:
        try:
            model_name = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
            return ChatOpenAI(model=model_name, api_key=openai_key)
        except Exception as e:
            log.warning(f"Could not initialize ChatOpenAI: {e}")

    gemini_key = os.environ.get("GEMINI_API_KEY")
    if gemini_key:
        try:
            model_name = os.environ.get("GEMINI_MODEL", "gemini-2.0-flash")
            return ChatGoogle(model=model_name, api_key=gemini_key)
        except Exception as e:
            log.warning(f"Could not initialize ChatGoogle: {e}")

    anthropic_key = os.environ.get("ANTHROPIC_API_KEY")
    if anthropic_key:
        try:
            model_name = os.environ.get("ANTHROPIC_MODEL", "claude-3-5-sonnet-20241022")
            return ChatAnthropic(model=model_name, api_key=anthropic_key)
        except Exception as e:
            log.warning(f"Could not initialize ChatAnthropic: {e}")

    # Fallback to local Ollama
    try:
        ollama_url = os.environ.get("OLLAMA_API_URL", "http://127.0.0.1:11434")
        default_model = os.environ.get("CIEL_DEFAULT_MODEL", "qwen2.5-coder:7b")
        return ChatOllama(model=default_model, host=ollama_url)
    except Exception as e:
        log.warning(f"Could not initialize ChatOllama: {e}")

    return None


async def _run_browser_task_async(task: str, visible: bool = False, max_steps: int = 15) -> Dict[str, Any]:
    """
    Executes an autonomous web browsing task using browser-use.
    """
    if not is_browser_use_available():
        return {
            "status": "error",
            "message": "browser-use or playwright is not installed. Run: pip install browser-use playwright && playwright install chromium"
        }

    try:
        from browser_use import Agent, Browser, BrowserProfile
    except Exception as e:
        return {
            "status": "error",
            "message": f"Failed importing browser_use components: {e}"
        }

    llm = _get_browser_llm()
    if llm is None:
        return {
            "status": "error",
            "message": "No suitable LLM found for Browser Agent. Set OPENAI_API_KEY / GEMINI_API_KEY or ensure local Ollama is active."
        }

    profile = BrowserProfile(
        headless=not visible,
        disable_security=True,
    )
    browser = Browser(browser_profile=profile)

    agent = Agent(
        task=task,
        llm=llm,
        browser=browser,
        max_actions_per_step=3,
        use_vision="auto"
    )

    try:
        history = await agent.run(max_steps=max_steps)
        final_res = history.final_result() if hasattr(history, "final_result") else str(history)
        urls = history.urls() if hasattr(history, "urls") else []
        steps = history.number_of_steps() if hasattr(history, "number_of_steps") else max_steps
        is_success = history.is_successful() if hasattr(history, "is_successful") else True

        return {
            "status": "success" if is_success else "partial",
            "task": task,
            "result": final_res or "Task completed by browser agent.",
            "urls": urls,
            "steps_count": steps
        }
    except Exception as e:
        log.exception(f"[BrowserAgent] Task failed: {e}")
        return {
            "status": "error",
            "message": str(e)
        }
    finally:
        try:
            await browser.close()
        except Exception:
            pass


def run_browser_task(task: str, visible: bool = False, max_steps: int = 15) -> Dict[str, Any]:
    """Synchronous entrypoint for tool calls from Ciel agent routines."""
    try:
        try:
            loop = asyncio.get_event_loop()
        except RuntimeError:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)

        if loop.is_running():
            import concurrent.futures
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(asyncio.run, _run_browser_task_async(task, visible, max_steps))
                return future.result()
        else:
            return loop.run_until_complete(_run_browser_task_async(task, visible, max_steps))
    except Exception as e:
        return {"status": "error", "message": str(e)}
