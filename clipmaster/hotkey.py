"""Registers the global shortcut through Cinnamon's keybinding schema.

Cinnamon stores custom shortcuts as a list of slot names ("custom0", "custom1", …)
in org.cinnamon.desktop.keybindings/custom-list, each backed by a relocatable
schema at .../custom-keybindings/<slot>/.
"""

from gi.repository import Gio

SCHEMA_LIST = "org.cinnamon.desktop.keybindings"
SCHEMA_ITEM = "org.cinnamon.desktop.keybindings.custom-keybinding"
PATH_TMPL = "/org/cinnamon/desktop/keybindings/custom-keybindings/{}/"

BINDING_NAME = "ClipMaster"
DEFAULT_ACCEL = "<Super>v"


def _item(slot):
    return Gio.Settings.new_with_path(SCHEMA_ITEM, PATH_TMPL.format(slot))


def _find_slot(slots, needle="clipmaster"):
    """Existing slot pointing at us, so re-installing doesn't pile up duplicates."""
    for slot in slots:
        if slot == "__dummy__":
            continue
        try:
            if needle in _item(slot).get_string("command").lower():
                return slot
        except Exception:
            continue
    return None


def _next_free(slots):
    taken = set(slots)
    i = 0
    while f"custom{i}" in taken:
        i += 1
    return f"custom{i}"


def install(command, accel=DEFAULT_ACCEL):
    """Bind `accel` to `command`. Returns the slot name used."""
    settings = Gio.Settings.new(SCHEMA_LIST)
    slots = list(settings.get_strv("custom-list"))

    slot = _find_slot(slots)
    if slot is None:
        slot = _next_free(slots)
        slots.append(slot)

    item = _item(slot)
    item.set_string("name", BINDING_NAME)
    item.set_string("command", command)
    item.set_strv("binding", [accel])

    settings.set_strv("custom-list", slots)
    Gio.Settings.sync()
    return slot


def uninstall():
    settings = Gio.Settings.new(SCHEMA_LIST)
    slots = list(settings.get_strv("custom-list"))
    slot = _find_slot(slots)
    if slot is None:
        return False
    item = _item(slot)
    for key in ("name", "command", "binding"):
        item.reset(key)
    settings.set_strv("custom-list", [s for s in slots if s != slot])
    Gio.Settings.sync()
    return True


def current_accel():
    settings = Gio.Settings.new(SCHEMA_LIST)
    slot = _find_slot(list(settings.get_strv("custom-list")))
    if slot is None:
        return None
    binding = _item(slot).get_strv("binding")
    return binding[0] if binding else None
