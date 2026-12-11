"""Subscription plans, entitlements, and lifecycle state machine for Linkten (Free & Linkten+)."""
import secrets
import time

PLAN_PERIOD_SECONDS = 30 * 86400
GB = 1024 ** 3

# Centralized plan catalog. Quota ceilings and future feature flags live here so
# plan terms can be tuned in one place without touching routes or UI templates.
PLANS = {
    'free': {
        'id': 'free',
        'name': 'Linkten Free',
        'short_name': 'Free',
        'tagline': 'Günlük indirmeler için temel ücretsiz plan',
        'price_amount': 0,
        'currency': 'TRY',
        'billing_cycle': 'none',
        'billing_label': 'Ücretsiz',
        'is_free_launch': False,
        'highlights': [
            'Reklamsız video, ses ve fotoğraf indirme',
            '45 dk video · 2 GB tek dosya · 4 GB çalışma alanı',
            '3 eşzamanlı işlem · saatte 45 işlem · Web ve iPhone için Linkten',
        ],
        'quotas': {
            'pending': 3,
            'collection_pending': 90,
            'hourly_jobs': 45,
            'hourly_collection': 120,
            'disk_bytes': 4 * GB,
            'max_file_bytes': 2 * GB,
            'max_duration_seconds': 2700,
            'max_owned_jobs': 95,
            'max_owned_non_spotify': 16,
            'unlimited': False,
        },
        # Reserved for future per-plan feature gating (4K, playlists, 320 kbps, etc.)
        'features': {},
    },
    'plus': {
        'id': 'plus',
        'name': 'Linkten+',
        'short_name': 'Linkten+',
        'tagline': 'Yüksek adil kullanım kotası ve Linkten+ deneyimi',
        'price_amount': 0,
        'currency': 'TRY',
        'billing_cycle': 'monthly',
        'billing_label': 'Ücretsiz · Aylık dönem',
        'is_free_launch': True,
        'highlights': [
            '120 dk video · 4 GB tek dosya · 12 GB çalışma alanı',
            '8 eşzamanlı işlem · saatte 180 işlem · Linkten+ rozeti ve iris ambiyansı',
            'Ödeme bilgisi gerekmez · İstediğin an tek tıkla iptal',
        ],
        'quotas': {
            'pending': 8,
            'collection_pending': 100,
            'hourly_jobs': 180,
            'hourly_collection': 150,
            'disk_bytes': 12 * GB,
            'max_file_bytes': 4 * GB,
            'max_duration_seconds': 7200,
            'max_owned_jobs': 120,
            'max_owned_non_spotify': 24,
            'unlimited': False,
        },
        'features': {},
    },
}

EVENT_LABELS = {
    'activated': 'Linkten+ etkinleştirildi',
    'renewed': 'Aylık ücretsiz dönem yenilendi',
    'cancel_scheduled': 'Dönem sonu iptali planlandı',
    'resumed': 'Abonelik iptali geri alındı',
    'expired_to_free': 'Dönem sonunda Free plana geçildi',
    'admin_granted': 'Yönetici tarafından Linkten+ tanımlandı',
    'admin_revoked': 'Yönetici tarafından Free plana geçirildi',
}

PROVIDER_LABELS = {
    'none': 'Ücretsiz',
    'free_launch': 'Ücretsiz dönem',
    'admin_grant': 'Özel tanımlı',
}

STATUS_LABELS = {
    'active': 'Aktif',
    'canceling': 'Dönem sonunda bitecek',
    'canceled': 'İptal edildi',
    'expired': 'Süresi doldu',
}


def public_plans():
    """Return client-safe Free & Plus plan comparison metadata."""
    items = []
    for key in ('free', 'plus'):
        spec = PLANS[key]
        items.append({
            'id': spec['id'],
            'name': spec['name'],
            'short_name': spec['short_name'],
            'tagline': spec['tagline'],
            'price_amount': spec['price_amount'],
            'currency': spec['currency'],
            'billing_cycle': spec['billing_cycle'],
            'billing_label': spec['billing_label'],
            'is_free_launch': spec['is_free_launch'],
            'highlights': list(spec['highlights']),
            'quotas': dict(spec['quotas']),
            'features': dict(spec['features']),
        })
    return items


def ensure_schema(db):
    """Create subscription tables and backfill any legacy is_vip=1 members."""
    db.executescript('''
        CREATE TABLE IF NOT EXISTS subscriptions (
            id TEXT PRIMARY KEY,
            member_id TEXT NOT NULL UNIQUE REFERENCES members(id) ON DELETE CASCADE,
            plan TEXT NOT NULL DEFAULT 'free',
            status TEXT NOT NULL DEFAULT 'active',
            provider TEXT NOT NULL DEFAULT 'none',
            provider_customer_id TEXT NOT NULL DEFAULT '',
            provider_subscription_id TEXT NOT NULL DEFAULT '',
            billing_cycle TEXT NOT NULL DEFAULT 'none',
            price_amount INTEGER NOT NULL DEFAULT 0,
            currency TEXT NOT NULL DEFAULT 'TRY',
            started_at REAL NOT NULL DEFAULT 0,
            current_period_start REAL NOT NULL DEFAULT 0,
            current_period_end REAL NOT NULL DEFAULT 0,
            cancel_at_period_end INTEGER NOT NULL DEFAULT 0,
            canceled_at REAL,
            updated_at REAL NOT NULL DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS subscriptions_period_due
            ON subscriptions(plan, billing_cycle, current_period_end);
        CREATE TABLE IF NOT EXISTS subscription_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            member_id TEXT NOT NULL REFERENCES members(id) ON DELETE CASCADE,
            subscription_id TEXT NOT NULL DEFAULT '',
            event_type TEXT NOT NULL,
            from_plan TEXT NOT NULL DEFAULT '',
            to_plan TEXT NOT NULL DEFAULT '',
            provider TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            created REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS subscription_events_member
            ON subscription_events(member_id, created DESC);
    ''')
    now = time.time()
    legacy_vips = db.execute(
        'SELECT id, created FROM members WHERE is_vip=1 AND id NOT IN (SELECT member_id FROM subscriptions)'
    ).fetchall()
    for row in legacy_vips:
        sub_id = secrets.token_hex(16)
        started = float(row['created'] or now)
        db.execute(
            '''INSERT INTO subscriptions(
                id, member_id, plan, status, provider, billing_cycle, price_amount, currency,
                started_at, current_period_start, current_period_end, cancel_at_period_end, canceled_at, updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
            (sub_id, row['id'], 'plus', 'active', 'admin_grant', 'lifetime', 0, 'TRY',
             started, started, 0.0, 0, None, now),
        )
        db.execute(
            '''INSERT INTO subscription_events(
                member_id, subscription_id, event_type, from_plan, to_plan, provider, note, created
            ) VALUES (?,?,?,?,?,?,?,?)''',
            (row['id'], sub_id, 'admin_granted', 'free', 'plus', 'admin_grant', 'Mevcut Linkten+ üyeliği aktarıldı', now),
        )


def _record_event(db, member_id, sub_id, event_type, from_plan, to_plan, provider, note='', now=None):
    ts = time.time() if now is None else float(now)
    db.execute(
        '''INSERT INTO subscription_events(
            member_id, subscription_id, event_type, from_plan, to_plan, provider, note, created
        ) VALUES (?,?,?,?,?,?,?,?)''',
        (member_id, sub_id or '', event_type, from_plan, to_plan, provider, note or '', ts),
    )


def reconcile_row(db, member_id, now=None):
    """Advance or expire a member's monthly subscription if its period has ended.

    Returns True when a state change was written to the database.
    """
    ts = time.time() if now is None else float(now)
    row = db.execute('SELECT * FROM subscriptions WHERE member_id=?', (member_id,)).fetchone()
    if not row:
        return False
    if row['plan'] != 'plus' or row['billing_cycle'] != 'monthly':
        return False
    period_end = float(row['current_period_end'] or 0)
    if period_end <= 0 or period_end > ts:
        return False

    if int(row['cancel_at_period_end'] or 0):
        db.execute(
            '''UPDATE subscriptions
               SET plan='free', status='canceled', billing_cycle='none',
                   cancel_at_period_end=0, current_period_start=0, current_period_end=0, updated_at=?
               WHERE member_id=?''',
            (ts, member_id),
        )
        db.execute('UPDATE members SET is_vip=0 WHERE id=?', (member_id,))
        _record_event(db, member_id, row['id'], 'expired_to_free', 'plus', 'free', row['provider'],
                      'Dönem sonu iptali tamamlandı', now=ts)
        db.execute('INSERT INTO membership_audit(member_id,action,created) VALUES (?,?,?)',
                   (member_id, 'subscription-expired', ts))
        return True

    if row['provider'] == 'free_launch':
        new_start = period_end
        while new_start + PLAN_PERIOD_SECONDS <= ts:
            new_start += PLAN_PERIOD_SECONDS
        new_end = new_start + PLAN_PERIOD_SECONDS
        db.execute(
            '''UPDATE subscriptions
               SET status='active', current_period_start=?, current_period_end=?,
                   cancel_at_period_end=0, canceled_at=NULL, updated_at=?
               WHERE member_id=?''',
            (new_start, new_end, ts, member_id),
        )
        db.execute('UPDATE members SET is_vip=1 WHERE id=?', (member_id,))
        _record_event(db, member_id, row['id'], 'renewed', 'plus', 'plus', 'free_launch',
                      'Aylık ücretsiz dönem otomatik yenilendi', now=ts)
        return True

    return False


def reconcile_due(db, now=None):
    """Reconcile all monthly Plus subscriptions whose period end is due."""
    ts = time.time() if now is None else float(now)
    rows = db.execute(
        "SELECT member_id FROM subscriptions WHERE plan='plus' AND billing_cycle='monthly' "
        "AND current_period_end > 0 AND current_period_end <= ?",
        (ts,),
    ).fetchall()
    changed = 0
    for row in rows:
        if reconcile_row(db, row['member_id'], now=ts):
            changed += 1
    return changed


def format_subscription(row, now=None):
    """Normalize a subscriptions DB row (or None) into a structured API dictionary."""
    if not row or row['plan'] != 'plus':
        spec = PLANS['free']
        return {
            'id': row['id'] if row else '',
            'plan': 'free',
            'plan_name': spec['name'],
            'short_name': spec['short_name'],
            'status': 'active',
            'status_label': STATUS_LABELS['active'],
            'provider': 'none',
            'provider_label': PROVIDER_LABELS['none'],
            'billing_cycle': 'none',
            'price_amount': 0,
            'currency': 'TRY',
            'billing_label': spec['billing_label'],
            'started_at': float(row['started_at']) if row and row['started_at'] else None,
            'current_period_start': None,
            'current_period_end': None,
            'cancel_at_period_end': False,
            'canceled_at': float(row['canceled_at']) if row and row['canceled_at'] else None,
            'updated_at': float(row['updated_at']) if row and row['updated_at'] else None,
            'is_plus': False,
            'is_admin_grant': False,
            'can_activate': True,
            'can_cancel': False,
            'can_resume': False,
        }

    spec = PLANS['plus']
    provider = row['provider'] or 'free_launch'
    billing_cycle = row['billing_cycle'] or 'monthly'
    cancel_scheduled = bool(row['cancel_at_period_end'])
    is_admin = provider == 'admin_grant'
    status = 'canceling' if cancel_scheduled else (row['status'] or 'active')
    return {
        'id': row['id'],
        'plan': 'plus',
        'plan_name': spec['name'],
        'short_name': spec['short_name'],
        'status': status,
        'status_label': STATUS_LABELS.get(status, 'Aktif'),
        'provider': provider,
        'provider_label': PROVIDER_LABELS.get(provider, provider),
        'billing_cycle': billing_cycle,
        'price_amount': int(row['price_amount'] or 0),
        'currency': row['currency'] or 'TRY',
        'billing_label': 'Özel tanımlı · Süresiz' if is_admin else spec['billing_label'],
        'started_at': float(row['started_at']) if row['started_at'] else None,
        'current_period_start': float(row['current_period_start']) if row['current_period_start'] else None,
        'current_period_end': float(row['current_period_end']) if row['current_period_end'] else None,
        'cancel_at_period_end': cancel_scheduled,
        'canceled_at': float(row['canceled_at']) if row['canceled_at'] else None,
        'updated_at': float(row['updated_at']) if row['updated_at'] else None,
        'is_plus': True,
        'is_admin_grant': is_admin,
        'can_activate': False,
        'can_cancel': (not is_admin) and (not cancel_scheduled),
        'can_resume': (not is_admin) and cancel_scheduled,
    }


def get_entitlements(sub_dict):
    """Compute effective quota/feature entitlements from a normalized subscription dict."""
    is_plus = bool(sub_dict and sub_dict.get('is_plus'))
    is_admin = bool(sub_dict and sub_dict.get('is_admin_grant'))
    spec = PLANS['plus'] if is_plus else PLANS['free']
    quotas = dict(spec['quotas'])
    if is_plus and is_admin:
        quotas['unlimited'] = True
    return {
        'plan': 'plus' if is_plus else 'free',
        'is_plus': is_plus,
        'is_admin_grant': is_admin,
        'unlimited': bool(quotas['unlimited']),
        'quotas': quotas,
        'features': dict(spec['features']),
    }


def activate_plus(db, member_id, now=None):
    """Activate free monthly Linkten+ (or resume a canceling subscription).

    Caller owns transaction (`BEGIN IMMEDIATE`). Returns `(sub_dict, changed, event_type)`.
    """
    ts = time.time() if now is None else float(now)
    reconcile_row(db, member_id, now=ts)
    row = db.execute('SELECT * FROM subscriptions WHERE member_id=?', (member_id,)).fetchone()
    if row and row['plan'] == 'plus':
        if row['provider'] == 'admin_grant':
            db.execute('UPDATE members SET is_vip=1 WHERE id=?', (member_id,))
            return format_subscription(row, now=ts), False, None
        if int(row['cancel_at_period_end'] or 0):
            db.execute(
                '''UPDATE subscriptions
                   SET status='active', cancel_at_period_end=0, canceled_at=NULL, updated_at=?
                   WHERE member_id=?''',
                (ts, member_id),
            )
            db.execute('UPDATE members SET is_vip=1 WHERE id=?', (member_id,))
            _record_event(db, member_id, row['id'], 'resumed', 'plus', 'plus', row['provider'],
                          'İptal geri alındı', now=ts)
            db.execute('INSERT INTO membership_audit(member_id,action,created) VALUES (?,?,?)',
                       (member_id, 'subscription-resume', ts))
            updated = db.execute('SELECT * FROM subscriptions WHERE member_id=?', (member_id,)).fetchone()
            return format_subscription(updated, now=ts), True, 'resumed'
        db.execute('UPDATE members SET is_vip=1 WHERE id=?', (member_id,))
        return format_subscription(row, now=ts), False, None

    sub_id = row['id'] if row else secrets.token_hex(16)
    period_end = ts + PLAN_PERIOD_SECONDS
    if row:
        db.execute(
            '''UPDATE subscriptions
               SET plan='plus', status='active', provider='free_launch', billing_cycle='monthly',
                   price_amount=0, currency='TRY', started_at=?, current_period_start=?,
                   current_period_end=?, cancel_at_period_end=0, canceled_at=NULL, updated_at=?
               WHERE member_id=?''',
            (ts, ts, period_end, ts, member_id),
        )
    else:
        db.execute(
            '''INSERT INTO subscriptions(
                id, member_id, plan, status, provider, billing_cycle, price_amount, currency,
                started_at, current_period_start, current_period_end, cancel_at_period_end, canceled_at, updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
            (sub_id, member_id, 'plus', 'active', 'free_launch', 'monthly', 0, 'TRY',
             ts, ts, period_end, 0, None, ts),
        )
    db.execute('UPDATE members SET is_vip=1 WHERE id=?', (member_id,))
    _record_event(db, member_id, sub_id, 'activated', 'free', 'plus', 'free_launch',
                  'Ücretsiz aylık dönem başlatıldı', now=ts)
    db.execute('INSERT INTO membership_audit(member_id,action,created) VALUES (?,?,?)',
               (member_id, 'subscription-activate', ts))
    updated = db.execute('SELECT * FROM subscriptions WHERE member_id=?', (member_id,)).fetchone()
    return format_subscription(updated, now=ts), True, 'activated'


def cancel_plus(db, member_id, now=None):
    """Schedule cancellation at period end for an active self-service Linkten+ subscription."""
    ts = time.time() if now is None else float(now)
    reconcile_row(db, member_id, now=ts)
    row = db.execute('SELECT * FROM subscriptions WHERE member_id=?', (member_id,)).fetchone()
    if not row or row['plan'] != 'plus':
        raise ValueError('İptal edilecek aktif bir Linkten+ aboneliğin bulunmuyor.')
    if row['provider'] == 'admin_grant':
        raise ValueError('Özel tanımlı Linkten+ üyeliği yönetici tarafından yönetilir.')
    if int(row['cancel_at_period_end'] or 0):
        return format_subscription(row, now=ts), False, None

    db.execute(
        '''UPDATE subscriptions
           SET status='canceling', cancel_at_period_end=1, canceled_at=?, updated_at=?
           WHERE member_id=?''',
        (ts, ts, member_id),
    )
    _record_event(db, member_id, row['id'], 'cancel_scheduled', 'plus', 'free', row['provider'],
                  'Dönem sonunda Free plana geçilecek', now=ts)
    db.execute('INSERT INTO membership_audit(member_id,action,created) VALUES (?,?,?)',
               (member_id, 'subscription-cancel', ts))
    updated = db.execute('SELECT * FROM subscriptions WHERE member_id=?', (member_id,)).fetchone()
    return format_subscription(updated, now=ts), True, 'cancel_scheduled'


def resume_plus(db, member_id, now=None):
    """Clear a scheduled cancellation on an active monthly Linkten+ subscription."""
    ts = time.time() if now is None else float(now)
    reconcile_row(db, member_id, now=ts)
    row = db.execute('SELECT * FROM subscriptions WHERE member_id=?', (member_id,)).fetchone()
    if not row or row['plan'] != 'plus':
        raise ValueError('Devam ettirilecek bir Linkten+ aboneliğin bulunmuyor.')
    if row['provider'] == 'admin_grant':
        return format_subscription(row, now=ts), False, None
    if not int(row['cancel_at_period_end'] or 0):
        return format_subscription(row, now=ts), False, None

    db.execute(
        '''UPDATE subscriptions
           SET status='active', cancel_at_period_end=0, canceled_at=NULL, updated_at=?
           WHERE member_id=?''',
        (ts, member_id),
    )
    db.execute('UPDATE members SET is_vip=1 WHERE id=?', (member_id,))
    _record_event(db, member_id, row['id'], 'resumed', 'plus', 'plus', row['provider'],
                  'İptal geri alındı', now=ts)
    db.execute('INSERT INTO membership_audit(member_id,action,created) VALUES (?,?,?)',
               (member_id, 'subscription-resume', ts))
    updated = db.execute('SELECT * FROM subscriptions WHERE member_id=?', (member_id,)).fetchone()
    return format_subscription(updated, now=ts), True, 'resumed'


def admin_set_plus(db, member_id, enabled, now=None):
    """Grant or revoke lifetime admin Linkten+ membership from Dashboard or CLI."""
    ts = time.time() if now is None else float(now)
    row = db.execute('SELECT * FROM subscriptions WHERE member_id=?', (member_id,)).fetchone()
    prev_plan = row['plan'] if row else 'free'
    sub_id = row['id'] if row else secrets.token_hex(16)
    if enabled:
        if row:
            db.execute(
                '''UPDATE subscriptions
                   SET plan='plus', status='active', provider='admin_grant', billing_cycle='lifetime',
                       price_amount=0, currency='TRY', started_at=CASE WHEN started_at>0 THEN started_at ELSE ? END,
                       current_period_start=?, current_period_end=0, cancel_at_period_end=0,
                       canceled_at=NULL, updated_at=?
                   WHERE member_id=?''',
                (ts, ts, ts, member_id),
            )
        else:
            db.execute(
                '''INSERT INTO subscriptions(
                    id, member_id, plan, status, provider, billing_cycle, price_amount, currency,
                    started_at, current_period_start, current_period_end, cancel_at_period_end, canceled_at, updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                (sub_id, member_id, 'plus', 'active', 'admin_grant', 'lifetime', 0, 'TRY',
                 ts, ts, 0.0, 0, None, ts),
            )
        db.execute('UPDATE members SET is_vip=1, video_access=1 WHERE id=?', (member_id,))
        _record_event(db, member_id, sub_id, 'admin_granted', prev_plan, 'plus', 'admin_grant',
                      'Yönetici panelinden tanımlandı', now=ts)
    else:
        if row:
            db.execute(
                '''UPDATE subscriptions
                   SET plan='free', status='canceled', billing_cycle='none',
                       current_period_start=0, current_period_end=0,
                       cancel_at_period_end=0, canceled_at=?, updated_at=?
                   WHERE member_id=?''',
                (ts, ts, member_id),
            )
        db.execute('UPDATE members SET is_vip=0 WHERE id=?', (member_id,))
        _record_event(db, member_id, sub_id, 'admin_revoked', prev_plan, 'free', 'admin_grant',
                      'Yönetici panelinden kaldırıldı', now=ts)
    updated = db.execute('SELECT * FROM subscriptions WHERE member_id=?', (member_id,)).fetchone()
    return format_subscription(updated, now=ts)


def list_events(db, member_id, limit=15):
    """Return recent chronological subscription events for a member."""
    rows = db.execute(
        '''SELECT id, event_type, from_plan, to_plan, provider, note, created
           FROM subscription_events WHERE member_id=? ORDER BY created DESC, id DESC LIMIT ?''',
        (member_id, max(1, min(50, int(limit)))),
    ).fetchall()
    return [
        {
            'id': int(r['id']),
            'event_type': r['event_type'],
            'label': EVENT_LABELS.get(r['event_type'], r['event_type']),
            'from_plan': r['from_plan'] or '',
            'to_plan': r['to_plan'] or '',
            'provider': r['provider'] or '',
            'note': r['note'] or '',
            'created': float(r['created']),
        }
        for r in rows
    ]
