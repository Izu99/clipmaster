"""User configuration, stored as JSON under the XDG config dir."""

import json
import os
from pathlib import Path

APP_ID = "org.isuru.ClipMaster"
APP_NAME = "ClipMaster"

CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "clipmaster"
DATA_DIR = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "clipmaster"
CONFIG_FILE = CONFIG_DIR / "config.json"
DB_FILE = DATA_DIR / "history.db"

DEFAULTS = {
    # history
    "max_items": 0,              # 0 = unlimited; use Clear all / Del to prune
    "keep_images": True,
    "max_image_mb": 8,           # Windows caps at 4
    "max_text_kb": 512,
    "collapse_duplicates": True,

    # behaviour
    "paste_on_select": True,     # auto Ctrl+V into the previously focused window
    "paste_delay_ms": 120,
    "quick_number_paste": True,  # 1-9 pastes that row
    "sort_mode": "recent",       # recent | frequent

    # appearance
    "popup_width": 840,
    "popup_height": 560,
    "preview_width": 320,        # left-hand preview pane
    "page_size": 15,             # entries per page
    "position": "pointer",       # pointer | center
    "show_source_app": True,

    # privacy
    "excluded_apps": [
        "keepassxc", "bitwarden", "1password", "keeper",
        "enpass", "seahorse", "gnome-keyring", "protonpass",
    ],
    "excluded_patterns": [],     # regex list; matching text is never stored
    "ignore_secret_targets": True,
    "paused": False,

    # internal
    "bootstrapped": False,       # set once per-user desktop integration is done
}


# Layout keys reset when upgrading a pre-two-pane config (see Config.load).
LAYOUT_KEYS = ("popup_width", "popup_height", "preview_width", "page_size", "max_items")


def ensure_dirs():
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    DATA_DIR.mkdir(parents=True, exist_ok=True)


class Config:
    def __init__(self):
        ensure_dirs()
        self._data = dict(DEFAULTS)
        self.load()

    def load(self):
        if not CONFIG_FILE.exists():
            self.save()  # leave a file there so there's something to edit
            return
        try:
            stored = json.loads(CONFIG_FILE.read_text())
        except (json.JSONDecodeError, OSError):
            return

        # only accept known keys so a stale file can't inject junk
        known = {k: v for k, v in stored.items() if k in DEFAULTS}

        # Configs written before the two-pane redesign carry a popup_width far
        # too narrow for a preview pane, and a max_items cap we no longer
        # impose. Absence of page_size is the marker for those older files.
        if "page_size" not in stored:
            for key in LAYOUT_KEYS:
                known.pop(key, None)

        self._data.update(known)
        self.save()

    def save(self):
        ensure_dirs()
        tmp = CONFIG_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._data, indent=2))
        tmp.replace(CONFIG_FILE)

    def __getitem__(self, key):
        return self._data.get(key, DEFAULTS.get(key))

    def __setitem__(self, key, value):
        self._data[key] = value

    def get(self, key, default=None):
        return self._data.get(key, default)
