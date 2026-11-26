"""
browser_agent.py - Autonomous Web & Canva Operator for Ciel Assistant
Integrates browser-use and playwright using Brave/Chrome persistent profiles
so Master's logged-in sessions (Canva, Google Docs, etc.) work automatically.
"""

import asyncio
import concurrent.futures
import logging
import os
from pathlib import Path
from typing import Any, Dict, Optional

from config import config

log = logging.getLogger("ciel.browser")

PERSISTENT_BROWSER_DIR = Path(config.paths.chats_dir) / "browser_profile"


def is_browser_use_available() -> bool:
    try:
        import browser_use  # noqa: F401
        import playwright  # noqa: F401
        return True
    except ImportError:
        return False


def find_browser_executable() -> Optional[str]:
    """Locate Brave or Chrome executable on Windows, preferring Master's preferred browser."""
    local_app = os.environ.get("LOCALAPPDATA", "")
    prog_files = os.environ.get("PROGRAMFILES", r"C:\Program Files")
    prog_x86 = os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")

    brave_candidates = [
        os.path.join(local_app, r"BraveSoftware\Brave-Browser\Application\brave.exe"),
        os.path.join(prog_files, r"BraveSoftware\Brave-Browser\Application\brave.exe"),
        os.path.join(prog_x86, r"BraveSoftware\Brave-Browser\Application\brave.exe"),
    ]
    chrome_candidates = [
        os.path.join(local_app, r"Google\Chrome\Application\chrome.exe"),
        os.path.join(prog_files, r"Google\Chrome\Application\chrome.exe"),
        os.path.join(prog_x86, r"Google\Chrome\Application\chrome.exe"),
    ]
    edge_candidates = [
        os.path.join(prog_x86, r"Microsoft\Edge\Application\msedge.exe"),
        os.path.join(prog_files, r"Microsoft\Edge\Application\msedge.exe"),
    ]

    for path in brave_candidates + chrome_candidates + edge_candidates:
        if path and os.path.isfile(path):
            return path
    return None


def _detect_live_cdp_url() -> Optional[str]:
    """Attach to an already-open Chrome/Brave debug session if active on port 9222."""
    cdp_env = os.environ.get("CIEL_BROWSER_CDP_URL", "").strip()
    candidates = [cdp_env] if cdp_env else ["http://127.0.0.1:9222"]
    import requests
    for url in candidates:
        try:
            r = requests.get(f"{url.rstrip('/')}/json/version", timeout=0.6)
            if r.status_code == 200:
                return url.rstrip("/")
        except Exception:
            continue
    return None


def _get_vision_llm():
    """Return local vision ChatOllama (`qwen3-vl:4b`) for visual UI fallback when cloud vision is absent."""
    try:
        from browser_use import ChatOllama
        return ChatOllama(model=config.ollama.vision_model, host=config.ollama.api_url)
    except Exception as e:
        log.warning(f"Could not initialize local vision LLM: {e}")
        return None


def describe_screenshot_with_vision(png_bytes: bytes, question: str = "Identify the primary UI buttons and state on screen.") -> str:
    """Use local Ollama vision model (`qwen3-vl:4b`) to inspect a browser screenshot."""
    import base64
    import requests

    try:
        b64 = base64.b64encode(png_bytes).decode("utf-8")
        r = requests.post(
            f"{config.ollama.api_url}/api/generate",
            json={
                "model": config.ollama.vision_model,
                "prompt": question,
                "images": [b64],
                "stream": False,
            },
            timeout=45,
        )
        if r.status_code == 200:
            return r.json().get("response", "").strip()
    except Exception as e:
        log.debug(f"[BrowserAgent] Vision inspection error: {e}")
    return ""


def _get_browser_llm(prefer_vision: bool = False):
    """Instantiate the best available LLM using Ciel's BrainConfigManager or env keys."""
    from browser_use import ChatGoogle, ChatOllama, ChatOpenAI

    try:
        from model_router import brain_manager
        cfg_prov, cfg_model, cfg_key, cfg_base = brain_manager.get_effective_provider()
        if cfg_prov == "openai" and cfg_key:
            return ChatOpenAI(model=cfg_model, api_key=cfg_key, base_url=cfg_base)
        if cfg_prov == "gemini" and cfg_key:
            return ChatGoogle(model=cfg_model, api_key=cfg_key)
        if cfg_prov == "groq" and cfg_key and not prefer_vision:
            return ChatOpenAI(model=cfg_model, api_key=cfg_key, base_url=cfg_base or "https://api.groq.com/openai/v1")
    except Exception as e:
        log.debug(f"[BrowserAgent] BrainConfig lookup skipped: {e}")

    openai_key = os.environ.get("OPENAI_API_KEY")
    if openai_key:
        try:
            return ChatOpenAI(model=os.environ.get("OPENAI_MODEL", "gpt-4o-mini"), api_key=openai_key)
        except Exception as e:
            log.warning(f"Could not initialize ChatOpenAI: {e}")

    gemini_key = os.environ.get("GEMINI_API_KEY")
    if gemini_key:
        try:
            return ChatGoogle(model=os.environ.get("GEMINI_MODEL", "gemini-2.5-flash"), api_key=gemini_key)
        except Exception as e:
            log.warning(f"Could not initialize ChatGoogle: {e}")

    if prefer_vision:
        vis = _get_vision_llm()
        if vis is not None:
            return vis

    try:
        ollama_url = config.ollama.api_url
        default_model = config.ollama.default_model
        return ChatOllama(model=default_model, host=ollama_url)
    except Exception as e:
        log.warning(f"Could not initialize ChatOllama: {e}")

    return None


async def _run_browser_task_async(
    task: str,
    visible: bool = True,
    max_steps: int = 20,
    use_persistent_profile: bool = True,
) -> Dict[str, Any]:
    """Execute an autonomous web task using Brave/Chrome and browser-use."""
    if not is_browser_use_available():
        return {
            "status": "error",
            "message": "browser-use or playwright is not installed. Run: pip install browser-use playwright && playwright install chromium",
        }

    try:
        from browser_use import Agent, Browser, BrowserProfile
    except Exception as e:
        return {"status": "error", "message": f"Failed importing browser_use components: {e}"}

    llm = _get_browser_llm()
    if llm is None:
        return {
            "status": "error",
            "message": "No suitable LLM found for Browser Agent. Start Ollama or configure Groq/Gemini/OpenAI in Settings.",
        }

    cdp_url = _detect_live_cdp_url()
    profile_kwargs: Dict[str, Any] = {
        "headless": not visible,
        "disable_security": True,
    }
    if cdp_url:
        profile_kwargs["cdp_url"] = cdp_url
        log.info(f"[BrowserAgent] Attaching to live browser CDP session at {cdp_url}")
    else:
        exe = find_browser_executable()
        if exe:
            profile_kwargs["executable_path"] = exe
        if use_persistent_profile:
            PERSISTENT_BROWSER_DIR.mkdir(parents=True, exist_ok=True)
            profile_kwargs["user_data_dir"] = str(PERSISTENT_BROWSER_DIR)

    browser = Browser(browser_profile=BrowserProfile(**profile_kwargs))
    vision_setting = (
        False
        if llm.__class__.__name__ == "ChatOllama" and "vl" not in str(getattr(llm, "model", "")).lower()
        else "auto"
    )
    agent_kwargs: Dict[str, Any] = {
        "task": task,
        "llm": llm,
        "browser": browser,
        "max_actions_per_step": 4,
        "use_vision": vision_setting,
    }
    try:
        import inspect
        if "enable_signal_handler" in inspect.signature(Agent.__init__).parameters:
            agent_kwargs["enable_signal_handler"] = False
    except Exception:
        pass
    agent = Agent(**agent_kwargs)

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
            "steps_count": steps,
        }
    except Exception as e:
        log.exception(f"[BrowserAgent] Task failed: {e}")
        return {"status": "error", "message": str(e)}
    finally:
        if not cdp_url:
            try:
                await browser.close()
            except Exception:
                pass


def run_browser_task(
    task: str,
    visible: bool = True,
    max_steps: int = 20,
    use_persistent_profile: bool = True,
) -> Dict[str, Any]:
    """Synchronous entrypoint for Ciel web automation tool calls."""
    try:
        try:
            loop = asyncio.get_event_loop()
        except RuntimeError:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)

        coro = _run_browser_task_async(task, visible=visible, max_steps=max_steps, use_persistent_profile=use_persistent_profile)
        if loop.is_running():
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
                return executor.submit(lambda: asyncio.run(coro)).result()
        return loop.run_until_complete(coro)
    except Exception as e:
        return {"status": "error", "message": str(e)}


def generate_canva_outline(topic: str, num_slides: int = 8, style: str = "") -> Dict[str, Any]:
    """
    Phase 1 of Hybrid Canva Runner: generate a crisp structured slide outline locally
    before opening the browser so Canva creation is faster and higher quality.
    """
    import json as _json
    import re as _re
    import requests

    clean_topic = (topic or "Project Overview").strip()
    slides_n = max(3, min(20, int(num_slides or 8)))
    style_note = f" Style: {style.strip()}." if style and style.strip() else ""

    prompt = (
        f"Create a concise {slides_n}-slide presentation outline about '{clean_topic}'.{style_note}\n"
        'Return ONLY valid JSON array of objects: [{"slide": 1, "title": "...", "bullets": ["...", "..."]}]. '
        "Keep each bullet under 12 words."
    )

    slides_data = None
    try:
        resp = requests.post(
            f"{config.ollama.api_url}/api/generate",
            json={
                "model": config.ollama.default_model,
                "prompt": prompt,
                "stream": False,
                "options": {"temperature": 0.3, "num_predict": 900},
            },
            timeout=25,
        )
        if resp.status_code == 200:
            raw_text = resp.json().get("response", "").strip()
            m = _re.search(r"(\[[\s\S]*\])", raw_text)
            if m:
                parsed = _json.loads(m.group(1))
                if isinstance(parsed, list) and parsed:
                    slides_data = parsed[:slides_n]
    except Exception as e:
        log.debug(f"[BrowserAgent] Local outline generation skipped to template fallback: {e}")

    if not slides_data:
        default_titles = [
            clean_topic,
            "Why It Matters Now",
            "Key Concepts & Core Ideas",
            "Current Landscape & Challenges",
            "Practical Solutions & Workflows",
            "Real-World Applications",
            "Step-by-Step Roadmap",
            "Key Takeaways & Next Steps",
        ]
        slides_data = []
        for idx in range(slides_n):
            title = default_titles[idx] if idx < len(default_titles) else f"{clean_topic} — Part {idx + 1}"
            slides_data.append({
                "slide": idx + 1,
                "title": title,
                "bullets": [
                    f"Core point on {title.lower()}",
                    f"Actionable insight for {clean_topic}",
                ],
            })

    formatted = "\n".join(
        f"Slide {s.get('slide', i + 1)}: {s.get('title', clean_topic)} — "
        + "; ".join(str(b) for b in (s.get("bullets") or [])[:3])
        for i, s in enumerate(slides_data)
    )
    return {
        "topic": clean_topic,
        "num_slides": slides_n,
        "style": style.strip() if style else "",
        "slides": slides_data,
        "formatted": formatted,
    }


def _playwright_canva_preflight(visible: bool = True) -> Dict[str, Any]:
    """
    Deterministic Playwright pre-flight for Canva: attaches to Brave/Chrome session,
    opens Canva Presentations, and immediately detects if sign-in is required.
    """
    if _detect_live_cdp_url():
        return {"ok": True, "login_required": False, "url": "https://www.canva.com/create/presentations/", "mode": "cdp"}

    try:
        from playwright.sync_api import sync_playwright
    except Exception:
        return {"ok": True, "login_required": False, "url": "https://www.canva.com/create/presentations/", "mode": "skip"}

    exe = find_browser_executable()
    PERSISTENT_BROWSER_DIR.mkdir(parents=True, exist_ok=True)
    launch_kwargs: Dict[str, Any] = {
        "user_data_dir": str(PERSISTENT_BROWSER_DIR),
        "headless": not visible,
    }
    if exe:
        launch_kwargs["executable_path"] = exe

    try:
        with sync_playwright() as p:
            ctx = p.chromium.launch_persistent_context(**launch_kwargs)
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto("https://www.canva.com/create/presentations/", wait_until="domcontentloaded", timeout=25000)
            current_url = page.url or ""
            body_text = (page.inner_text("body") or "")[:1200].lower()
            ctx.close()
            if "/login" in current_url.lower() or "log in or sign up" in body_text or "continue with google" in body_text:
                return {"ok": False, "login_required": True, "url": current_url, "mode": "persistent"}
            return {"ok": True, "login_required": False, "url": current_url, "mode": "persistent"}
    except Exception as e:
        log.debug(f"[BrowserAgent] Playwright preflight note: {e}")
        return {"ok": True, "login_required": False, "url": "https://www.canva.com/create/presentations/", "mode": "fallback"}


def build_canva_presentation_prompt(
    topic: str,
    num_slides: int = 8,
    style: str = "",
    outline_text: str = "",
) -> str:
    clean_topic = (topic or "Project Overview").strip()
    slides_n = max(3, min(20, int(num_slides or 8)))
    style_clause = f" using a '{style.strip()}' visual style/theme" if style and style.strip() else ""
    outline_clause = f"\nUse this pre-planned outline across slides:\n{outline_text}\n" if outline_text else ""
    return (
        f"Open https://www.canva.com/create/presentations/ and create a {slides_n}-slide presentation about '{clean_topic}'{style_clause}. "
        "Steps:\n"
        "1. If Canva asks you to log in or solve a verification gate, STOP immediately and report: 'Canva sign-in required in the persistent Ciel browser window — please sign in once and re-run.'\n"
        "2. Click 'Create blank Presentation' or use Canva's Presentation template / Magic Design search bar to generate a presentation draft on the topic.\n"
        f"3. Ensure there are clear slide titles and bullet content covering '{clean_topic}' across {slides_n} slides (or use Magic Design / Apply all pages on a relevant presentation template and update slide 1 title to '{clean_topic}').\n"
        f"{outline_clause}"
        "4. Return the final Canva editor URL and a short summary of the created slides."
    )


def run_canva_presentation_task(
    topic: str,
    num_slides: int = 8,
    style: str = "",
    visible: bool = True,
    max_steps: int = 25,
    skip_preflight: bool = False,
) -> Dict[str, Any]:
    """Run hybrid 2-phase Canva presentation creation inside Ciel's persistent Brave/Chrome session."""
    outline = generate_canva_outline(topic=topic, num_slides=num_slides, style=style)
    try:
        import pyperclip
        pyperclip.copy(outline["formatted"])
    except Exception:
        pass

    if not skip_preflight:
        pre = _playwright_canva_preflight(visible=visible)
        if pre.get("login_required"):
            return {
                "status": "partial",
                "login_required": True,
                "topic": outline["topic"],
                "outline": outline,
                "result": (
                    "Canva sign-in required in Ciel's persistent Brave/Chrome profile "
                    f"(`{PERSISTENT_BROWSER_DIR}`). Slide outline is ready on your clipboard — "
                    "sign in to Canva once and re-run."
                ),
                "urls": [pre.get("url", "https://www.canva.com/login")],
                "steps_count": 1,
            }

    task_prompt = build_canva_presentation_prompt(
        topic=topic,
        num_slides=num_slides,
        style=style,
        outline_text=outline["formatted"],
    )
    res = run_browser_task(task=task_prompt, visible=visible, max_steps=max_steps, use_persistent_profile=True)
    res["outline"] = outline
    return res
