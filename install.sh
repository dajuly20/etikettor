#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Add Etikettor to the application menu (current user only, no sudo).
#   bash install.sh              install / update (idempotent)
#   bash install.sh --uninstall  remove exactly the installed files again
set -euo pipefail

DIR="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
ASSETS="$DIR/assets"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
ICONS="$DATA/icons/hicolor"
APPS="$DATA/applications"
MIME="$DATA/mime"
SIZES=(16 24 32 48 64 128 256)

DESKTOP_FILE="$APPS/etikettor.desktop"
MIME_FILE="$MIME/packages/x-ptouch-lbx.xml"
SVG_FILE="$ICONS/scalable/apps/etikettor.svg"
MIME_ICON_SVG="$ICONS/scalable/mimetypes/application-x-ptouch-lbx.svg"

say() { echo "==> $*"; }

refresh() {
    # Refresh caches; failures (tool missing etc.) are not fatal.
    if command -v update-mime-database >/dev/null 2>&1 && [[ -d "$MIME/packages" ]]; then
        say "Refreshing MIME database ($MIME)"
        update-mime-database "$MIME" || echo "   (update-mime-database failed, ignored)"
    fi
    if command -v update-desktop-database >/dev/null 2>&1 && [[ -d "$APPS" ]]; then
        say "Refreshing desktop database ($APPS)"
        update-desktop-database "$APPS" || echo "   (update-desktop-database failed, ignored)"
    fi
    if command -v gtk-update-icon-cache >/dev/null 2>&1 && [[ -d "$ICONS" ]]; then
        say "Refreshing icon cache ($ICONS)"
        gtk-update-icon-cache -f -t -q "$ICONS" || echo "   (gtk-update-icon-cache failed, ignored)"
    fi
}

uninstall() {
    say "Removing Etikettor"
    local f
    for f in "$DESKTOP_FILE" "$MIME_FILE" "$SVG_FILE" "$MIME_ICON_SVG"; do
        if [[ -e "$f" ]]; then rm -f "$f" && echo "   removed: $f"; fi
    done
    for s in "${SIZES[@]}"; do
        for f in "$ICONS/${s}x${s}/apps/etikettor.png" "$ICONS/${s}x${s}/mimetypes/application-x-ptouch-lbx.png"; do
            if [[ -e "$f" ]]; then rm -f "$f" && echo "   removed: $f"; fi
        done
    done
    refresh
    say "Done. Etikettor was removed from the menu (the program folder $DIR is left untouched)."
}

install_files() {
    say "Installing Etikettor from $DIR"
    for s in "${SIZES[@]}"; do
        install -Dm644 "$ASSETS/etikettor-$s.png" "$ICONS/${s}x${s}/apps/etikettor.png"
        install -Dm644 "$ASSETS/etikettor-$s.png" "$ICONS/${s}x${s}/mimetypes/application-x-ptouch-lbx.png"
        echo "   icon ${s}x${s}"
    done
    install -Dm644 "$ASSETS/etikettor.svg" "$SVG_FILE"
    install -Dm644 "$ASSETS/etikettor.svg" "$MIME_ICON_SVG"
    echo "   icon scalable (SVG)"

    say "Writing menu entry: $DESKTOP_FILE"
    mkdir -p "$APPS"
    local tmp
    tmp="$(mktemp)"
    # Quote the path in Exec= so spaces/special characters work
    sed -e "s|^Exec=python3 @ETIKETTOR_DIR@/etikettor.py|Exec=python3 \"$DIR/etikettor.py\"|" \
        -e "s|@ETIKETTOR_DIR@|$DIR|g" "$ASSETS/etikettor.desktop" > "$tmp"
    install -m644 "$tmp" "$DESKTOP_FILE"
    rm -f "$tmp"

    say "Registering file type *.lbx (application/x-ptouch-lbx): $MIME_FILE"
    install -Dm644 "$ASSETS/x-ptouch-lbx.xml" "$MIME_FILE"

    refresh
    say "Done. \"Etikettor\" is now in the application menu (Office); .lbx files open with a double click."
    echo "   Make it the default application for .lbx (optional):"
    echo "   xdg-mime default etikettor.desktop application/x-ptouch-lbx"
}

case "${1:-}" in
    --uninstall|-u) uninstall ;;
    ""|--install) install_files ;;
    -h|--help) sed -n '3,5p' "$0" | sed 's/^# \{0,1\}//' ;;
    *) echo "Unknown option: $1 (allowed: --uninstall, --help)" >&2; exit 2 ;;
esac
