"""
memory_manager.py — Persistent Personal Long-Term Memory for Ciel
Stores user facts, preferences, project configurations, and past directives.
Persisted in JSON storage and injected into LLM system prompt across sessions.
"""

import os
import json
import uuid
from datetime import datetime
from pathlib import Path
from config import config

MEMORY_FILE = Path(config.paths.memory_file)

def _ensure_memory_file():
    if not MEMORY_FILE.parent.exists():
        MEMORY_FILE.parent.mkdir(parents=True, exist_ok=True)
    if not MEMORY_FILE.exists():
        with open(MEMORY_FILE, "w", encoding="utf-8") as f:
            json.dump([], f, indent=2)

def get_all_memories():
    _ensure_memory_file()
    try:
        with open(MEMORY_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except Exception as e:
        print("[MemoryManager] Error reading memories:", e)
        return []

def add_memory(fact: str, category: str = "general"):
    fact = (fact or "").strip()
    if not fact:
        return None
    memories = get_all_memories()
    
    # Check if duplicate fact exists
    for m in memories:
        if m.get("fact", "").lower() == fact.lower():
            return m
            
    mem_id = uuid.uuid4().hex[:8]
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    new_mem = {
        "id": mem_id,
        "fact": fact,
        "category": category or "general",
        "created_at": timestamp
    }
    memories.append(new_mem)
    try:
        with open(MEMORY_FILE, "w", encoding="utf-8") as f:
            json.dump(memories, f, indent=2, ensure_ascii=False)
        return new_mem
    except Exception as e:
        print("[MemoryManager] Error saving memory:", e)
        return None

def delete_memory(mem_id: str) -> bool:
    memories = get_all_memories()
    initial_len = len(memories)
    memories = [m for m in memories if m.get("id") != mem_id and m.get("fact") != mem_id]
    if len(memories) < initial_len:
        try:
            with open(MEMORY_FILE, "w", encoding="utf-8") as f:
                json.dump(memories, f, indent=2, ensure_ascii=False)
            return True
        except Exception as e:
            print("[MemoryManager] Error deleting memory:", e)
    return False

def clear_all_memories() -> bool:
    try:
        with open(MEMORY_FILE, "w", encoding="utf-8") as f:
            json.dump([], f, indent=2)
        return True
    except Exception as e:
        print("[MemoryManager] Error clearing memories:", e)
        return False

def format_memory_for_system_prompt() -> str:
    memories = get_all_memories()
    if not memories:
        return ""
    lines = ["[MASTER'S PERSISTENT PERSONAL MEMORY & PREFERENCES]"]
    for m in memories:
        cat = m.get("category", "general")
        fact = m.get("fact", "")
        lines.append(f"- ({cat.upper()}) {fact}")
    lines.append("Always incorporate these preferences and knowledge seamlessly into your answers.\n")
    return "\n".join(lines)
