"""X11 focus tracking and synthetic paste, via xdotool.

The popup takes keyboard focus when it opens, so we record the window that was
focused *before* showing it and restore focus there before sending Ctrl+V.
"""

import shutil
import subprocess

HAVE_XDOTOOL = shutil.which("xdotool") is not None


def _run(args, timeout=2):
    try:
        out = subprocess.run(
            args, capture_output=True, text=True, timeout=timeout, check=False
        )
        return out.stdout.strip() if out.returncode == 0 else None
    except (subprocess.SubprocessError, OSError):
        return None


def active_window():
    """Window id of whatever currently has focus, or None."""
    if not HAVE_XDOTOOL:
        return None
    return _run(["xdotool", "getactivewindow"])


def window_class(win_id=None):
    """WM_CLASS of a window, lowercased. Used for the privacy denylist."""
    if not HAVE_XDOTOOL:
        return None
    win_id = win_id or active_window()
    if not win_id:
        return None
    out = _run(["xprop", "-id", win_id, "WM_CLASS"])
    if not out or "=" not in out:
        return None
    # WM_CLASS(STRING) = "navigator", "Firefox"
    parts = [p.strip().strip('"') for p in out.split("=", 1)[1].split(",")]
    return (parts[-1] if parts else "").lower() or None


def focus(win_id):
    if not (HAVE_XDOTOOL and win_id):
        return False
    return _run(["xdotool", "windowactivate", "--sync", win_id]) is not None


def send_paste(win_id=None):
    """Restore focus (if given) and synthesise Ctrl+V."""
    if not HAVE_XDOTOOL:
        return False
    if win_id:
        focus(win_id)
    return _run(["xdotool", "key", "--clearmodifiers", "ctrl+v"]) is not None
