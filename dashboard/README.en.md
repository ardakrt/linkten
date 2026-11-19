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

## Assistant conversation context and verification

`panel_chat.py` keeps the last eight complete question/answer pairs instead of injecting a large server snapshot on every request. Tool dumps are excluded from conversation history; title/year references stay compact. Follow-ups such as “What about season 5?” or “How many episodes in the second one's fourth season?” reuse the previous subject. Unresolved alternatives require clarification, and changing topics does not carry the old title into a new question.

Catalog, backup, disk and health questions require the relevant fresh read tool. Read failures do not mean missing content. If the model cannot complete the required check, the response states that verification was incomplete. Plain greetings make no server-health claim. These guards do not guarantee the correctness of every free-form model statement.

Identical tool/argument calls execute once per message. Old commands are not new authorization; model-proposed mutations are blocked on information-only questions. Existing critical-action confirmations remain. An accepted background request is not reported as completed.

Context lives in server memory, keyed to the login session: up to eight pairs, a 22,000-character history budget and a two-hour idle limit. Process restarts clear it; this is not persistent or cross-device chat memory. Existing request spacing, usage limits and per-session concurrency protection remain.

```sh
python -m unittest discover -s tests/dashboard -p test_assistant_dialogue.py
```

14 isolated tests passed on Windows and Oracle Linux. Authenticated live API conversations covered a greeting, a title query, fifth/fourth-season follow-ups, choosing the second of two titles and switching to backup status in one session. Explicit titles and season numbers take precedence over the model's guess. This is API validation, not browser UI testing.

`install_assistant_dialogue.py --expected-sha256 HASH` validates source and backs up the existing assistant/context helper under `/opt/jellyfin/maintenance-backups/assistant-dialogue-*`. Only dashboard/broker processes reload; deployment waits for the login endpoint. Failed startup/readiness restores previous sources. Source modules contain no credentials and use mode 0644 so both processes can import them.

## Architecture

### Assistant workspace and launcher position

The sidebar **Asistan** entry (mobile: **Diğer → Asistan**) opens the same conversation in a wide workspace. Expand/shrink preserves messages, preferences, confirmation cards and an in-flight request without creating a second panel or request. The existing **Asistan işlemleri** audit view stays separate.

The floating launcher supports mouse/touch pointer dragging. A six-pixel movement threshold distinguishes dragging from clicking; releasing a drag does not open chat. A normalized position is saved in this browser's `localStorage`, then clamped to the visible viewport when the window or on-screen keyboard changes size. With the launcher focused, **Alt + arrows** moves it and **Alt + Home** resets its position. The small panel opens nearby within screen bounds. Saving the launcher position does not persist chat text.

Live browser validation covered drag/click separation, persistence after reload, 390px viewport bounds, keyboard reset, sidebar/mobile navigation, shared conversation across modes, switching during a response, and dark/light themes. Checks confirmed one `panel-chat` element and one user request; JavaScript syntax and browser error logs were checked. This is not a physical iPhone touch test.

### Additional assistant tools

- **Diagnosis:** `diagnose` reads measured preparation stages from up to 12 recent platform jobs and monitoring incidents. Only completed jobs contribute timing averages. Missing stages stay unknown; different videos/qualities are not a controlled benchmark. Existing `logs` can inspect bounded log sources separately. Missing measurements never imply no bottleneck.
- **Catalog details:** `library_recent` uses primary-library index creation order. `library_details` reports the latest indexed episode and gaps between existing season/episode numbers. It does not verify the complete published episode list or playback.
- **Changes:** `changes` compares recorded incidents and newly observed titles over 24 hours. The initial catalog snapshot is a baseline, not new content; quality copies are not new titles. Catalog observation runs every five minutes. Earlier history is not invented.
- **Relevant destinations:** Responses expose allowlisted dashboard sections and Jellyfin links built from validated item IDs on a fixed host. The model cannot provide arbitrary action URLs.
- **Job tracking:** Accepted backup, sync, metadata/monitor jobs and confirmed library scans get durable observers. Minute checks require new execution/completion evidence; previous success is not reused. Success, failure and unknown completion remain separate. Unverified jobs time out after six hours. Observation continues with the browser closed; results appear when reopened. Open chat polls every 15 seconds and shows a local completion notification. This does not create Telegram or browser-push subscriptions.
- **Preferences:** A chat disclosure lets the admin view, save or delete short/detailed response style and an optional default title. Only explicit selections persist, keyed to the authenticated admin. Chat text is not stored as a preference and preferences never authorize actions. Evidence-formatted operational summaries retain their fixed concise format.
- **Evidence/time:** Tool responses show check time, source and unavailable status in Turkey time. Checking historical evidence today does not imply the event occurred today.

Operational summaries are formatted from structured evidence rather than free-form model claims. Existing catalog/conversation guards remain. Preference/tracking modes use the existing authenticated, same-origin `POST /dashboard/api/chat`. The gateway overwrites `_actor` using the authenticated session; RPC permissions are unchanged.

State lives in `/var/lib/jellypanel-assistant/assistant.sqlite3` (directory 0700, database 0600). Completed tracking records expire after 30 days; preferences persist until deleted. Off-server backup inclusion is not assumed. `jellypanel-assistant.timer` runs a read-only observer every minute; it never starts media/backup jobs. CPU quota is 10%, memory limit 128 MiB.

`install_assistant_features.py` requires an adjacent `expected.json` mapping each destination to its expected SHA-256, or null for a new file. It validates sources, refuses changed targets, and backs up under `/opt/jellyfin/maintenance-backups/assistant-suite-*`. Dashboard/broker reload; failed readiness or observer startup rolls sources back. Minecraft/Jellyfin/Akış do not restart. Durable new state is retained on rollback.

Validation: 34 tests across `test_assistant_dialogue.py`, `test_assistant_features.py`, `test_library_catalog.py` on Windows and Oracle Linux. Authenticated live tests covered five new read tools, saving/deleting preferences, invalid input/cross-origin rejection and actual monitor-job completion. Preferences and source/destination rendering were checked on desktop and a 390px browser viewport. No sustained load test was performed.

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
python -m unittest discover -s tests/dashboard -p test_control_center.py
python -m unittest discover -s tests/ops -p test_ops_alerts.py
node --check dashboard/ui/control-center.js
```

12 control-center and 19 notification tests passed on Windows and Oracle Linux. An unreadable maintenance database does not stop notifications; tests are isolated from production data.

The October 23, 2026 release used hash guards and backups under `/home/opc/dashboard-20261023/{before,before-functional-fix,before-final-functions,before-polish}`. Only the dashboard/broker and Telegram command listener restarted. Media application services did not restart. The sampler has a 10% CPU quota and 96 MiB memory limit.

Live checks covered authentication on all seven JSON endpoints, invalid inputs, cross-origin rejection, scoped maintenance/start/end, session-derived actors and auditing a rejected membership request. Test maintenance was ended and real members were not modified. The intentionally rejected membership validation remains an actual failed audit event. Desktop and 390px mobile UI were inspected in dark/light themes.

Local evidence: `artifacts/dashboard-live-proof.json`, `artifacts/dashboard-visual-proof.json` and `.impeccable/review/dashboard/`. These contain no passwords/sessions and are excluded from Git.

## Search, service map and personal home

Global search (`Ctrl/⌘ K`) reads the title catalog, members, download jobs, services and incident records. Queries contain 2–120 characters; source/result limits are shown in the UI. Unavailable sources are distinguished from empty matches. Passwords, sessions and source video URLs are never projected into results. `/dashboard/control/{search,service-map,disk-forecast}` requires the existing administrator session and adds no action permissions.

The service map combines real states for eight fixed services with declared application data flows. It is not network discovery or a complete systemd dependency graph. Selecting a node explains possible impact without assuming cascading failures. Minecraft is shown independently of the web flow.

Disk forecasting aggregates the existing sampler's last eight days into hourly points without adding a collector. It requires at least 24 hours, 24 points and 70% coverage. A latest point older than 90 minutes, a capacity change above 2%, or inconsistent growth prevents an estimate. Linear regression provides conditional times to 90%/full only with sufficient growth and R² ≥ 0.5. Future downloads and cleanups are unknown. Production history was too short to calculate an ETA during initial verification.

Home sections can be hidden/reordered and fixed destinations pinned. Health warnings remain visible. Preferences live only in this browser under `jellypanel.home.v1`, with a reset action. The sidebar has four main destinations and Media / Server / Records groups; mobile retains four destinations plus More.

October 24 validation: eight discovery tests and 12 control-center tests passed on Windows and Oracle Linux. Live API checks covered anonymous rejection, invalid parameters, safe projections and actual service states. Desktop and 390px browser checks covered navigation, dark/light appearance and preference persistence after reload; no physical iPhone test was performed. Deployment reloaded only the dashboard and privileged broker. The new server module is `/opt/jellypanel-web/dashboard_discovery.py`.

## Jellyfin media care

**Season and episode checks** in Library compare one series' source files against Jellyfin's index. Season posters, episode artwork records, generic episode names and TMDB IDs are assessed separately. Unavailable source data and partial indexes are not treated as proof of missing files. Source traversal is bounded to 10,000 directory entries, 1,000 folders and two seconds; Jellyfin retrieval is capped at 5,000 children. This does not validate TMDB's complete published episode list or playable media. No media files are modified.

The existing Nginx image cache retains its 2 GiB cap. `min_free=5g` was added to `proxy_cache_path`; Nginx evicts least-recently-used cache data incrementally under pressure. Original Drive artwork is untouched. Authentication and credential-sensitive cache keys are preserved. Panel usage measurements are cached for one minute; this is not a guarantee for the entire server's free space. Two live image requests returned `MISS → HIT`; different clients, credentials or image URLs may have distinct entries. [Nginx documentation](https://nginx.org/en/docs/http/ngx_http_proxy_module.html#proxy_cache_path)

Playback reports accept an active item or a Jellyfin item link. They correlate the item/time with current playback sessions and at most ten matching log lines from the last five minutes. Missing evidence does not establish a cause. Credentials and source URLs are redacted. Reports require the administrator session, deduplicate the same actor/item for 60 seconds and allow ten submissions per actor/hour. Local storage is `/var/lib/jellypanel-control/media-care.sqlite3` (0600), retained for 90 days. Resolution is an operator assertion, not an automatic playback test. The assistant's read-only `media_reports` tool reads up to five recent reports.

`media_care.py` and `assistant_media.py` live in `/opt/jellypanel-web/`. A final `assistant_media.register(globals(), context, insights)` call in existing `/opt/jellyfin/panel_chat.py` registers only a read tool. Routes are `/dashboard/control/{library-health,image-cache,media-reports}` plus the existing same-origin-protected action endpoint; actors are session-derived. No sidebar destination or continuous collector was added.

Validation: 11 media and 12 control-center tests passed on Windows and Oracle Linux. Live checks covered source/index comparison, a real cache hit, authentication/anonymous rejection, identifier validation, deduplication and assistant reads. A clearly marked test report was closed after validation. Only the dashboard/broker reloaded; Nginx configuration was tested and reloaded without restarting media services.

## Dashboard session security

The toolbar lock opens active sessions and the latest 30 authentication events. Revoke one device, other devices or all sessions. Sessions retain a seven-day absolute lifetime and survive process restarts. A systemd watcher restarts the dashboard when its administrator password **file** changes; the security store invalidates prior sessions when the new credential fingerprint is loaded. This does not detect an independent password change inside Jellyfin; update the panel's `/opt/jellyfin/admin.pass` file.

`panel_security.py` stores HMAC token digests in `/var/lib/jellypanel-web/security.sqlite3`. Database/key permissions are 0600 and the state directory is 0700. Failed-login locks survive restarts; IPv6 attempts share a /64 bucket. Events retain at most 30 days/5,000 rows without passwords or raw tokens. Session activity writes are throttled to five minutes.

Cookies are scoped to `/dashboard`; login/logout delete the legacy root cookie. Logout and revocation require POST and an exact HTTPS Origin. Administrator scripts and additional styles require authentication; shared login CSS and PWA definitions remain public. CSP restricts scripts to the same origin while preserving existing inline styles. No VPN requirement is added.

Deploy the state-directory service override and credential watcher from `ops/infra/dashboard-security-state.conf` and `ops/infra/dashboard-credentials.{path,service}`. Install `panel_security.py` alongside the HTTP gateway. `ops/infra/nginx-dashboard-https.conf.example` documents the route-scoped CSP without tightening `/vpn/`. Focused tests cover storage and real local HTTP handlers. Live checks revoke only a known test session, confirm restart persistence and check CSRF/asset protection; unrelated production sessions are not revoked for testing.
