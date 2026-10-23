[Türkçe](README.md) · <strong>English</strong>

# JellyPanel control center

Seven extensions to the existing `dashboard.ardakaratas.com.tr` admin panel. This directory extends that deployment; it is not a standalone Jellyfin distribution.

## Features

- **Notification center:** Durable server/Akış monitoring incidents and existing panel warnings, with open/resolved filters, search, onset, duration, evidence source and investigating administrator.
- **Overview:** Existing health and resource measurements plus open incidents, backup evidence and maintenance. Mobile puts incidents before resource statistics.
- **Resource history:** Minute CPU/RAM/root-disk/network samples even while the panel is closed. Hour/day/week ranges, with 5/30-minute aggregation for longer ranges. Missing intervals and unknown first CPU/network readings are not fabricated.
- **Akış operations:** Live jobs, waiting queues, recent preparations and platform totals. Separate extraction, download/merge, iPhone conversion and total durations when available. Historical unknown fields remain explicit. Failure rates use completed plus failed jobs, excluding pending/cancelled jobs.
- **Backup calendar:** Akış/Jellyfin/Minecraft timer schedules and accumulated manifest history. Completion, upload evidence and sample restore verification are independent. Readable archives alone do not prove a restore.
- **Management audit:** Authenticated actor, timestamp, action, outcome and limited target fields for membership, maintenance, review and existing management POSTs. Passwords, tokens and chat contents are excluded. Legacy assistant history remains available.
- **Maintenance:** Scope, reason and a 15–240 minute duration. Checks and services continue; only matching Telegram deliveries are muted. Every publisher enforces expiry itself, independent of the UI/sampler. Maintenance can end early; continuing incidents can notify again after maintenance.

## Assistant catalog search

`library_search` answers title/season availability questions from Jellyfin's actual local index. Turkish characters and ASCII equivalents match. It searches primary movie/series libraries, excluding alternative-source roots and virtual items. Quality copies are grouped and episode numbers deduplicated. If a metadata episode number is still blank, only the filename of an already-indexed row is used.

Ambiguous titles produce alternatives. No match differs from a catalog-read failure. Asking a question never starts sync, metadata processing or scanning. Queries use read-only connections, SQL parameters, a two-second SQLite work limit and at most five results. Catalog presence does not prove playback availability.

`install_catalog_assistant.py --expected-sha256 HASH` backs up and patches the existing assistant. The helper source is 0644 because both gateway and broker import it; it contains no credentials/data and does not change database permissions. Only dashboard/broker processes reload. Rollback: restore `panel_chat.py` from `/opt/jellyfin/maintenance-backups/catalog-assistant-*` and restart the broker.

9 tests passed on Windows and Oracle Linux (`test_library_catalog.py`). Authenticated live chat requests verified an existing fourth season and a missing title through `library_search`, both HTTP 200, with no mutation/confirmation actions.

## Architecture

`gateway_core.py` extends the existing unprivileged HTTP gateway. `dashboard_admin.py` adds only fixed `control.query`, `control.mutate`, `control.audit` operations to its UID-checked local broker. Arbitrary commands, paths or service names are never accepted.

`control_center.py` runs in that broker. A separate minute timer reads local `/proc` metrics, monitoring snapshots, job databases and existing backup manifests. It never starts backup/media jobs. Existing panel status responses also populate incident history without introducing another background probe.

Production paths:

- `/opt/jellypanel-web/{gateway_core.py,dashboard_admin.py,control_center.py}`
- `/opt/jellyfin/ui/{dashboard.html,control-center.css,control-center.js}`
- `/opt/akis-ops/ops_alerts.py`
- `/etc/systemd/system/jellypanel-control.{service,timer}`

The existing `/opt/jellyfin` modules, credential integration and membership bridge remain dependencies. Running this directory alone does not recreate them.

## Persistence and access

`/var/lib/jellypanel-control/control.sqlite3` retains resource/stage samples for 8 days, backup/resolved incident history for 90 days and audit events for 180 days. Open incidents are retained. Directory mode is 0700 and database mode 0600; the web user cannot read it directly. Inclusion of these new local records in existing off-server backups must not be assumed.

Private `/dashboard/control/{summary,incidents,resources,akis,backups,audit,maintenance}` JSON endpoints require the existing admin session. JSON mutations use `/dashboard/control/action` with same-origin enforcement. Actors come from the server-side session. Notification publishers and maintenance operations share the same committed SQLite state, avoiding a separate JSON replica.

New stage measurements are archived; legacy totals come from membership metrics. Expired historical queue rows are not reported as live jobs. Resource/backup history before installation is not invented.

## Verification and deployment

```sh
python -m unittest discover -s tests -p test_control_center.py
python -m unittest discover -s tests -p test_ops_alerts.py
node --check dashboard/ui/control-center.js
```

12 control-center and 19 notification tests passed on Windows and Oracle Linux. An unreadable maintenance database does not stop notifications; tests are isolated from production data.

The October 23, 2026 release used hash guards and backups under `/home/opc/dashboard-20261023/{before,before-functional-fix,before-final-functions,before-polish}`. Only the dashboard/broker and Telegram command listener restarted. Media application services did not restart. The sampler has a 10% CPU quota and 96 MiB memory limit.

Live checks covered authentication on all seven JSON endpoints, invalid inputs, cross-origin rejection, scoped maintenance/start/end, session-derived actors and auditing a rejected membership request. Test maintenance was ended and real members were not modified. The intentionally rejected membership validation remains an actual failed audit event. Desktop and 390px mobile UI were inspected in dark/light themes.

Local evidence: `artifacts/dashboard-live-proof.json`, `artifacts/dashboard-visual-proof.json` and `.impeccable/review/dashboard/`. These contain no passwords/sessions and are excluded from Git.
