"""
memory_manager.py — Persistent Personal Long-Term Cognitive Memory for Ciel
Integrates Mem0 AI with local Ollama embeddings and JSON storage.
Stores user facts, preferences, project configurations, and past directives.
"""

import os
import json
import uuid
import logging
from datetime import datetime
from pathlib import Path
from config import config

log = logging.getLogger("ciel.memory")

MEMORY_FILE = Path(config.paths.memory_file)
MEM0_STORAGE_PATH = str(Path(config.paths.chats_dir) / "mem0_storage")

_mem0_instance = None
_mem0_available = None


def _get_mem0():
    """Lazy initialize local Mem0 instance using Ollama + Qdrant."""
    global _mem0_instance, _mem0_available
    if _mem0_available is False:
        return None
    if _mem0_instance is not None:
        return _mem0_instance

    try:
        from mem0 import Memory
        ollama_url = getattr(config.ollama, "api_url", "http://127.0.0.1:11434")
        cfg = {
            "vector_store": {
                "provider": "qdrant",
                "config": {
                    "path": MEM0_STORAGE_PATH,
                    "embedding_model_dims": 768
                }
            },
            "llm": {
                "provider": "ollama",
                "config": {
                    "model": getattr(config.ollama, "fast_model", "qwen2.5:1.5b"),
                    "ollama_base_url": ollama_url
                }
            },
            "embedder": {
                "provider": "ollama",
                "config": {
                    "model": "nomic-embed-text",
                    "ollama_base_url": ollama_url
                }
            }
        }
        _mem0_instance = Memory.from_config(cfg)
        _mem0_available = True
        log.info("[MemoryManager] Mem0 cognitive vector memory initialized with nomic-embed-text.")
        return _mem0_instance
    except Exception as e:
        log.warning(f"[MemoryManager] Mem0 initialization deferred: {e}")
        _mem0_available = False
        return None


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
        log.error(f"[MemoryManager] Error reading memories: {e}")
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
    except Exception as e:
        log.error(f"[MemoryManager] Error saving memory file: {e}")

    # Synchronize into Mem0 vector memory
    try:
        mem0 = _get_mem0()
        if mem0:
            mem0.add(fact, user_id="master")
    except Exception as e:
        log.warning(f"[MemoryManager] Mem0 sync warning: {e}")

    return new_mem


def search_memories(query: str = "", limit: int = 5):
    """Semantic vector search via Mem0 with fallback to keyword matching."""
    if not query:
        return get_all_memories()

    # Try Mem0 semantic search
    try:
        mem0 = _get_mem0()
        if mem0:
            res = mem0.search(query, filters={"user_id": "master"}, limit=limit)
            if res and isinstance(res, dict) and res.get("results"):
                results = []
                for item in res.get("results", []):
                    results.append({
                        "id": item.get("id", "")[:8],
                        "fact": item.get("memory", ""),
                        "category": "cognitive",
                        "score": round(item.get("score", 0.0), 3)
                    })
                if results:
                    return results
    except Exception as e:
        log.warning(f"[MemoryManager] Mem0 semantic search failed, falling back: {e}")

    # Fallback to local keyword search
    q = query.lower()
    memories = get_all_memories()
    return [m for m in memories if q in m.get("fact", "").lower() or q in m.get("category", "").lower()]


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
            log.error(f"[MemoryManager] Error deleting memory: {e}")
    return False


def clear_all_memories() -> bool:
    try:
        with open(MEMORY_FILE, "w", encoding="utf-8") as f:
            json.dump([], f, indent=2)
        return True
    except Exception as e:
        log.error(f"[MemoryManager] Error clearing memories: {e}")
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
