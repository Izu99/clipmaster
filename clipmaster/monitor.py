"""Watches the X11 CLIPBOARD selection and records every change.

GTK delivers `owner-change` whenever another client takes the selection. We
defer the actual read by a few ms so the new owner has finished advertising its
targets, then pull the richest representation we understand.
"""

import re

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk  # noqa: E402

from . import paste, transforms  # noqa: E402

# Formats apps use to say "this is a secret, don't log it". Honouring these is
# the Linux equivalent of Windows' ExcludeClipboardContentFromMonitorProcessing.
SECRET_TARGETS = {
    "x-kde-passwordManagerHint",
    "application/x-password-manager-hint",
    "SECRET",
}

READ_DELAY_MS = 60


class ClipboardMonitor:
    def __init__(self, config, store, on_change=None):
        self.config = config
        self.store = store
        self.on_change = on_change or (lambda: None)

        self.clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        self.clipboard.connect("owner-change", self._on_owner_change)

        self._suppress = 0      # >0 while we are the ones writing
        self._pending = None    # GLib source id of a queued read

    # ---------- public ----------

    def suppress_next(self):
        """Call right before we set the clipboard ourselves."""
        self._suppress += 1

    def set_paused(self, paused):
        self.config["paused"] = bool(paused)
        self.config.save()

    # ---------- internals ----------

    def _on_owner_change(self, _clipboard, _event):
        if self._suppress > 0:
            self._suppress -= 1
            return
        if self.config["paused"]:
            return
        if self._pending:
            GLib.source_remove(self._pending)
        self._pending = GLib.timeout_add(READ_DELAY_MS, self._read)

    def _read(self):
        self._pending = None
        try:
            self._capture()
        except Exception as exc:  # never let a bad read kill the monitor
            print(f"[clipmaster] capture failed: {exc}")
        return GLib.SOURCE_REMOVE

    def _capture(self):
        ok, atoms = self.clipboard.wait_for_targets()
        if not ok or not atoms:
            return
        targets = {a.name() for a in atoms}

        if self.config["ignore_secret_targets"] and (targets & SECRET_TARGETS):
            return

        source = paste.window_class()
        if self._app_excluded(source):
            return

        item_id = None
        if "text/uri-list" in targets:
            item_id = self._capture_uris(source)
        if item_id is None and self.config["keep_images"] and self._has_image(targets):
            item_id = self._capture_image(source)
        if item_id is None:
            item_id = self._capture_text(source)

        if item_id is not None:
            self.store.trim(self.config["max_items"])
            self.on_change()

    def _app_excluded(self, source):
        if not source:
            return False
        needle = source.lower()
        return any(bad.lower() in needle for bad in self.config["excluded_apps"])

    def _text_excluded(self, text):
        for pattern in self.config["excluded_patterns"]:
            try:
                if re.search(pattern, text):
                    return True
            except re.error:
                continue
        return False

    @staticmethod
    def _has_image(targets):
        return any(t.startswith("image/") for t in targets)

    def _capture_uris(self, source):
        uris = self.clipboard.wait_for_uris()
        if not uris:
            return None
        # Browsers also advertise text/uri-list for plain links; only treat this
        # as a file drop when the URIs are actually local paths.
        if not any(u.startswith("file://") for u in uris):
            return None
        body = "\n".join(uris)
        return self.store.add("uris", text=body, meta={"count": len(uris)}, source_app=source)

    def _capture_image(self, source):
        pixbuf = self.clipboard.wait_for_image()
        if pixbuf is None:
            return None
        ok, data = pixbuf.save_to_bufferv("png", [], [])
        if not ok:
            return None
        if len(data) > self.config["max_image_mb"] * 1024 * 1024:
            return None
        meta = {
            "width": pixbuf.get_width(),
            "height": pixbuf.get_height(),
            "bytes": len(data),
        }
        return self.store.add("image", blob=bytes(data), meta=meta, source_app=source)

    def _capture_text(self, source):
        text = self.clipboard.wait_for_text()
        if not text or not text.strip():
            return None
        if len(text.encode()) > self.config["max_text_kb"] * 1024:
            return None
        if self._text_excluded(text):
            return None
        return self.store.add(transforms.classify(text), text=text, source_app=source)
