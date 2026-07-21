#!/usr/bin/env bash
# ClipMaster installer for Linux Mint / Cinnamon.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
BIN_DIR="$HOME/.local/bin"
BIN="$BIN_DIR/clipmaster"
ACCEL="${1:-<Super>v}"

say() { printf '\033[1;36m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m!!\033[0m %s\n' "$*"; }

# ---- dependencies -----------------------------------------------------------
say "Checking dependencies"
MISSING=()
python3 -c "import gi; gi.require_version('Gtk','3.0')" 2>/dev/null || MISSING+=(python3-gi gir1.2-gtk-3.0)
python3 -c "import gi; gi.require_version('AyatanaAppIndicator3','0.1')" 2>/dev/null \
    || MISSING+=(gir1.2-ayatanaappindicator3-0.1)
command -v xdotool >/dev/null || MISSING+=(xdotool)
command -v xprop   >/dev/null || MISSING+=(x11-utils)

if [ ${#MISSING[@]} -gt 0 ]; then
    warn "Missing packages: ${MISSING[*]}"
    say "Installing (sudo required)…"
    sudo apt-get install -y "${MISSING[@]}"
else
    say "All dependencies present"
fi

# ---- link the launcher ------------------------------------------------------
say "Linking launcher → $BIN"
mkdir -p "$BIN_DIR"
chmod +x "$HERE/clipmaster-bin"
ln -sf "$HERE/clipmaster-bin" "$BIN"

case ":$PATH:" in
    *":$BIN_DIR:"*) ;;
    *) warn "$BIN_DIR is not on your PATH — add it to ~/.bashrc:"
       printf '    export PATH="$HOME/.local/bin:$PATH"\n' ;;
esac

# ---- shortcut + autostart ---------------------------------------------------
say "Registering $ACCEL"
"$BIN" --install-hotkey --accel "$ACCEL"

say "Enabling autostart"
mkdir -p "$HOME/.config/autostart"
cat > "$HOME/.config/autostart/clipmaster.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=ClipMaster
Comment=Clipboard history
Exec=$BIN
Icon=edit-paste
Terminal=false
X-GNOME-Autostart-enabled=true
EOF

# ---- start ------------------------------------------------------------------
if pgrep -f "python3 -m clipmaster" >/dev/null 2>&1; then
    say "Restarting running instance"
    "$BIN" --stop 2>/dev/null || true
    sleep 1
fi

say "Starting ClipMaster"
nohup "$BIN" >/dev/null 2>&1 &
sleep 2

if pgrep -f "python3 -m clipmaster" >/dev/null 2>&1; then
    say "Running. Press $ACCEL to open the panel."
else
    warn "Did not start — run '$BIN' in a terminal to see the error."
    exit 1
fi
