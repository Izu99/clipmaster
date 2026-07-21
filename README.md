# ClipMaster

A clipboard history manager for **Linux Mint / Cinnamon** — Windows' `Win+V`
panel, rebuilt natively, plus the things Windows never got around to adding.

Python 3 + GTK3 + PyGObject. No Electron, no daemon zoo, no cloud.

---

## Install

```bash
cd ~/Desktop/clipmaster
./install.sh
```

The installer checks dependencies, links `~/.local/bin/clipmaster`, binds
**Super+V**, enables autostart, and launches the daemon.

Use a different shortcut with `./install.sh '<Super><Shift>v'`.

---

## Feature parity with Windows Clipboard History

| Windows | ClipMaster |
|---|---|
| `Win+V` history panel | `Super+V` panel |
| 25-item cap | configurable, default **200** |
| Pin items across reboots | ✅ |
| Text + image entries | ✅ text, images, **links, colors, file paths** |
| Paste as plain text | ✅ plus 11 other transforms |
| Per-item delete / clear all | ✅ |
| Excluded-content formats for password managers | ✅ target sniffing **+ app denylist + regex rules** |
| 4 MB item limit | 8 MB images / 512 KB text, both configurable |
| Cloud sync across devices | ❌ deliberately — everything stays local |

## What it adds over Windows

- **Live preview pane** on the left — hover or select any entry to see its full
  text (scrollable) or the image at size, instead of a truncated row
- **Pagination** at 15 entries per page, with unlimited pages
- **Instant search** across the whole history (Windows has none)
- **Type filters** — All / Text / Links / Images / Files
- **Source app tracking** — see which app each entry came from
- **12 paste transforms** — plain text, trim, one-line, UPPER, lower, Title,
  slugify, pretty-print JSON, Base64 encode/decode, URL encode/decode
- **Quick-paste `1`–`9`** — open the panel and hit a number
- **Frequency sorting** — surface what you actually reuse
- **Duplicate collapsing** — re-copying bumps the existing entry instead of
  filling the list with repeats
- **Regex exclusion rules** — never store anything matching your patterns
- **Pause capture** from the tray while doing sensitive work
- **Colour swatches** rendered inline for hex/rgb/hsl values

---

## Keyboard

| Key | Action |
|---|---|
| `Super+V` | open / close the panel |
| type | search |
| `↑` `↓` | move (wraps onto the next/previous page) |
| `PgUp` `PgDn` | previous / next page |
| `Enter` | paste |
| `Ctrl+Enter` | paste as… (transform menu) |
| `1`–`9` | quick-paste that row |
| `Ctrl+P` | pin / unpin |
| `Del` | delete entry |
| `Esc` | close |

## CLI

```bash
clipmaster                 # start the daemon
clipmaster --toggle        # open/close the panel
clipmaster --pause         # pause/resume capture
clipmaster --clear         # clear history (keeps pinned)
clipmaster --stop          # quit
clipmaster --install-hotkey --accel '<Super>v'
```

---

## Configuration

`~/.config/clipmaster/config.json` — created on first run.

```jsonc
{
  "max_items": 0,              // 0 = unlimited; prune with Clear all / Del
  "page_size": 15,             // entries per page
  "preview_width": 320,        // left preview pane
  "max_image_mb": 8,
  "max_text_kb": 512,
  "paste_on_select": true,     // auto Ctrl+V after choosing
  "sort_mode": "recent",       // or "frequent"
  "position": "pointer",       // or "center"
  "excluded_apps": ["keepassxc", "bitwarden", "1password"],
  "excluded_patterns": ["^sk-[A-Za-z0-9]{20,}$"]   // regex; never stored
}
```

History lives at `~/.local/share/clipmaster/history.db` (SQLite).

---

## Privacy

Nothing leaves the machine. Content is skipped entirely when:

1. the source window's `WM_CLASS` matches `excluded_apps`,
2. the owner advertises a password-manager hint target, or
3. the text matches any `excluded_patterns` regex.

For sensitive work, **Pause capture** from the tray menu.

---

## Notes / limits

- **X11 only.** Cinnamon's Wayland session is still experimental; the monitor
  would need `wlr-data-control` and `ydotool` to work there.
- Pasting a file selection hands back **plain filesystem paths**, not a
  `text/uri-list` — so it lands correctly in editors and terminals, but won't
  perform a file copy in Nemo.
- Auto-paste needs `xdotool`. Without it, entries still go to the clipboard;
  you just press `Ctrl+V` yourself.

## Uninstall

```bash
clipmaster --stop
rm ~/.local/bin/clipmaster ~/.config/autostart/clipmaster.desktop
rm -rf ~/.config/clipmaster ~/.local/share/clipmaster
```
Then remove the Super+V entry in *Keyboard → Shortcuts → Custom Shortcuts*.
