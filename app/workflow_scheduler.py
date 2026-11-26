"""
workflow_scheduler.py -- Chained Pipeline Executor & Persistent Automation Scheduler for Manas Ciel.
Runs multi-step workflows (tool -> connector -> Canva -> desktop notification) and checks
due scheduled routines in a lightweight background loop.
"""

import json
import logging
import os
import shutil
import subprocess
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from automation_workflows import get_automation_by_id, load_automations
from config import config

log = logging.getLogger("ciel.scheduler")

SCHEDULES_FILE = Path(config.paths.chats_dir) / "schedules.json"
_sched_lock = threading.RLock()


def send_desktop_notification(title: str, message: str) -> bool:
    """Display a non-blocking Windows notification balloon cleanly when an automation finishes."""
    clean_title = (title or "Manas Ciel").replace("'", " ").replace('"', " ")[:80]
    clean_msg = (message or "Automation complete.").replace("'", " ").replace('"', " ")[:220]
    if os.name != "nt":
        return False
    ps_script = (
        "Add-Type -AssemblyName System.Windows.Forms; "
        "$n = New-Object System.Windows.Forms.NotifyIcon; "
        "$n.Icon = [System.Drawing.SystemIcons]::Information; "
        "$n.Visible = $true; "
        f"$n.ShowBalloonTip(5000, '{clean_title}', '{clean_msg}', [System.Windows.Forms.ToolTipIcon]::Info); "
        "Start-Sleep -Milliseconds 1500; $n.Dispose()"
    )
    try:
        subprocess.Popen(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_script],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return True
    except Exception:
        return False


def _render_template(val: Any, context: Dict[str, str]) -> Any:
    if isinstance(val, str):
        out = val
        for k, v in context.items():
            out = out.replace("{" + k + "}", str(v))
            out = out.replace("{{" + k + "}}", str(v))
        return out
    if isinstance(val, dict):
        return {k: _render_template(v, context) for k, v in val.items()}
    if isinstance(val, list):
        return [_render_template(x, context) for x in val]
    return val


def run_automation_pipeline(
    workflow: Dict[str, Any],
    topic: str = "",
    prompt_executor: Optional[Callable[[str], str]] = None,
    task_ctx: Any = None,
) -> Dict[str, Any]:
    """
    Execute either a multi-step chained pipeline (`workflow["steps"]`) or a single-prompt workflow.
    Feeds each step's result into `{{prev}}` for downstream steps.
    """
    steps = workflow.get("steps") or []
    if not steps:
        raw_prompt = (workflow.get("prompt") or "").strip()
        if not raw_prompt:
            raise ValueError("Workflow has neither steps nor a prompt.")
        steps = [{"type": "prompt", "prompt": raw_prompt}]

    ctx_vars: Dict[str, str] = {
        "topic": (topic or "Weekly Review").strip(),
        "prev": "",
    }
    outputs: List[Dict[str, str]] = []
    total = len(steps)

    from agent_tools import authorized_background_execution

    with authorized_background_execution():
        for idx, raw_step in enumerate(steps):
            if task_ctx and getattr(task_ctx, "cancel_event", None) and task_ctx.cancel_event.is_set():
                raise RuntimeError("Automation pipeline cancelled by user.")

            step = _render_template(raw_step, ctx_vars)
            stype = str(step.get("type", "prompt")).strip().lower()
            if task_ctx:
                pct = int(10 + ((idx / max(total, 1)) * 80))
                task_ctx.update_progress(pct, f"Running step {idx + 1}/{total}: {stype}...")

            step_out = ""
            if stype == "tool":
                from agent_tools import parse_and_execute_tool_call
                tool_name = str(step.get("tool", "")).strip()
                tool_args = step.get("args") if isinstance(step.get("args"), dict) else {}
                payload = json.dumps({"tool": tool_name, "args": tool_args})
                res_list = list(parse_and_execute_tool_call(f"```tool\n{payload}\n```"))
                step_out = res_list[0][2] if res_list else f"[ERROR] Tool '{tool_name}' produced no output."
            elif stype == "canva":
                from browser_agent import run_canva_presentation_task
                c_res = run_canva_presentation_task(
                    topic=step.get("topic") or ctx_vars["topic"],
                    num_slides=int(step.get("num_slides") or 8),
                    style=str(step.get("style") or ""),
                    visible=bool(step.get("visible", True)),
                )
                if c_res.get("status") == "error":
                    raise RuntimeError(c_res.get("message", "Canva step failed"))
                step_out = str(c_res.get("result", "Canva workflow completed."))
            elif stype == "gmail":
                from personal_connectors import check_gmail_inbox
                step_out = check_gmail_inbox(
                    query=str(step.get("query", "is:unread")),
                    max_items=int(step.get("max_items") or 10),
                    visible=bool(step.get("visible", True)),
                )
            elif stype == "calendar":
                from personal_connectors import check_google_calendar
                step_out = check_google_calendar(
                    timeframe=str(step.get("timeframe", "today")),
                    visible=bool(step.get("visible", True)),
                    offline_only=bool(step.get("offline_only", False)),
                )
            elif stype == "gdoc":
                from personal_connectors import create_google_doc_from_notes
                step_out = create_google_doc_from_notes(
                    title=str(step.get("title") or ctx_vars["topic"]),
                    content=str(step.get("content") or ctx_vars["prev"]),
                    visible=bool(step.get("visible", True)),
                )
            elif stype == "notify":
                n_title = str(step.get("title") or workflow.get("name") or "Manas Ciel")
                n_msg = str(step.get("message") or ctx_vars["prev"] or "Workflow finished.")
                sent = send_desktop_notification(n_title, n_msg)
                step_out = f"[NOTIFY {'SENT' if sent else 'SKIPPED'}] {n_title}: {n_msg}"
            else:
                # Prompt step: try direct commands first, then custom executor or local fallback
                prompt_text = str(step.get("prompt") or "").strip()
                from agent_tools import handle_direct_command
                handled, direct_res = handle_direct_command(prompt_text)
                if handled:
                    step_out = direct_res
                elif prompt_executor is not None:
                    step_out = str(prompt_executor(prompt_text))
                else:
                    from browser_agent import run_browser_task
                    if any(k in prompt_text.lower() for k in ("canva", "gmail", "calendar", "browser", "website")):
                        b_res = run_browser_task(prompt_text, visible=True)
                        step_out = str(b_res.get("result") or b_res.get("message") or "")
                    else:
                        step_out = f"[QUEUED PROMPT] {prompt_text}"

            ctx_vars["prev"] = step_out
            outputs.append({"step": idx + 1, "type": stype, "output": step_out})

    if task_ctx:
        task_ctx.update_progress(100, f"Completed {total}-step automation '{workflow.get('name', 'Workflow')}'.")

    return {
        "status": "success",
        "workflow_id": workflow.get("id", "custom"),
        "workflow_name": workflow.get("name", "Custom Pipeline"),
        "steps_completed": len(outputs),
        "final_output": ctx_vars["prev"],
        "steps": outputs,
    }


def load_schedules() -> List[Dict[str, Any]]:
    with _sched_lock:
        if not SCHEDULES_FILE.exists():
            return []
        for candidate in (SCHEDULES_FILE, Path(str(SCHEDULES_FILE) + ".bak")):
            if candidate.exists():
                try:
                    raw = json.loads(candidate.read_text(encoding="utf-8"))
                    if isinstance(raw, list):
                        return raw
                except Exception:
                    continue
        return []


def _save_schedules(items: List[Dict[str, Any]]) -> None:
    SCHEDULES_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(str(SCHEDULES_FILE) + ".tmp")
    bak = Path(str(SCHEDULES_FILE) + ".bak")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    if SCHEDULES_FILE.exists() and SCHEDULES_FILE.stat().st_size > 2:
        try:
            shutil.copy2(SCHEDULES_FILE, bak)
        except Exception:
            pass
    os.replace(tmp, SCHEDULES_FILE)


def add_schedule(
    automation_id: str,
    frequency: str = "daily",
    time_of_day: str = "08:30",
    interval_minutes: int = 60,
    topic: str = "",
    enabled: bool = True,
) -> Dict[str, Any]:
    auto = get_automation_by_id(automation_id)
    if not auto:
        raise ValueError(f"Automation '{automation_id}' not found.")

    freq = (frequency or "daily").strip().lower()
    if freq not in ("daily", "weekdays", "interval"):
        raise ValueError("Frequency must be 'daily', 'weekdays', or 'interval'.")

    clean_time = (time_of_day or "08:30").strip()
    if freq in ("daily", "weekdays"):
        try:
            datetime.strptime(clean_time, "%H:%M")
        except ValueError:
            raise ValueError("time_of_day must use HH:MM 24-hour format (e.g. '08:30').")

    interval_m = max(5, min(1440, int(interval_minutes or 60)))
    entry = {
        "id": f"sched_{uuid.uuid4().hex[:8]}",
        "automation_id": automation_id,
        "automation_name": auto.get("name", automation_id),
        "frequency": freq,
        "time_of_day": clean_time,
        "interval_minutes": interval_m,
        "topic": (topic or "").strip()[:160],
        "enabled": bool(enabled),
        "last_run": None,
        "last_status": "never",
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    with _sched_lock:
        items = load_schedules()
        items.append(entry)
        _save_schedules(items)
    return entry


def toggle_schedule(sched_id: str) -> Optional[Dict[str, Any]]:
    with _sched_lock:
        items = load_schedules()
        updated = None
        for item in items:
            if item.get("id") == sched_id:
                item["enabled"] = not bool(item.get("enabled", True))
                updated = dict(item)
                break
        if updated is not None:
            _save_schedules(items)
        return updated


def delete_schedule(sched_id: str) -> bool:
    with _sched_lock:
        items = load_schedules()
        filtered = [i for i in items if i.get("id") != sched_id]
        if len(filtered) == len(items):
            return False
        _save_schedules(filtered)
        return True


def is_schedule_due(item: Dict[str, Any], now: Optional[datetime] = None) -> bool:
    """Return True if an enabled schedule is due at `now` and has not already run for this window."""
    if not item.get("enabled", True):
        return False
    ref = now or datetime.now()
    freq = item.get("frequency", "daily")
    last_raw = item.get("last_run")
    last_dt: Optional[datetime] = None
    if last_raw:
        try:
            last_dt = datetime.fromisoformat(last_raw)
        except Exception:
            last_dt = None

    if freq == "interval":
        interval_m = max(5, int(item.get("interval_minutes") or 60))
        if last_dt is None:
            return True
        return (ref - last_dt).total_seconds() >= interval_m * 60

    if freq == "weekdays" and ref.weekday() >= 5:
        return False

    try:
        hh, mm = [int(x) for x in str(item.get("time_of_day", "08:30")).split(":", 1)]
    except Exception:
        return False

    target_today = ref.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if ref < target_today:
        return False
    if last_dt is not None and last_dt >= target_today:
        return False
    return True


def build_windows_task_command(automation_id: str, time_of_day: str = "08:30") -> str:
    """Generate a ready-to-run Windows Task Scheduler command hitting Ciel's local API."""
    clean_time = time_of_day if len(time_of_day) == 5 else "08:30"
    task_name = f"ManasCiel_{automation_id}"
    url = f"http://{config.server.host}:{config.server.port}/api/automations/{automation_id}/run"
    return (
        f'schtasks /Create /SC DAILY /TN "{task_name}" /ST {clean_time} /F '
        f'/TR "powershell -NoProfile -WindowStyle Hidden -Command Invoke-RestMethod -Method Post -Uri \'{url}\'"'
    )


class WorkflowScheduler:
    """Lightweight daemon poller checking due scheduled automations every 30 seconds."""

    def __init__(self, poll_seconds: int = 30):
        self.poll_seconds = poll_seconds
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def tick_once(
        self,
        now: Optional[datetime] = None,
        runner: Optional[Callable[[Dict[str, Any], Dict[str, Any]], Any]] = None,
    ) -> List[str]:
        ref = now or datetime.now()
        items = load_schedules()
        triggered: List[str] = []
        changed = False

        for item in items:
            if not is_schedule_due(item, ref):
                continue
            auto = get_automation_by_id(item.get("automation_id", ""))
            if not auto:
                item["last_status"] = "missing_automation"
                item["last_run"] = ref.isoformat(timespec="seconds")
                changed = True
                continue

            item["last_run"] = ref.isoformat(timespec="seconds")
            item["last_status"] = "queued"
            changed = True
            triggered.append(item["id"])

            if runner is not None:
                try:
                    runner(item, auto)
                    item["last_status"] = "completed"
                except Exception as e:
                    item["last_status"] = f"error: {e}"
            else:
                from task_manager import task_manager
                topic_val = item.get("topic", "")

                def _job(task_ctx=None, wf=auto, tp=topic_val, sid=item["id"]):
                    res = run_automation_pipeline(wf, topic=tp, task_ctx=task_ctx)
                    self._mark_status(sid, "completed")
                    return res

                task_manager.submit("scheduled_automation", _job)

        if changed:
            with _sched_lock:
                _save_schedules(items)
        return triggered

    def _mark_status(self, sched_id: str, status: str) -> None:
        with _sched_lock:
            items = load_schedules()
            for item in items:
                if item.get("id") == sched_id:
                    item["last_status"] = status
                    _save_schedules(items)
                    break

    def _loop(self) -> None:
        while not self._stop_event.wait(self.poll_seconds):
            try:
                self.tick_once()
            except Exception as e:
                log.warning(f"[Scheduler] Tick error: {e}")

    def start(self) -> None:
        if os.environ.get("CIEL_DISABLE_SCHEDULER", "").lower() in ("1", "true", "yes"):
            return
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, name="ciel_scheduler", daemon=True)
        self._thread.start()
        log.info("[Scheduler] Background workflow scheduler started.")

    def stop(self) -> None:
        self._stop_event.set()


workflow_scheduler = WorkflowScheduler()
