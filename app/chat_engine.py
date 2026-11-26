"""
chat_engine.py -- Clean Chat Sanitization, Cloud Multimodal Adapter, Memory Extractor,
and Non-Blocking SSE Streaming Loop for Manas Ciel.
"""

import json
import logging
import os
import re
import subprocess
import time
from typing import Any, Callable, Dict, Generator, List, Optional, Tuple

import requests

from config import config

log = logging.getLogger("ciel.chat")

_STOPWORDS = {
    "ready", "trying", "looking", "working", "using", "going", "asking",
    "checking", "here", "fine", "good", "sure", "happy", "sorry", "not",
    "just", "doing", "having", "getting", "making", "running", "building",
    "done", "able", "busy", "back", "home", "tired", "hungry", "free",
}


def sanitize_chat_messages(
    messages: List[Dict[str, Any]],
    req_images: Optional[List[str]] = None,
) -> Tuple[List[Dict[str, Any]], str]:
    """Prune aborted/empty turns, compact history beyond 14 messages, and attach images."""
    user_last = ""
    for m in reversed(messages):
        if isinstance(m, dict) and m.get("role") == "user":
            user_last = m.get("content", "")
            break

    filtered = [dict(m) for m in messages if isinstance(m, dict) and m.get("role") != "system"]
    for m in filtered:
        if m.get("content"):
            m["content"] = re.sub(
                r"\[(?:Celebrate Your Soul|All Pin Music|K-pop)[^\]]*\][^\n]*",
                "",
                str(m["content"]),
                flags=re.I,
            ).strip()

    while filtered and filtered[-1].get("role") == "assistant" and not (filtered[-1].get("content") or "").strip():
        filtered.pop()

    sanitized: List[Dict[str, Any]] = []
    i = 0
    while i < len(filtered):
        curr = filtered[i]
        curr_role = curr.get("role")
        curr_content = (curr.get("content") or "").strip()

        if i == len(filtered) - 1:
            if curr_role == "user" and curr_content:
                sanitized.append(curr)
            break

        if curr_role == "user" and i < len(filtered) - 1:
            next_msg = filtered[i + 1]
            next_role = next_msg.get("role")
            next_content = (next_msg.get("content") or "").strip()
            low_next = next_content.lower()
            is_unfulfilled = (
                next_role == "assistant"
                and (
                    not next_content
                    or "[generation stopped]" in low_next
                    or "[generation cancelled" in low_next
                    or "[request cancelled" in low_next
                    or "[notice] transmission error" in low_next
                )
            )
            if is_unfulfilled:
                i += 2
                continue
            if next_role == "user":
                i += 1
                continue

        if curr_role == "assistant" and (
            not curr_content
            or "[generation stopped]" in curr_content.lower()
            or "[generation cancelled" in curr_content.lower()
        ):
            i += 1
            continue

        sanitized.append(curr)
        i += 1

    if not sanitized and user_last:
        sanitized = [{"role": "user", "content": user_last}]

    if len(sanitized) > 14:
        compacted = (
            sanitized[:2]
            + [{"role": "assistant", "content": "[Notice] ... earlier dialogue compacted for optimal speed ..."}]
            + sanitized[-12:]
        )
    else:
        compacted = sanitized

    if req_images and compacted:
        for msg in reversed(compacted):
            if msg.get("role") == "user":
                clean_imgs = []
                for img in req_images:
                    if isinstance(img, str) and "," in img:
                        clean_imgs.append(img.split(",", 1)[1])
                    elif isinstance(img, str) and img:
                        clean_imgs.append(img)
                if clean_imgs:
                    msg["images"] = clean_imgs
                break

    return compacted, user_last


def build_cloud_messages(target_msgs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Convert internal message list into OpenAI/Gemini format, preserving attached base64 images."""
    out: List[Dict[str, Any]] = []
    for m in target_msgs:
        role = m.get("role", "user")
        text = m.get("content", "")
        imgs = m.get("images") or []
        if imgs and role == "user":
            parts: List[Dict[str, Any]] = [{"type": "text", "text": text or "Inspect the attached image."}]
            for img in imgs:
                url = img if str(img).startswith("data:") else f"data:image/png;base64,{img}"
                parts.append({"type": "image_url", "image_url": {"url": url}})
            out.append({"role": role, "content": parts})
        else:
            out.append({"role": role, "content": text})
    return out


def extract_user_memories(user_msg: str, add_fact_fn: Callable[[str], Any]) -> None:
    """Extract personal user facts ONLY from user_msg (never assistant prose), filtering common stopwords."""
    text = (user_msg or "").strip()
    if not text:
        return

    name_m = re.search(r"\b(?:my name is|call me)\s+([A-Z][a-z]{1,24})\b", text, re.I)
    if name_m:
        cand = name_m.group(1).strip()
        if cand.lower() not in _STOPWORDS:
            add_fact_fn(f"Master's name is {cand}")

    patterns = [
        (r"\bi (?:prefer|always use)\s+(.{3,40}?)(?:[.,!?]|$)", "Master prefers {0}"),
        (r"\bi(?:'m| am) (?:based in|located in)\s+([A-Za-z\s]{3,30})(?:[.,!?]|$)", "Master is located in {0}"),
    ]
    for pattern, template in patterns:
        for m in re.finditer(pattern, text, re.I):
            val = m.group(1).strip()
            if val and val.lower() not in _STOPWORDS:
                add_fact_fn(template.format(val))


def _emit(payload: Dict[str, Any], is_ndjson: bool) -> str:
    if is_ndjson:
        return json.dumps({
            "message": {"role": "assistant", "content": payload.get("content", "")},
            "done": bool(payload.get("done", False)),
        }) + "\n"
    return f"data: {json.dumps(payload)}\n\n"


def stream_chat_response(
    *,
    final_msgs: List[Dict[str, Any]],
    user_last: str,
    model: str,
    provider: str,
    routed_label: Optional[str],
    agent_mode: bool,
    is_ndjson: bool,
    ollama_api_url: str,
    abort_event: Any,
    stream_lock: Any,
    set_active_stream: Callable[[Any], None],
    brain_manager: Any,
    agent_tools_module: Any,
    on_complete: Optional[Callable[[str], None]] = None,
) -> Generator[str, None, None]:
    """
    Stream direct commands, LLM replies, and multi-step tool executions safely,
    guaranteeing `done: True` is emitted exactly once at the end of the turn.
    """
    full_response = ""

    # 1. Stream Direct Commands asynchronously inside generator (never block before HTTP headers!)
    if agent_mode and user_last:
        is_slow = any(k in user_last.lower() for k in ("canva", "gmail", "calendar", "schedule", "google doc", "docs.new"))
        if is_slow:
            yield _emit({"content": "", "thinking": "", "done": False, "routed_model": "System Operator"}, is_ndjson)
        try:
            is_direct, direct_resp = agent_tools_module.handle_direct_command(user_last)
            if is_direct:
                if not is_slow:
                    yield _emit({"content": "", "thinking": "", "done": False, "routed_model": "System Tool"}, is_ndjson)
                yield _emit({"content": direct_resp, "thinking": "", "done": True}, is_ndjson)
                return
        except Exception as e:
            log.error(f"[DirectCommand] Error: {e}")

    def _stream_engine(target_msgs: List[Dict[str, Any]], target_model: str, target_provider: str, allow_heal: bool = True):
        nonlocal full_response
        r = None
        try:
            if target_provider in ("groq", "gemini", "openai"):
                _, _, c_key, c_base = brain_manager.get_effective_provider()
                url = f"{c_base}/chat/completions"
                headers = {"Authorization": f"Bearer {c_key}", "Content-Type": "application/json"}
                cloud_payload = {
                    "model": target_model,
                    "messages": build_cloud_messages(target_msgs),
                    "stream": True,
                    "temperature": 0.35,
                    "max_tokens": 4096,
                }
                r = requests.post(url, headers=headers, json=cloud_payload, stream=True, timeout=120)
                if r.status_code != 200:
                    err_text = r.text[:200]
                    log.error(f"[Chat] {target_provider.upper()} HTTP {r.status_code}: {err_text}")
                    if allow_heal and brain_manager.get_raw_config().get("fallback_to_ollama", True):
                        err_notice = f"\n\n[Notice: Cloud API HTTP {r.status_code}. Engaging local Ollama core...]\n\n"
                        yield _emit({"content": err_notice, "thinking": "", "done": False}, is_ndjson)
                        local_mod = brain_manager.get_raw_config().get("ollama_model", config.ollama.default_model)
                        yield from _stream_engine(target_msgs, local_mod, "ollama", allow_heal=False)
                        return
                    yield _emit({"content": f"[Error: {target_provider.upper()} HTTP {r.status_code}]", "done": False}, is_ndjson)
                    return

                with stream_lock:
                    set_active_stream(r)

                for line in r.iter_lines():
                    if abort_event.is_set():
                        break
                    if not line:
                        continue
                    line_str = line.decode("utf-8") if isinstance(line, bytes) else str(line)
                    if not line_str.startswith("data: "):
                        continue
                    data_part = line_str[6:].strip()
                    if data_part == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data_part)
                        choices = chunk.get("choices", [])
                        if not choices:
                            continue
                        delta = choices[0].get("delta", {})
                        content = delta.get("content", "")
                        thinking = delta.get("reasoning", "") or delta.get("reasoning_content", "")
                        if content:
                            full_response += content
                        yield _emit({"content": content, "thinking": thinking, "done": False}, is_ndjson)
                    except json.JSONDecodeError:
                        continue
            else:
                ollama_payload = {
                    "model": target_model,
                    "messages": target_msgs,
                    "stream": True,
                    "keep_alive": "5m",
                }
                r = requests.post(f"{ollama_api_url}/api/chat", json=ollama_payload, stream=True, timeout=300)
                if r.status_code != 200:
                    err_msg = f"[Notice] Ollama engine error (HTTP {r.status_code})"
                    try:
                        err_data = r.json()
                        if "error" in err_data:
                            err_msg += f": {err_data['error']}"
                    except Exception:
                        pass
                    log.error(f"[Chat] {err_msg}")
                    yield _emit({"content": err_msg, "done": False}, is_ndjson)
                    return

                with stream_lock:
                    set_active_stream(r)

                for line in r.iter_lines():
                    if abort_event.is_set():
                        break
                    if not line:
                        continue
                    try:
                        chunk = json.loads(line.decode("utf-8"))
                        if "error" in chunk:
                            err_msg = f"[Notice] Engine error: {chunk['error']}"
                            log.error(f"[Chat] {err_msg}")
                            yield _emit({"content": err_msg, "done": False}, is_ndjson)
                            return
                        content = chunk.get("message", {}).get("content", "")
                        thinking = chunk.get("message", {}).get("thinking", "")
                        if content:
                            full_response += content
                        # Never emit done=True here; the outer loop owns final termination.
                        if content or thinking:
                            yield _emit({"content": content, "thinking": thinking, "done": False}, is_ndjson)
                    except json.JSONDecodeError:
                        continue
        except requests.exceptions.ConnectionError:
            if target_provider == "ollama" and allow_heal:
                ollama_exe = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Ollama", "ollama.exe")
                if os.path.exists(ollama_exe):
                    yield _emit({"content": "[Notice] Neural engine was offline. Awakening local core...", "thinking": "", "done": False}, is_ndjson)
                    subprocess.Popen([ollama_exe, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                    time.sleep(2.5)
                    yield from _stream_engine(target_msgs, target_model, target_provider, allow_heal=False)
                    return
            yield _emit({"content": f"[Notice] {target_provider.capitalize()} is not reachable. Please check connection, Master.", "done": False}, is_ndjson)
        except Exception as e:
            if "closed" in str(e).lower() or isinstance(e, requests.exceptions.RequestException):
                return
            err = f"[Notice] Transmission error: {e}"
            log.error(f"[Chat] {err}")
            yield _emit({"content": err, "done": False}, is_ndjson)
        finally:
            with stream_lock:
                set_active_stream(None)
            if r:
                try:
                    r.close()
                except Exception:
                    pass

    if routed_label and not is_ndjson:
        yield _emit({"content": "", "thinking": "", "done": False, "routed_model": routed_label}, is_ndjson)

    yield from _stream_engine(final_msgs, model, provider, allow_heal=True)

    # 2. Multi-Step Autonomous Agent Loop
    if agent_mode:
        MAX_AGENT_STEPS = 8
        current_msgs = list(final_msgs)
        step_count = 0

        while step_count < MAX_AGENT_STEPS and not abort_event.is_set():
            if not full_response.strip():
                break

            latest_reply = full_response
            tool_items = list(
                agent_tools_module.parse_and_execute_tool_call(
                    latest_reply,
                    user_last,
                    allow_fallback=(step_count == 0),
                )
            )
            if not tool_items:
                break

            step_outputs = []
            for item in tool_items:
                if abort_event.is_set():
                    break
                if len(item) == 4:
                    tool_name, tool_args, tool_result, was_called = item
                else:
                    tool_result, was_called = item
                    tool_name, tool_args = "tool", {}

                if was_called and tool_result:
                    step_count += 1
                    if not is_ndjson:
                        yield _emit({
                            "content": "",
                            "done": False,
                            "step": step_count,
                            "max_steps": MAX_AGENT_STEPS,
                            "tool_name": tool_name,
                            "tool_args": tool_args,
                            "tool_result": tool_result,
                        }, is_ndjson)
                    step_outputs.append(f"[{tool_name}]: {tool_result}")

            if not step_outputs or abort_event.is_set():
                break

            combined = "\n\n---\n\n".join(step_outputs)
            if len(combined) > 6000:
                combined = combined[:6000] + "\n...[truncated for length]"

            current_msgs.append({"role": "assistant", "content": latest_reply})
            current_msgs.append({
                "role": "user",
                "content": (
                    f"[Report: Subsystem Execution Step {step_count}/{MAX_AGENT_STEPS}]\n{combined}\n\n"
                    "[Directive]: If additional tools are required, emit the next ```tool call now. "
                    "Otherwise synthesize the final outcome concisely as Manas Ciel."
                ),
            })
            if not is_ndjson:
                yield _emit({"content": "\n\n", "thinking": "", "done": False}, is_ndjson)
            full_response = ""
            yield from _stream_engine(current_msgs, model, provider, allow_heal=False)

    yield _emit({"content": "", "done": True}, is_ndjson)
    if on_complete and full_response.strip():
        on_complete(full_response)
