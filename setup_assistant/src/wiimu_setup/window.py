"""Open Show Tree Connect in an app window sized for the wizard.

Preference order:
1. A native window via pywebview (WKWebView on macOS, WebView2 on Windows,
   GTK/Qt on Linux). Closing the window quits the app.
2. A Chromium-based browser in app mode (Edge ships with Windows), which
   gives a chromeless window of the right size.
3. The default browser. The page detects the large viewport and shows the
   wizard at its fixed size.
"""

from __future__ import annotations

import contextlib
import logging
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import webbrowser

_LOGGER = logging.getLogger(__name__)

TITLE = "Show Tree Connect"
WIDTH, HEIGHT = 780, 540
MIN_SIZE = (720, 500)


def run_native_window(url: str, stopping: threading.Event) -> bool:
    """Show a native window and block until it closes. False if unavailable."""
    try:
        import webview
    except ImportError:
        return False
    try:
        window = webview.create_window(
            TITLE,
            url,
            width=WIDTH,
            height=HEIGHT,
            min_size=MIN_SIZE,
            text_select=True,
        )
        window.events.closed += stopping.set

        def close_when_done() -> None:
            stopping.wait()
            with contextlib.suppress(Exception):
                window.destroy()

        threading.Thread(target=close_when_done, daemon=True).start()
        webview.start(private_mode=True)
    except Exception:
        _LOGGER.debug("Native window unavailable", exc_info=True)
        return False
    stopping.set()
    return True


def _chromium_candidates() -> list[str]:
    names: list[str] = []
    if sys.platform == "win32":
        for base in (os.environ.get("PROGRAMFILES(X86)"), os.environ.get("PROGRAMFILES"), os.environ.get("LOCALAPPDATA")):
            if not base:
                continue
            names += [
                str(Path(base) / "Microsoft/Edge/Application/msedge.exe"),
                str(Path(base) / "Google/Chrome/Application/chrome.exe"),
            ]
    elif sys.platform == "darwin":
        names += [
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
        ]
    else:
        for exe in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge"):
            if found := shutil.which(exe):
                names.append(found)
    return [n for n in names if Path(n).exists()]


def open_app_mode(url: str) -> bool:
    """Open a chromeless browser window of the wizard's size."""
    for exe in _chromium_candidates():
        profile = tempfile.mkdtemp(prefix="showtree-connect-")
        try:
            subprocess.Popen(  # noqa: S603 - fixed arguments, no shell
                [
                    exe,
                    f"--app={url}",
                    f"--window-size={WIDTH},{HEIGHT + 32}",
                    f"--user-data-dir={profile}",
                    "--no-first-run",
                    "--no-default-browser-check",
                    "--disable-sync",
                    "--disable-extensions",
                ]
            )
            return True
        except OSError:
            shutil.rmtree(profile, ignore_errors=True)
    return False


def open_browser(url: str) -> None:
    """Last resort: the default browser."""
    webbrowser.open(url)
