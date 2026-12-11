#!/usr/bin/env python3
"""Standalone Linkten membership administration CLI (no dashboard or web app needed)."""
import argparse
import getpass
import json
import os
import sqlite3
import sys
import time
from datetime import datetime
from pathlib import Path

from . import avatar_media
from . import maintenance as maintenance_mod


def load_env(path):
    for line in Path(path).read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
            value = value[1:-1]
        os.environ.setdefault(key, value)


def when(value):
    if not value:
        return '-'
    return datetime.fromtimestamp(float(value)).astimezone().strftime('%Y-%m-%d %H:%M')


def size(value):
    value = float(value or 0)
    for unit in ('B', 'KB', 'MB', 'GB', 'TB'):
        if abs(value) < 1024 or unit == 'TB':
            return f'{value:.0f} {unit}' if unit == 'B' else f'{value:.1f} {unit}'
        value /= 1024


def _revoke_member_shares(directory, member_id):
    """Revoke all active share links owned by member_id in jobs.sqlite3 if present."""
    jobs_db = Path(directory) / 'jobs.sqlite3'
    if not jobs_db.is_file():
        return 0
    conn = sqlite3.connect(str(jobs_db), timeout=10)
    try:
        has_table = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='share_links'"
        ).fetchone()
        if not has_table:
            return 0
        with conn:
            cur = conn.execute(
                'UPDATE share_links SET revoked=1 WHERE owner=? AND revoked=0',
                ('member:' + member_id,),
            )
            return int(cur.rowcount or 0)
    except sqlite3.Error as exc:
        _emit(f'Uyarı: Paylaşım bağlantıları iptal edilemedi ({type(exc).__name__}).', err=True)
        return 0
    finally:
        conn.close()


def _emit(text='', *, err=False):
    stream = sys.stderr if err else sys.stdout
    message = str(text)
    try:
        print(message, file=stream)
    except UnicodeEncodeError:
        encoding = getattr(stream, 'encoding', None) or 'ascii'
        safe = message.encode(encoding, errors='replace').decode(encoding, errors='replace')
        print(safe, file=stream)


def _emit_json(payload):
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    try:
        print(text, file=sys.stdout)
    except UnicodeEncodeError:
        print(json.dumps(payload, ensure_ascii=True, indent=2), file=sys.stdout)


def _prompt(text):
    try:
        return input(text)
    except UnicodeEncodeError:
        encoding = getattr(sys.stdout, 'encoding', None) or 'ascii'
        safe = str(text).encode(encoding, errors='replace').decode(encoding, errors='replace')
        return input(safe)


def _secret_prompt(text):
    try:
        return getpass.getpass(text)
    except UnicodeEncodeError:
        encoding = getattr(sys.stderr, 'encoding', None) or getattr(sys.stdout, 'encoding', None) or 'ascii'
        safe = str(text).encode(encoding, errors='replace').decode(encoding, errors='replace')
        return getpass.getpass(safe)


def ask_password(args):
    from .accounts import password_value
    if getattr(args, 'password_stdin', False):
        value = sys.stdin.readline().rstrip('\r\n')
        return password_value(value)
    first = _secret_prompt('Yeni şifre: ')
    second = _secret_prompt('Yeni şifre tekrar: ')
    if first != second:
        raise ValueError('Şifreler eşleşmiyor.')
    return password_value(first)


def main(argv=None):
    parser = argparse.ArgumentParser(description='Linkten üyelik yönetimi')
    parser.add_argument('--data-dir', help='members.sqlite3 dosyasının bulunduğu dizin')
    parser.add_argument('--env-file', help='DATA_DIR gibi ayarları oku (ör. /etc/video-downloader.env)')
    parser.add_argument('--json', action='store_true', help='Uygun komutlarda JSON çıktısı ver')
    sub = parser.add_subparsers(dest='command', required=True)

    sub.add_parser('list', help='Üyeleri listele')
    p = sub.add_parser('show', help='Tek üyeyi göster'); p.add_argument('email')
    p = sub.add_parser('create', help='Onaylı üye oluştur'); p.add_argument('email'); p.add_argument('--password-stdin', action='store_true')
    for name, text in [
        ('approve', 'Üyeliği onayla'),
        ('grant', 'Video erişimini aç'),
        ('revoke', 'Video erişimini kapat'),
        ('grant-vip', 'VIP üyelik ver'),
        ('revoke-vip', 'VIP üyeliği kaldır'),
        ('grant-admin', 'Admin yetkisi ver'),
        ('revoke-admin', 'Admin yetkisini kaldır'),
        ('ban', 'Üyeyi yasakla'),
        ('unban', 'Üye yasağını kaldır'),
    ]:
        p = sub.add_parser(name, help=text); p.add_argument('member_id')
        if name == 'ban':
            p.add_argument('--reason', default='', help='Yasaklama sebebi')
            p.add_argument('--hours', type=float, default=0, help='Süreli yasaklama saati (0 = kalıcı)')
    p = sub.add_parser('delete', help='Üyeyi ve verilerini sil'); p.add_argument('member_id'); p.add_argument('--yes', action='store_true')
    p = sub.add_parser('reset-password', help='Şifreyi yönetici olarak sıfırla'); p.add_argument('email'); p.add_argument('--password-stdin', action='store_true')
    p = sub.add_parser('sessions', help='Açık oturumları göster'); p.add_argument('email')
    p = sub.add_parser('revoke-sessions', help='Tüm oturumları kapat'); p.add_argument('email')
    sub.add_parser('stats', help='Kullanım özeti')
    pm = sub.add_parser('maintenance', help='Bakım modunu görüntüle, aç veya kapat')
    pm.add_argument('state', choices=('status', 'on', 'off'), help='status, on veya off')
    pm.add_argument('--message', default='', help='Bakım sayfasında gösterilecek özel mesaj')
    pm.add_argument('--eta', default='', help='Tahmini dönüş süresi veya saati (ör. 15 dakika)')
    pm.add_argument('--retry-after', type=int, default=maintenance_mod.DEFAULT_RETRY_AFTER, help='HTTP Retry-After saniye değeri')

    args = parser.parse_args(argv)
    if args.env_file:
        load_env(args.env_file)
    from .accounts import Accounts, email_address
    directory = Path(args.data_dir or os.environ.get('DATA_DIR') or 'data').resolve()
    if args.command == 'maintenance':
        if args.state == 'status':
            st = maintenance_mod.read_state(directory)
            if args.json:
                _emit_json(st)
            else:
                _emit(f"Bakım modu: {'AÇIK' if st['enabled'] else 'KAPALI'}")
                if st.get('message'):
                    _emit(f"Mesaj: {st['message']}")
                if st.get('eta'):
                    _emit(f"Tahmini dönüş: {st['eta']}")
            return 0
        enabled = args.state == 'on'
        st = maintenance_mod.write_state(
            directory,
            enabled=enabled,
            message=args.message if enabled else '',
            eta=args.eta if enabled else '',
            retry_after=args.retry_after,
            updated_by='cli',
        )
        if args.json:
            _emit_json(st)
        else:
            _emit('Bakım modu açıldı.' if enabled else 'Bakım modu kapatıldı.')
        return 0
    database = directory / 'members.sqlite3'
    if not database.is_file():
        _emit(f'Hata: üyelik veritabanı bulunamadı: {database}', err=True)
        return 2
    accounts = Accounts(database)

    try:
        if args.command == 'list':
            rows = accounts.listing()
            if args.json:
                _emit_json(rows)
                return 0
            _emit(f"{'ID':<34} {'E-posta':<38} {'Onay':<4} {'Video':<5} {'VIP':<3} {'Admin':<5} {'Oturum':>6}  {'Kayıt':<16} {'Son giriş':<16}")
            for row in rows:
                _emit(f"{row['id']:<34} {row['email']:<38} {'evet' if row['approved'] else 'hayır':<4} "
                      f"{'evet' if row['video_access'] else 'hayır':<5} {'evet' if row.get('is_vip') else 'hayır':<3} {'evet' if row.get('is_admin') else 'hayır':<5} {row['sessions']:>6}  "
                      f"{when(row['created']):<16} {when(row['last_login']):<16}")
            _emit(f'\nToplam {len(rows)} üye.')
            return 0

        if args.command == 'show':
            member_id = accounts.member_id(args.email)
            profile = accounts.profile(member_id)
            row = next((x for x in accounts.listing() if x['id'] == member_id), {})
            data = dict(id=member_id, **profile, approved=row.get('approved'), video_access=row.get('video_access'),
                        is_admin=bool(row.get('is_admin')), sessions=row.get('sessions'), last_login=row.get('last_login'))
            if args.json:
                _emit_json(data)
            else:
                _emit(f"ID: {member_id}\nE-posta: {profile['email']}\nAd: {profile['display_name'] or '-'}\n"
                      f"Kayıt: {when(profile['created'])}\nSon giriş: {when(row.get('last_login'))}\n"
                      f"Onay: {'evet' if row.get('approved') else 'hayır'}\nVideo erişimi: {'evet' if row.get('video_access') else 'hayır'}\n"
                      f"VIP: {'evet' if row.get('is_vip') else 'hayır'}\nAdmin: {'evet' if row.get('is_admin') else 'hayır'}\n"
                      f"Açık oturum: {row.get('sessions', 0)}")
            return 0

        if args.command == 'create':
            email = email_address(args.email)
            password = ask_password(args)
            member_id = accounts.create(email, password, approved=True)
            _emit(f'Üye oluşturuldu: {member_id}')
            _emit('E-posta doğrulaması yönetici oluşturmasında atlanır; üye hemen giriş yapabilir.')
            return 0

        if args.command in ('approve', 'grant', 'revoke', 'grant-vip', 'revoke-vip', 'grant-admin', 'revoke-admin', 'ban', 'unban'):
            action_key = {
                'grant-vip': 'grant_vip',
                'revoke-vip': 'revoke_vip',
                'grant-admin': 'grant_admin',
                'revoke-admin': 'revoke_admin',
            }.get(args.command, args.command)
            duration_seconds = max(0, int(round(float(getattr(args, 'hours', 0) or 0) * 3600))) if action_key == 'ban' else 0
            accounts.manage(args.member_id, action_key, reason=getattr(args, 'reason', ''), duration_seconds=duration_seconds)
            if action_key in ('ban', 'revoke'):
                _revoke_member_shares(directory, args.member_id)
            _emit({
                'approve': 'Üyelik onaylandı.',
                'grant': 'Video erişimi açıldı.',
                'revoke': 'Video erişimi kapatıldı.',
                'grant-vip': 'VIP üyelik verildi.',
                'revoke-vip': 'VIP üyelik kaldırıldı.',
                'grant-admin': 'Admin yetkisi verildi.',
                'revoke-admin': 'Admin yetkisi kaldırıldı.',
                'ban': 'Üye yasaklandı.',
                'unban': 'Üye yasağı kaldırıldı.',
            }[args.command])
            return 0

        if args.command == 'delete':
            member_id = args.member_id
            profile = accounts.profile(member_id)
            if not args.yes:
                answer = _prompt(f"{profile['email']} üyeliğini kalıcı olarak silmek için e-postayı yaz: ").strip()
                if answer.lower() != profile['email'].lower():
                    _emit('İptal edildi.', err=True)
                    return 1
            accounts.manage(member_id, 'delete')
            avatar_media.delete_avatar(directory, member_id)
            _revoke_member_shares(directory, member_id)
            _emit('Üyelik ve bağlı veriler silindi. Çalışan işler en geç bir dakika içinde temizlenir.')
            return 0

        if args.command == 'reset-password':
            email = email_address(args.email)
            password = ask_password(args)
            member_id = accounts.set_password(email, password)
            _emit(f'Şifre sıfırlandı: {email} ({member_id}). Tüm oturumlar ve kestirme anahtarı kapatıldı.')
            return 0

        if args.command == 'sessions':
            member_id = accounts.member_id(args.email)
            with accounts.db() as db:
                rows = db.execute(
                    'SELECT created,last_seen,device,remember,expires FROM browser_sessions '
                    'WHERE member_id=? AND (expires IS NULL OR expires>?) ORDER BY created DESC',
                    (member_id, time.time())
                ).fetchall()
            rows = [dict(row) for row in rows]
            if args.json:
                _emit_json(rows)
                return 0
            if not rows:
                _emit('Açık oturum yok.')
                return 0
            for row in rows:
                _emit(f"{when(row['created'])}  son: {when(row['last_seen'])}  "
                      f"{'beni hatırla' if row['remember'] else 'kısa oturum'}  {row['device'] or 'bilinmeyen cihaz'}")
            return 0

        if args.command == 'revoke-sessions':
            member_id = accounts.member_id(args.email)
            accounts.revoke_session(member_id, None)
            _emit('Tüm oturumlar ve kestirme anahtarı kapatıldı.')
            return 0

        if args.command == 'stats':
            data = accounts.statistics()
            if args.json:
                _emit_json(data)
                return 0
            totals = data['totals']
            _emit(f"İşlem: {totals['jobs']}  Tamamlanan: {totals['completed']}  Hata: {totals['errors']}  "
                  f"İptal: {totals['cancelled']}")
            _emit(f"İndirme: {totals['downloads']}  Hazırlanan: {size(totals['prepared_bytes'])}  "
                  f"Trafik: {size(totals['traffic_bytes'])}")
            _emit(f"Üye: {len(data['users'])}")
            return 0
    except (ValueError, PermissionError) as error:
        _emit(f'Hata: {error}', err=True)
        return 1
    except KeyboardInterrupt:
        _emit('\nİptal edildi.', err=True)
        return 130
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
