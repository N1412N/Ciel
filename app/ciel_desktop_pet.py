"""
ciel_desktop_pet.py — Standalone Transparent Desktop Pet Companion Launcher
Opens Ciel's interactive animated character as a borderless, floating desktop pet
using pywebview (Edge WebView2) with fallback to Chromium app mode.
"""

import os
import sys
import time
import shutil
import subprocess

PET_URL = os.environ.get("CIEL_PET_URL", "http://127.0.0.1:5000/pet")


def launch_pywebview():
    try:
        import webview
        window = webview.create_window(
            title="Ciel Desktop Pet",
            url=PET_URL,
            width=310,
            height=450,
            frameless=True,
            easy_drag=True,
            on_top=True,
            transparent=True,
            background_color="#00000000"
        )
        webview.start(gui="edgechromium")
        return True
    except Exception as e:
        print(f"[DesktopPet] pywebview failed: {e}. Falling back to browser app mode.")
        return False


def launch_browser_app():
    # Candidates for borderless app mode window
    candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        shutil.which("msedge"),
        shutil.which("chrome"),
    ]

    exe = None
    for c in candidates:
        if c and os.path.exists(c):
            exe = c
            break

    if not exe:
        print("[DesktopPet] No suitable browser found for app mode.")
        return False

    cmd = [
        exe,
        f"--app={PET_URL}",
        "--window-size=320,460",
        "--window-position=1200,450"
    ]
    p = subprocess.Popen(cmd)
    p.wait()
    return True


if __name__ == "__main__":
    if not launch_pywebview():
        launch_browser_app()
