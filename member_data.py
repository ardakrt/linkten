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
            'SELECT email,display_name,created,last_login,created_ip FROM members WHERE id=?',
            (member_id,)
        ).fetchone()
        if not member:
            raise ValueError('Hesap bulunamadı. Yeniden giriş yap.')
        account = {
            'email': member['email'],
            'display_name': member['display_name'] or '',
            'created_at': _iso(member['created']),
            'last_login_at': _iso(member['last_login']),
            'registration_ip': member['created_ip'] or '',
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

    return {
        'export_version': 1,
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'account': account,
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
            'Bu dosya Akış hesabındaki kişisel verilerin bir kopyasıdır.',
            'Şifre özetleri, oturum çerezleri ve kestirme anahtarları güvenlik nedeniyle dışa aktarılmaz.',
        ],
    }


def export_json(accounts, member_id):
    return json.dumps(export_member(accounts, member_id), ensure_ascii=False, indent=2)


def delete_account(accounts, member_id, password):
    return accounts.delete_self(member_id, password)
