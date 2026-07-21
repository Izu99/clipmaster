"""The Super+V panel: preview pane on the left, paged history on the right."""

import json
import time

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango  # noqa: E402

from . import paste, transforms  # noqa: E402

FILTERS = [
    ("all", "All"),
    ("text", "Text"),
    ("link", "Links"),
    ("image", "Images"),
    ("uris", "Files"),
]

KIND_ICONS = {
    "text": "text-x-generic-symbolic",
    "link": "web-browser-symbolic",
    "color": "preferences-color-symbolic",
    "image": "image-x-generic-symbolic",
    "uris": "folder-symbolic",
}

KIND_LABELS = {
    "text": "Text",
    "link": "Link",
    "color": "Colour",
    "image": "Image",
    "uris": "Files",
}

CSS = b"""
window.clipmaster { background: transparent; }

.cv-shell {
    background: @theme_bg_color;
    border: 1px solid alpha(@theme_fg_color, 0.16);
    border-radius: 12px;
}
.cv-header { padding: 10px 12px 6px 12px; }
.cv-title { font-weight: 700; font-size: 1.05em; }
.cv-search entry, .cv-search { border-radius: 8px; }

.cv-chip {
    padding: 2px 12px;
    border-radius: 999px;
    font-size: 0.85em;
    background: alpha(@theme_fg_color, 0.07);
    border: none;
}
.cv-chip:checked {
    background: @theme_selected_bg_color;
    color: @theme_selected_fg_color;
}

list.cv-list { background: transparent; }
row.cv-row {
    padding: 8px 10px;
    border-radius: 8px;
    margin: 2px 6px;
}
row.cv-row:selected { background: alpha(@theme_selected_bg_color, 0.9); }

.cv-index {
    font-size: 0.75em;
    font-family: monospace;
    color: alpha(@theme_fg_color, 0.45);
    min-width: 16px;
}
.cv-preview { font-size: 0.95em; }
.cv-meta { font-size: 0.78em; color: alpha(@theme_fg_color, 0.55); }
.cv-pinned { color: @theme_selected_bg_color; }

.cv-actions button {
    padding: 2px;
    min-width: 26px;
    min-height: 26px;
    border-radius: 6px;
    background: none;
    border: none;
}
.cv-actions button:hover { background: alpha(@theme_fg_color, 0.12); }

/* ---- left preview pane ---- */
.cv-pv { padding: 10px 12px 12px 12px; }
.cv-pv-title { font-weight: 600; font-size: 0.95em; }
.cv-pv-meta  { font-size: 0.76em; color: alpha(@theme_fg_color, 0.55); }
.cv-pv-body, .cv-pv-body text {
    background: alpha(@theme_fg_color, 0.04);
    border-radius: 8px;
}
.cv-pv-body text {
    font-family: monospace;
    font-size: 0.82em;
    padding: 8px;
}
.cv-pane-sep { background: alpha(@theme_fg_color, 0.10); }

/* ---- footer + pager ---- */
.cv-footer {
    padding: 5px 10px;
    font-size: 0.78em;
    color: alpha(@theme_fg_color, 0.5);
    border-top: 1px solid alpha(@theme_fg_color, 0.1);
}
.cv-pager button {
    min-width: 24px;
    min-height: 22px;
    padding: 0 6px;
    border-radius: 6px;
    background: alpha(@theme_fg_color, 0.07);
    border: none;
}
.cv-pager button:disabled { opacity: 0.35; }
.cv-page-label { font-size: 0.78em; font-family: monospace; }

.cv-empty { color: alpha(@theme_fg_color, 0.5); }
.cv-thumb { border-radius: 6px; }
"""


def relative_time(ts):
    delta = max(0, time.time() - ts)
    if delta < 60:
        return "just now"
    if delta < 3600:
        return f"{int(delta // 60)}m ago"
    if delta < 86400:
        return f"{int(delta // 3600)}h ago"
    if delta < 604800:
        return f"{int(delta // 86400)}d ago"
    return time.strftime("%d %b", time.localtime(ts))


def human_bytes(n):
    return f"{n / 1024:.0f} KB" if n < 1024 * 1024 else f"{n / 1048576:.1f} MB"


def install_css():
    provider = Gtk.CssProvider()
    provider.load_from_data(CSS)
    Gtk.StyleContext.add_provider_for_screen(
        Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
    )


def _load_pixbuf(blob):
    loader = GdkPixbuf.PixbufLoader.new_with_type("png")
    loader.write(blob)
    loader.close()
    return loader.get_pixbuf()


def thumb_pixbuf(blob, max_h=54):
    pb = _load_pixbuf(blob)
    if pb.get_height() <= max_h:
        return pb
    scale = max_h / pb.get_height()
    return pb.scale_simple(
        max(1, int(pb.get_width() * scale)), max_h, GdkPixbuf.InterpType.BILINEAR
    )


def fit_pixbuf(blob, max_w, max_h):
    """Scale down to fit the preview pane; never scale a small image up."""
    pb = _load_pixbuf(blob)
    w, h = pb.get_width(), pb.get_height()
    scale = min(max_w / w, max_h / h, 1.0)
    if scale >= 1.0:
        return pb
    return pb.scale_simple(
        max(1, int(w * scale)), max(1, int(h * scale)), GdkPixbuf.InterpType.BILINEAR
    )


class PreviewPane(Gtk.Box):
    """Shows the full content of whichever row is hovered or selected."""

    def __init__(self, config):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        self.config = config
        self.set_size_request(config["preview_width"], -1)
        self.get_style_context().add_class("cv-pv")

        self.title = Gtk.Label(xalign=0)
        self.title.get_style_context().add_class("cv-pv-title")
        self.title.set_ellipsize(Pango.EllipsizeMode.END)
        self.pack_start(self.title, False, False, 0)

        self.meta = Gtk.Label(xalign=0)
        self.meta.get_style_context().add_class("cv-pv-meta")
        self.meta.set_line_wrap(True)
        self.meta.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self.pack_start(self.meta, False, False, 0)

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(80)

        empty = Gtk.Label(label="Hover or select an entry\nto preview it here")
        empty.set_justify(Gtk.Justification.CENTER)
        empty.get_style_context().add_class("cv-empty")
        self.stack.add_named(empty, "empty")

        self.textview = Gtk.TextView()
        self.textview.set_editable(False)
        self.textview.set_cursor_visible(False)
        self.textview.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        text_scroll = Gtk.ScrolledWindow()
        text_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        text_scroll.get_style_context().add_class("cv-pv-body")
        text_scroll.add(self.textview)
        self.stack.add_named(text_scroll, "text")

        self.image = Gtk.Image()
        image_scroll = Gtk.ScrolledWindow()
        image_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        image_scroll.add(self.image)
        self.stack.add_named(image_scroll, "image")

        self.pack_start(self.stack, True, True, 0)
        self.display(None)

    def display(self, item):
        """`display` rather than `show` — Gtk.Widget.show is already taken."""
        if item is None:
            self.title.set_text("")
            self.meta.set_text("")
            self.stack.set_visible_child_name("empty")
            return

        kind = item["kind"]
        self.title.set_text(KIND_LABELS.get(kind, "Text"))
        self.meta.set_text(self._meta(item))

        if kind == "image" and item["blob"]:
            try:
                pb = fit_pixbuf(item["blob"], self.config["preview_width"] - 30, 360)
                self.image.set_from_pixbuf(pb)
                self.stack.set_visible_child_name("image")
                return
            except Exception:
                pass  # fall through to the text representation

        body = item["text"] or ""
        if kind == "uris":
            body = "\n".join(
                GLib.filename_from_uri(u)[0] if u.startswith("file://") else u
                for u in body.splitlines()
            )
        self.textview.get_buffer().set_text(body)
        self.stack.set_visible_child_name("text")

    @staticmethod
    def _meta(item):
        bits = [relative_time(item["used_at"])]
        if item["source_app"]:
            bits.append(item["source_app"])

        if item["kind"] == "image":
            meta = json.loads(item["meta"]) if item["meta"] else {}
            bits.append(f"{meta.get('width', '?')}×{meta.get('height', '?')}")
            bits.append(human_bytes(meta.get("bytes", 0)))
        elif item["kind"] == "uris":
            n = len((item["text"] or "").splitlines())
            bits.append(f"{n} file{'s' if n != 1 else ''}")
        else:
            text = item["text"] or ""
            bits.append(f"{len(text)} chars")
            bits.append(f"{len(text.splitlines())} lines")

        if item["use_count"] > 1:
            bits.append(f"used {item['use_count']}×")
        if item["pinned"]:
            bits.append("pinned")
        return "  ·  ".join(bits)


class ClipRow(Gtk.ListBoxRow):
    """One history entry."""

    def __init__(self, item, index, config, popup):
        super().__init__()
        self.item = item
        self.popup = popup
        self.get_style_context().add_class("cv-row")

        # visible_window=False keeps row styling intact while still giving us
        # pointer events for the hover preview
        hover = Gtk.EventBox()
        hover.set_visible_window(False)
        hover.add_events(Gdk.EventMask.ENTER_NOTIFY_MASK)
        hover.connect("enter-notify-event", self._on_enter)
        self.add(hover)

        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        hover.add(box)

        badge = Gtk.Label(label=str(index) if index <= 9 else "")
        badge.get_style_context().add_class("cv-index")
        badge.set_valign(Gtk.Align.CENTER)
        box.pack_start(badge, False, False, 0)

        box.pack_start(self._build_visual(item), False, False, 0)

        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        text_box.set_valign(Gtk.Align.CENTER)

        preview = Gtk.Label(label=self._preview_text(item), xalign=0)
        preview.set_ellipsize(Pango.EllipsizeMode.END)
        preview.set_lines(2)
        preview.set_line_wrap(True)
        preview.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        preview.get_style_context().add_class("cv-preview")
        text_box.pack_start(preview, False, False, 0)

        meta = Gtk.Label(label=self._meta_text(item, config), xalign=0)
        meta.set_ellipsize(Pango.EllipsizeMode.END)
        meta.get_style_context().add_class("cv-meta")
        text_box.pack_start(meta, False, False, 0)

        box.pack_start(text_box, True, True, 0)
        box.pack_start(self._build_actions(item), False, False, 0)

    def _on_enter(self, *_):
        self.popup.preview.display(self.item)
        return False

    # -- pieces --

    def _build_visual(self, item):
        if item["kind"] == "image" and item["blob"]:
            try:
                img = Gtk.Image.new_from_pixbuf(thumb_pixbuf(item["blob"]))
                img.get_style_context().add_class("cv-thumb")
                return img
            except Exception:
                pass
        if item["kind"] == "color" and item["text"]:
            swatch = Gtk.DrawingArea()
            swatch.set_size_request(22, 22)
            swatch.set_valign(Gtk.Align.CENTER)
            rgba = Gdk.RGBA()
            if rgba.parse(item["text"].strip()):
                swatch.connect("draw", self._draw_swatch, rgba)
                return swatch
        icon = Gtk.Image.new_from_icon_name(
            KIND_ICONS.get(item["kind"], "text-x-generic-symbolic"),
            Gtk.IconSize.LARGE_TOOLBAR,
        )
        icon.set_valign(Gtk.Align.CENTER)
        return icon

    @staticmethod
    def _draw_swatch(widget, cr, rgba):
        w, h = widget.get_allocated_width(), widget.get_allocated_height()
        cr.set_source_rgba(rgba.red, rgba.green, rgba.blue, rgba.alpha)
        cr.rectangle(0, 0, w, h)
        cr.fill()
        return False

    def _build_actions(self, item):
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        box.get_style_context().add_class("cv-actions")
        box.set_valign(Gtk.Align.CENTER)

        pin = Gtk.Button()
        pin.set_relief(Gtk.ReliefStyle.NONE)
        pin.add(Gtk.Image.new_from_icon_name(
            "starred-symbolic" if item["pinned"] else "non-starred-symbolic",
            Gtk.IconSize.MENU))
        pin.set_tooltip_text("Unpin" if item["pinned"] else "Pin (Ctrl+P)")
        if item["pinned"]:
            pin.get_style_context().add_class("cv-pinned")
        pin.connect("clicked", lambda *_: self.popup.toggle_pin(item["id"]))
        box.pack_start(pin, False, False, 0)

        more = Gtk.Button()
        more.set_relief(Gtk.ReliefStyle.NONE)
        more.add(Gtk.Image.new_from_icon_name("view-more-symbolic", Gtk.IconSize.MENU))
        more.set_tooltip_text("Paste as… (Ctrl+Enter)")
        more.connect("clicked", lambda btn: self.popup.show_transform_menu(item, btn))
        box.pack_start(more, False, False, 0)

        delete = Gtk.Button()
        delete.set_relief(Gtk.ReliefStyle.NONE)
        delete.add(Gtk.Image.new_from_icon_name("window-close-symbolic", Gtk.IconSize.MENU))
        delete.set_tooltip_text("Delete (Del)")
        delete.connect("clicked", lambda *_: self.popup.delete_item(item["id"]))
        box.pack_start(delete, False, False, 0)

        return box

    @staticmethod
    def _preview_text(item):
        if item["kind"] == "image":
            meta = json.loads(item["meta"]) if item["meta"] else {}
            return f"Image  {meta.get('width', '?')}×{meta.get('height', '?')}"
        if item["kind"] == "uris":
            uris = (item["text"] or "").splitlines()
            head = uris[0].rsplit("/", 1)[-1] if uris else ""
            extra = f"  +{len(uris) - 1} more" if len(uris) > 1 else ""
            return f"{GLib.uri_unescape_string(head, None) or head}{extra}"
        return " ".join((item["text"] or "").split())

    @staticmethod
    def _meta_text(item, config):
        bits = [relative_time(item["used_at"])]
        if config["show_source_app"] and item["source_app"]:
            bits.append(item["source_app"])
        if item["kind"] == "image":
            meta = json.loads(item["meta"]) if item["meta"] else {}
            bits.append(human_bytes(meta.get("bytes", 0)))
        elif item["kind"] != "uris":
            bits.append(f"{len(item['text'] or '')} chars")
        if item["use_count"] > 1:
            bits.append(f"used {item['use_count']}×")
        return "  ·  ".join(bits)


class Popup(Gtk.Window):
    def __init__(self, app):
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.app = app
        self.config = app.config
        self.store = app.store
        self.target_window = None
        self.filter_kind = "all"
        self.page = 0
        self._rows = []

        self.get_style_context().add_class("clipmaster")
        self.set_decorated(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_keep_above(True)
        self.set_type_hint(Gdk.WindowTypeHint.DIALOG)
        self.set_default_size(self.config["popup_width"], self.config["popup_height"])

        visual = self.get_screen().get_rgba_visual()
        if visual:
            self.set_visual(visual)
            self.set_app_paintable(True)

        self._build()
        self.connect("key-press-event", self._on_key)
        self.connect("focus-out-event", lambda *_: self.hide_popup())
        self.connect("delete-event", lambda *_: self.hide_popup() or True)

    # ---------- construction ----------

    def _build(self):
        shell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        shell.get_style_context().add_class("cv-shell")
        self.add(shell)

        shell.pack_start(self._build_header(), False, False, 0)

        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)

        self.preview = PreviewPane(self.config)
        body.pack_start(self.preview, False, False, 0)

        sep = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
        sep.get_style_context().add_class("cv-pane-sep")
        body.pack_start(sep, False, False, 0)

        self.scroller = Gtk.ScrolledWindow()
        self.scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.scroller.add_events(Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.scroller.connect("leave-notify-event", self._on_list_leave)

        self.listbox = Gtk.ListBox()
        self.listbox.get_style_context().add_class("cv-list")
        self.listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.listbox.set_activate_on_single_click(True)
        self.listbox.connect("row-activated", lambda _lb, row: self.activate(row.item))
        self.listbox.connect("row-selected", self._on_row_selected)
        self.scroller.add(self.listbox)
        body.pack_start(self.scroller, True, True, 0)

        shell.pack_start(body, True, True, 0)
        shell.pack_start(self._build_footer(), False, False, 0)

    def _build_header(self):
        header = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        header.get_style_context().add_class("cv-header")

        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        title = Gtk.Label(label="Clipboard", xalign=0)
        title.get_style_context().add_class("cv-title")
        top.pack_start(title, True, True, 0)

        clear = Gtk.Button(label="Clear all")
        clear.set_relief(Gtk.ReliefStyle.NONE)
        clear.set_tooltip_text("Delete everything except pinned items")
        clear.connect("clicked", lambda *_: self.clear_all())
        top.pack_start(clear, False, False, 0)
        header.pack_start(top, False, False, 0)

        self.search = Gtk.SearchEntry()
        self.search.set_placeholder_text("Search clipboard…")
        self.search.get_style_context().add_class("cv-search")
        self.search.connect("search-changed", lambda *_: self.refresh(reset_page=True))
        self.search.connect("activate", lambda *_: self._activate_selected())
        header.pack_start(self.search, False, False, 0)

        chips = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._chips = {}
        for kind, label in FILTERS:
            btn = Gtk.ToggleButton(label=label)
            btn.get_style_context().add_class("cv-chip")
            btn.set_active(kind == "all")
            btn.connect("toggled", self._on_chip, kind)
            chips.pack_start(btn, False, False, 0)
            self._chips[kind] = btn
        header.pack_start(chips, False, False, 0)
        return header

    def _build_footer(self):
        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        footer.get_style_context().add_class("cv-footer")

        hints = Gtk.Label(xalign=0)
        hints.set_markup(
            "<b>↵</b> paste  ·  <b>Ctrl+↵</b> paste as…  ·  "
            "<b>Ctrl+P</b> pin  ·  <b>Del</b> remove"
        )
        hints.set_ellipsize(Pango.EllipsizeMode.END)
        footer.pack_start(hints, True, True, 0)

        self.count_label = Gtk.Label(xalign=1)
        self.count_label.get_style_context().add_class("cv-page-label")
        footer.pack_start(self.count_label, False, False, 0)

        pager = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        pager.get_style_context().add_class("cv-pager")

        self.prev_btn = Gtk.Button(label="‹")
        self.prev_btn.set_tooltip_text("Previous page (Page Up)")
        self.prev_btn.connect("clicked", lambda *_: self.go_page(-1))
        pager.pack_start(self.prev_btn, False, False, 0)

        self.page_label = Gtk.Label()
        self.page_label.get_style_context().add_class("cv-page-label")
        pager.pack_start(self.page_label, False, False, 0)

        self.next_btn = Gtk.Button(label="›")
        self.next_btn.set_tooltip_text("Next page (Page Down)")
        self.next_btn.connect("clicked", lambda *_: self.go_page(1))
        pager.pack_start(self.next_btn, False, False, 0)

        footer.pack_start(pager, False, False, 0)
        return footer

    # ---------- data ----------

    def refresh(self, reset_page=False):
        if reset_page:
            self.page = 0

        query = self.search.get_text().strip() or None
        page_size = max(1, int(self.config["page_size"]))
        total = self.store.count_matching(query, self.filter_kind)
        pages = max(1, -(-total // page_size))          # ceil division
        self.page = max(0, min(self.page, pages - 1))   # clamp after deletions

        items = self.store.list(
            query=query,
            kind=self.filter_kind,
            sort=self.config["sort_mode"],
            limit=page_size,
            offset=self.page * page_size,
        )

        for child in self.listbox.get_children():
            self.listbox.remove(child)
        self._rows = []

        if not items:
            label = ("Nothing here yet — copy something."
                     if not query else f"No matches for “{query}”.")
            empty = Gtk.Label(label=label)
            empty.get_style_context().add_class("cv-empty")
            empty.set_margin_top(28)
            empty.set_margin_bottom(28)
            row = Gtk.ListBoxRow()
            row.set_selectable(False)
            row.add(empty)
            self.listbox.add(row)
        else:
            for i, item in enumerate(items, start=1):
                row = ClipRow(item, i, self.config, self)
                self.listbox.add(row)
                self._rows.append(row)

        self.listbox.show_all()

        self.page_label.set_text(f"{self.page + 1} / {pages}")
        self.prev_btn.set_sensitive(self.page > 0)
        self.next_btn.set_sensitive(self.page < pages - 1)
        self.count_label.set_text(f"{total} item{'' if total == 1 else 's'}")

        if self._rows:
            self.listbox.select_row(self._rows[0])
        else:
            self.preview.display(None)

    def go_page(self, delta):
        target = self.page + delta
        if target < 0:
            return
        self.page = target
        self.refresh()
        self.scroller.get_vadjustment().set_value(0)

    # ---------- preview ----------

    def _on_row_selected(self, _listbox, row):
        self.preview.display(row.item if isinstance(row, ClipRow) else None)

    def _on_list_leave(self, _widget, event):
        # moving onto a child still counts as leaving the scroller; ignore that
        if event.detail == Gdk.NotifyType.INFERIOR:
            return False
        self.preview_selected()
        return False

    def preview_selected(self):
        row = self.listbox.get_selected_row()
        self.preview.display(row.item if isinstance(row, ClipRow) else None)

    # ---------- actions ----------

    def activate(self, item, transform_id=None):
        self.app.apply_to_clipboard(item, transform_id)
        self.store.touch(item["id"])
        target = self.target_window
        self.hide_popup()
        if self.config["paste_on_select"]:
            GLib.timeout_add(
                self.config["paste_delay_ms"], lambda: paste.send_paste(target) and False
            )

    def _activate_selected(self, transform_id=None):
        row = self.listbox.get_selected_row()
        if isinstance(row, ClipRow):
            self.activate(row.item, transform_id)

    def toggle_pin(self, item_id):
        item = self.store.get(item_id)
        if item:
            self.store.set_pinned(item_id, not item["pinned"])
            self.refresh()

    def delete_item(self, item_id):
        self.store.delete(item_id)
        self.refresh()

    def clear_all(self):
        self.store.clear(keep_pinned=True)
        self.refresh(reset_page=True)

    def show_transform_menu(self, item, anchor):
        if item["kind"] not in ("text", "link", "color"):
            return
        menu = Gtk.Menu()
        for tid, label, _fn in transforms.TRANSFORMS:
            entry = Gtk.MenuItem(label=label)
            entry.connect("activate", lambda _m, t=tid: self.activate(item, t))
            menu.append(entry)
        menu.show_all()
        menu.popup_at_widget(anchor, Gdk.Gravity.SOUTH_WEST, Gdk.Gravity.NORTH_WEST, None)

    # ---------- window lifecycle ----------

    def show_popup(self):
        self.target_window = paste.active_window()  # capture before we steal focus
        self.search.set_text("")
        self.refresh(reset_page=True)
        self._place()
        self.show_all()
        self.present_with_time(Gdk.CURRENT_TIME)
        self.search.grab_focus()

    def hide_popup(self):
        self.hide()
        return False

    def _place(self):
        display = Gdk.Display.get_default()
        w, h = self.config["popup_width"], self.config["popup_height"]

        if self.config["position"] == "pointer":
            _screen, px, py = display.get_default_seat().get_pointer().get_position()
            monitor = display.get_monitor_at_point(px, py)
        else:
            monitor = display.get_primary_monitor() or display.get_monitor(0)
            geo = monitor.get_workarea()
            px, py = geo.x + geo.width // 2, geo.y + geo.height // 2

        area = monitor.get_workarea()
        x = min(max(px - w // 2, area.x + 8), area.x + area.width - w - 8)
        y = min(max(py - 20, area.y + 8), area.y + area.height - h - 8)
        self.move(x, y)

    # ---------- keyboard ----------

    def _on_chip(self, button, kind):
        if not button.get_active():
            if self.filter_kind == kind:   # don't allow deselecting the active chip
                button.set_active(True)
            return
        for other, btn in self._chips.items():
            if other != kind and btn.get_active():
                btn.set_active(False)
        self.filter_kind = kind
        self.refresh(reset_page=True)

    def _on_key(self, _widget, event):
        key = event.keyval
        ctrl = bool(event.state & Gdk.ModifierType.CONTROL_MASK)

        if key == Gdk.KEY_Escape:
            self.hide_popup()
            return True

        if key in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            if ctrl:
                row = self.listbox.get_selected_row()
                if isinstance(row, ClipRow):
                    self.show_transform_menu(row.item, row)
            else:
                self._activate_selected()
            return True

        if key in (Gdk.KEY_Page_Down, Gdk.KEY_Page_Up):
            self.go_page(1 if key == Gdk.KEY_Page_Down else -1)
            return True

        if key in (Gdk.KEY_Down, Gdk.KEY_Up):
            self._move_selection(1 if key == Gdk.KEY_Down else -1)
            return True

        if key == Gdk.KEY_Delete:
            row = self.listbox.get_selected_row()
            if isinstance(row, ClipRow):
                self.delete_item(row.item["id"])
            return True

        if ctrl and key in (Gdk.KEY_p, Gdk.KEY_P):
            row = self.listbox.get_selected_row()
            if isinstance(row, ClipRow):
                self.toggle_pin(row.item["id"])
            return True

        # 1-9 quick paste, but only when not typing a search
        if (self.config["quick_number_paste"] and not self.search.get_text()
                and Gdk.KEY_1 <= key <= Gdk.KEY_9):
            idx = key - Gdk.KEY_1
            if idx < len(self._rows):
                self.activate(self._rows[idx].item)
            return True

        return False

    def _move_selection(self, delta):
        """Arrow past either end of the page to step to the next/previous one."""
        if not self._rows:
            return
        current = self.listbox.get_selected_row()
        try:
            pos = self._rows.index(current)
        except ValueError:
            pos = -1 if delta > 0 else 0

        target = pos + delta
        if target < 0 and self.page > 0:
            self.go_page(-1)
            if self._rows:
                self.listbox.select_row(self._rows[-1])
            self.search.grab_focus_without_selecting()
            return
        if target >= len(self._rows) and self.next_btn.get_sensitive():
            self.go_page(1)
            self.search.grab_focus_without_selecting()
            return

        pos = max(0, min(len(self._rows) - 1, target))
        row = self._rows[pos]
        self.listbox.select_row(row)
        row.grab_focus()
        self.search.grab_focus_without_selecting()
