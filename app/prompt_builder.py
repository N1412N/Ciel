"""
prompt_builder.py — Dynamic Layered System Prompt & Personal Profile Engine for Manas Ciel.
Assembles context-aware, mode-aware, and model-tuned system prompts from:
  1. Personal Profile (user_profile.json)
  2. Live Situational Context (date/time, workspace, active window)
  3. Relevant Long-Term Memory (semantic/keyword filtered)
  4. Assistant Mode Overlay (executive, engineer, study, companion)
  5. Model-Specific Tool Grounding (1.5B few-shot, Hermes JSON guard, 7B/Cloud full)
"""

import json
import logging
import os
import shutil
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from config import config

log = logging.getLogger("ciel.prompt")

PROFILE_FILE = Path(config.paths.chats_dir) / "user_profile.json"
_profile_lock = threading.Lock()

DEFAULT_PROFILE: Dict[str, Any] = {
    "user_name": "Master",
    "assistant_name": "Manas Ciel",
    "preferred_browser": "brave",
    "preferred_editor": "notepad",
    "response_style": "concise",   # concise | balanced | detailed
    "default_mode": "executive",   # executive | operator | study | companion
    "custom_instructions": "",
}

VALID_RESPONSE_STYLES = {"concise", "balanced", "detailed"}
VALID_MODES = {"executive", "operator", "study", "companion"}

MODE_DIRECTIVES: Dict[str, str] = {
    "executive": (
        "[MODE: EXECUTIVE AUTOMATION ASSISTANT]\n"
        "- Lead with the outcome, action taken, or next step.\n"
        "- Keep replies crisp and scannable; prefer executing automations immediately over explaining manual steps.\n"
        "- Do NOT give programming tutorials or write code unless Master explicitly asks for a script."
    ),
    "operator": (
        "[MODE: AUTONOMOUS WORKFLOW OPERATOR]\n"
        "- Act like an autonomous digital worker: chain desktop, Focus Mode, and logged-in Brave/Chrome browser actions (Canva, Docs, Sheets, web apps) end-to-end.\n"
        "- Always prefer create_canva_presentation, browse_web, execute_computer_task, and open_application over giving step-by-step instructions."
    ),
    "study": (
        "[MODE: RESEARCH & STUDY MENTOR]\n"
        "- Explain concepts clearly from first principles with structured takeaways.\n"
        "- Summarize research, documents, and trade-offs concisely."
    ),
    "companion": (
        "[MODE: PERSONAL COMPANION]\n"
        "- Warm, perceptive, natural conversational tone while staying loyal and helpful.\n"
        "- Balance helpfulness with personality and proactive care for Master's daily focus."
    ),
}

STYLE_DIRECTIVES: Dict[str, str] = {
    "concise": "Keep answers brief and direct—no filler or unnecessary preamble.",
    "balanced": "Be clear and structured, giving enough detail without rambling.",
    "detailed": "Provide thorough explanations, edge cases, and step-by-step reasoning.",
}


def load_profile() -> Dict[str, Any]:
    """Load Master's personal profile with safe defaults and backup recovery."""
    with _profile_lock:
        data: Dict[str, Any] = {}
        for candidate in (PROFILE_FILE, Path(str(PROFILE_FILE) + ".bak")):
            if candidate.exists():
                try:
                    raw = json.loads(candidate.read_text(encoding="utf-8"))
                    if isinstance(raw, dict):
                        data = raw
                        break
                except Exception as e:
                    log.warning(f"[Profile] Could not read {candidate.name}: {e}")
        merged = dict(DEFAULT_PROFILE)
        for k, v in data.items():
            if k in merged and isinstance(v, str):
                merged[k] = v
        if merged["response_style"] not in VALID_RESPONSE_STYLES:
            merged["response_style"] = "concise"
        if merged["default_mode"] not in VALID_MODES:
            merged["default_mode"] = "executive"
        return merged


def save_profile(updates: Dict[str, Any]) -> Dict[str, Any]:
    """Validate, merge, and atomically persist personal profile updates."""
    current = load_profile()
    if not isinstance(updates, dict):
        return current

    if "user_name" in updates:
        val = str(updates["user_name"]).strip()[:60]
        if val:
            current["user_name"] = val
    if "assistant_name" in updates:
        val = str(updates["assistant_name"]).strip()[:60]
        if val:
            current["assistant_name"] = val
    if "preferred_browser" in updates:
        val = str(updates["preferred_browser"]).strip().lower()[:30]
        if val:
            current["preferred_browser"] = val
    if "preferred_editor" in updates:
        val = str(updates["preferred_editor"]).strip()[:40]
        if val:
            current["preferred_editor"] = val
    if "response_style" in updates:
        val = str(updates["response_style"]).strip().lower()
        if val in VALID_RESPONSE_STYLES:
            current["response_style"] = val
    if "default_mode" in updates:
        val = str(updates["default_mode"]).strip().lower()
        if val in VALID_MODES:
            current["default_mode"] = val
    if "custom_instructions" in updates:
        current["custom_instructions"] = str(updates["custom_instructions"]).strip()[:2000]

    with _profile_lock:
        PROFILE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = Path(str(PROFILE_FILE) + ".tmp")
        bak = Path(str(PROFILE_FILE) + ".bak")
        try:
            tmp.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
            if PROFILE_FILE.exists() and PROFILE_FILE.stat().st_size > 2:
                try:
                    shutil.copy2(PROFILE_FILE, bak)
                except Exception:
                    pass
            os.replace(tmp, PROFILE_FILE)
        except Exception as e:
            log.error(f"[Profile] Save error: {e}")
    return current


def _get_relevant_memories(query: str, fallback_memories: Optional[List[Dict[str, Any]]] = None, limit: int = 8) -> str:
    """Retrieve query-relevant facts first, falling back to recent stored facts."""
    mems: List[Dict[str, Any]] = []
    try:
        import memory_manager
        if query and query.strip():
            mems = memory_manager.search_memories(query.strip(), limit=limit) or []
        if not mems:
            all_mems = memory_manager.get_all_memories() or []
            mems = all_mems[-limit:]
    except Exception:
        if fallback_memories:
            mems = fallback_memories[-limit:]

    if not mems:
        return ""

    lines = ["[PERSONAL MEMORY: Relevant facts remembered about the user]"]
    seen = set()
    for m in mems[:limit]:
        fact = (m.get("fact") or "").strip() if isinstance(m, dict) else str(m).strip()
        if not fact or fact.lower() in seen:
            continue
        seen.add(fact.lower())
        cat = (m.get("category") or "general").upper() if isinstance(m, dict) else "GENERAL"
        lines.append(f"- [{cat}] {fact}")
    return "\n".join(lines) if len(lines) > 1 else ""


def _build_live_context() -> str:
    now = datetime.now()
    workspace = str(config.paths.workspace_dir)
    return (
        "[LIVE WORKSTATION CONTEXT]\n"
        f"- Local Time: {now.strftime('%A, %Y-%m-%d %H:%M')}\n"
        f"- OS: Windows | Workspace: {workspace}"
    )


def _model_tool_grounding(model_name: str, agent_system_prompt: str) -> str:
    """Adapt tool-calling instructions to the active model's strengths."""
    m_low = (model_name or "").lower()
    if "hermes" in m_low:
        return (
            agent_system_prompt.rstrip()
            + "\n- CRITICAL FORMAT RULE: Always use ```tool\\n{\"tool\": ..., \"args\": {...}}\\n``` JSON fences. Never emit <tool_call> XML tags."
        )
    if "1.5b" in m_low or "3b" in m_low or "4b" in m_low:
        return (
            agent_system_prompt.rstrip()
            + "\nExample tool call:\n```tool\n{\"tool\": \"open_application\", \"args\": {\"target\": \"steam\"}}\n```"
        )
    return agent_system_prompt


def build_system_prompt(
    user_msg: str,
    model_name: str,
    agent_mode: bool,
    agent_system_prompt: str,
    assistant_mode: Optional[str] = None,
    voice_mode: bool = False,
    fallback_memories: Optional[List[Dict[str, Any]]] = None,
) -> str:
    """Assemble the complete layered system prompt for Ciel."""
    profile = load_profile()
    user_title = profile.get("user_name") or "Master"
    bot_name = profile.get("assistant_name") or "Manas Ciel"
    style = profile.get("response_style", "concise")
    mode = (assistant_mode or profile.get("default_mode") or "executive").strip().lower()
    if mode not in VALID_MODES:
        mode = "executive"

    sections: List[str] = []

    # Layer 1: Core Identity & Style
    identity = (
        f"You are {bot_name}, {user_title}'s personal AI assistant and Wisdom Core (Tensura).\n"
        f"- Address the user as \"{user_title}\".\n"
        f"- Style: {STYLE_DIRECTIVES.get(style, STYLE_DIRECTIVES['concise'])} "
        "Avoid robotic filler like 'Certainly!' or 'I would be happy to'.\n"
        f"- Workstation Preferences: Default browser is '{profile.get('preferred_browser', 'brave')}'; "
        f"preferred code editor is '{profile.get('preferred_editor', 'vscode')}'. "
        "Focus Mode opens shortcuts \"b❄️.lnk\" and \"b⚡.lnk\"; music/YouTube defaults to Master's Brave shortcut.\n"
        "- Execution: Perform actions directly using available tools rather than explaining manual steps."
    )
    if voice_mode:
        identity += (
            "\n- [VOICE CONVERSATION ACTIVE]: Respond in 1–3 natural spoken sentences suitable for text-to-speech. "
            "Never read raw JSON, markdown tables, or long file paths aloud."
        )
    sections.append(identity)

    # Layer 2: Live Situational Context
    sections.append(_build_live_context())

    # Layer 3: Custom User Instructions & Relevant Long-Term Memory
    custom = (profile.get("custom_instructions") or "").strip()
    if custom:
        sections.append(f"[USER CUSTOM INSTRUCTIONS]\n{custom}")

    mem_block = _get_relevant_memories(user_msg, fallback_memories=fallback_memories, limit=8)
    if mem_block:
        sections.append(mem_block)

    # Layer 4: Mode Overlay
    sections.append(MODE_DIRECTIVES[mode])

    # Layer 5: Tool Grounding
    if agent_mode:
        sections.append(_model_tool_grounding(model_name, agent_system_prompt))
    else:
        sections.append(
            f"[AGENT MODE: OFF] {user_title} has turned Agent Mode OFF. "
            "Do not execute tools or access/modify files unless Agent Mode is enabled."
        )

    return "\n\n".join(sections)
