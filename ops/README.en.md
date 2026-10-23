[Türkçe](README.md) · <strong>English</strong>

# Server notifications

Detailed incident/recovery messages and a private `/durum` status command through the existing Telegram bot. Uses Python's standard library without an inbound network port.

## Behavior

- `ops_alerts.py` tracks checks independently. New failures and severity changes do not wait for another incident's reminder window. Unchanged incidents have a six-hour reminder interval; changing numerical details alone does not trigger messages.
- Messages include severity, first detection, elapsed time, consecutive observations, last healthy observation, evidence and a dashboard link. Recovery messages include downtime. Times use Turkey time (UTC+3).
- Existing thresholds remain: three consecutive observations for Jellyfin/Drive, one for disk/backups and Akış checks. Checks run every five minutes. Only the server monitor publishes disk alerts, avoiding duplicate disk notifications.
- Delivery is acknowledged only after Telegram accepts the message. Failed sends are retried on the next run. Each result is persisted before the next send, preserving successful deliveries across interruption. A network timeout can leave acceptance uncertain; exactly-once delivery is not guaranteed.
- `/durum` requires both the configured private chat and owner. Other users, groups, bots and commands older than three minutes receive no response. Commands never restart services, delete files or execute shell input.
- Status reports contain monitoring snapshots, RAM, load average and uptime. Snapshots older than fifteen minutes are clearly marked. Requests do not start downloads or expensive Drive scans.

## Installation and state

Runtime: `/opt/akis-ops`. Credentials: `/etc/jellypanel/telegram-alerts.env`. Keep the existing `TELEGRAM_BOT_TOKEN`. Optional `TELEGRAM_CHAT_ID` and `TELEGRAM_OWNER_ID` default to this server's existing private owner. Groups are unsupported. Never commit or log credentials.

`install_ops.sh` installs Akış files and the command service. `jellypanel-monitor.py` is a source copy of this server's existing monitor and is not automatically installed over another monitor. Review paths, service names and differences before installing elsewhere. Preserve disk protection and Drive checks. Verify hashes, back up files, briefly stop monitoring timers and let running checks finish before deploying. Application services do not need restarting.

```sh
sudo python3 /opt/akis-ops/telegram_ops.py --preflight
sudo systemctl enable --now akis-telegram.service
sudo journalctl -u akis-telegram -n 30
```

Existing webhooks are never removed. A competing long-poll consumer causes HTTP 409 and stops the command service. Registering `/durum` is scoped to the owner's chat and preserves other commands.

State files (0600): `/var/lib/jellypanel-monitor/alerts-v2.json`, `/var/lib/akis-ops/alerts-v2.json`, `/var/lib/akis-telegram/state.json`. Legacy monitoring/backup state remains intact.

## Verification and rollback

```sh
python -m unittest discover -s tests -p test_ops_alerts.py
```

Tests cover incident transitions, failed delivery, interruption, stale snapshots and unauthorized commands. Live checks separately verify accepted Telegram status delivery and polling progress. A real user sending `/durum` remains a distinct interaction check.

Deployment backups dated October 23, 2026: `/home/opc/akis-notifications-20261023/before-retry1`. To roll back, stop/disable the command service, briefly stop monitoring timers, restore the backed-up monitor/health scripts, then restore timer states. New incident state can remain; the old scripts ignore it. Do not restart Jellyfin, Minecraft or Akış.
