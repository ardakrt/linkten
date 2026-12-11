"""Job exceptions, member/guest quotas, expiration checks, and job invalidation."""
import hmac
import ipaddress
import os
import shutil

from flask import jsonify, request

from . import subscriptions
from .media import extension

ACTIVE = ('queued', 'inspecting', 'downloading', 'cancelling')
MAX_BYTES = 2 * 1024 ** 3
TTL = 3600
MEMBER_PENDING = 3
SPOTIFY_MEMBER_PENDING = 90
GUEST_PENDING = 1
GUEST_IP_PENDING = 2
GUEST_GLOBAL_PENDING = 4
MEMBER_DISK_BYTES = 4 * 1024 ** 3
MEMBER_MAX_DURATION = 2700
GUEST_DISK_BYTES = 500 * 1024 * 1024
GUEST_MAX_DURATION = 900
MIN_FREE_BYTES = 4 * MAX_BYTES + 1024 ** 3  # Two transfers with merge space and a 1 GiB reserve.
INFLIGHT_VIDEO_RESERVE_BYTES = 64 * 1024 * 1024
INFLIGHT_AUDIO_RESERVE_BYTES = 10 * 1024 * 1024


class Cancelled(Exception):
    pass


class SizeLimitError(ValueError):
    pass


class JoinPrompt(ValueError):
    """A guest reached a membership limit; the UI offers a friendly sign-up shortcut."""


class PlusUpgradePrompt(ValueError):
    """A Free member reached a quota limit; the UI offers a direct link to free Linkten+."""


class GuestSizeLimit(SizeLimitError, JoinPrompt):
    """Guest file-size cap: still retryable with a lower quality, but nudges sign-up."""


def join_response(error, code=429):
    return jsonify(error=str(error), upgrade=True), code


def plus_upgrade_response(error, code=429):
    return jsonify(error=str(error), plus_upgrade=True), code


def register_quota_policy(ctx):
    """Register quota constants, exception types, and admission/invalidation helpers on ctx."""

    def check_job_access(job):
        owner = job.get('owner', '')
        if job.get('cancel_requested'):
            raise Cancelled()
        if owner.startswith('member:'):
            if not ctx.accounts.authorized(owner.removeprefix('member:')):
                raise Cancelled()
        elif not owner.startswith('guest:'):
            raise Cancelled()

    def job_expired(job, now=None):
        return (now or ctx.time.time()) >= job.get('_expires_at', job.get('updated', 0) + ctx.TTL)

    def job_output_exists(job, directory):
        """Return True when all completed output artifact(s) for job exist on disk or in OCI."""
        if job.get('media_type') == 'image':
            items = job.get('items') or []
            return bool(items) and all((directory / f"photo-{item['index']}.jpg").is_file() for item in items)
        if (directory / ('video.' + extension(job))).is_file():
            return True
        return bool(job.get('_oci_ready') and getattr(ctx, 'oci_downloads', None) is not None)

    _owner_bytes_cache = {}

    def invalidate_owner_bytes(owner=None):
        if owner is None:
            _owner_bytes_cache.clear()
        else:
            _owner_bytes_cache.pop(owner, None)

    def _reserved_job_bytes(job):
        """Return reserved in-flight byte estimate for an active download job."""
        explicit = job.get('_reserved_bytes')
        if isinstance(explicit, int) and explicit > 0:
            return explicit
        is_guest_job = str(job.get('owner') or '').startswith('guest:')
        cap = owner_max_file_bytes(job.get('owner')) if not is_guest_job else ctx.GUEST_DISK_BYTES
        mode = job.get('mode') or 'video'
        estimates = job.get('estimates') if isinstance(job.get('estimates'), dict) else {}
        q = job.get('quality') if job.get('quality') is not None else job.get('requested_quality')
        est = None
        if mode == 'audio' or job.get('platform') == 'Spotify' or job.get('_collection_audio'):
            audio_est = estimates.get('audio') if isinstance(estimates.get('audio'), dict) else {}
            if q is not None and isinstance(audio_est.get(str(q)), (int, float)) and audio_est[str(q)] > 0:
                est = int(audio_est[str(q)])
            else:
                est = INFLIGHT_AUDIO_RESERVE_BYTES
        else:
            video_est = estimates.get('video') if isinstance(estimates.get('video'), dict) else {}
            if q == 'best' and isinstance(job.get('best_source_bytes'), (int, float)) and job['best_source_bytes'] > 0:
                est = int(job['best_source_bytes'])
            elif q is not None and isinstance(video_est.get(str(q)), (int, float)) and video_est[str(q)] > 0:
                est = int(video_est[str(q)])
            else:
                est = INFLIGHT_VIDEO_RESERVE_BYTES
        return max(0, min(int(est), cap))

    def _dir_file_bytes(path):
        total = 0
        try:
            with os.scandir(path) as entries:
                for entry in entries:
                    try:
                        if entry.is_file(follow_symlinks=False):
                            total += entry.stat(follow_symlinks=False).st_size
                        elif entry.is_dir(follow_symlinks=False):
                            total += _dir_file_bytes(entry.path)
                    except OSError:
                        pass
        except OSError:
            pass
        return total

    def owner_bytes(owner):
        now_m = ctx.time.monotonic()
        cached = _owner_bytes_cache.get(owner)
        if cached is not None and now_m - cached[0] < 2.0:
            return cached[1]
        total = 0
        for job in ctx.jobs.values():
            if job['owner'] != owner:
                continue
            status = job.get('status')
            if status in ('cancelled', 'error'):
                continue
            job_dir = ctx.DATA / job['id']
            if status == 'complete' and isinstance(job.get('size'), int) and job['size'] > 0 and (job_dir.is_dir() or job.get('_oci_ready')):
                total += job['size']
                continue
            on_disk = _dir_file_bytes(job_dir) if job_dir.is_dir() else 0
            is_inflight_dl = (
                status == 'downloading'
                or (status == 'queued' and (job.get('_action') == 'download' or bool(job.get('auto_prepare'))))
            )
            if is_inflight_dl:
                total += max(on_disk, _reserved_job_bytes(job))
            else:
                total += on_disk
        if len(_owner_bytes_cache) > 512:
            _owner_bytes_cache.clear()
        _owner_bytes_cache[owner] = (now_m, total)
        return total

    def guest_network():
        try:
            address = ipaddress.ip_address((request.remote_addr or '127.0.0.1').strip())
        except ValueError:
            address = ipaddress.ip_address('127.0.0.1')
        if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
            address = address.ipv4_mapped
        network = str(ipaddress.ip_network(str(address) + '/64', strict=False)) if address.version == 6 else str(address)
        return hmac.new(ctx.app.secret_key.encode(), network.encode(), 'sha256').hexdigest()

    def owner_entitlements(owner):
        if isinstance(owner, str) and owner.startswith('member:'):
            return ctx.accounts.entitlements(owner.removeprefix('member:'))
        return None

    def is_vip_owner(owner):
        ent = owner_entitlements(owner)
        return bool(ent and ent.get('is_plus'))

    def member_disk_limit(owner):
        if isinstance(owner, str) and owner.startswith('guest:'):
            return ctx.GUEST_DISK_BYTES
        ent = owner_entitlements(owner)
        if not ent:
            return ctx.MEMBER_DISK_BYTES
        if ent.get('unlimited'):
            return None
        if ent.get('is_plus'):
            default_plus_disk = subscriptions.PLANS['plus']['quotas']['disk_bytes']
            return ent['quotas'].get('disk_bytes', default_plus_disk)
        return ctx.MEMBER_DISK_BYTES

    def owner_max_duration(owner):
        if isinstance(owner, str) and owner.startswith('guest:'):
            return ctx.GUEST_MAX_DURATION
        ent = owner_entitlements(owner)
        plus_dur = subscriptions.PLANS['plus']['quotas'].get('max_duration_seconds', 7200)
        if ent and ent.get('unlimited'):
            return plus_dur
        if ent and ent.get('is_plus'):
            return int((ent.get('quotas') or {}).get('max_duration_seconds', plus_dur))
        return ctx.MEMBER_MAX_DURATION

    def owner_max_file_bytes(owner):
        if isinstance(owner, str) and owner.startswith('guest:'):
            return ctx.GUEST_DISK_BYTES
        ent = owner_entitlements(owner)
        plus_file = subscriptions.PLANS['plus']['quotas'].get('max_file_bytes', 4 * 1024 ** 3)
        if ent and ent.get('unlimited'):
            return plus_file
        if ent and ent.get('is_plus'):
            return int((ent.get('quotas') or {}).get('max_file_bytes', plus_file))
        return ctx.MAX_BYTES

    def admit_work(owner, amount=1, *, spotify_audio=False, count_budget=True, reserve_bytes=0):
        """Caller holds lock; all routes and retries share this reservation check."""
        is_guest = owner.startswith('guest:')
        if ctx.work.maxsize > 0 and (ctx.work.full() or ctx.work.qsize() + amount > ctx.work.maxsize):
            raise ValueError('Sıra dolu. Biraz sonra tekrar dene.')
        ent = None if is_guest else owner_entitlements(owner)
        if ent and ent.get('unlimited'):
            invalidate_owner_bytes(owner)
            return
        is_plus = bool(ent and ent.get('is_plus'))
        quotas = (ent.get('quotas') or {}) if ent else {}
        free_quotas = subscriptions.PLANS['free']['quotas']
        plus_quotas = subscriptions.PLANS['plus']['quotas']
        if is_guest:
            max_pending = ctx.GUEST_PENDING
            disk_limit = ctx.GUEST_DISK_BYTES
            budget_max = 10
        elif is_plus:
            max_pending = quotas.get('collection_pending', plus_quotas['collection_pending']) if spotify_audio else quotas.get('pending', plus_quotas['pending'])
            disk_limit = quotas.get('disk_bytes', plus_quotas['disk_bytes'])
            budget_max = quotas.get('hourly_collection', plus_quotas['hourly_collection']) if spotify_audio else quotas.get('hourly_jobs', plus_quotas['hourly_jobs'])
        else:
            max_pending = quotas.get('collection_pending', ctx.SPOTIFY_MEMBER_PENDING) if spotify_audio else ctx.MEMBER_PENDING
            disk_limit = ctx.MEMBER_DISK_BYTES
            budget_max = quotas.get('hourly_collection', free_quotas['hourly_collection']) if spotify_audio else quotas.get('hourly_jobs', free_quotas['hourly_jobs'])
        budget_bucket = 'spotify-budget' if (not is_guest and spotify_audio) else 'job-budget'
        is_col_audio = lambda j: j.get('platform') == 'Spotify' or bool(j.get('_collection_audio'))
        pending_count = sum(
            j['owner'] == owner
            and (j['status'] in ctx.ACTIVE or j.get('_action') == 'preview')
            and (is_guest or (is_col_audio(j) if spotify_audio else not is_col_audio(j)))
            for j in ctx.jobs.values()
        )
        if pending_count + amount > max_pending:
            if is_guest:
                raise JoinPrompt('Şu an misafir olarak tek seferde bir işlem hazırlayabilirsin. Ücretsiz kayıt olursan toplu indirmeleri sıraya ekleyebilirsin.')
            if spotify_audio:
                raise ValueError(f'Şu an en fazla {max_pending} parça aynı anda sıraya eklenebilir.')
            if not is_plus:
                raise PlusUpgradePrompt(f'Free planda en fazla {max_pending} işlem aynı anda hazırlanabilir. Ücretsiz Linkten+ ile sınırını artırabilirsin.')
            raise ValueError(f'Şu an en fazla {max_pending} işlem hazırlanıyor. Hazırlananları indirdikten sonra yeni işlem ekleyebilirsin.')
        invalidate_owner_bytes(owner)
        extra_reserve = max(0, int(reserve_bytes or 0))
        current_bytes = ctx.owner_bytes(owner)
        if current_bytes >= disk_limit or (extra_reserve > 0 and current_bytes + extra_reserve > disk_limit):
            free_gb = max(1, round(ctx.MEMBER_DISK_BYTES / (1024 ** 3)))
            guest_mb = max(1, round(ctx.GUEST_DISK_BYTES / (1024 ** 2)))
            if is_guest:
                raise JoinPrompt(f'Misafir kotan ({guest_mb} MB) doldu. Ücretsiz kayıt olursan {free_gb} GB kotayla daha fazla dosyayı saklayabilirsin.')
            if not is_plus:
                plus_gb = max(1, round(plus_quotas['disk_bytes'] / (1024 ** 3)))
                raise PlusUpgradePrompt(f'Free plan dosya kotan ({free_gb} GB) doldu. Ücretsiz Linkten+ ile {plus_gb} GB alana çıkabilirsin.')
            raise ValueError('Dosya kotan doldu. Süresi dolan dosyalar temizlendiğinde tekrar deneyebilirsin.')
        budget_owner = owner
        if is_guest:
            network = ctx.guest_network()
            guest_jobs = [j for j in ctx.jobs.values() if j['owner'].startswith('guest:')]
            pending = [j for j in guest_jobs if j['status'] in ctx.ACTIVE or j.get('_action') == 'preview']
            if (len(pending) + amount > ctx.GUEST_GLOBAL_PENDING or
                    sum(j.get('_guest_network') == network for j in pending) + amount > ctx.GUEST_IP_PENDING):
                raise JoinPrompt('Misafir işlem sınırına ulaşıldı. Hazırlanan işlemlerin bitmesini bekle veya ücretsiz kayıt ol.')
            owners = {j['owner'] for j in guest_jobs if j.get('_guest_network') == network}
            for item in owners:
                invalidate_owner_bytes(item)
            net_bytes = sum(ctx.owner_bytes(item) for item in owners)
            if net_bytes >= ctx.GUEST_DISK_BYTES or (extra_reserve > 0 and net_bytes + extra_reserve > ctx.GUEST_DISK_BYTES):
                raise JoinPrompt('Bu ağın misafir dosya kotası doldu. Dosyaların süresi dolunca tekrar dene veya ücretsiz kayıt ol.')
            budget_owner = 'guest-network:' + network
        if not count_budget:
            invalidate_owner_bytes(owner)
            return
        if ctx.accounts.limited(budget_bucket, budget_owner, budget_max, 3600, amount):
            free_hr = int(free_quotas.get('hourly_jobs', 45))
            plus_hr = int(plus_quotas.get('hourly_jobs', 180))
            if is_guest:
                raise JoinPrompt(f'Misafir olarak saatte 10 işlem hazırlayabilirsin. Bu sınıra ulaştın; ücretsiz kayıt olursan saatte {free_hr} işleme çıkabilirsin.')
            if not is_plus:
                raise PlusUpgradePrompt(f'Free plan saatlik işlem sınırına ({free_hr} işlem/saat) ulaştın. Ücretsiz Linkten+ ile saatte {plus_hr} işleme çıkabilirsin.')
            raise ValueError('Saatlik işlem sınırına ulaştın. Kısa bir aradan sonra tekrar deneyebilirsin.')
        invalidate_owner_bytes(owner)

    def invalidate_member_jobs(member_id, delete=False):
        """Cancel queued and running work without racing a worker holding a job reference."""
        owner = 'member:' + member_id
        matched_keys = []
        rmtree_keys = []
        remote_cancel_keys = []
        remote_cleanup_keys = []
        oci_revoke_keys = set()
        with ctx.lock:
            invalidate_owner_bytes(owner)
            pending = {key for key, _action in ctx.work.pending()}
            for key, job in list(ctx.jobs.items()):
                if job['owner'] != owner:
                    continue
                matched_keys.append(key)
                oci_revoke_keys.add(key)
                src_id = job.get('_oci_source_job_id')
                if src_id:
                    oci_revoke_keys.add(src_id)
                job['cancel_requested'] = True
                if delete:
                    job['_purge'] = True
                running = (job['status'] in ctx.ACTIVE or bool(job.get('_action'))) and key not in pending
                if key in pending:
                    ctx.work.discard(key)
                if running:
                    job['status'] = 'cancelling'
                    remote_cancel_keys.append(key)
                else:
                    job.update(status='cancelled', _action=None)
                    rmtree_keys.append(key)
                    if delete:
                        ctx.jobs.pop(key, None)
                    remote_cleanup_keys.append(key)
                ctx.accounts.finish_job(key, 'cancelled', job)
                ctx.state.save(job)
        if hasattr(ctx.state, 'revoke_owner_shares'):
            try:
                share_jids = ctx.state.revoke_owner_shares(owner) or []
                oci_revoke_keys.update(share_jids)
            except Exception:
                pass
        oci = getattr(ctx, 'oci_downloads', None)
        if oci is not None and hasattr(oci, 'revoke_read_par'):
            for key in oci_revoke_keys:
                try:
                    oci.revoke_read_par(key)
                except Exception:
                    pass
        for key in matched_keys:
            ctx.clear_ephemeral_cookies(key)
            ctx.cancel_prewarm(key)
        for key in rmtree_keys:
            shutil.rmtree(ctx.DATA / key, ignore_errors=True)
        if getattr(ctx, 'remote_worker', None) and ctx.remote_worker.enabled():
            for key in remote_cancel_keys:
                ctx.remote_worker.cancel_job(key)
            for key in remote_cleanup_keys:
                ctx.remote_worker.cleanup_job(key)

    for name, value in dict(
        ACTIVE=ACTIVE,
        MAX_BYTES=MAX_BYTES,
        TTL=TTL,
        MEMBER_PENDING=MEMBER_PENDING,
        SPOTIFY_MEMBER_PENDING=SPOTIFY_MEMBER_PENDING,
        GUEST_PENDING=GUEST_PENDING,
        GUEST_IP_PENDING=GUEST_IP_PENDING,
        GUEST_GLOBAL_PENDING=GUEST_GLOBAL_PENDING,
        MEMBER_DISK_BYTES=MEMBER_DISK_BYTES,
        MEMBER_MAX_DURATION=MEMBER_MAX_DURATION,
        GUEST_DISK_BYTES=GUEST_DISK_BYTES,
        GUEST_MAX_DURATION=GUEST_MAX_DURATION,
        MIN_FREE_BYTES=MIN_FREE_BYTES,
        Cancelled=Cancelled,
        SizeLimitError=SizeLimitError,
        JoinPrompt=JoinPrompt,
        PlusUpgradePrompt=PlusUpgradePrompt,
        GuestSizeLimit=GuestSizeLimit,
        join_response=join_response,
        plus_upgrade_response=plus_upgrade_response,
        check_job_access=check_job_access,
        job_expired=job_expired,
        job_output_exists=job_output_exists,
        owner_bytes=owner_bytes,
        invalidate_owner_bytes=invalidate_owner_bytes,
        guest_network=guest_network,
        admit_work=admit_work,
        owner_entitlements=owner_entitlements,
        member_disk_limit=member_disk_limit,
        owner_max_duration=owner_max_duration,
        owner_max_file_bytes=owner_max_file_bytes,
        is_vip_owner=is_vip_owner,
        invalidate_member_jobs=invalidate_member_jobs,
    ).items():
        setattr(ctx, name, value)
