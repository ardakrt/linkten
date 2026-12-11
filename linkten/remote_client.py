"""Oracle-side client for dispatching media inspection/downloads to the AWS worker."""
from concurrent.futures import ThreadPoolExecutor
import hmac
import http.client
import json
import os
from pathlib import Path
import queue
import re
import threading
import time
import urllib.parse

from .media import download_details, extension, prepack_photos_zip
from . import spotify_media
from .url_rules import is_youtube_playlist_url

SAFE_ARTIFACT_RE = re.compile(r'^(video\.(?:mp4|mp3|m4a|opus|flac|wav)|subtitle\.(?:srt|vtt)|photo-[0-9]+\.jpg|sample(?:-[0-9]+)?\.mp3)$')


class RemoteWorkerUnavailable(Exception):
    """Raised when the AWS worker tunnel is down or rejects new work before start."""


def _read_optional_json(path):
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError):
        return None


class RemoteWorkerClient:
    def __init__(self, base_url, token, logger):
        self.base_url = base_url.rstrip('/')
        self.token = token.strip()
        self.logger = logger
        parsed = urllib.parse.urlsplit(self.base_url)
        self._scheme = (parsed.scheme or 'http').lower()
        self._host = parsed.hostname or ''
        self._port = parsed.port or (443 if self._scheme == 'https' else 80)
        self._base_path = parsed.path.rstrip('/')
        self._pool = []
        self._pool_lock = threading.Lock()
        self._pool_max = 8

    def enabled(self):
        if not (self.base_url and self.token and self._host):
            return False
        if self._scheme == 'https':
            return True
        if self._scheme == 'http' and self._host.lower() in ('127.0.0.1', 'localhost', '::1'):
            return True
        return os.environ.get('AKIS_ALLOW_INSECURE_REMOTE_WORKER') == '1'

    def _headers(self, extra=None):
        headers = {
            'Authorization': 'Bearer ' + self.token,
            'Connection': 'keep-alive',
        }
        if extra:
            headers.update(extra)
        return headers

    def _new_conn(self, timeout):
        cls = http.client.HTTPSConnection if self._scheme == 'https' else http.client.HTTPConnection
        return cls(self._host, self._port, timeout=timeout)

    def _borrow_conn(self, timeout):
        now = time.monotonic()
        with self._pool_lock:
            while self._pool:
                conn, last_used = self._pool.pop()
                if now - last_used > 45.0 or conn.sock is None:
                    try:
                        conn.close()
                    except OSError:
                        pass
                    continue
                conn.timeout = timeout
                try:
                    conn.sock.settimeout(timeout)
                except OSError:
                    try:
                        conn.close()
                    except OSError:
                        pass
                    continue
                return conn, True
        return self._new_conn(timeout), False

    def _return_conn(self, conn):
        if conn.sock is None:
            return
        with self._pool_lock:
            if len(self._pool) >= self._pool_max:
                try:
                    conn.close()
                except OSError:
                    pass
                return
            self._pool.append((conn, time.monotonic()))

    def _request_json(self, method, path, payload=None, timeout=10.0):
        data = json.dumps(payload, ensure_ascii=False).encode('utf-8') if payload is not None else None
        headers = self._headers({'Content-Type': 'application/json'} if data is not None else None)
        target_path = self._base_path + path
        for attempt in range(2):
            conn, reused = self._borrow_conn(timeout)
            try:
                conn.request(method, target_path, body=data, headers=headers)
                resp = conn.getresponse()
                max_json_resp = 16 * 1024 * 1024
                raw = resp.read(max_json_resp + 1)
                if len(raw) > max_json_resp:
                    conn.close()
                    raise RemoteWorkerUnavailable('Remote worker JSON response exceeded 16 MiB')
                status = resp.status
                will_close = resp.will_close
                if will_close:
                    conn.close()
                else:
                    self._return_conn(conn)
                text = raw.decode('utf-8', 'replace')
                try:
                    parsed = json.loads(text) if text else {}
                except ValueError:
                    if 200 <= status < 300:
                        raise
                    parsed = {'error': text}
                return status, parsed
            except (http.client.RemoteDisconnected, http.client.BadStatusLine, ConnectionResetError, BrokenPipeError, ConnectionRefusedError) as exc:
                try:
                    conn.close()
                except OSError:
                    pass
                if attempt == 0 and (reused or method == 'GET'):
                    if not reused:
                        time.sleep(0.4)
                    continue
                raise RemoteWorkerUnavailable(str(exc)) from exc
            except (http.client.HTTPException, OSError, TimeoutError, ValueError) as exc:
                try:
                    conn.close()
                except OSError:
                    pass
                raise RemoteWorkerUnavailable(str(exc)) from exc

    def _download_artifact(self, job_id, fname, dest_path, timeout=180.0):
        target_path = f'{self._base_path}/worker/jobs/{job_id}/artifact/{fname}'
        headers = self._headers()
        tmp = dest_path.with_name(dest_path.name + '.remote.tmp')
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        for attempt in range(2):
            conn, reused = self._borrow_conn(timeout)
            try:
                conn.request('GET', target_path, headers=headers)
                resp = conn.getresponse()
                if resp.status != 200:
                    resp.read()
                    if resp.will_close:
                        conn.close()
                    else:
                        self._return_conn(conn)
                    raise RemoteWorkerUnavailable(f'Remote artifact failed ({resp.status})')
                max_artifact_bytes = 2 * 1024 * 1024 * 1024 + 32 * 1024 * 1024
                written_bytes = 0
                with tmp.open('wb') as out:
                    while True:
                        chunk = resp.read(256 * 1024)
                        if not chunk:
                            break
                        written_bytes += len(chunk)
                        if written_bytes > max_artifact_bytes:
                            conn.close()
                            raise RemoteWorkerUnavailable('Remote artifact exceeded maximum allowed size')
                        out.write(chunk)
                if resp.will_close:
                    conn.close()
                else:
                    self._return_conn(conn)
                tmp.chmod(0o640)
                tmp.replace(dest_path)
                return
            except (http.client.RemoteDisconnected, http.client.BadStatusLine, ConnectionResetError, BrokenPipeError) as exc:
                tmp.unlink(missing_ok=True)
                try:
                    conn.close()
                except OSError:
                    pass
                if reused and attempt == 0:
                    continue
                raise RemoteWorkerUnavailable(str(exc)) from exc
            except Exception as exc:
                tmp.unlink(missing_ok=True)
                try:
                    conn.close()
                except OSError:
                    pass
                if isinstance(exc, RemoteWorkerUnavailable):
                    raise
                raise RemoteWorkerUnavailable(str(exc)) from exc

    def cleanup_job(self, job_id):
        try:
            self._request_json('DELETE', f'/worker/jobs/{job_id}', timeout=5.0)
        except RemoteWorkerUnavailable:
            pass

    def cancel_job(self, job_id):
        try:
            self._request_json('POST', f'/worker/jobs/{job_id}/cancel', payload={}, timeout=3.0)
        except RemoteWorkerUnavailable:
            pass

    def health(self):
        try:
            code, data = self._request_json('GET', '/health', timeout=2.5)
            return code == 200 and bool(data.get('ok')), data
        except RemoteWorkerUnavailable:
            return False, None

    def run_job(self, ctx, job, job_id, directory, action):
        """Submit a job phase to the AWS worker, sync live progress, and retrieve OCI or artifacts."""
        if not self.enabled():
            raise RemoteWorkerUnavailable('Remote worker not configured')

        with ctx.lock:
            raw_owner = str(job.get('owner') or '')
            is_guest = raw_owner.startswith('guest:')
            ephemeral_cookies = ctx._ephemeral_cookies.get(job_id)
            owner_is_plus = (
                False if is_guest
                else bool(callable(getattr(ctx, 'is_vip_owner', None)) and ctx.is_vip_owner(raw_owner))
            )
            owner_disk_lim = (
                getattr(ctx, 'GUEST_DISK_BYTES', 500 * 1024 * 1024) if is_guest
                else (
                    ctx.member_disk_limit(raw_owner)
                    if callable(getattr(ctx, 'member_disk_limit', None))
                    else getattr(ctx, 'MEMBER_DISK_BYTES', getattr(ctx, 'MAX_BYTES', 2 * 1024 ** 3))
                )
            )
            owner_file_lim = (
                getattr(ctx, 'GUEST_DISK_BYTES', 500 * 1024 * 1024) if is_guest
                else (
                    ctx.owner_max_file_bytes(raw_owner)
                    if callable(getattr(ctx, 'owner_max_file_bytes', None))
                    else getattr(ctx, 'MAX_BYTES', 2 * 1024 ** 3)
                )
            )
            if not isinstance(owner_disk_lim, (int, float)):
                owner_disk_lim = 2 * 1024 ** 3
            if not isinstance(owner_file_lim, (int, float)):
                owner_file_lim = 2 * 1024 ** 3
            owner_dur_lim = (
                getattr(ctx, 'GUEST_MAX_DURATION', 900) if is_guest
                else (
                    ctx.owner_max_duration(raw_owner)
                    if callable(getattr(ctx, 'owner_max_duration', None))
                    else getattr(ctx, 'MEMBER_MAX_DURATION', 2700)
                )
            )
            job_snapshot = {
                k: v for k, v in job.items()
                if not k.startswith('_') or k in (
                    '_cache_key', '_no_reuse', '_photo_choice', '_shortcut_auto_mode',
                    '_exact_menu', '_deferred_choice', '_deferred_mode',
                    '_deferred_shortcut_short', '_deferred_watermark',
                    '_photo_retry_target', '_tiktok_is_photo', '_tiktok_probing',
                    '_resolved_youtube_url', '_matched_youtube_id', '_spotify_candidates',
                    '_music_search_track', '_collection_audio', '_preview_video', '_started',
                )
            }
            if action == 'inspect' and job_snapshot.get('auto_prepare'):
                job_snapshot['_oracle_auto_prepare'] = True

        hmac_key = (str(getattr(getattr(ctx, 'app', None), 'secret_key', '') or '') or self.token).encode('utf-8')
        owner_prefix = 'guest:' if is_guest else 'member:'
        owner_tag = owner_prefix + hmac.new(hmac_key, raw_owner.encode('utf-8'), 'sha256').hexdigest()[:32]

        sidecars = {}
        sidecar_specs = [
            ('source_entries', 'source-entries.json'),
            ('source_photos', 'source-photos.json'),
            ('source_photo_music', 'source-photo-music.json'),
            ('spotify_track', 'spotify-track.json'),
            ('spotify_collection', 'spotify-collection.json'),
        ]
        if action in ('download', 'preview'):
            sidecar_specs.append(('source_info', 'source.info.json'))
        for key, fname in sidecar_specs:
            val = _read_optional_json(directory / fname)
            if val is not None:
                sidecars[key] = val

        st_track = sidecars.get('spotify_track')
        if isinstance(st_track, dict) and st_track.get('id') and not job_snapshot.get('_matched_youtube_id'):
            cached_match = spotify_media.get_cached_match(ctx.DATA, st_track['id'])
            if cached_match and cached_match.get('youtube_id'):
                job_snapshot['_matched_youtube_id'] = cached_match['youtube_id']
                job_snapshot['_resolved_youtube_url'] = f"https://www.youtube.com/watch?v={cached_match['youtube_id']}" 

        oci_prep = None
        write_url = None
        expires = time.time() + ctx.TTL
        raw_url = str(job_snapshot.get('url') or '')
        sp_parsed = spotify_media.parse_spotify_url(raw_url) if job_snapshot.get('platform') == 'Spotify' else None
        is_spotify_collection = bool(sp_parsed and sp_parsed[0] in ('playlist', 'album'))
        is_photo_candidate = bool(
            job_snapshot.get('photo_post')
            or job_snapshot.get('_tiktok_is_photo')
            or job_snapshot.get('_photo_retry_target') == 'photos'
            or '/photo/' in urllib.parse.urlsplit(raw_url).path
        )
        upfront_auto_chain = (
            action == 'inspect'
            and bool(job_snapshot.get('auto_prepare'))
            and not is_photo_candidate
            and not is_spotify_collection
            and not job_snapshot.get('_music_search_track')
            and not is_youtube_playlist_url(raw_url)
        )
        oci_active = ctx.oci_downloads is not None and getattr(ctx.oci_downloads, 'enabled', lambda: True)()
        if (
            (action == 'download' or upfront_auto_chain)
            and oci_active
            and job_snapshot.get('media_type') != 'image'
            and job_snapshot.get('_photo_retry_target') != 'photos'
        ):
            fname = 'video.' + extension(job_snapshot)
            oci_prep = ctx.oci_downloads.prepare_remote_upload(job_id, fname, expires)
            if oci_prep:
                write_url = oci_prep['write_url']
                if upfront_auto_chain:
                    job_snapshot['_remote_auto_chain'] = True

        payload = {
            'job_id': job_id,
            'action': action,
            'is_guest': is_guest,
            'owner_tag': owner_tag,
            'quotas': {
                'is_plus': owner_is_plus,
                'disk_limit': int(owner_disk_lim),
                'max_file_bytes': int(owner_file_lim),
                'max_duration': int(owner_dur_lim),
            },
            'job': job_snapshot,
            'sidecars': sidecars,
            'ephemeral_cookies': ephemeral_cookies,
            'write_url': write_url,
        }

        try:
            code, resp = self._request_json('POST', '/worker/jobs', payload=payload, timeout=8.0)
        except RemoteWorkerUnavailable:
            if oci_prep:
                ctx.oci_downloads.abort_remote_upload(oci_prep['name'], oci_prep['write_par_id'])
            raise
        if code >= 500 or code in (401, 403, 404, 409, 413):
            if oci_prep:
                ctx.oci_downloads.abort_remote_upload(oci_prep['name'], oci_prep['write_par_id'])
            raise RemoteWorkerUnavailable(f'Remote worker rejected submission ({code}): {resp}')
        if code != 202:
            if oci_prep:
                ctx.oci_downloads.abort_remote_upload(oci_prep['name'], oci_prep['write_par_id'])
            raise ValueError(resp.get('error') or 'Uzak işleyici isteği reddetti.')

        # Track cancellation and stream live progress back into Oracle's job dictionary.
        cancel_sent = False
        poll_errors = 0
        poll_deadline = time.monotonic() + (180.0 if (action in ('inspect', 'preview') and not job_snapshot.get('_remote_auto_chain')) else 1500.0)
        try:
            while True:
                if time.monotonic() > poll_deadline:
                    self.cancel_job(job_id)
                    raise ctx.TransientError('Uzak işleyici zaman aşımına uğradı. Tekrar deneyebilirsin.', 'remote_timeout')
                should_cancel = False
                with ctx.lock:
                    if job.get('cancel_requested') and not cancel_sent:
                        cancel_sent = True
                        should_cancel = True
                if should_cancel:
                    self.cancel_job(job_id)
                    if oci_prep:
                        ctx.oci_downloads.abort_remote_upload(oci_prep['name'], oci_prep['write_par_id'])
                    raise ctx.Cancelled()

                try:
                    poll_code, remote = self._request_json('GET', f'/worker/jobs/{job_id}?wait=3.0', timeout=10.0)
                except RemoteWorkerUnavailable:
                    poll_errors += 1
                    if poll_errors > 2 or time.monotonic() >= poll_deadline:
                        raise
                    sleep_until = min(poll_deadline, time.monotonic() + 0.6)
                    while time.monotonic() < sleep_until:
                        with ctx.lock:
                            if job.get('cancel_requested') or job_id not in ctx.jobs:
                                cancel_sent = True
                                self.cancel_job(job_id)
                                if oci_prep:
                                    ctx.oci_downloads.abort_remote_upload(oci_prep['name'], oci_prep['write_par_id'])
                                raise ctx.Cancelled()
                        time.sleep(0.1)
                    continue
                if poll_code == 404:
                    with ctx.lock:
                        cancelled_locally = bool(
                            job.get('cancel_requested')
                            or job.get('dismiss_requested')
                            or job_id not in ctx.jobs
                        )
                    if cancelled_locally:
                        cancel_sent = True
                        if oci_prep:
                            ctx.oci_downloads.abort_remote_upload(oci_prep['name'], oci_prep['write_par_id'])
                        raise ctx.Cancelled()
                    raise RemoteWorkerUnavailable('Remote job state disappeared')
                if poll_code >= 500:
                    poll_errors += 1
                    if poll_errors > 2 or time.monotonic() >= poll_deadline:
                        raise RemoteWorkerUnavailable(f'Remote poll failed ({poll_code})')
                    time.sleep(0.6)
                    continue
                if poll_code != 200:
                    raise RemoteWorkerUnavailable(f'Remote poll failed ({poll_code})')
                poll_errors = 0

                if action == 'preview':
                    pstat = remote.get('preview_status')
                    if pstat in ('queued', 'preparing'):
                        with ctx.lock:
                            job['preview_status'] = pstat
                            ctx.state.save(job)
                        continue
                    if pstat == 'error':
                        raise ValueError(remote.get('preview_error') or 'Ses örneği hazırlanamadı.')
                    break

                rstatus = remote.get('status')
                with ctx.lock:
                    ctx.check_job_access(job)
                    for field in ('phase', 'progress', 'speed', 'eta', 'downloaded_bytes', 'total_bytes'):
                        if field in remote:
                            job[field] = remote[field]
                    if rstatus in ('queued', 'inspecting', 'downloading'):
                        if action == 'inspect' and rstatus in ('inspecting', 'downloading'):
                            job['status'] = rstatus
                        elif action == 'download' and rstatus == 'downloading':
                            job['status'] = 'downloading'
                        ctx.state.save(job)
                if rstatus not in ctx.ACTIVE:
                    break
        except Exception:
            if oci_prep and not cancel_sent:
                ctx.oci_downloads.abort_remote_upload(oci_prep['name'], oci_prep['write_par_id'])
            if action in ('inspect', 'download', 'photos', 'preview') or job_snapshot.get('_remote_auto_chain'):
                self.cleanup_job(job_id)
            raise

        # Finalize result on Oracle
        if action == 'preview':
            artifacts = remote.get('artifacts') or []
            preview_dir = directory / 'preview'
            for fname in artifacts:
                if not isinstance(fname, str) or not SAFE_ARTIFACT_RE.fullmatch(fname):
                    raise RemoteWorkerUnavailable('Invalid remote preview artifact name')
                self._download_artifact(job_id, fname, preview_dir / fname, timeout=45.0)
            with ctx.lock:
                ready_list = list(job.get('_ready_previews') or [])
                target_v = int(job.get('_preview_video') or job.get('selected_video') or 1)
                if target_v not in ready_list:
                    ready_list.append(target_v)
                job.update(preview_status='ready', preview_error=None, _ready_previews=ready_list)
            self.cleanup_job(job_id)
            return

        rstatus = remote.get('status')
        if rstatus == 'cancelled':
            if oci_prep:
                ctx.oci_downloads.abort_remote_upload(oci_prep['name'], oci_prep['write_par_id'])
            self.cleanup_job(job_id)
            raise ctx.Cancelled()

        if rstatus == 'error':
            if oci_prep:
                ctx.oci_downloads.abort_remote_upload(oci_prep['name'], oci_prep['write_par_id'])
            self.cleanup_job(job_id)
            err_msg = remote.get('error') or 'İşlem tamamlanamadı.'
            err_code = remote.get('error_code') or 'processing_failed'
            err_kind = remote.get('error_kind') or 'permanent'
            if remote.get('upgrade'):
                raise ctx.JoinPrompt(err_msg)
            if err_kind == 'size_limit':
                raise ctx.SizeLimitError(err_msg)
            if err_kind == 'transient':
                raise ctx.TransientError(err_msg, err_code)
            raise ctx.DownloadError(err_msg, err_code)

        # Sync any Spotify YouTube match discovered by AWS back into Oracle's cache ONLY when metadata is verified
        sp_track_local = _read_optional_json(directory / 'spotify-track.json') or (remote.get('sidecars') or {}).get('spotify_track')
        if (
            isinstance(sp_track_local, dict)
            and sp_track_local.get('verified') is True
            and sp_track_local.get('id')
            and remote.get('_matched_youtube_id')
            and re.fullmatch(r'[A-Za-z0-9_-]{11}', str(remote.get('_matched_youtube_id') or ''))
        ):
            spotify_media.save_cached_match(
                ctx.DATA,
                sp_track_local['id'],
                remote['_matched_youtube_id'],
                yt_title=remote.get('title') or sp_track_local.get('title') or '',
                duration=remote.get('duration') or sp_track_local.get('duration'),
            )

        # Save sidecars returned from inspect
        for key, fname in (
            ('source_entries', 'source-entries.json'),
            ('source_photos', 'source-photos.json'),
            ('source_photo_music', 'source-photo-music.json'),
            ('spotify_track', 'spotify-track.json'),
            ('spotify_collection', 'spotify-collection.json'),
        ):
            val = (remote.get('sidecars') or {}).get(key)
            if val is not None:
                p = directory / fname
                p.write_text(json.dumps(val, ensure_ascii=False), encoding='utf-8')
                p.chmod(0o600)

        # Download any artifacts produced on AWS (images or non-OCI fallback video/audio)
        artifacts = remote.get('artifacts') or []
        downloaded_files = []
        valid_fnames = []
        for fname in artifacts:
            if not isinstance(fname, str) or not SAFE_ARTIFACT_RE.fullmatch(fname):
                raise RemoteWorkerUnavailable('Invalid remote artifact name')
            valid_fnames.append(fname)
        if len(valid_fnames) > 1:
            with ThreadPoolExecutor(max_workers=min(4, len(valid_fnames))) as pool:
                futures = [
                    (directory / fname, pool.submit(self._download_artifact, job_id, fname, directory / fname, timeout=300.0))
                    for fname in valid_fnames
                ]
                for dest, fut in futures:
                    fut.result()
                    downloaded_files.append(dest)
        else:
            for fname in valid_fnames:
                dest = directory / fname
                self._download_artifact(job_id, fname, dest, timeout=300.0)
                downloaded_files.append(dest)
        if downloaded_files:
            ctx._grant_nginx_access(directory, *downloaded_files)

        # Validate structured fields returned from remote worker before merging into Oracle job state
        if isinstance(remote, dict):
            res_yt = remote.get('_resolved_youtube_url')
            if res_yt is not None and (
                not isinstance(res_yt, str)
                or not re.fullmatch(r'https://www\.youtube\.com/watch\?v=[A-Za-z0-9_-]{11}', res_yt)
            ):
                remote.pop('_resolved_youtube_url', None)
            matched_yt = remote.get('_matched_youtube_id')
            if matched_yt is not None and (
                not isinstance(matched_yt, str)
                or not re.fullmatch(r'[A-Za-z0-9_-]{11}', matched_yt)
            ):
                remote.pop('_matched_youtube_id', None)
            raw_items = remote.get('items')
            if raw_items is not None:
                if isinstance(raw_items, list):
                    remote['items'] = [
                        it for it in raw_items[:20]
                        if isinstance(it, dict)
                        and type(it.get('index')) is int
                        and 0 <= it['index'] < 20
                    ]
                else:
                    remote.pop('items', None)
            r_thumb = remote.get('thumbnail')
            if r_thumb is not None and (not isinstance(r_thumb, str) or not r_thumb.startswith('https://') or len(r_thumb) > 2048):
                remote.pop('thumbnail', None)
            if remote.get('mode') not in (None, 'video', 'audio'):
                remote.pop('mode', None)
            if remote.get('audio_format') not in (None, 'mp3', 'm4a', 'opus', 'flac', 'wav'):
                remote.pop('audio_format', None)
            if remote.get('clip_format') not in (None, 'mp4', 'gif', 'webp'):
                remote.pop('clip_format', None)
            r_sub = remote.get('subtitle_file')
            if r_sub is not None and (not isinstance(r_sub, str) or not re.fullmatch(r'subtitle\.(?:srt|vtt)', r_sub)):
                remote.pop('subtitle_file', None)
            r_qual = remote.get('quality')
            if r_qual is not None and r_qual not in ('best', 'lossless') and not (type(r_qual) is int and 1 <= r_qual <= 8192):
                remote.pop('quality', None)
            r_size = remote.get('size')
            raw_ctx_max = getattr(ctx, 'MAX_BYTES', owner_file_lim)
            effective_max_size = max(
                int(raw_ctx_max) if isinstance(raw_ctx_max, (int, float)) else int(owner_file_lim),
                int(owner_file_lim),
            )
            if r_size is not None and (type(r_size) is not int or r_size < 0 or r_size > effective_max_size):
                remote.pop('size', None)

        # Apply updated metadata fields
        sync_fields = (
            'title', 'duration', 'chapters', 'subtitles', 'audio_tracks', 'clip_start', 'clip_end',
            'subtitle_lang', 'subtitle_mode', 'subtitle_file', 'sponsorblock',
            'sponsorblock_segments', 'sponsorblock_removed_seconds',
            'audio_format', 'loudnorm', 'embed_cover', 'mute_audio', 'clip_format', 'audio_lang',
            'thumbnail', 'qualities', 'quality_labels', 'max_height',
            'estimates', 'best_source_bytes', 'audio_available', 'audio_only', 'mode', 'quality',
            'requested_quality', 'selected_video', 'video_entries', 'photo_post',
            'mixed_photo_count', 'photo_music', 'media_type', 'items', 'image_count',
            'instant_qualities', 'iphone_transcoded', 'collection_video_allowed',
            'collection_platform', 'spotify_kind', 'spotify_owner', 'spotify_total',
            'spotify_tracks', 'spotify_track', 'spotify_artist', 'spotify_album',
            'spotify_source', '_resolved_youtube_url', '_matched_youtube_id', '_spotify_candidates',
        )

        if action == 'inspect':
            if remote.get('status') == 'complete' and remote.get('media_type') == 'image':
                if oci_prep:
                    ctx.oci_downloads.abort_remote_upload(oci_prep['name'], oci_prep['write_par_id'])
                with ctx.lock:
                    ctx.check_job_access(job)
                    for f in sync_fields:
                        if remote.get(f) is not None or f in ('video_entries', 'mixed_photo_count'):
                            if remote.get(f) is not None:
                                job[f] = remote[f]
                    job['timings'].update(remote.get('timings') or {})
                    job['timings']['remote_worker'] = True
                    job['timings']['total'] = round(time.monotonic() - job['_started'], 3)
                    job.update(
                        status='complete', phase='complete', progress=100,
                        size=remote.get('size') or sum(p.stat().st_size for p in downloaded_files),
                        updated=time.time(), _expires_at=time.time() + ctx.TTL,
                    )
                    ctx.state.save(job)
                if job.get('_client_version') and downloaded_files:
                    threading.Thread(
                        target=prepack_photos_zip,
                        args=(directory, len(job.get('items') or [])),
                        kwargs={'grant_acl': getattr(ctx, '_grant_nginx_access', None)},
                        daemon=True,
                    ).start()
                ctx.accounts.finish_job(job_id, 'complete', job)
                ctx.clear_ephemeral_cookies(job_id)
                self.cleanup_job(job_id)
                return

            if remote.get('status') == 'complete' and (remote.get('_oci_uploaded') or downloaded_files):
                with ctx.lock:
                    ctx.check_job_access(job)
                    for f in sync_fields:
                        if f in remote and remote[f] is not None:
                            job[f] = remote[f]
                    details_snap = dict(job)
                oci_ready = False
                size_val = int(remote.get('size') or 0)
                media_file = next((p for p in downloaded_files if p.name.startswith('video.')), None)
                if remote.get('_oci_uploaded') and oci_prep:
                    if ctx.oci_downloads.complete_remote_upload(job_id, oci_prep['name'], oci_prep['write_par_id'], size_val, expires):
                        oci_ready = True
                    else:
                        raise ValueError('Dosya depolama alanına kaydedilemedi. Tekrar dene.')
                elif oci_prep:
                    ctx.oci_downloads.abort_remote_upload(oci_prep['name'], oci_prep['write_par_id'])
                    if media_file is not None:
                        mimetype, _, disposition = download_details(details_snap)
                        oci_ready = bool(ctx.oci_downloads.upload(job_id, media_file, expires, mimetype, disposition))
                with ctx.lock:
                    ctx.check_job_access(job)
                    job['timings'].update(remote.get('timings') or {})
                    job['timings']['remote_worker'] = True
                    job['timings']['total'] = round(time.monotonic() - job['_started'], 3)
                    final_size = size_val or sum(p.stat().st_size for p in downloaded_files)
                    job.update(
                        status='complete', phase='complete', progress=100,
                        size=final_size, updated=time.time(), _expires_at=expires,
                        _oci_ready=oci_ready,
                    )
                    ctx.state.save(job)
                if oci_ready and hasattr(ctx.oci_downloads, 'presign_download_async'):
                    ctx.oci_downloads.presign_download_async(job_id, expires)
                ctx.accounts.finish_job(job_id, 'complete', job)
                ctx.clear_ephemeral_cookies(job_id)
                self.cleanup_job(job_id)
                return

            if oci_prep:
                ctx.oci_downloads.abort_remote_upload(oci_prep['name'], oci_prep['write_par_id'])

            deferred_limit_error = None
            with ctx.lock:
                ctx.check_job_access(job)
                for f in sync_fields:
                    if f in remote and remote[f] is not None:
                        job[f] = remote[f]
                job['timings'].update(remote.get('timings') or {})
                job['timings']['remote_worker'] = True
                if 'inspect' not in job['timings']:
                    job['timings']['inspect'] = round(time.monotonic() - job['_started'], 3)
                should_chain = False
                next_action = 'download'
                if job.get('photo_post') and job.get('_photo_retry_target') in ('video', 'audio') and job.get('auto_prepare'):
                    should_chain = True
                elif job.get('_deferred_choice') and not job.get('auto_prepare'):
                    def_mode = job.get('_deferred_mode', 'video')
                    labels_map = job.get('quality_labels') or {}
                    if def_mode == 'audio':
                        if not job.get('audio_available', True):
                            raise ValueError('Bu videoda indirilebilen bir ses kanalı bulunamadı.')
                        target_h = 320
                    else:
                        short_val = job.get('_deferred_shortcut_short', 'best')
                        if short_val == 'best' or not labels_map:
                            target_h = 'best'
                        else:
                            below = [labels_map[k] for k in labels_map if int(k[:-1]) <= short_val]
                            target_h = max(below) if below else min(labels_map.values())
                        est_bytes = (
                            job.get('best_source_bytes')
                            if target_h == 'best'
                            else (job.get('estimates') or {}).get('video', {}).get(str(target_h))
                        )
                        if est_bytes and est_bytes > owner_file_lim:
                            job['quality'] = target_h
                            job['mode'] = 'video'
                            deferred_limit_error = 'Seçilen kalite dosya boyutu sınırını aşıyor. Daha düşük bir kalite seç.'
                    if not deferred_limit_error:
                        from .download_settings import settings as download_settings
                        job.update(download_settings(job, job.get('duration') or 0, mode=def_mode, platform=job.get('platform')))
                        job['quality'] = target_h
                        job['mode'] = def_mode
                        job['watermark'] = bool(job.get('_deferred_watermark'))
                        job['status'] = 'downloading'
                        should_chain = True
                elif job.get('auto_prepare') or remote.get('auto_prepare'):
                    if not (job.get('spotify_kind') in ('playlist', 'album')):
                        from .download_settings import settings as download_settings
                        job.update(download_settings(job, job.get('duration') or 0, mode=job.get('mode'), platform=job.get('platform')))
                        if job.get('mode') == 'audio' and not job['audio_available']:
                            raise ValueError('Bu videoda indirilebilen bir ses kanalı bulunamadı.')
                        requested = job.get('requested_quality')
                        qualities = [q for q in (job.get('qualities') or []) if isinstance(q, int)]
                        job['quality'] = (
                            requested if job.get('mode') == 'audio'
                            else 'best' if requested == 'best'
                            else max((h for h in qualities if h <= requested), default=min(qualities) if qualities else 'best')
                        )
                        job['auto_prepare'] = True
                        job['status'] = 'downloading'
                        should_chain = True
                    else:
                        job['status'] = 'ready'
                        job['phase'] = 'ready'
                elif remote.get('status') == 'ready':
                    job['status'] = 'ready'
                    job['phase'] = 'ready'
                ctx.state.save(job)
            if deferred_limit_error:
                raise ctx.SizeLimitError(deferred_limit_error)
            if should_chain:
                enqueued = False
                on_inspect_lane = threading.current_thread() is getattr(ctx, 'inspection_thread', None)
                worker_alive = bool(getattr(ctx, 'worker_thread', None) and ctx.worker_thread.is_alive())
                if on_inspect_lane and worker_alive and hasattr(ctx, 'work'):
                    with ctx.lock:
                        try:
                            if not ctx.work.full():
                                job['status'] = 'queued'
                                job['phase'] = 'queued'
                                ctx.work.put_nowait((job_id, next_action))
                                ctx.state.save(job)
                                enqueued = True
                        except queue.Full:
                            enqueued = False
                if not enqueued:
                    ctx.process(job_id, next_action)
            return

        if action in ('download', 'photos'):
            with ctx.lock:
                ctx.check_job_access(job)
                for f in sync_fields:
                    if f in remote and remote[f] is not None:
                        job[f] = remote[f]
                details_snap = dict(job)
            oci_ready = False
            size_val = int(remote.get('size') or 0)
            media_file = next((p for p in downloaded_files if p.name.startswith('video.')), None)
            if remote.get('_oci_uploaded') and oci_prep:
                if ctx.oci_downloads.complete_remote_upload(job_id, oci_prep['name'], oci_prep['write_par_id'], size_val, expires):
                    oci_ready = True
                else:
                    raise ValueError('Dosya depolama alanına kaydedilemedi. Tekrar dene.')
            elif oci_prep:
                ctx.oci_downloads.abort_remote_upload(oci_prep['name'], oci_prep['write_par_id'])
                if media_file is not None:
                    mimetype, _, disposition = download_details(details_snap)
                    oci_ready = bool(ctx.oci_downloads.upload(job_id, media_file, expires, mimetype, disposition))

            with ctx.lock:
                ctx.check_job_access(job)
                job['timings'].update(remote.get('timings') or {})
                job['timings']['remote_worker'] = True
                job['timings']['total'] = round(time.monotonic() - job['_started'], 3)
                final_size = size_val or sum(p.stat().st_size for p in downloaded_files)
                job.update(
                    status='complete',
                    phase='complete',
                    progress=100,
                    size=final_size,
                    updated=time.time(),
                    _expires_at=expires,
                    _oci_ready=oci_ready,
                )
                ctx.state.save(job)
            if oci_ready and hasattr(ctx.oci_downloads, 'presign_download_async'):
                ctx.oci_downloads.presign_download_async(job_id, expires)
            ctx.accounts.finish_job(job_id, 'complete', job)
            ctx.clear_ephemeral_cookies(job_id)
            self.cleanup_job(job_id)
