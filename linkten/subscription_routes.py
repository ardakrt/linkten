"""Self-service Free & Linkten+ subscription management routes."""
import inspect
import threading

from flask import Blueprint, g, jsonify

from . import i18n
from . import subscriptions


def _no_store(response):
    response.headers['Cache-Control'] = 'no-store'
    return response


def _build_usage(ctx, member_id, ent):
    owner = 'member:' + member_id
    is_col_audio = lambda j: j.get('platform') == 'Spotify' or bool(j.get('_collection_audio'))
    with ctx.lock:
        pending = sum(
            j['owner'] == owner
            and (j['status'] in ctx.ACTIVE or j.get('_action') == 'preview')
            and not is_col_audio(j)
            for j in ctx.jobs.values()
        )
        disk_bytes = ctx.owner_bytes(owner)
    hourly_used = ctx.accounts.hourly_budget_used('job-budget', owner, 3600)
    unlimited = bool(ent.get('unlimited'))
    quotas = ent.get('quotas') or {}
    is_plus = bool(ent.get('is_plus'))
    plus_quotas = subscriptions.PLANS['plus']['quotas']
    free_quotas = subscriptions.PLANS['free']['quotas']
    return {
        'unlimited': unlimited,
        'pending': pending,
        'pending_limit': None if unlimited else (quotas.get('pending', plus_quotas['pending']) if is_plus else ctx.MEMBER_PENDING),
        'hourly_used': hourly_used,
        'hourly_limit': None if unlimited else quotas.get('hourly_jobs', plus_quotas['hourly_jobs'] if is_plus else free_quotas['hourly_jobs']),
        'disk_bytes': disk_bytes,
        'disk_limit': None if unlimited else (quotas.get('disk_bytes', plus_quotas['disk_bytes']) if is_plus else ctx.MEMBER_DISK_BYTES),
    }


def _subscription_payload(ctx, member_id, sub=None):
    if sub is None:
        sub = ctx.accounts.subscription(member_id)
    ent = subscriptions.get_entitlements(sub)
    return {
        'subscription': sub,
        'entitlements': ent,
        'plans': subscriptions.public_plans(),
        'usage': _build_usage(ctx, member_id, ent),
        'events': ctx.accounts.subscription_events(member_id, limit=15),
    }


def _dispatch_subscription_email(ctx, member_id, email, display_name, event_type, period_end):
    """Send transactional subscription status email asynchronously with daily throttle."""
    sender = getattr(ctx, 'send_subscription_email', None)
    if not sender or not email:
        return
    if ctx.accounts.limited('subscription-mail', member_id, 20, 86400):
        return
    if ctx.accounts.limited('subscription-mail-global', 'global', 100, 3600):
        return
    req_lang = i18n.get_request_lang()

    def _run():
        try:
            kwargs = {'display_name': display_name, 'period_end': period_end}
            try:
                params = inspect.signature(sender).parameters
                accepts_lang = 'lang' in params or any(
                    p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()
                )
            except (TypeError, ValueError):
                accepts_lang = True
            if accepts_lang:
                kwargs['lang'] = req_lang
            sender(email, event_type, **kwargs)
        except Exception:
            ctx.app.logger.exception('Subscription email failed for %s', event_type)

    threading.Thread(target=_run, daemon=True, name='akis-sub-mail').start()


def register_subscriptions(ctx):
    """Register authenticated subscription endpoints on ctx.app."""
    base = ctx.BASE
    bp = Blueprint('subscriptions', __name__)

    @bp.get(base + '/api/subscription')
    def subscription_get():
        if not getattr(g, 'video_user', None):
            return _no_store(jsonify(error='Abonelik bilgilerini görmek için giriş yap.')), 401
        member_id = g.video_user['id']
        try:
            data = _subscription_payload(ctx, member_id)
        except ValueError as error:
            return _no_store(jsonify(error=str(error))), 404
        return _no_store(jsonify(ok=True, **data))

    @bp.post(base + '/api/subscription/activate')
    def subscription_activate():
        if not getattr(g, 'video_user', None):
            return _no_store(jsonify(error='Linkten+ için önce giriş yapmalısın.')), 401
        member_id = g.video_user['id']
        if ctx.accounts.limited('subscription-action', member_id, 20, 3600):
            return _no_store(jsonify(error='Çok fazla abonelik işlemi yapıldı. Biraz sonra tekrar dene.')), 429
        try:
            sub, changed, event_type = ctx.accounts.activate_plus(member_id)
        except PermissionError as error:
            return _no_store(jsonify(error=str(error))), 403
        except ValueError as error:
            return _no_store(jsonify(error=str(error))), 400
        if changed and event_type in ('activated', 'resumed'):
            _dispatch_subscription_email(
                ctx, member_id, g.video_user.get('email', ''),
                g.video_user.get('display_name', ''), event_type, sub.get('current_period_end'),
            )
        msg = (
            'Linkten+ aboneliğin etkinleştirildi. Ücretsiz dönemin keyfini çıkar.'
            if event_type == 'activated'
            else 'Linkten+ iptal talebin geri alındı, aboneliğin kesintisiz devam ediyor.'
            if event_type == 'resumed'
            else 'Linkten+ aboneliğin zaten aktif.'
        )
        return _no_store(jsonify(ok=True, changed=changed, message=msg, **_subscription_payload(ctx, member_id, sub)))

    @bp.post(base + '/api/subscription/cancel')
    def subscription_cancel():
        if not getattr(g, 'video_user', None):
            return _no_store(jsonify(error='İşlem için giriş yapmalısın.')), 401
        member_id = g.video_user['id']
        if ctx.accounts.limited('subscription-action', member_id, 20, 3600):
            return _no_store(jsonify(error='Çok fazla abonelik işlemi yapıldı. Biraz sonra tekrar dene.')), 429
        try:
            sub, changed, event_type = ctx.accounts.cancel_plus(member_id)
        except PermissionError as error:
            return _no_store(jsonify(error=str(error))), 403
        except ValueError as error:
            return _no_store(jsonify(error=str(error))), 400
        if changed and event_type == 'cancel_scheduled':
            _dispatch_subscription_email(
                ctx, member_id, g.video_user.get('email', ''),
                g.video_user.get('display_name', ''), event_type, sub.get('current_period_end'),
            )
        msg = (
            'İptal talebin alındı. Mevcut dönemin sonuna kadar Linkten+ ayrıcalıkların devam edecek.'
            if changed else 'Aboneliğin zaten dönem sonunda sona erecek şekilde ayarlı.'
        )
        return _no_store(jsonify(ok=True, changed=changed, message=msg, **_subscription_payload(ctx, member_id, sub)))

    @bp.post(base + '/api/subscription/resume')
    def subscription_resume():
        if not getattr(g, 'video_user', None):
            return _no_store(jsonify(error='İşlem için giriş yapmalısın.')), 401
        member_id = g.video_user['id']
        if ctx.accounts.limited('subscription-action', member_id, 20, 3600):
            return _no_store(jsonify(error='Çok fazla abonelik işlemi yapıldı. Biraz sonra tekrar dene.')), 429
        try:
            sub, changed, event_type = ctx.accounts.resume_plus(member_id)
        except PermissionError as error:
            return _no_store(jsonify(error=str(error))), 403
        except ValueError as error:
            return _no_store(jsonify(error=str(error))), 400
        if changed and event_type == 'resumed':
            _dispatch_subscription_email(
                ctx, member_id, g.video_user.get('email', ''),
                g.video_user.get('display_name', ''), event_type, sub.get('current_period_end'),
            )
        msg = (
            'İptal talebin geri alındı. Linkten+ aboneliğin kesintisiz devam edecek.'
            if changed else 'Linkten+ aboneliğin zaten aktif durumda.'
        )
        return _no_store(jsonify(ok=True, changed=changed, message=msg, **_subscription_payload(ctx, member_id, sub)))

    ctx.app.register_blueprint(bp)
