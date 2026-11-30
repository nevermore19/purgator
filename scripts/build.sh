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

echo ">> Built: $(ls -d dist/purgator)"
