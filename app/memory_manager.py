"""
memory_manager.py — Persistent Personal Long-Term Cognitive Memory for Ciel
Integrates Mem0 AI with local Ollama embeddings and JSON storage.
Stores user facts, preferences, project configurations, and past directives.
"""

import os
import json
import uuid
import logging
import shutil
import threading
from datetime import datetime
from pathlib import Path
from config import config

log = logging.getLogger("ciel.memory")

MEMORY_FILE = Path(config.paths.memory_file)
MEM0_STORAGE_PATH = str(Path(config.paths.chats_dir) / "mem0_storage")

_memory_file_lock = threading.RLock()
_mem0_instance = None
_mem0_available = None


def _get_mem0():
    """Lazy initialize local Mem0 instance only when explicitly enabled via CIEL_ENABLE_MEM0=1."""
    global _mem0_instance, _mem0_available
    if os.environ.get("CIEL_ENABLE_MEM0", "").strip().lower() not in ("1", "true", "yes"):
        return None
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


def _memory_path() -> Path:
    return Path(MEMORY_FILE)


def _ensure_memory_file():
    mem_path = _memory_path()
    mem_path.parent.mkdir(parents=True, exist_ok=True)
    if not mem_path.exists():
        _write_memories_atomic([])


def _write_memories_atomic(memories: list):
    mem_path = _memory_path()
    mem_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = mem_path.with_suffix(".json.tmp")
    bak_path = mem_path.with_suffix(".json.bak")
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(memories, f, indent=2, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    if mem_path.is_file():
        try:
            shutil.copy2(mem_path, bak_path)
        except Exception:
            pass
    os.replace(tmp_path, mem_path)


def get_all_memories():
    with _memory_file_lock:
        _ensure_memory_file()
        mem_path = _memory_path()
        bak_path = mem_path.with_suffix(".json.bak")
        for cand in (mem_path, bak_path):
            if not cand.is_file():
                continue
            try:
                with open(cand, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, list):
                        return data
            except Exception as e:
                log.error(f"[MemoryManager] Error reading memories from {cand}: {e}")
        return []


def add_memory(fact: str, category: str = "general"):
    fact = (fact or "").strip()
    if not fact:
        return None

    with _memory_file_lock:
        memories = get_all_memories()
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
            _write_memories_atomic(memories)
        except Exception as e:
            log.error(f"[MemoryManager] Error saving memory file: {e}")

    # Optional vector sync when explicitly enabled
    try:
        mem0 = _get_mem0()
        if mem0:
            mem0.add(fact, user_id="master")
    except Exception as e:
        log.warning(f"[MemoryManager] Mem0 sync warning: {e}")

    return new_mem


def search_memories(query: str = "", limit: int = 5):
    """Search persistent memories via Mem0 (if enabled) or local ranked keyword matching."""
    if not query:
        return get_all_memories()[:limit] if limit else get_all_memories()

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
                    return results[:limit]
    except Exception as e:
        log.warning(f"[MemoryManager] Mem0 semantic search failed, falling back: {e}")

    q = query.lower().strip()
    tokens = [t for t in q.split() if len(t) > 1]
    memories = get_all_memories()
    scored = []
    for m in memories:
        hay_fact = m.get("fact", "").lower()
        hay_cat = m.get("category", "").lower()
        score = 0
        if q in hay_fact or q in hay_cat:
            score += 10
        score += sum(1 for tok in tokens if tok in hay_fact or tok in hay_cat)
        if score > 0:
            scored.append((score, m))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [pair[1] for pair in scored[:max(1, int(limit or 5))]]


def delete_memory(mem_id: str) -> bool:
    with _memory_file_lock:
        memories = get_all_memories()
        initial_len = len(memories)
        filtered = [m for m in memories if m.get("id") != mem_id and m.get("fact") != mem_id]
        if len(filtered) < initial_len:
            try:
                _write_memories_atomic(filtered)
                return True
            except Exception as e:
                log.error(f"[MemoryManager] Error deleting memory: {e}")
        return False


def clear_all_memories() -> bool:
    with _memory_file_lock:
        try:
            _write_memories_atomic([])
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
