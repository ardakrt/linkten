# Progressive downloads — v32

**Removed at user request on 2026-10-15.** The v33 deployment restores complete-file
preparation followed by a manual attachment download. The streaming worker,
route and automatic browser transfers are no longer installed. Existing membership,
history, branding and icons remain intact. Rollback backup:
`/opt/backups/akis-remove-stream32-20261015-190802`.

Removal verification: 9 pipeline tests passed; live public-origin MP4 download
completed successfully, stale progressive requests were ignored and `/stream`
returned 404. The disposable verification member was deleted afterward.

The remainder records the historical v32 implementation and its tests.

Deployed on 2026-10-15 to https://video.ardakaratas.com.tr/indir/.

Selecting quality requests progressive preparation. The panel opens a native
attachment transfer as soon as append-only output exists. No full-file JavaScript
buffer is used. MP4 uses fragmented output; MP3 encodes while receiving its source.
FFmpeg reads local pipes only. Native yt-dlp children retain the HTTP destination
guard and service egress restrictions. All subprocesses share a cancellable group.

## Evidence

- Full regression suite: 72 tests passed in 89.071 seconds.
- After compatibility fallback: 7 streaming tests passed; 9 pipeline tests passed.
- Real source pipeline at 384K/sec: MP4 first bytes 0.81 s, completion 6.02 s;
  MP3 first bytes 0.70 s, completion 1.10 s.
- Two-input pipeline fixture using separate guarded source processes: first bytes
  0.81 s, completion 4.31 s. This is a synthetic split of a public TikTok source,
  not a successful YouTube extraction.
- Final public-origin authenticated test: first bytes 0.72 s while API status
  remained `downloading`; all 2,001,512 transferred bytes matched the completed
  file by SHA-256.
- Browser: selecting 1280p automatically produced an MP4 in Windows Downloads.
  Downloaded SHA-256 matched the server file. No browser console errors.
- Owner isolation, session revocation, Range rejection, failed-pipeline abort,
  connection cleanup, partial-transfer byte metering and zero-output fallback
  are covered by streaming tests.
- Temporary member, its jobs, local test download and credential file removed.

## Limits and recovery

- Browsers may require download permission; a manual transfer link is shown while
  output is available, and the finished attachment remains available afterward.
- Growing-file delivery has no Content-Length or resume support. Once finished,
  the existing Nginx attachment path still supports normal conditional/Range reads.
- At most two growing-file HTTP responses run concurrently, preserving two of the
  four application threads for API requests. Other jobs still finish on the server.
- A source that cannot be muxed from a pipe falls back to buffered preparation
  only if it has produced no output. A sent prefix is never silently replaced.
- YouTube extraction remains externally blocked by bot verification. This change
  does not repair that restriction. iPhone/Safari download behavior is unverified.
- Backup: `/opt/backups/akis-stream32-20261015-190018`.
- Final fallback update backup: `/opt/backups/akis-stream32-fallback-20261015-190330`.
- Only downloader files and the video virtual host's download-log matcher changed.

![Browser verification](stream32-browser.png)
