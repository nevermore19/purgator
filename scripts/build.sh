#!/usr/bin/env bash
# Usage: scripts/build.sh [--onedir]
set -euo pipefail

cd "$(dirname "$0")/.."

mode=--onefile
case "${1:-}" in
    --onedir) mode=--onedir ;;
    "") ;;
    *) echo "usage: $0 [--onedir]" >&2; exit 2 ;;
esac

[[ -x .venv/bin/python ]] || { echo "!! Run scripts/setup.sh first" >&2; exit 1; }
.venv/bin/pip install -e '.[build]'

.venv/bin/pyinstaller --noconfirm --clean \
    --name purgator \
    "$mode" \
    --paths src \
    --add-data "assets:assets" \
    --collect-submodules purgator \
    src/purgator/__main__.py

if [[ "$mode" == "--onedir" ]]; then
    binary=dist/purgator/purgator
else
    binary=dist/purgator
fi
echo ">> Built: $binary"

# Linux executables cannot embed an icon; register a desktop entry pointing at
# the binary so the app menu and taskbar can find the icon.
if [[ "${PURGATOR_SKIP_DESKTOP:-}" != "1" ]]; then
    ./scripts/install-desktop.sh "$PWD/$binary"
fi
