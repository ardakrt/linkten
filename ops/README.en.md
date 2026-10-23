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

## Jellyfin new-season verification

`jellyfin_index.py` checks imported STRM paths against Jellyfin's database in read-only mode. HTTP 204 means accepted, not indexed. It refreshes the nearest known season or series without replacing images or manual metadata. Pending paths remain until database verification succeeds.

`media-index-repair.timer` retries every two minutes. If targeted refresh cannot complete, a guarded library scan may run: existing scans are never duplicated, a one-hour cooldown applies, and active playback or less than 5 GiB free space defers it. The guard never automatically restarts Jellyfin. A stuck Jellyfin queue can also accept requests without making progress; the status file does not mark these imports completed.

`install_index_guard.py --expected-sha256 HASH` patches the existing bridge only after a hash check and a backup under `/opt/jellyfin/maintenance-backups/index-guard-*`. The producer persists paths before network operations; producer and verifier share a lock. Oracle SELinux labels are restored. Rollback: disable the new timer and restore the backed-up `xtream-sync.py` and `resume_after_scan.py`. No direct Jellyfin database writes are performed.

11 tests passed on Windows and Oracle Linux (`test_jellyfin_index.py`). The October 23 live case verified eight season-four episodes through the primary user's API and eight database records for the alternative source. Other previously missing imports remain queued. Jellyfin's stuck cancellation queue required one restart with no active playback; Minecraft and Akış were not restarted.

## TMDB artwork for new episodes

`tmdb_episode_refresh.py` tracks the episode inventory of already-matched shows. New seasons and episodes bypass the old show-level `done` shortcut. Unchanged completed shows are seeded without downloading the archive again; changed seasons and pending items are processed. Newly matched shows use the same flow.

Missing season posters and episode stills are downloaded through Jellyfin's image API and verified afterward. Existing images, titles and descriptions are preserved; only missing NFO fields are filled. Only HTTPS `image.tmdb.org` URLs are accepted, with at most 16 missing-image downloads per show per pass. Index/download gaps retry on later worker passes; stills absent from TMDB retry daily. Existing load/disk gates and sole-writer metadata ownership remain in place.

`install_episode_artwork.py --expected-sha256 HASH` backs up and narrowly patches the existing worker, restarting only the TMDB worker. Rollback: stop it, restore `tmdb-metadata.py` from `/opt/jellyfin/maintenance-backups/episode-artwork-*`, and restart it. The unused helper may remain; user accounts and the media database are not replaced.

6 tests passed on Windows and Oracle Linux (`test_episode_artwork.py`). The live Çekiç ve Gül season-four case verified its season poster and six episode stills; all six image requests returned HTTP 200 JPEGs. TMDB had no stills for episodes two and three; these were recorded as unavailable at the source, not successful downloads.

## Incremental source polling

`xtream-incremental.timer` compares only the Xtream series list every 15 minutes. New IDs or changed `last_modified` values trigger episode-detail requests for those series, using the existing importer to add missing STRM/NFO files. An unchanged catalog causes no episode-detail fetch, image download or Jellyfin scan request. Source discovery and the two-minute Jellyfin index verifier are separate jobs.

At most four series details are processed per poll; remaining changes remain eligible on later polls. Failed detail requests back off for 30 minutes without acknowledging the update. A provider that fails to update its timestamps cannot offer instant discovery guarantees; when no changes are found, at most one old entry is audited every six hours. This audit does not enumerate every episode in the archive.

The existing six-hour movie/series maintenance job remains. Both jobs and the poster completion bridge share `xtream-sync.lock`. Each completed series is checkpointed and queued before HTTP notification. The new service is capped at 20% CPU, 256 MiB memory and eight minutes. It does not restart Jellyfin, Minecraft or Akış.

`install_xtream_incremental.py --expected-sync-sha256 HASH` installs without changing the existing importer. Status: `/opt/jellyfin/xtream-incremental-status.json`; logs: `journalctl -u xtream-incremental.service`. Rollback: stop/disable the new timer; the six-hour job remains. 8 tests passed on Windows and Oracle Linux (`test_xtream_incremental.py`).

## Verification and rollback

```sh
python -m unittest discover -s tests -p test_ops_alerts.py
```

Tests cover incident transitions, failed delivery, interruption, stale snapshots and unauthorized commands. Live checks separately verify accepted Telegram status delivery and polling progress. A real user sending `/durum` remains a distinct interaction check.

Deployment backups dated October 23, 2026: `/home/opc/akis-notifications-20261023/before-retry1`. To roll back, stop/disable the command service, briefly stop monitoring timers, restore the backed-up monitor/health scripts, then restore timer states. New incident state can remain; the old scripts ignore it. Do not restart Jellyfin, Minecraft or Akış.

## Parallel TMDB research

`ai_tmdb.py` mirrors the Oracle research worker. A single coordinator admits at most two title-research tasks, commits results by ID and serializes admission to the existing metadata application queue. Queue IDs remain durable until completion, and saved results are reused after interruption or application failure. A process lock prevents a second coordinator. Stop drains active tasks without admitting new work; failed IDs remain resumable. The existing provider pacing, quotas, strict title/year/type match, backup guard and 8 GiB disk guard remain in effect. The former fixed eight-second per-title delay is removed. This does not parallelize Jellyfin metadata writes or guarantee a fixed speedup under shared API limits.

Isolated tests: `python -m unittest discover -s tests -p test_tmdb_parallel.py`. Production imports (`tmdb_review`, `ai_provider`) and credentials remain server-side; they are not distributed by this module.

### AI decision flow (v2)

The default action is now research-and-apply, not suggestion-only. Successful research is routed to the existing serialized application queue when the strict match gate passes; no-match and uncertain results receive durable `skipped` decisions with reasons. Provider/TMDB failures pause resumable work instead of becoming exclusions. Source fingerprints (kind, normalized title, year) also exclude regenerated IDs for the same source. Only explicit manual reopening overrides that decision. Existing application errors remain a separate technical-error category; the user's earlier 23 exclusions stay excluded.

The five dashboard counts derive from current decisions: waiting, waiting for application (including researched-ready items), actually applied, permanently excluded and technical error. Historical `auto_queued` flags are not live queue counts. Counts cover the catalog, while progress covers the current research batch. New eligible titles are checked every five minutes without waiting for ten titles. Saved-ready results are admitted as application queue capacity becomes available; player/library-scan/backup guards remain in the existing metadata worker. Application can therefore wait even after research completes. Twenty-three workflow/coordinator tests run on Linux; the real-file process-lock case is skipped on Windows. A live migration preserved 68 applied entries and moved the remaining unsuitable entries to the durable excluded list.

### WireGuard host netfilter preflight

WG-Easy used legacy iptables inside its network namespace. After host boot, unloaded `iptable_nat`/filter/mangle modules caused `Table does not exist` and a restart loop; the container had no host `/lib/modules` directory to load them. `wg-easy-netfilter.conf` is installed as `/etc/systemd/system/wg-easy.service.d/10-netfilter.conf` and loads only the required host modules before the existing VPN command. It does not replace credentials, firewall policies or container arguments. The live repair checked the interface listen port, existing NAT rule, web panel HTTP 200 and a stable restart counter; an actual remote client tunnel was not tested.
