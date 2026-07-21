#!/usr/bin/env bash
# Builds clipmaster_<version>_all.deb
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
VERSION="1.0.0"
REVISION="1"
MAINTAINER="isuru <adzceptsoftware@gmail.com>"
OUTDIR="${1:-$HOME/Desktop}"

PKG="clipmaster_${VERSION}-${REVISION}_all"
ROOT="$HERE/build/$PKG"

say() { printf '\033[1;36m==>\033[0m %s\n' "$*"; }

rm -rf "$HERE/build"
mkdir -p "$ROOT/DEBIAN" \
         "$ROOT/usr/bin" \
         "$ROOT/usr/share/clipmaster" \
         "$ROOT/usr/share/applications" \
         "$ROOT/usr/share/icons/hicolor/scalable/apps" \
         "$ROOT/usr/share/doc/clipmaster"

# ---- python package -------------------------------------------------------
say "Staging application"
cp -r "$HERE/clipmaster" "$ROOT/usr/share/clipmaster/"
find "$ROOT/usr/share/clipmaster" -name '__pycache__' -type d -exec rm -rf {} + 2>/dev/null || true
find "$ROOT/usr/share/clipmaster" -name '*.py' -exec chmod 644 {} +

# ---- launcher -------------------------------------------------------------
cat > "$ROOT/usr/bin/clipmaster" <<'EOF'
#!/bin/sh
exec env PYTHONPATH=/usr/share/clipmaster${PYTHONPATH:+:$PYTHONPATH} \
     python3 -m clipmaster "$@"
EOF
chmod 755 "$ROOT/usr/bin/clipmaster"

# ---- icons ----------------------------------------------------------------
say "Rendering icons"
python3 - "$HERE" "$ROOT" <<'PY'
import sys, os, gi
gi.require_version('GdkPixbuf', '2.0')
from gi.repository import GdkPixbuf
here, root = sys.argv[1], sys.argv[2]
for name in ("clipmaster", "clipmaster-paused"):
    src = f"{here}/data/{name}.svg"
    for s in (16, 22, 24, 32, 48, 64, 128, 256, 512):
        d = f"{root}/usr/share/icons/hicolor/{s}x{s}/apps"
        os.makedirs(d, exist_ok=True)
        GdkPixbuf.Pixbuf.new_from_file_at_size(src, s, s).savev(
            f"{d}/{name}.png", "png", [], [])

# Monochrome tray icons, rendered from the symbolic glyphs into ordinary size
# directories -- xapp-sn-watcher only finds tray icons there, not in symbolic/.
for src_name, out_name in (("clipmaster-symbolic", "clipmaster-tray"),
                           ("clipmaster-paused-symbolic", "clipmaster-tray-paused")):
    src = f"{here}/data/{src_name}.svg"
    for s in (16, 22, 24, 32, 48):
        d = f"{root}/usr/share/icons/hicolor/{s}x{s}/apps"
        os.makedirs(d, exist_ok=True)
        GdkPixbuf.Pixbuf.new_from_file_at_size(src, s, s).savev(
            f"{d}/{out_name}.png", "png", [], [])
PY
cp "$HERE/data/clipmaster.svg" "$HERE/data/clipmaster-paused.svg" \
   "$ROOT/usr/share/icons/hicolor/scalable/apps/"

# symbolic tray glyphs: transparent background, recoloured by the panel theme
mkdir -p "$ROOT/usr/share/icons/hicolor/symbolic/apps"
cp "$HERE/data/clipmaster-symbolic.svg" "$HERE/data/clipmaster-paused-symbolic.svg" \
   "$ROOT/usr/share/icons/hicolor/symbolic/apps/"

# ---- desktop entry --------------------------------------------------------
cat > "$ROOT/usr/share/applications/clipmaster.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=ClipMaster
GenericName=Clipboard Manager
Comment=Searchable clipboard history, recalled with Super+V
Exec=clipmaster
Icon=clipmaster
Terminal=false
Categories=Utility;GTK;
Keywords=clipboard;history;copy;paste;snippet;clip;
StartupNotify=false
EOF

# ---- docs -----------------------------------------------------------------
cp "$HERE/README.md" "$ROOT/usr/share/doc/clipmaster/"

cat > "$ROOT/usr/share/doc/clipmaster/copyright" <<EOF
Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/
Upstream-Name: clipmaster

Files: *
Copyright: $(date +%Y) $MAINTAINER
License: MIT
 Permission is hereby granted, free of charge, to any person obtaining a copy
 of this software and associated documentation files (the "Software"), to deal
 in the Software without restriction, including without limitation the rights
 to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
 copies of the Software, and to permit persons to whom the Software is
 furnished to do so, subject to the following conditions:
 .
 The above copyright notice and this permission notice shall be included in
 all copies or substantial portions of the Software.
 .
 THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
 IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
 FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
 AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
 LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
 OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
 SOFTWARE.
EOF

cat > "$HERE/build/changelog" <<EOF
clipmaster ($VERSION-$REVISION) unstable; urgency=low

  * Initial release.
  * Super+V clipboard history panel with search, pinning and type filters.
  * Text, image, link, colour and file-path capture with duplicate collapsing.
  * Twelve paste transforms; password-manager and regex exclusion rules.

 -- $MAINTAINER  $(date -R)
EOF
gzip -9n -c "$HERE/build/changelog" > "$ROOT/usr/share/doc/clipmaster/changelog.Debian.gz"

# ---- control --------------------------------------------------------------
say "Writing control metadata"
INSTALLED_KB=$(du -sk "$ROOT/usr" | cut -f1)

cat > "$ROOT/DEBIAN/control" <<EOF
Package: clipmaster
Version: $VERSION-$REVISION
Section: utils
Priority: optional
Architecture: all
Depends: python3 (>= 3.10),
         python3-gi (>= 3.40),
         python3-gi-cairo,
         gir1.2-gtk-3.0,
         gir1.2-ayatanaappindicator3-0.1,
         xdotool,
         x11-utils
Recommends: xclip
Installed-Size: $INSTALLED_KB
Maintainer: $MAINTAINER
Description: Searchable clipboard history manager for Cinnamon
 ClipMaster keeps a history of everything you copy and brings it back with
 Super+V, in the spirit of the Windows clipboard panel - but with the things
 that panel never got: full-text search, type filters, source-app tracking
 and paste transforms.
 .
 Features:
  * Searchable history of text, images, links, colours and file paths
  * Pin entries so they survive restarts and "clear all"
  * Filter by type; quick-paste the top nine entries with 1-9
  * Twelve paste transforms including plain text, JSON pretty-print,
    Base64 and URL encode/decode
  * Duplicate collapsing and optional most-used ordering
  * Skips password managers, honours secret clipboard targets, and supports
    regex exclusion rules
  * Entirely local - no cloud sync, no telemetry
 .
 Requires an X11 session.
EOF

cat > "$ROOT/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
if [ "$1" = "configure" ]; then
    if command -v gtk-update-icon-cache >/dev/null 2>&1; then
        gtk-update-icon-cache -q -f /usr/share/icons/hicolor 2>/dev/null || true
    fi
    if command -v update-desktop-database >/dev/null 2>&1; then
        update-desktop-database -q /usr/share/applications 2>/dev/null || true
    fi
fi
exit 0
EOF

cat > "$ROOT/DEBIAN/postrm" <<'EOF'
#!/bin/sh
set -e
if [ "$1" = "remove" ] || [ "$1" = "purge" ]; then
    if command -v gtk-update-icon-cache >/dev/null 2>&1; then
        gtk-update-icon-cache -q -f /usr/share/icons/hicolor 2>/dev/null || true
    fi
    if command -v update-desktop-database >/dev/null 2>&1; then
        update-desktop-database -q /usr/share/applications 2>/dev/null || true
    fi
fi
exit 0
EOF

chmod 755 "$ROOT/DEBIAN/postinst" "$ROOT/DEBIAN/postrm"
chmod 644 "$ROOT/DEBIAN/control"

# md5sums, relative to the package root
( cd "$ROOT" && find usr -type f -print0 | sort -z \
  | xargs -0 md5sum > DEBIAN/md5sums )
chmod 644 "$ROOT/DEBIAN/md5sums"

# ---- build ----------------------------------------------------------------
say "Building package"
mkdir -p "$OUTDIR"
dpkg-deb --root-owner-group --build "$ROOT" "$OUTDIR/$PKG.deb" >/dev/null

say "Built $OUTDIR/$PKG.deb"
ls -lh "$OUTDIR/$PKG.deb" | awk '{print "    size:", $5}'
