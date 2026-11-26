"""
model_router.py -- Multi-Engine Neural Router for Ciel Desktop Assistant
Supports:
  1. Groq Cloud (Ultra-Fast 300+ tokens/sec, 0 MB RAM, Llama 3.3 70B / Qwen 2.5 32B)
  2. Google Gemini (Gemini 2.0 Flash / 1.5 Flash via OpenAI-compatible endpoint)
  3. OpenAI / OpenRouter / Custom OpenAI-compatible endpoints
  4. Local Ollama (100% offline, private, fallback)
"""

from dataclasses import dataclass
import json
import logging
import os
from pathlib import Path
import re
import subprocess
import threading
import time
from typing import Any, Dict, Generator, List, Optional, Set, Tuple

import requests
from config import config

log = logging.getLogger("ciel.router")

BRAIN_CONFIG_FILE = Path(config.paths.chats_dir) / "brain_config.json"


@dataclass
class RouteDecision:
    model: str
    reason: str
    fallback_used: bool
    available: bool
    label: str
    provider: str = "ollama"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "model": self.model,
            "reason": self.reason,
            "fallback_used": self.fallback_used,
            "available": self.available,
            "label": self.label,
            "provider": self.provider,
        }


class BrainConfigManager:
    """Manages cloud and local brain provider settings with disk persistence."""

    def __init__(self, config_path: Path = BRAIN_CONFIG_FILE):
        self.config_path = config_path
        self._lock = threading.RLock()
        self._data: Dict[str, Any] = self._load()

    def _defaults(self) -> Dict[str, Any]:
        return {
            "active_provider": os.environ.get("CIEL_BRAIN_PROVIDER", "auto"),  # "auto", "groq", "gemini", "openai", "ollama"
            "groq_api_key": os.environ.get("GROQ_API_KEY", "").strip(),
            "groq_model": os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile"),
            "gemini_api_key": os.environ.get("GEMINI_API_KEY", "").strip(),
            "gemini_model": os.environ.get("GEMINI_MODEL", "gemini-2.5-flash"),
            "openai_api_key": os.environ.get("OPENAI_API_KEY", "").strip(),
            "openai_base_url": os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").strip(),
            "openai_model": os.environ.get("OPENAI_MODEL", "gpt-4o-mini"),
            "ollama_model": config.ollama.default_model,
            "fallback_to_ollama": True,
        }

    def _load(self) -> Dict[str, Any]:
        data = self._defaults()
        if self.config_path.is_file():
            try:
                with open(self.config_path, "r", encoding="utf-8") as f:
                    saved = json.load(f)
                    if isinstance(saved, dict):
                        for k, v in saved.items():
                            if v is not None and (isinstance(v, bool) or str(v).strip()):
                                data[k] = v
            except Exception as e:
                log.warning(f"[BrainConfig] Error loading {self.config_path}: {e}")
        return data

    def get_config(self, mask_keys: bool = True) -> Dict[str, Any]:
        with self._lock:
            cfg = dict(self._data)
            cfg["has_groq"] = bool(cfg.get("groq_api_key"))
            cfg["has_gemini"] = bool(cfg.get("gemini_api_key"))
            cfg["has_openai"] = bool(cfg.get("openai_api_key"))
            if mask_keys:
                for k in ["groq_api_key", "gemini_api_key", "openai_api_key"]:
                    val = cfg.get(k, "")
                    if val and len(val) > 8:
                        cfg[k] = val[:4] + "••••••••" + val[-4:]
                    elif val:
                        cfg[k] = "••••••••"
            return cfg

    def get_raw_config(self) -> Dict[str, Any]:
        with self._lock:
            return dict(self._data)

    def update_config(self, updates: Dict[str, Any]) -> Dict[str, Any]:
        with self._lock:
            for k in [
                "active_provider",
                "groq_api_key",
                "groq_model",
                "gemini_api_key",
                "gemini_model",
                "openai_api_key",
                "openai_base_url",
                "openai_model",
                "ollama_model",
                "fallback_to_ollama",
            ]:
                if k in updates:
                    val = updates[k]
                    if isinstance(val, str):
                        val = val.strip()
                        if "••••" in val:
                            continue  # Keep existing unmasked key
                    self._data[k] = val

            try:
                self.config_path.parent.mkdir(parents=True, exist_ok=True)
                tmp_path = self.config_path.with_suffix(".json.tmp")
                with open(tmp_path, "w", encoding="utf-8") as f:
                    json.dump(self._data, f, indent=2)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp_path, self.config_path)
                log.info(f"[BrainConfig] Updated brain settings. Provider: {self._data.get('active_provider')}")
            except Exception as e:
                log.error(f"[BrainConfig] Failed to save {self.config_path}: {e}")

            return self.get_config(mask_keys=True)

    def get_effective_provider(self) -> Tuple[str, str, str, Optional[str]]:
        """
        Returns (provider, model_name, api_key_or_url, base_url).
        Resolves 'auto' by picking the fastest available provider with an API key,
        or falling back to 'ollama'.
        """
        with self._lock:
            p = self._data.get("active_provider", "auto").lower()
            groq_key = self._data.get("groq_api_key", "").strip()
            gemini_key = self._data.get("gemini_api_key", "").strip()
            openai_key = self._data.get("openai_api_key", "").strip()

            if p == "groq" and groq_key:
                return "groq", self._data.get("groq_model", "llama-3.3-70b-versatile"), groq_key, "https://api.groq.com/openai/v1"
            if p == "gemini" and gemini_key:
                return "gemini", self._data.get("gemini_model", "gemini-2.5-flash"), gemini_key, "https://generativelanguage.googleapis.com/v1beta/openai"
            if p == "openai" and openai_key:
                base = self._data.get("openai_base_url", "https://api.openai.com/v1").strip()
                return "openai", self._data.get("openai_model", "gpt-4o-mini"), openai_key, base
            if p == "ollama":
                return "ollama", self._data.get("ollama_model", config.ollama.default_model), config.ollama.api_url, None

            # Auto mode: prioritize ultra-fast Groq (300 t/s) -> Gemini -> OpenAI -> Ollama
            if groq_key:
                return "groq", self._data.get("groq_model", "llama-3.3-70b-versatile"), groq_key, "https://api.groq.com/openai/v1"
            if gemini_key:
                return "gemini", self._data.get("gemini_model", "gemini-2.5-flash"), gemini_key, "https://generativelanguage.googleapis.com/v1beta/openai"
            if openai_key:
                base = self._data.get("openai_base_url", "https://api.openai.com/v1").strip()
                return "openai", self._data.get("openai_model", "gpt-4o-mini"), openai_key, base

            return "ollama", self._data.get("ollama_model", config.ollama.default_model), config.ollama.api_url, None


brain_manager = BrainConfigManager()


class ModelRouter:
    """
    Multi-Engine Router:
    Intelligently routes between Ultra-Fast Cloud APIs (Groq 300+ t/s, Gemini Flash, OpenAI)
    and Local Ollama engines.
    """

    def __init__(self, api_url: Optional[str] = None):
        self.api_url = api_url or config.ollama.api_url
        self.brain_manager = brain_manager
        self._cache_lock = threading.Lock()
        self._installed_models_cache: Set[str] = set()
        self._last_cache_time: float = 0.0
        self._cache_ttl_seconds: float = 15.0
        self._start_lock = threading.Lock()

    def is_ollama_online(self, timeout: float = 1.5) -> bool:
        try:
            resp = requests.get(f"{self.api_url}/api/tags", timeout=timeout)
            return resp.status_code == 200
        except Exception:
            return False

    def get_installed_models(self, force_refresh: bool = False, timeout: float = 2.0) -> Set[str]:
        with self._cache_lock:
            now = time.time()
            if not force_refresh and (now - self._last_cache_time < self._cache_ttl_seconds):
                return set(self._installed_models_cache)

            try:
                resp = requests.get(f"{self.api_url}/api/tags", timeout=timeout)
                if resp.status_code == 200:
                    data = resp.json()
                    models = set()
                    for m in data.get("models", []):
                        name = m.get("name", "")
                        if name:
                            models.add(name.lower())
                            if name.endswith(":latest"):
                                models.add(name[:-7].lower())
                    self._installed_models_cache = models
                    self._last_cache_time = now
                    return set(models)
            except Exception as e:
                log.debug(f"[ModelRouter] Could not query Ollama tags: {e}")

            return set(self._installed_models_cache)

    def is_model_installed(self, model_name: str) -> bool:
        if not model_name or not isinstance(model_name, str):
            return False
        clean = model_name.strip().lower()
        installed = self.get_installed_models()
        return clean in installed or f"{clean}:latest" in installed

    def classify_task(self, prompt: str, code: str = "") -> Tuple[str, str, str]:
        text = f"{prompt or ''} {code or ''}".strip().lower()

        deep_keywords = [
            "think deeply", "step by step proof", "complex reasoning",
            "mathematical proof", "deep analysis", "prove that", "derive",
            "prove ", "theorem", "formal proof"
        ]
        if any(k in text for k in deep_keywords):
            return "qwen3:latest", "Deep reasoning", "Qwen 3 (Reasoning Engine)"

        persona_and_creative_signals = [
            "roleplay", "write a story", "write a poem", "tell me about yourself",
            "who are you", "tensura", "rimuru", "manas ciel", "chat with me",
            "brainstorm", "philosophy", "life advice", "creative writing"
        ]
        if not (code and code.strip()) and any(p in text for p in persona_and_creative_signals):
            return "hermes3:8b", "Persona & creative intelligence", "Hermes 3 8B (Persona Core)"

        automation_signals = [
            "powershell", "execute", "run command", "terminal", "cmd",
            "automate", "workflow", "organize", "search", "find file", "process",
            "browse", "canva", "presentation", "slides", "slide deck", "docs", "sheets",
            "click", "mouse", "keyboard", "system info", "download", "focus mode",
            "open ", "launch ", "schedule", "remind", "email", "summarize", "check",
            "explain", "analyze", "compare", "what", "why", "how", "should", "focus", "plan", "brief"
        ]
        words = text.split()
        is_trivial_greeting_or_math = (
            len(words) <= 4
            and (
                bool(re.fullmatch(r"[\d\s+\-*/().=?]+", text))
                or any(g == text or text.startswith(g + " ") for g in ("hi", "hello", "hey", "yo", "thanks", "thank you", "ok", "okay", "bye", "ping", "test"))
            )
        )
        has_complex_signal = (
            not is_trivial_greeting_or_math
            and (
                bool(code and code.strip())
                or any(s in text for s in automation_signals)
                or len(words) > 4
                or "?" in text
            )
        )
        if has_complex_signal:
            return config.ollama.default_model, "Autonomous desktop & web workflow execution", "Primary Automation Engine (7B)"

        return config.ollama.fast_model, "Fast dialogue & desktop query", "1.5B Speed Core (Assistant)"

    def classify_local_task(self, prompt: str) -> Tuple[str, str, str]:
        return self.classify_task(prompt)

    def route_task(self, prompt: str, *args, requested_model: Optional[str] = None, **kwargs) -> RouteDecision:
        if requested_model is None and args:
            candidate = args[0]
            if isinstance(candidate, str) and (self.is_model_installed(candidate) or candidate in ("ciel-auto", "auto")):
                requested_model = candidate
        provider, model_name, api_key_or_url, base_url = brain_manager.get_effective_provider()

        # Cloud API Route
        if provider in ("groq", "gemini", "openai"):
            label_map = {
                "groq": f"⚡ Groq ({model_name} · 300+ t/s)",
                "gemini": f"🧠 Gemini ({model_name} · High Context)",
                "openai": f"🌐 {provider.upper()} ({model_name})",
            }
            label = label_map.get(provider, f"{provider.upper()} ({model_name})")
            return RouteDecision(
                model=model_name,
                reason=f"Active high-speed cloud neural core ({provider})",
                fallback_used=False,
                available=True,
                label=label,
                provider=provider,
            )

        # Local Ollama Route
        online = self.is_ollama_online()
        if requested_model and requested_model not in ("ciel-auto", "auto", "", None):
            preferred = requested_model.strip()
            reason = f"Explicitly requested model: {requested_model}"
            label = f"Local ({requested_model})"
        else:
            preferred, reason, label = self.classify_local_task(prompt)

        if not online:
            return RouteDecision(
                model=preferred,
                reason=f"{reason} (Ollama appears offline)",
                fallback_used=False,
                available=False,
                label=label,
                provider="ollama",
            )

        if self.is_model_installed(preferred):
            return RouteDecision(
                model=preferred,
                reason=reason,
                fallback_used=False,
                available=True,
                label=label,
                provider="ollama",
            )

        # Fallback to any installed local model
        installed = self.get_installed_models()
        fallback = None
        for cand in ["qwen2.5:7b", "qwen3:4b", "hermes3:8b", "qwen2.5:1.5b", "llama3.2:latest"]:
            if cand in installed:
                fallback = cand
                break
        if not fallback and installed:
            fallback = sorted(installed)[0]

        if fallback:
            return RouteDecision(
                model=fallback,
                reason=f"{reason} (Fallback: '{preferred}' not installed)",
                fallback_used=True,
                available=True,
                label=f"Fallback: {fallback}",
                provider="ollama",
            )

        return RouteDecision(
            model=preferred,
            reason=f"{reason} (Model tag pending)",
            fallback_used=False,
            available=False,
            label=label,
            provider="ollama",
        )

    def test_provider(self, provider: str, api_key: str, model: Optional[str] = None, base_url: Optional[str] = None) -> Dict[str, Any]:
        """Test API connectivity and return latency and model info."""
        t0 = time.time()
        try:
            if provider == "groq":
                url = "https://api.groq.com/openai/v1/chat/completions"
                headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
                payload = {
                    "model": model or "llama-3.3-70b-versatile",
                    "messages": [{"role": "user", "content": "Respond with 'ONLINE'"}],
                    "max_tokens": 10,
                }
                r = requests.post(url, headers=headers, json=payload, timeout=10)
                lat = round((time.time() - t0) * 1000)
                if r.status_code == 200:
                    return {"status": "ok", "latency_ms": lat, "message": f"Groq connected successfully ({lat}ms)."}
                return {"status": "error", "message": f"Groq HTTP {r.status_code}: {r.text[:200]}"}

            if provider == "gemini":
                url = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
                headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
                payload = {
                    "model": model or "gemini-2.5-flash",
                    "messages": [{"role": "user", "content": "Respond with 'ONLINE'"}],
                    "max_tokens": 10,
                }
                r = requests.post(url, headers=headers, json=payload, timeout=10)
                lat = round((time.time() - t0) * 1000)
                if r.status_code == 200:
                    return {"status": "ok", "latency_ms": lat, "message": f"Gemini connected successfully ({lat}ms)."}
                return {"status": "error", "message": f"Gemini HTTP {r.status_code}: {r.text[:200]}"}

            if provider == "openai":
                base = (base_url or "https://api.openai.com/v1").rstrip("/")
                url = f"{base}/chat/completions"
                headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
                payload = {
                    "model": model or "gpt-4o-mini",
                    "messages": [{"role": "user", "content": "Respond with 'ONLINE'"}],
                    "max_tokens": 10,
                }
                r = requests.post(url, headers=headers, json=payload, timeout=10)
                lat = round((time.time() - t0) * 1000)
                if r.status_code == 200:
                    return {"status": "ok", "latency_ms": lat, "message": f"OpenAI connected successfully ({lat}ms)."}
                return {"status": "error", "message": f"OpenAI HTTP {r.status_code}: {r.text[:200]}"}

            if provider == "ollama":
                online = self.is_ollama_online(timeout=2.0)
                lat = round((time.time() - t0) * 1000)
                if online:
                    models = list(self.get_installed_models(force_refresh=True))
                    return {"status": "ok", "latency_ms": lat, "message": f"Ollama local is active ({lat}ms). Installed: {len(models)} models."}
                return {"status": "error", "message": "Ollama local server is not running on 127.0.0.1:11434."}

            return {"status": "error", "message": f"Unknown provider: {provider}"}
        except Exception as e:
            return {"status": "error", "message": str(e)}

    def start_ollama_process(self, ollama_executable_path: str) -> bool:
        with self._start_lock:
            if self.is_ollama_online(timeout=1.0):
                return True
            try:
                subprocess.Popen(
                    [ollama_executable_path, "serve"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                time.sleep(2)
                return self.is_ollama_online(timeout=3.0)
            except Exception as e:
                log.error(f"[ModelRouter] Failed to start Ollama process: {e}")
                return False


model_router = ModelRouter()
