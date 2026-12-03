#!/usr/bin/env bash
# Install the Purgator desktop entry and icon for the current user, so that
# KDE (and other desktops) can show the app icon in the menu and the taskbar.
# Usage: scripts/install-desktop.sh [path-to-executable]
set -euo pipefail

project="$(cd "$(dirname "$0")/.." && pwd)"
exec_path="${1:-$project/.venv/bin/purgator}"

[[ -x "$exec_path" ]] || { echo "!! Executable not found: $exec_path" >&2; exit 1; }
exec_path="$(readlink -f "$exec_path")"

data_dir="${XDG_DATA_HOME:-$HOME/.local/share}"
apps_dir="$data_dir/applications"
icons_dir="$data_dir/icons/hicolor"

install -d "$apps_dir"
install -Dm644 "$project/assets/icons/purgator-icon.svg" \
    "$icons_dir/scalable/apps/purgator.svg"
for png in "$project/assets/icons"/purgator-icon-*.png; do
    [[ -f "$png" ]] || continue
    size="${png##*-}"
    size="${size%.png}"
    install -Dm644 "$png" "$icons_dir/${size}x${size}/apps/purgator.png"
done

cat > "$apps_dir/purgator.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Purgator
Comment=Cleans caches, stale files and project build artifacts
Exec="$exec_path"
Icon=purgator
Terminal=false
Categories=Utility;System;
StartupWMClass=purgator
EOF

command -v update-desktop-database >/dev/null && update-desktop-database "$apps_dir" 2>/dev/null || true
command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -f "$icons_dir" 2>/dev/null || true
for cache in kbuildsycoca6 kbuildsycoca5; do
    command -v "$cache" >/dev/null && "$cache" >/dev/null 2>&1 || true
done

echo ">> Installed desktop entry for $exec_path"
