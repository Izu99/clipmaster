"""Application object: single instance, tray icon, CLI verbs.

Runs as a background daemon holding the GTK main loop. The Super+V shortcut
re-invokes the binary with --toggle, which GApplication routes to the already
running instance over D-Bus rather than starting a second copy.
"""

import shlex
import shutil
import signal
import sys
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("AyatanaAppIndicator3", "0.1")

from gi.repository import AyatanaAppIndicator3 as AppIndicator  # noqa: E402
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk  # noqa: E402

from . import __version__, hotkey, transforms, ui  # noqa: E402
from .config import APP_ID, APP_NAME, Config  # noqa: E402
from .monitor import ClipboardMonitor  # noqa: E402
from .store import Store  # noqa: E402

AUTOSTART_FILE = Path.home() / ".config" / "autostart" / "clipmaster.desktop"

ICON_NAME = "clipmaster"              # colour tile: menu, alt-tab
# Mint's xapp-sn-watcher resolves tray icons out of hicolor/<size>/apps only —
# a name under hicolor/symbolic/ silently fails to render, so ship real PNGs.
TRAY_ICON = "clipmaster-tray"
TRAY_ICON_PAUSED = "clipmaster-tray-paused"

CLI_OPTIONS = [
    ("toggle", "t", "Show or hide the clipboard panel"),
    ("show", "s", "Show the clipboard panel"),
    ("pause", "p", "Toggle capture on/off"),
    ("clear", "c", "Clear unpinned history"),
    ("stop", "q", "Quit the running instance"),
]


def launcher_command():
    """A command line that starts us, usable from .desktop files and gsettings."""
    exe = shutil.which("clipmaster")
    if exe:
        return exe
    root = Path(__file__).resolve().parent.parent
    return (f"env PYTHONPATH={shlex.quote(str(root))} "
            f"{shlex.quote(sys.executable)} -m clipmaster")


def autostart_enabled():
    return AUTOSTART_FILE.exists()


def set_autostart(enabled):
    if not enabled:
        AUTOSTART_FILE.unlink(missing_ok=True)
        return
    AUTOSTART_FILE.parent.mkdir(parents=True, exist_ok=True)
    AUTOSTART_FILE.write_text(
        "[Desktop Entry]\n"
        "Type=Application\n"
        f"Name={APP_NAME}\n"
        "Comment=Clipboard history\n"
        f"Exec={launcher_command()}\n"
        f"Icon={ICON_NAME}\n"
        "Terminal=false\n"
        "X-GNOME-Autostart-enabled=true\n"
    )


class ClipMaster(Gtk.Application):
    def __init__(self):
        super().__init__(
            application_id=APP_ID,
            flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE,
        )
        for name, short, desc in CLI_OPTIONS:
            self.add_main_option(
                name, ord(short), GLib.OptionFlags.NONE,
                GLib.OptionArg.NONE, desc, None,
            )
        self.config = None
        self.store = None
        self.monitor = None
        self.popup = None
        self.indicator = None

    # ---------- lifecycle ----------

    def do_startup(self):
        Gtk.Application.do_startup(self)
        self.config = Config()
        self.store = Store()

        ui.install_css()
        self.popup = ui.Popup(self)
        self.monitor = ClipboardMonitor(
            self.config, self.store, on_change=self._on_history_changed
        )
        self._build_indicator()

        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, self._on_sigint)
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, self._on_sigint)

        self._bootstrap_desktop_integration()
        self.hold()  # keep running with no visible window

    def do_activate(self):
        pass  # we're a background service; the panel opens on demand

    def _bootstrap_desktop_integration(self):
        """First launch after a package install: claim the shortcut + autostart.

        A .deb installs system-wide as root, so per-user setup has to happen
        here rather than in a maintainer script. Runs once; if you later unbind
        the shortcut by hand we won't put it back.
        """
        if self.config["bootstrapped"]:
            return
        try:
            if hotkey.current_accel() is None:
                hotkey.install(f"{launcher_command()} --toggle")
            set_autostart(True)
        except Exception as exc:
            print(f"[clipmaster] desktop integration skipped: {exc}")
        self.config["bootstrapped"] = True
        self.config.save()

    def do_command_line(self, command_line):
        opts = command_line.get_options_dict().end().unpack()

        if "stop" in opts:
            self.quit()
            return 0
        if "clear" in opts:
            self.store.clear(keep_pinned=True)
            self._on_history_changed()
            return 0
        if "pause" in opts:
            self._set_paused(not self.config["paused"])
            return 0
        if "toggle" in opts:
            self.toggle_popup()
        elif "show" in opts:
            self.show_popup()

        self.activate()
        return 0

    def _on_sigint(self):
        self.quit()
        return GLib.SOURCE_REMOVE

    def do_shutdown(self):
        if self.store:
            self.store.close()
        Gtk.Application.do_shutdown(self)

    # ---------- panel ----------

    def show_popup(self):
        self.popup.show_popup()

    def toggle_popup(self):
        if self.popup.get_visible():
            self.popup.hide_popup()
        else:
            self.popup.show_popup()

    def _on_history_changed(self):
        if self.popup and self.popup.get_visible():
            self.popup.refresh()

    # ---------- clipboard writes ----------

    def apply_to_clipboard(self, item, transform_id=None):
        """Put a history entry back on the clipboard, optionally transformed."""
        clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        self.monitor.suppress_next()

        if item["kind"] == "image" and item["blob"]:
            loader = GdkPixbuf.PixbufLoader.new_with_type("png")
            loader.write(item["blob"])
            loader.close()
            clipboard.set_image(loader.get_pixbuf())
        else:
            text = item["text"] or ""
            if item["kind"] == "uris":
                # hand back real filesystem paths — that's what editors and
                # terminals expect when you paste a file selection
                text = "\n".join(
                    GLib.filename_from_uri(u)[0] if u.startswith("file://") else u
                    for u in text.splitlines()
                )
            elif transform_id:
                text = transforms.apply(transform_id, text)
            clipboard.set_text(text, -1)

        clipboard.store()  # survive our own exit via the session clipboard manager

    # ---------- tray ----------

    def _build_indicator(self):
        self.indicator = AppIndicator.Indicator.new(
            APP_ID, TRAY_ICON, AppIndicator.IndicatorCategory.APPLICATION_STATUS
        )
        self.indicator.set_status(AppIndicator.IndicatorStatus.ACTIVE)
        self.indicator.set_title(APP_NAME)

        menu = Gtk.Menu()

        accel = hotkey.current_accel() or "not set"
        open_item = Gtk.MenuItem(label=f"Open clipboard   {accel}")
        open_item.connect("activate", lambda *_: self.show_popup())
        menu.append(open_item)

        menu.append(Gtk.SeparatorMenuItem())

        self.pause_item = Gtk.CheckMenuItem(label="Pause capture")
        self.pause_item.set_active(bool(self.config["paused"]))
        self.pause_item.connect(
            "toggled", lambda w: self._set_paused(w.get_active(), from_menu=True)
        )
        menu.append(self.pause_item)

        auto_item = Gtk.CheckMenuItem(label="Start automatically at login")
        auto_item.set_active(autostart_enabled())
        auto_item.connect("toggled", lambda w: set_autostart(w.get_active()))
        menu.append(auto_item)

        clear_item = Gtk.MenuItem(label="Clear history (keeps pinned)")
        clear_item.connect("activate", lambda *_: self._clear())
        menu.append(clear_item)

        menu.append(Gtk.SeparatorMenuItem())

        quit_item = Gtk.MenuItem(label="Quit")
        quit_item.connect("activate", lambda *_: self.quit())
        menu.append(quit_item)

        menu.show_all()
        self.indicator.set_menu(menu)
        self.indicator.set_secondary_activate_target(open_item)

    def _clear(self):
        self.store.clear(keep_pinned=True)
        self._on_history_changed()

    def _set_paused(self, paused, from_menu=False):
        self.monitor.set_paused(paused)
        self.indicator.set_icon_full(TRAY_ICON_PAUSED if paused else TRAY_ICON, APP_NAME)
        if not from_menu and self.pause_item.get_active() != paused:
            self.pause_item.set_active(paused)


def main(argv):
    # These work without a running daemon, so handle them before GApplication.
    if "--version" in argv:
        print(f"{APP_NAME} {__version__}")
        return 0
    if "--install-hotkey" in argv:
        cmd = f"{launcher_command()} --toggle"
        accel = hotkey.DEFAULT_ACCEL
        for i, a in enumerate(argv):
            if a == "--accel" and i + 1 < len(argv):
                accel = argv[i + 1]
        slot = hotkey.install(cmd, accel)
        print(f"Bound {accel} → {cmd}  (slot {slot})")
        return 0

    argv = [a for a in argv if a not in ("--install-hotkey",)]
    return ClipMaster().run(argv)
