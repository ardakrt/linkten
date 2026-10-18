# Performance operations

Akış keeps two general processing workers and one reserved worker for interactive
metadata inspection. The reserved worker does not accept automatic video downloads
or audio previews. All workers share the bounded, member-aware queue and existing
admission limits. Automatic downloads keep using the general workers.

The current card and queue share an in-memory, 650 ms account snapshot. Visible
polling uses 750 ms during inspection, 1 second during preparation and 1.2 seconds
for the queue. Background polling uses 5 seconds, with an immediate refresh on
return. POST requests and authentication changes invalidate snapshots. No account
or job data is stored in the service worker cache.

## Reuse and retention

Fresh extractor metadata may be copied between jobs owned by the same member for
up to 5 minutes. The original modification time is preserved so copying does not
extend signed URL validity. Existing expired-source refresh remains in place.

After the member chooses a quality, a matching completed video or audio file may
be hard-linked to the new job instead of transferred again. Owner, video identity,
quality, output mode, iOS compatibility, clipping and expiration must match. The
new job inherits the original file deadline. Different members never share files.
Deleting one job does not invalidate another job's hard link. Logical per-member
quota accounting remains conservative and counts each job.

## Transfer profiles

The service reads these optional environment settings, independently for each
platform, with no application code changes:

- `DOWNLOAD_YOUTUBE_FRAGMENTS` and `DOWNLOAD_YOUTUBE_CHUNK_MIB`
- `DOWNLOAD_INSTAGRAM_FRAGMENTS` and `DOWNLOAD_INSTAGRAM_CHUNK_MIB`
- `DOWNLOAD_TIKTOK_FRAGMENTS` and `DOWNLOAD_TIKTOK_CHUNK_MIB`
- `DOWNLOAD_X_FRAGMENTS` and `DOWNLOAD_X_CHUNK_MIB`

Defaults remain 10 fragments and 10 MiB HTTP chunks. Fragments are bounded to 1–16
and chunks to 1–10 MiB. Invalid values fall back to defaults. Fragment concurrency
only affects formats that actually use the corresponding fragment downloader.
Compare repeated, uncached transfers at the same resolution and output mode
before changing a profile; one small video is not a throughput benchmark.

## Disk work

The per-file limit is 2 GiB (2,147,483,648 bytes). The member quota is 8 GiB,
including temporary files. Starting work requires 9 GiB free, allowing room for
two transfers and their merge files plus a 1 GiB reserve. The 30-minute duration
limit and 1-hour output retention remain unchanged.

Progress output is limited to two updates per second. Log tails are reread only
when they change, at most approximately once per 300 ms. Temporary directory size
checks run every 500 ms, while cancellation and process-exit checks keep their
100 ms cadence. Existing final file limits and member quota checks remain active.
Unchanged SQLite job snapshots no longer replace the same row or generate a row
write. Matching outputs use hard links rather than full file copies.

Keep a single Gunicorn worker process while the scheduler and job dictionary are
process-local. Adding Gunicorn processes requires shared scheduling and state
coordination first. Finished files should continue to use authenticated Nginx
internal redirects and sendfile.

## Checks

Run Python test modules in separate processes, with the application's Flask
environment. The extractor worker test additionally needs
`EXTRACTOR_TEST_PYTHON` pointing to the yt-dlp Python environment. Test cookie paths
must point to disposable files, not production credentials.

`tests/test_performance.py` covers private reuse, fixed deadlines, metadata ages,
reserved queue capacity, profile bounds and unchanged snapshot writes.
`tests/test_pipeline.py` covers end-to-end reuse while retaining quality selection.
`node tests/test_polling_browser.cjs` checks shared requests, background cadence,
foreground refresh and cancellation invalidation with fixture APIs. Real platform
access must be checked separately; none of these changes bypass platform gates.
