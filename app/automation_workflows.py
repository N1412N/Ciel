"""
automation_workflows.py -- Personal Workflow & Macro Registry for Manas Ciel.
Stores repeatable desktop & logged-in web automations, including multi-step
chained pipelines (Canva presentations, Focus Mode, Gmail/Calendar triage, and custom macros).
"""

import json
import os
import shutil
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from config import config

AUTOMATIONS_FILE = Path(config.paths.chats_dir) / "automations.json"
_auto_lock = threading.RLock()

DEFAULT_AUTOMATIONS: List[Dict[str, Any]] = [
    {
        "id": "canva-deck",
        "name": "Canva Presentation Maker",
        "category": "web",
        "icon": "fa-wand-magic-sparkles",
        "description": "Plans a slide outline locally, opens Brave/Chrome logged into Canva, and creates your slide deck.",
        "prompt": "Create a Canva presentation about {topic} with 8 slides",
        "steps": [
            {"type": "canva", "topic": "{topic}", "num_slides": 8, "style": ""},
            {"type": "notify", "title": "Ciel Canva Automation", "message": "Canva presentation workflow finished for {topic}."},
        ],
        "builtin": True,
    },
    {
        "id": "morning-briefing-pipeline",
        "name": "Morning Focus & Briefing Pipeline",
        "category": "pipeline",
        "icon": "fa-sun",
        "description": "Chained routine: checks system telemetry, inspects today's calendar/schedule, and launches Focus Mode.",
        "prompt": "Run morning executive briefing, check my calendar for today, and enable focus mode",
        "steps": [
            {"type": "tool", "tool": "executive_briefing", "args": {}},
            {"type": "calendar", "timeframe": "today"},
            {"type": "tool", "tool": "launch_routine", "args": {"mode": "focus"}},
            {"type": "notify", "title": "Ciel Morning Routine", "message": "Briefing ready & Focus Mode activated."},
        ],
        "builtin": True,
    },
    {
        "id": "focus-mode",
        "name": "Focus Mode Workspace",
        "category": "desktop",
        "icon": "fa-bolt",
        "description": "Launches your configured desktop Focus Mode shortcuts (b❄️.lnk and b⚡.lnk).",
        "prompt": "enable focus mode",
        "builtin": True,
    },
    {
        "id": "screen-summary",
        "name": "Screen Check & Next Action",
        "category": "desktop",
        "icon": "fa-desktop",
        "description": "Captures your current screen, reads active windows with local vision, and suggests your next step.",
        "prompt": "Take a screenshot of my screen and summarize what is open and what I should do next.",
        "steps": [
            {"type": "tool", "tool": "analyze_screen", "args": {"prompt": "Summarize what is on screen and suggest the next practical action."}},
        ],
        "builtin": True,
    },
    {
        "id": "gmail-triage",
        "name": "Gmail Inbox Triage",
        "category": "connector",
        "icon": "fa-envelope-open-text",
        "description": "Opens your logged-in Brave/Chrome Gmail inbox and extracts priority unread messages.",
        "prompt": "check my gmail inbox",
        "steps": [
            {"type": "gmail", "query": "is:unread", "max_items": 10},
        ],
        "builtin": True,
    },
    {
        "id": "youtube-brave",
        "name": "Open YouTube in Brave",
        "category": "desktop",
        "icon": "fa-play-circle",
        "description": "Opens YouTube directly using your preferred Brave browser profile.",
        "prompt": "open youtube in brave",
        "builtin": True,
    },
]


def _seed_if_missing() -> List[Dict[str, Any]]:
    if not AUTOMATIONS_FILE.exists():
        AUTOMATIONS_FILE.parent.mkdir(parents=True, exist_ok=True)
        AUTOMATIONS_FILE.write_text(json.dumps(DEFAULT_AUTOMATIONS, ensure_ascii=False, indent=2), encoding="utf-8")
        return [dict(item) for item in DEFAULT_AUTOMATIONS]
    return []


def _merge_builtin_defaults(existing: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Ensure new built-in workflows appear for existing users without overwriting custom ones."""
    existing_ids = {item.get("id") for item in existing if isinstance(item, dict)}
    merged = list(existing)
    added = False
    for default_item in DEFAULT_AUTOMATIONS:
        if default_item["id"] not in existing_ids:
            merged.insert(0, dict(default_item))
            added = True
    if added:
        _save_all(merged)
    return merged


def load_automations() -> List[Dict[str, Any]]:
    with _auto_lock:
        if not AUTOMATIONS_FILE.exists():
            return _seed_if_missing()
        for candidate in (AUTOMATIONS_FILE, Path(str(AUTOMATIONS_FILE) + ".bak")):
            if candidate.exists():
                try:
                    raw = json.loads(candidate.read_text(encoding="utf-8"))
                    if isinstance(raw, list):
                        return _merge_builtin_defaults(raw)
                except Exception:
                    continue
        return [dict(item) for item in DEFAULT_AUTOMATIONS]


def get_automation_by_id(auto_id: str) -> Optional[Dict[str, Any]]:
    for item in load_automations():
        if item.get("id") == auto_id:
            return item
    return None


def _save_all(items: List[Dict[str, Any]]) -> None:
    AUTOMATIONS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(str(AUTOMATIONS_FILE) + ".tmp")
    bak = Path(str(AUTOMATIONS_FILE) + ".bak")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    if AUTOMATIONS_FILE.exists() and AUTOMATIONS_FILE.stat().st_size > 2:
        try:
            shutil.copy2(AUTOMATIONS_FILE, bak)
        except Exception:
            pass
    os.replace(tmp, AUTOMATIONS_FILE)


def _normalize_steps(raw_steps: Any) -> List[Dict[str, Any]]:
    if not raw_steps:
        return []
    steps: List[Dict[str, Any]] = []
    if isinstance(raw_steps, list):
        for step in raw_steps[:12]:
            if isinstance(step, dict) and step.get("type"):
                steps.append(dict(step))
            elif isinstance(step, str) and step.strip():
                steps.append({"type": "prompt", "prompt": step.strip()})
    elif isinstance(raw_steps, str):
        for line in raw_steps.splitlines():
            clean = line.strip()
            if clean:
                steps.append({"type": "prompt", "prompt": clean})
    return steps


def add_automation(
    name: str,
    prompt: str,
    description: str = "",
    category: str = "custom",
    icon: str = "fa-robot",
    steps: Optional[Any] = None,
) -> Dict[str, Any]:
    clean_name = (name or "").strip()[:80]
    clean_prompt = (prompt or "").strip()[:1000]
    norm_steps = _normalize_steps(steps)
    if not clean_name or (not clean_prompt and not norm_steps):
        raise ValueError("Automation name and action prompt (or steps) are required.")
    if not clean_prompt and norm_steps:
        clean_prompt = " -> ".join(
            s.get("prompt") or s.get("topic") or s.get("tool") or s.get("type", "step")
            for s in norm_steps
        )[:1000]

    items = load_automations()
    entry = {
        "id": f"auto_{uuid.uuid4().hex[:8]}",
        "name": clean_name,
        "category": (category or ("pipeline" if len(norm_steps) > 1 else "custom")).strip().lower(),
        "icon": (icon or "fa-robot").strip(),
        "description": (description or "").strip()[:240]
        or (f"Chained {len(norm_steps)}-step automation pipeline." if len(norm_steps) > 1 else "Custom desktop/web automation workflow."),
        "prompt": clean_prompt,
        "builtin": False,
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    if norm_steps:
        entry["steps"] = norm_steps

    with _auto_lock:
        items.append(entry)
        _save_all(items)
    return entry


def delete_automation(auto_id: str) -> bool:
    items = load_automations()
    filtered = [i for i in items if i.get("id") != auto_id or i.get("builtin")]
    if len(filtered) == len(items):
        return False
    with _auto_lock:
        _save_all(filtered)
    return True
