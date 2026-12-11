"""Personal data export and self-service account deletion."""
import json
from datetime import datetime, timezone


def _iso(value):
    if not value:
        return None
    return datetime.fromtimestamp(float(value), tz=timezone.utc).isoformat()


def export_member(accounts, member_id):
    """Return a JSON-serialisable copy of one member's data (no secrets or token hashes)."""
    with accounts.db() as db:
        member = db.execute(
            'SELECT email,display_name,username,bio,profile_public,public_stats,is_vip,created,last_login,created_ip,shortcut_mode,'
            'pref_theme,pref_mode,pref_video,pref_audio,prefs_updated,avatar_version,cover_version,profile_accent,profile_links '
            'FROM members WHERE id=?',
            (member_id,)
        ).fetchone()
        if not member:
            raise ValueError('Hesap bulunamadı. Yeniden giriş yap.')
        account = {
            'email': member['email'],
            'display_name': member['display_name'] or '',
            'username': member['username'] or '',
            'bio': member['bio'] or '',
            'profile_public': bool(member['profile_public']),
            'public_stats': bool(member['public_stats']),
            'is_vip': bool(member['is_vip']),
            'has_avatar': bool(member['avatar_version']),
            'has_cover': bool(member['cover_version']),
            'profile_accent': member['profile_accent'] or 'auto',
            'profile_links': json.loads(member['profile_links'] or '{}') if (member['profile_links'] or '').startswith('{') else {},
            'created_at': _iso(member['created']),
            'last_login_at': _iso(member['last_login']),
            'registration_ip': member['created_ip'] or '',
            'preferences': {
                'theme': member['pref_theme'] or 'dark',
                'default_mode': member['pref_mode'] or 'video',
                'favorite_video_quality': member['pref_video'] or '',
                'favorite_audio_quality': member['pref_audio'] or '',
                'shortcut_mode': member['shortcut_mode'] or 'ask',
                'updated_at': _iso(member['prefs_updated']),
            },
        }
        sessions = [
            {
                'created_at': _iso(row['created']),
                'last_seen_at': _iso(row['last_seen']),
                'device': row['device'] or '',
                'remember': bool(row['remember']),
                'expires_at': _iso(row['expires']),
            }
            for row in db.execute(
                'SELECT created,last_seen,device,remember,expires FROM browser_sessions '
                'WHERE member_id=? ORDER BY created DESC', (member_id,)
            )
        ]
        history = [
            {
                'job_id': row['job_id'],
                'title': row['title'],
                'platform': row['platform'],
                'url': row['url'],
                'thumbnail': row['thumbnail'],
                'quality': row['quality'],
                'size_bytes': row['size'],
                'download_name': row['download_name'] or '',
                'mode': row['mode'],
                'downloaded_at': _iso(row['downloaded']),
            }
            for row in db.execute(
                'SELECT job_id,title,platform,url,thumbnail,quality,size,download_name,mode,downloaded '
                'FROM download_history WHERE member_id=? ORDER BY downloaded DESC', (member_id,)
            )
        ]
        metrics = [
            {
                'job_id': row['job_id'],
                'platform': row['platform'],
                'created_at': _iso(row['created']),
                'status': row['status'],
                'mode': row['mode'],
                'size_bytes': row['size'],
                'elapsed_seconds': row['elapsed'],
                'error': row['error'],
                'downloaded': bool(row['downloaded']),
            }
            for row in db.execute(
                'SELECT job_id,platform,created,status,mode,size,elapsed,error,downloaded '
                'FROM job_metrics WHERE member_id=? ORDER BY created DESC', (member_id,)
            )
        ]
        transfer_rows = db.execute(
            'SELECT id,job_id,bytes,created FROM transfer_events WHERE member_id=? '
            'ORDER BY created DESC LIMIT 100001', (member_id,)
        ).fetchall()
        transfers = [
            {
                'id': row['id'],
                'job_id': row['job_id'],
                'bytes': row['bytes'],
                'created_at': _iso(row['created']),
            }
            for row in transfer_rows[:100000]
        ]
        shortcut = db.execute(
            'SELECT created,last_seen FROM shortcut_keys WHERE member_id=?', (member_id,)
        ).fetchone()
        audit = [
            {'action': row['action'], 'created_at': _iso(row['created'])}
            for row in db.execute(
                'SELECT action,created FROM membership_audit WHERE member_id=? ORDER BY created DESC',
                (member_id,)
            )
        ]
        code_requests = [
            {
                'purpose': row['purpose'],
                'created_at': _iso(row['created']),
                'verified': bool(row['verified']),
            }
            for row in db.execute(
                'SELECT purpose,created,verified FROM email_codes WHERE email=? ORDER BY created DESC',
                (member['email'],)
            )
        ]
        sub_row = db.execute(
            'SELECT id,plan,status,provider,billing_cycle,price_amount,currency,started_at,'
            'current_period_start,current_period_end,cancel_at_period_end,canceled_at,updated_at '
            'FROM subscriptions WHERE member_id=?',
            (member_id,),
        ).fetchone()
        subscription = {
            'plan': sub_row['plan'] if sub_row else ('plus' if member['is_vip'] else 'free'),
            'status': sub_row['status'] if sub_row else 'active',
            'provider': sub_row['provider'] if sub_row else 'none',
            'billing_cycle': sub_row['billing_cycle'] if sub_row else 'none',
            'price_amount': int(sub_row['price_amount'] or 0) if sub_row else 0,
            'currency': (sub_row['currency'] or 'TRY') if sub_row else 'TRY',
            'started_at': _iso(sub_row['started_at']) if sub_row else None,
            'current_period_start': _iso(sub_row['current_period_start']) if sub_row else None,
            'current_period_end': _iso(sub_row['current_period_end']) if sub_row else None,
            'cancel_at_period_end': bool(sub_row['cancel_at_period_end']) if sub_row else False,
            'canceled_at': _iso(sub_row['canceled_at']) if sub_row else None,
            'updated_at': _iso(sub_row['updated_at']) if sub_row else None,
        }
        sub_events = [
            {
                'event_type': row['event_type'],
                'from_plan': row['from_plan'] or '',
                'to_plan': row['to_plan'] or '',
                'provider': row['provider'] or '',
                'note': row['note'] or '',
                'created_at': _iso(row['created']),
            }
            for row in db.execute(
                'SELECT event_type,from_plan,to_plan,provider,note,created '
                'FROM subscription_events WHERE member_id=? ORDER BY created DESC, id DESC',
                (member_id,),
            )
        ]

    return {
        'export_version': 1,
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'account': account,
        'subscription': subscription,
        'subscription_events': sub_events,
        'sessions': sessions,
        'download_history': history,
        'job_metrics': metrics,
        'transfer_events': transfers,
        'transfer_events_truncated': len(transfer_rows) > 100000,
        'shortcut': {
            'enabled': bool(shortcut),
            'created_at': _iso(shortcut['created']) if shortcut else None,
            'last_seen_at': _iso(shortcut['last_seen']) if shortcut else None,
        },
        'membership_audit': audit,
        'email_verification_requests': code_requests,
        'notes': [
            'Bu dosya Linkten hesabındaki kişisel verilerin bir kopyasıdır.',
            'Şifre özetleri, oturum çerezleri ve kestirme anahtarları güvenlik nedeniyle dışa aktarılmaz.',
        ],
    }


def export_json(accounts, member_id):
    return json.dumps(export_member(accounts, member_id), ensure_ascii=False, indent=2)


def delete_account(accounts, member_id, password):
    return accounts.delete_self(member_id, password)
