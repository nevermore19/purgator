#!/usr/bin/env bash
# Install (or remove) a systemd --user service that runs Purgator tasks
# without the GUI. Usage: scripts/enable-scheduler.sh [--remove]
set -euo pipefail

project="$(cd "$(dirname "$0")/.." && pwd)"
unit_dir="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
unit="$unit_dir/purgator-scheduler.service"

case "${1:-}" in
    --remove)
        systemctl --user disable --now purgator-scheduler.service || true
        rm -f "$unit"
        systemctl --user daemon-reload
        echo ">> Purgator scheduler service removed"
        ;;
    "")
        mkdir -p "$unit_dir"
        cat > "$unit" <<EOF
[Unit]
Description=Purgator scheduled tasks
After=network.target

[Service]
Type=simple
WorkingDirectory="$project"
ExecStart="$project/.venv/bin/purgator" --daemon
Restart=on-failure
RestartSec=10

[Install]
WantedBy=default.target
EOF
        systemctl --user daemon-reload
        systemctl --user enable --now purgator-scheduler.service
        echo ">> Scheduler running: systemctl --user status purgator-scheduler"
        ;;
    *)
        echo "usage: $0 [--remove]" >&2
        exit 2
        ;;
esac
