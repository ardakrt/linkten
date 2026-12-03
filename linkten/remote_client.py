"""Oracle-side client for dispatching media inspection/downloads to the AWS worker."""
import json
from pathlib import Path
import re
import shutil
import time
import urllib.error
import urllib.request

from .media import download_details, extension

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

    def enabled(self):
        return bool(self.base_url and self.token)

    def _headers(self, extra=None):
        headers = {'Authorization': 'Bearer ' + self.token}
        if extra:
            headers.update(extra)
        return headers

    def _request_json(self, method, path, payload=None, timeout=10.0):
        data = json.dumps(payload, ensure_ascii=False).encode('utf-8') if payload is not None else None
        headers = self._headers({'Content-Type': 'application/json'} if data is not None else None)
        req = urllib.request.Request(self.base_url + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.status, json.loads(resp.read().decode('utf-8'))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode('utf-8', 'replace')
            try:
                parsed = json.loads(body)
            except ValueError:
                parsed = {'error': body}
            return exc.code, parsed
        except (OSError, urllib.error.URLError, TimeoutError, ValueError) as exc:
            raise RemoteWorkerUnavailable(str(exc)) from exc

    def _download_artifact(self, job_id, fname, dest_path, timeout=180.0):
        req = urllib.request.Request(
            f'{self.base_url}/worker/jobs/{job_id}/artifact/{fname}',
            method='GET',
            headers=self._headers(),
        )
        tmp = dest_path.with_name(dest_path.name + '.remote.tmp')
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp, tmp.open('wb') as out:
                shutil.copyfileobj(resp, out, length=256 * 1024)
            tmp.chmod(0o640)
            tmp.replace(dest_path)
        except Exception:
            tmp.unlink(missing_ok=True)
            raise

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
            is_guest = str(job.get('owner') or '').startswith('guest:')
            ephemeral_cookies = ctx._ephemeral_cookies.get(job_id)
            job_snapshot = {
                k: v for k, v in job.items()
                if not k.startswith('_') or k in (
                    '_cache_key', '_no_reuse', '_photo_choice', '_shortcut_auto_mode',
                    '_exact_menu', '_deferred_choice', '_deferred_mode',
                    '_deferred_shortcut_short', '_deferred_watermark',
                    '_photo_retry_target', '_tiktok_is_photo', '_tiktok_probing',
                    '_resolved_youtube_url', '_matched_youtube_id', '_spotify_candidates',
                    '_collection_audio', '_preview_video', '_started',
                )
            }
            if action == 'inspect' and job_snapshot.get('auto_prepare'):
                job_snapshot['_oracle_auto_prepare'] = True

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

        oci_prep = None
        write_url = None
        expires = time.time() + ctx.TTL
        if action == 'download' and ctx.oci_downloads is not None and not job_snapshot.get('media_type') == 'image':
            fname = 'video.' + extension(job_snapshot)
            oci_prep = ctx.oci_downloads.prepare_remote_upload(job_id, fname, expires)
            if oci_prep:
                write_url = oci_prep['write_url']

        payload = {
            'job_id': job_id,
            'action': action,
            'is_guest': is_guest,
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
        if code >= 500 or code in (401, 403, 404):
            if oci_prep:
                ctx.oci_downloads.abort_remote_upload(oci_prep['name'], oci_prep['write_par_id'])
            raise RemoteWorkerUnavailable(f'Remote worker rejected submission ({code}): {resp}')
        if code != 202:
            if oci_prep:
                ctx.oci_downloads.abort_remote_upload(oci_prep['name'], oci_prep['write_par_id'])
            raise ValueError(resp.get('error') or 'Uzak işleyici isteği reddetti.')

        # Track cancellation and stream live progress back into Oracle's job dictionary.
        cancel_sent = False
        poll_deadline = time.monotonic() + (180.0 if action in ('inspect', 'preview') else 1500.0)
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

                poll_code, remote = self._request_json('GET', f'/worker/jobs/{job_id}?wait=1.5', timeout=10.0)
                if poll_code == 404:
                    raise RemoteWorkerUnavailable('Remote job state disappeared')
                if poll_code != 200:
                    raise RemoteWorkerUnavailable(f'Remote poll failed ({poll_code})')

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
                        if action == 'inspect' and rstatus == 'inspecting':
                            job['status'] = 'inspecting'
                        elif action == 'download' and rstatus == 'downloading':
                            job['status'] = 'downloading'
                        ctx.state.save(job)
                if rstatus not in ctx.ACTIVE:
                    break
        except Exception:
            if oci_prep and not cancel_sent:
                ctx.oci_downloads.abort_remote_upload(oci_prep['name'], oci_prep['write_par_id'])
            if action in ('download', 'photos', 'preview'):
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
        for fname in artifacts:
            if not isinstance(fname, str) or not SAFE_ARTIFACT_RE.fullmatch(fname):
                raise RemoteWorkerUnavailable('Invalid remote artifact name')
            dest = directory / fname
            self._download_artifact(job_id, fname, dest, timeout=300.0)
            downloaded_files.append(dest)
        if downloaded_files:
            ctx._grant_nginx_access(directory, *downloaded_files)

        # Apply updated metadata fields
        sync_fields = (
            'title', 'duration', 'chapters', 'subtitles', 'clip_start', 'clip_end',
            'subtitle_lang', 'subtitle_mode', 'subtitle_file', 'sponsorblock',
            'audio_format', 'loudnorm', 'embed_cover', 'thumbnail', 'qualities', 'quality_labels', 'max_height',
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
                ctx.accounts.finish_job(job_id, 'complete', job)
                ctx.clear_ephemeral_cookies(job_id)
                self.cleanup_job(job_id)
                return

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
                elif job.get('auto_prepare') or remote.get('auto_prepare'):
                    if not (job.get('spotify_kind') in ('playlist', 'album')):
                        from .download_settings import settings as download_settings
                        job.update(download_settings(job, job.get('duration') or 0))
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
            if should_chain:
                ctx.process(job_id, next_action)
            return

        if action in ('download', 'photos'):
            oci_ready = False
            size_val = int(remote.get('size') or 0)
            if remote.get('_oci_uploaded') and oci_prep:
                if ctx.oci_downloads.complete_remote_upload(job_id, oci_prep['name'], oci_prep['write_par_id'], size_val, expires):
                    oci_ready = True
                else:
                    raise ValueError('Dosya depolama alanına kaydedilemedi. Tekrar dene.')
            elif oci_prep:
                ctx.oci_downloads.abort_remote_upload(oci_prep['name'], oci_prep['write_par_id'])
                if downloaded_files:
                    mimetype, _, disposition = download_details(job)
                    ctx.oci_downloads.upload(job_id, downloaded_files[0], expires, mimetype, disposition)

            with ctx.lock:
                ctx.check_job_access(job)
                for f in sync_fields:
                    if f in remote and remote[f] is not None:
                        job[f] = remote[f]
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
            ctx.accounts.finish_job(job_id, 'complete', job)
            ctx.clear_ephemeral_cookies(job_id)
            self.cleanup_job(job_id)
