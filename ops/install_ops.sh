#!/bin/bash
set -euo pipefail
if [ "$(id -u)" -ne 0 ]; then
  echo "Bu betik root ile çalışmalı." >&2
  exit 1
fi
SRC="$(cd "$(dirname "$0")" && pwd)"
install -d -m 700 /opt/akis-ops /opt/backups/akis /root/.config/restic
install -d -o videodl -g videodl -m 750 /var/lib/akis-ops
install -m 755 "$SRC/backup_akis.py" /opt/akis-ops/backup_akis.py
install -m 755 "$SRC/healthcheck_akis.py" /opt/akis-ops/healthcheck_akis.py
install -m 644 "$SRC/ops_alerts.py" /opt/akis-ops/ops_alerts.py
install -m 755 "$SRC/telegram_ops.py" /opt/akis-ops/telegram_ops.py
install -d -m 700 /var/lib/akis-telegram
install -m 644 "$SRC/akis-telegram.service" /etc/systemd/system/akis-telegram.service
install -m 644 "$SRC/restore.md" /opt/akis-ops/restore.md
install -m 755 "$SRC/akis-members" /usr/local/bin/akis-members
install -m 755 "$SRC/akis-restore" /usr/local/bin/akis-restore
install -m 644 "$SRC/akis-backup.service" /etc/systemd/system/akis-backup.service
install -m 644 "$SRC/akis-backup.timer" /etc/systemd/system/akis-backup.timer
install -m 644 "$SRC/akis-healthcheck.service" /etc/systemd/system/akis-healthcheck.service
install -m 644 "$SRC/akis-healthcheck.timer" /etc/systemd/system/akis-healthcheck.timer
systemctl daemon-reload
echo "Kuruldu. Sıradaki adımlar:"
echo "1) /root/.config/restic/akis.password dosyasını 600 izinle yerleştir."
echo "2) /etc/jellypanel/telegram-alerts.env içindeki bot token'ının okunabildiğini doğrula."
echo "3) sudo /usr/bin/python3 /opt/akis-ops/healthcheck_akis.py --test-telegram"
echo "4) sudo /usr/bin/python3 /opt/akis-ops/backup_akis.py"
echo "5) systemctl enable --now akis-backup.timer akis-healthcheck.timer"
echo "6) sudo /usr/bin/python3 /opt/akis-ops/telegram_ops.py --preflight"
echo "7) Webhook/poller çakışması yoksa: systemctl enable --now akis-telegram.service"
