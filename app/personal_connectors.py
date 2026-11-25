"""
personal_connectors.py -- Logged-in Personal Web & Local Calendar Connectors for Manas Ciel.
Provides zero-OAuth-hassle Gmail Inbox Triage, Google Calendar + offline .ics agenda reading,
and Google Docs creation using Ciel's persistent Brave/Chrome browser session.
"""

import logging
import os
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from config import config

log = logging.getLogger("ciel.connectors")


def _detect_ics_files() -> List[Path]:
    """Locate local .ics calendar files across user directories and chats/."""
    search_dirs = [
        Path(config.paths.chats_dir),
        Path(os.path.expanduser("~")) / "Desktop",
        Path(os.path.expanduser("~")) / "OneDrive" / "Desktop",
        Path(os.path.expanduser("~")) / "Documents",
        Path(os.path.expanduser("~")) / "Downloads",
    ]
    found: List[Path] = []
    seen = set()
    for d in search_dirs:
        if not d.is_dir():
            continue
        try:
            for item in d.glob("*.ics"):
                resolved = str(item.resolve())
                if resolved not in seen:
                    seen.add(resolved)
                    found.append(item)
                    if len(found) >= 15:
                        return found
        except Exception:
            continue
    return found


def _parse_ics_dt(raw: str) -> Optional[datetime]:
    val = (raw or "").strip().split(":")[-1].strip()
    if val.endswith("Z"):
        val = val[:-1]
    for fmt in ("%Y%m%dT%H%M%S", "%Y%m%d"):
        try:
            return datetime.strptime(val, fmt)
        except ValueError:
            continue
    return None


def parse_local_ics_events(
    ics_paths: Optional[List[Path]] = None,
    days_ahead: int = 7,
    now: Optional[datetime] = None,
) -> List[Dict[str, str]]:
    """Parse VEVENT entries from local .ics calendar files within [today, today + days_ahead]."""
    files = ics_paths if ics_paths is not None else _detect_ics_files()
    ref_now = now or datetime.now()
    window_start = ref_now.replace(hour=0, minute=0, second=0, microsecond=0)
    window_end = window_start + timedelta(days=max(1, int(days_ahead or 1)))
    events: List[Dict[str, str]] = []

    for path in files:
        try:
            text = Path(path).read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        # Unfold RFC 5545 folded lines
        text = re.sub(r"\r?\n[ \t]", "", text)
        blocks = re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", text, flags=re.DOTALL | re.IGNORECASE)
        for blk in blocks:
            summary_m = re.search(r"^SUMMARY(?:;[^:]*)?:(.*)$", blk, flags=re.MULTILINE | re.IGNORECASE)
            dtstart_m = re.search(r"^DTSTART(?:;[^:]*)?:(.*)$", blk, flags=re.MULTILINE | re.IGNORECASE)
            loc_m = re.search(r"^LOCATION(?:;[^:]*)?:(.*)$", blk, flags=re.MULTILINE | re.IGNORECASE)
            dt_val = _parse_ics_dt(dtstart_m.group(1)) if dtstart_m else None
            if dt_val is None:
                continue
            if window_start <= dt_val <= window_end:
                events.append({
                    "summary": (summary_m.group(1).strip() if summary_m else "Untitled Event"),
                    "start": dt_val.strftime("%Y-%m-%d %H:%M"),
                    "location": (loc_m.group(1).strip() if loc_m else ""),
                    "source": Path(path).name,
                })

    events.sort(key=lambda e: e["start"])
    return events


def check_gmail_inbox(query: str = "is:unread", max_items: int = 10, visible: bool = True) -> str:
    """Open Master's logged-in Brave/Chrome Gmail inbox and summarize recent/matching emails."""
    from browser_agent import run_browser_task

    clean_query = (query or "").strip()
    limit = max(1, min(25, int(max_items or 10)))
    target_url = (
        f"https://mail.google.com/mail/u/0/#search/{clean_query.replace(' ', '+')}"
        if clean_query and clean_query.lower() not in ("inbox", "all")
        else "https://mail.google.com/mail/u/0/#inbox"
    )
    task_prompt = (
        f"Open {target_url} in the persistent Brave/Chrome session. "
        "1. If Gmail asks you to sign in or complete verification, STOP immediately and report: "
        "'Gmail sign-in required in the persistent Ciel browser window — please log in once and re-run.'\n"
        f"2. Read up to the top {limit} visible email rows (sender, subject, short snippet/date).\n"
        "3. Return a concise bulleted summary grouped into Action Required vs Informational."
    )
    res = run_browser_task(task=task_prompt, visible=visible, max_steps=15, use_persistent_profile=True)
    if res.get("status") == "error":
        return f"[GMAIL ERROR] {res.get('message', 'Failed to inspect Gmail.')}"
    return f"### [GMAIL INBOX SUMMARY]\n{res.get('result', 'Done.')}"


def check_google_calendar(timeframe: str = "today", visible: bool = True, offline_only: bool = False) -> str:
    """Read upcoming events from local .ics calendars and (optionally) logged-in Google Calendar."""
    tf = (timeframe or "today").strip().lower()
    days = 7 if any(w in tf for w in ("week", "7", "upcoming")) else 1
    local_events = parse_local_ics_events(days_ahead=days)

    lines: List[str] = [f"### [CALENDAR AGENDA — {timeframe.upper()}]"]
    if local_events:
        lines.append("**Local `.ics` Calendar Events:**")
        for ev in local_events[:15]:
            loc = f" @ {ev['location']}" if ev.get("location") else ""
            lines.append(f"- `{ev['start']}` — **{ev['summary']}**{loc} *(from {ev['source']})*")
    else:
        lines.append("- No local `.ics` calendar events found in Desktop/Documents/Downloads/chats.")

    if offline_only:
        return "\n".join(lines)

    from browser_agent import run_browser_task

    cal_url = "https://calendar.google.com/calendar/u/0/r/week" if days > 1 else "https://calendar.google.com/calendar/u/0/r/day"
    task_prompt = (
        f"Open {cal_url} in the persistent Brave/Chrome session. "
        "1. If Google Calendar asks to log in or verify, STOP and report: "
        "'Google Calendar sign-in required in the persistent Ciel browser window — please sign in once and re-run.'\n"
        f"2. List all scheduled events, times, and titles visible for {timeframe}.\n"
        "3. Highlight free focus blocks between meetings."
    )
    res = run_browser_task(task=task_prompt, visible=visible, max_steps=14, use_persistent_profile=True)
    if res.get("status") == "error":
        lines.append(f"\n**Google Calendar (Web):** [Skipped/Error: {res.get('message', '')}]")
    else:
        lines.append(f"\n**Google Calendar (Web):**\n{res.get('result', '')}")
    return "\n".join(lines)


def create_google_doc_from_notes(title: str, content: str, visible: bool = True) -> str:
    """Save a local Markdown copy and draft the content into a new Google Doc in Brave/Chrome."""
    clean_title = (title or "Ciel Notes").strip()[:120]
    clean_body = (content or "").strip()
    if not clean_body:
        return "[ERROR] Document content is empty."

    docs_dir = Path(config.paths.chats_dir) / "exported_docs"
    docs_dir.mkdir(parents=True, exist_ok=True)
    safe_slug = re.sub(r"[^a-zA-Z0-9_\-]+", "_", clean_title).strip("_") or "ciel_doc"
    backup_path = docs_dir / f"{safe_slug}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md"
    backup_path.write_text(f"# {clean_title}\n\n{clean_body}\n", encoding="utf-8")

    # Stage content on Windows clipboard so browser automation can paste cleanly if desired
    try:
        import pyperclip
        pyperclip.copy(f"{clean_title}\n\n{clean_body}")
    except Exception:
        pass

    from browser_agent import run_browser_task

    preview_snippet = clean_body[:2500]
    task_prompt = (
        "Open https://docs.new in the persistent Brave/Chrome session. "
        "1. If Google Docs asks to log in, STOP immediately and report: "
        "'Google Docs sign-in required in the persistent Ciel browser window — local backup saved.'\n"
        f"2. Set the document title to '{clean_title}' and paste or type this body content into the document:\n"
        f"{preview_snippet}\n"
        "3. Return the created Google Doc URL."
    )
    res = run_browser_task(task=task_prompt, visible=visible, max_steps=15, use_persistent_profile=True)
    if res.get("status") == "error":
        return (
            f"[GOOGLE DOCS PARTIAL] Local backup saved to `{backup_path}`, "
            f"but browser automation returned: {res.get('message', '')}"
        )
    return (
        f"### [GOOGLE DOC CREATED]\n"
        f"- **Local Backup:** `{backup_path}`\n"
        f"- **Browser Result:** {res.get('result', '')}"
    )


def get_connectors_status() -> Dict[str, Any]:
    """Inspect local & persistent-browser connector readiness."""
    from browser_agent import PERSISTENT_BROWSER_DIR, _detect_live_cdp_url, find_browser_executable, is_browser_use_available

    ics_files = _detect_ics_files()
    browser_exe = find_browser_executable()
    cdp_url = _detect_live_cdp_url()
    profile_exists = Path(PERSISTENT_BROWSER_DIR).exists()

    return {
        "browser_automation_ready": is_browser_use_available() and bool(browser_exe),
        "browser_executable": Path(browser_exe).name if browser_exe else None,
        "live_cdp_attached": bool(cdp_url),
        "persistent_profile_initialized": profile_exists,
        "local_ics_count": len(ics_files),
        "local_ics_files": [p.name for p in ics_files[:5]],
        "connectors": [
            {"id": "canva", "name": "Canva Presentations", "mode": "Brave/Chrome Persistent Session", "ready": bool(browser_exe)},
            {"id": "gmail", "name": "Gmail Inbox Triage", "mode": "Brave/Chrome Persistent Session", "ready": bool(browser_exe)},
            {"id": "calendar", "name": "Google Calendar + Local .ics", "mode": "Hybrid (.ics + Browser)", "ready": True},
            {"id": "gdocs", "name": "Google Docs Exporter", "mode": "Brave/Chrome + Local Markdown", "ready": True},
        ],
    }
