#!/usr/bin/env bash
# Copyright (c) 2026 Stefan Koelle (https://stefankoelle.de)
# Licensed under the MIT License. See LICENSE file in project root for details.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
TRIGGER="$REPO_DIR/scripts/trigger-deploy.sh"
ENV_FILE="$UNIT_DIR/darts-dispatch.env"

command -v systemctl >/dev/null || { echo "systemctl nicht gefunden"; exit 1; }
[ -x "$TRIGGER" ] || { echo "Nicht ausführbar: $TRIGGER"; exit 1; }

mkdir -p "$UNIT_DIR"

if [ ! -f "$ENV_FILE" ]; then
    TOKEN="${GH_TOKEN:-${GITHUB_TOKEN:-}}"
    if [ -n "$TOKEN" ]; then
        ( umask 077; printf 'GH_TOKEN=%s\n' "$TOKEN" > "$ENV_FILE" )
        echo "Token-Datei angelegt: $ENV_FILE"
    else
        echo "Warnung: weder GH_TOKEN noch GITHUB_TOKEN gesetzt;"
        echo "         $ENV_FILE fehlt, der Service kann sich nicht authentifizieren."
    fi
fi

cat > "$UNIT_DIR/darts-dispatch.service" <<EOF
[Unit]
Description=Trigger daily darts calendar deploy

[Service]
Type=oneshot
Environment=PATH=/usr/local/bin:/usr/bin:/bin
EnvironmentFile=-$ENV_FILE
ExecStart=$TRIGGER
EOF

cat > "$UNIT_DIR/darts-dispatch.timer" <<'EOF'
[Unit]
Description=Twice-daily trigger for darts calendar deploy

[Timer]
OnCalendar=*-*-* 03:00:00
OnCalendar=*-*-* 09:00:00
Persistent=true

[Install]
WantedBy=timers.target
EOF

systemctl --user daemon-reload
systemctl --user enable --now darts-dispatch.timer
systemctl --user list-timers darts-dispatch.timer
