"""
automation_workflows.py -- Personal Workflow & Macro Registry for Manas Ciel.
Stores repeatable desktop & logged-in web automations (Canva presentations,
Focus Mode routines, briefings, and custom macros).
"""

import json
import os
import shutil
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

from config import config

AUTOMATIONS_FILE = Path(config.paths.chats_dir) / "automations.json"
_auto_lock = threading.Lock()

DEFAULT_AUTOMATIONS: List[Dict[str, Any]] = [
    {
        "id": "canva-deck",
        "name": "Canva Presentation Maker",
        "category": "web",
        "icon": "fa-wand-magic-sparkles",
        "description": "Opens Brave/Chrome logged into Canva and generates a structured slide presentation on your topic.",
        "prompt": "Create a Canva presentation about {topic} with 8 slides",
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
        "description": "Captures your current screen, reads active windows, and tells you the next actionable step.",
        "prompt": "Take a screenshot of my screen and summarize what is open and what I should do next.",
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


def load_automations() -> List[Dict[str, Any]]:
    with _auto_lock:
        if not AUTOMATIONS_FILE.exists():
            return _seed_if_missing()
        for candidate in (AUTOMATIONS_FILE, Path(str(AUTOMATIONS_FILE) + ".bak")):
            if candidate.exists():
                try:
                    raw = json.loads(candidate.read_text(encoding="utf-8"))
                    if isinstance(raw, list):
                        return raw
                except Exception:
                    continue
        return [dict(item) for item in DEFAULT_AUTOMATIONS]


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


def add_automation(name: str, prompt: str, description: str = "", category: str = "custom", icon: str = "fa-robot") -> Dict[str, Any]:
    clean_name = (name or "").strip()[:80]
    clean_prompt = (prompt or "").strip()[:1000]
    if not clean_name or not clean_prompt:
        raise ValueError("Automation name and action prompt are required.")
    items = load_automations()
    entry = {
        "id": f"auto_{uuid.uuid4().hex[:8]}",
        "name": clean_name,
        "category": (category or "custom").strip().lower(),
        "icon": (icon or "fa-robot").strip(),
        "description": (description or "").strip()[:240] or "Custom desktop/web automation workflow.",
        "prompt": clean_prompt,
        "builtin": False,
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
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
