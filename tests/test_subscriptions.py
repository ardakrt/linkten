"""End-to-end tests for Linkten Free & Linkten+ self-service subscription system."""
import json
import os
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault('SESSION_SECRET', 'test-secret-subscriptions-0123456789')
if not os.environ.get('DATA_DIR'):
    import atexit, shutil
    _test_data_dir = tempfile.mkdtemp(prefix='linkten-test-')
    os.environ['DATA_DIR'] = _test_data_dir
    atexit.register(shutil.rmtree, _test_data_dir, ignore_errors=True)
os.environ['AKIS_SKIP_WORKERS'] = '1'

import linkten.accounts as accounts_mod
import linkten.app as video_app
import linkten.member_data as member_data
import linkten.subscriptions as subscriptions


class SubscriptionSystemTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.prev_accounts = video_app.accounts
        self.prev_data = video_app.DATA
        self.prev_jobs = video_app.jobs
        self.prev_mail = video_app.send_subscription_email
        self.sent_emails = []

        def fake_mail(to_email, event_type, *, display_name='', period_end=None):
            self.sent_emails.append((to_email, event_type, display_name, period_end))
            return True, 'MOCK'

        video_app.DATA = self.root
        video_app.accounts = accounts_mod.Accounts(self.root / 'members.sqlite3')
        video_app.jobs = {}
        video_app.send_subscription_email = fake_mail
        self.client = video_app.app.test_client()

        self.member_id = video_app.accounts.create(
            'plus-user@example.com', 'SuperSecretPass123!', approved=True
        )
        self.token = video_app.accounts.issue_session(self.member_id, remember=True, device='TestBrowser')
        self.client.set_cookie(video_app.COOKIE, self.token, path=video_app.BASE)

    def tearDown(self):
        video_app.accounts = self.prev_accounts
        video_app.DATA = self.prev_data
        video_app.jobs = self.prev_jobs
        video_app.send_subscription_email = self.prev_mail
        self.tmp.cleanup()

    def _headers(self):
        return {'Origin': 'http://localhost', 'Sec-Fetch-Site': 'same-origin'}

    def test_legacy_vip_backfill_on_schema_init(self):
        db_path = self.root / 'legacy.sqlite3'
        conn = sqlite3.connect(db_path)
        conn.executescript('''
            CREATE TABLE members (
                id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL, approved INTEGER NOT NULL DEFAULT 1,
                video_access INTEGER NOT NULL DEFAULT 1,
                created REAL NOT NULL, last_login REAL,
                email_verified INTEGER NOT NULL DEFAULT 1,
                display_name TEXT NOT NULL DEFAULT '',
                created_ip TEXT NOT NULL DEFAULT '',
                shortcut_mode TEXT NOT NULL DEFAULT 'ask',
                is_vip INTEGER NOT NULL DEFAULT 0
            );
            INSERT INTO members(id, email, password_hash, approved, video_access, created, is_vip)
            VALUES ('legacyvip1', 'vip@example.com', 'hash', 1, 1, 1700000000, 1);
        ''')
        conn.commit()
        conn.close()

        acc = accounts_mod.Accounts(db_path)
        sub = acc.subscription('legacyvip1')
        self.assertEqual(sub['plan'], 'plus')
        self.assertEqual(sub['provider'], 'admin_grant')
        self.assertEqual(sub['billing_cycle'], 'lifetime')
        self.assertTrue(sub['is_admin_grant'])
        self.assertFalse(sub['can_cancel'])
        ent = acc.entitlements('legacyvip1')
        self.assertTrue(ent['is_plus'])
        self.assertTrue(ent['unlimited'])

    def test_full_self_service_lifecycle_and_emails(self):
        # 1. Starts on Free
        res = self.client.get('/indir/api/subscription')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.headers.get('Cache-Control'), 'no-store')
        data = res.get_json()
        self.assertEqual(data['subscription']['plan'], 'free')
        self.assertTrue(data['subscription']['can_activate'])
        self.assertFalse(data['subscription']['can_cancel'])
        self.assertEqual(len(data['plans']), 2)
        self.assertEqual(data['usage']['pending_limit'], subscriptions.PLANS['free']['quotas']['pending'])
        self.assertEqual(data['usage']['hourly_limit'], subscriptions.PLANS['free']['quotas']['hourly_jobs'])

        # 2. Activate free Linkten+
        res = self.client.post('/indir/api/subscription/activate', json={}, headers=self._headers())
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data['changed'])
        self.assertEqual(data['subscription']['plan'], 'plus')
        self.assertEqual(data['subscription']['status'], 'active')
        self.assertEqual(data['subscription']['provider'], 'free_launch')
        self.assertEqual(data['subscription']['price_amount'], 0)
        self.assertTrue(data['subscription']['can_cancel'])
        self.assertEqual(data['usage']['pending_limit'], subscriptions.PLANS['plus']['quotas']['pending'])
        self.assertEqual(data['usage']['hourly_limit'], subscriptions.PLANS['plus']['quotas']['hourly_jobs'])
        self.assertFalse(data['usage']['unlimited'])

        # Session reflects Plus immediately
        sess = self.client.get('/indir/api/session').get_json()
        self.assertTrue(sess['is_vip'])
        self.assertEqual(sess['plan'], 'plus')
        self.assertEqual(sess['subscription_status'], 'active')

        # Idempotent re-activate
        res2 = self.client.post('/indir/api/subscription/activate', json={}, headers=self._headers())
        self.assertEqual(res2.status_code, 200)
        self.assertFalse(res2.get_json()['changed'])

        # 3. Schedule cancel at period end
        res = self.client.post('/indir/api/subscription/cancel', json={}, headers=self._headers())
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data['changed'])
        self.assertEqual(data['subscription']['plan'], 'plus')
        self.assertEqual(data['subscription']['status'], 'canceling')
        self.assertTrue(data['subscription']['cancel_at_period_end'])
        self.assertTrue(data['subscription']['can_resume'])
        self.assertFalse(data['subscription']['can_cancel'])
        self.assertTrue(video_app.accounts.is_vip(self.member_id))

        # 4. Resume before period end
        res = self.client.post('/indir/api/subscription/resume', json={}, headers=self._headers())
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data['changed'])
        self.assertEqual(data['subscription']['status'], 'active')
        self.assertFalse(data['subscription']['cancel_at_period_end'])
        self.assertTrue(data['subscription']['can_cancel'])

        # Wait briefly for daemon email threads
        deadline = time.time() + 2.0
        while len(self.sent_emails) < 3 and time.time() < deadline:
            time.sleep(0.05)
        event_types = [ev[1] for ev in self.sent_emails]
        self.assertIn('activated', event_types)
        self.assertIn('cancel_scheduled', event_types)
        self.assertIn('resumed', event_types)

        # KVKK export includes subscription & events
        exported = member_data.export_member(video_app.accounts, self.member_id)
        self.assertEqual(exported['subscription']['plan'], 'plus')
        self.assertGreaterEqual(len(exported['subscription_events']), 3)

    def test_period_auto_renewal_and_expiration_to_free(self):
        t0 = 1800000000.0
        sub, changed, _ev = video_app.accounts.activate_plus(self.member_id, now=t0)
        self.assertTrue(changed)
        first_end = sub['current_period_end']
        self.assertAlmostEqual(first_end, t0 + subscriptions.PLAN_PERIOD_SECONDS, delta=1.0)

        # After 31 days without cancel -> auto-renewed seamlessly
        t_renew = first_end + 86400.0
        changed_count = video_app.accounts.reconcile_due_subscriptions(now=t_renew)
        self.assertEqual(changed_count, 1)
        sub2 = video_app.accounts.subscription(self.member_id, now=t_renew)
        self.assertEqual(sub2['plan'], 'plus')
        self.assertEqual(sub2['status'], 'active')
        self.assertGreater(sub2['current_period_end'], t_renew)

        # Now cancel and let period expire -> transitions to Free & is_vip=0
        video_app.accounts.cancel_plus(self.member_id, now=t_renew + 60)
        t_expire = sub2['current_period_end'] + 10.0
        sub3 = video_app.accounts.subscription(self.member_id, now=t_expire)
        self.assertEqual(sub3['plan'], 'free')
        self.assertFalse(sub3['is_plus'])
        self.assertFalse(video_app.accounts.is_vip(self.member_id))

        events = [e['event_type'] for e in video_app.accounts.subscription_events(self.member_id)]
        self.assertIn('renewed', events)
        self.assertIn('expired_to_free', events)

    def test_admin_grant_is_unlimited_and_cannot_be_self_canceled(self):
        video_app.accounts.manage(self.member_id, 'grant_vip')
        ent = video_app.accounts.entitlements(self.member_id)
        self.assertTrue(ent['is_plus'])
        self.assertTrue(ent['unlimited'])

        res = self.client.post('/indir/api/subscription/cancel', json={}, headers=self._headers())
        self.assertEqual(res.status_code, 400)

        listing = video_app.accounts.listing()
        row = next(r for r in listing if r['id'] == self.member_id)
        self.assertEqual(row['subscription_provider'], 'admin_grant')
        self.assertEqual(row['subscription_plan'], 'plus')

        video_app.accounts.manage(self.member_id, 'revoke_vip')
        self.assertFalse(video_app.accounts.is_vip(self.member_id))

    def test_free_quota_limit_returns_plus_upgrade_signal_and_plus_has_fair_use_cap(self):
        owner = 'member:' + self.member_id
        # Fill Free pending cap (4)
        for i in range(4):
            video_app.jobs[f'jobfree{i:024d}'] = {
                'id': f'jobfree{i:024d}',
                'owner': owner,
                'status': 'downloading',
                'platform': 'YouTube',
            }
        with self.assertRaises(video_app.PlusUpgradePrompt):
            video_app.admit_work(owner)

        # Activate free Plus -> 4 pending is now allowed (limit is 12)
        video_app.accounts.activate_plus(self.member_id)
        video_app.admit_work(owner)  # Does not raise

        # Fill up to self-service Plus fair-use ceiling (12) -> blocked with regular ValueError (not PlusUpgradePrompt)
        for i in range(4, 12):
            video_app.jobs[f'jobplus{i:024d}'] = {
                'id': f'jobplus{i:024d}',
                'owner': owner,
                'status': 'downloading',
                'platform': 'YouTube',
            }
        with self.assertRaises(ValueError) as ctx_err:
            video_app.admit_work(owner)
        self.assertNotIsInstance(ctx_err.exception, video_app.PlusUpgradePrompt)

    def test_legal_pages_reflect_free_plus_terms(self):
        terms = self.client.get('/indir/kullanim-sartlari').get_data(as_text=True)
        privacy = self.client.get('/indir/gizlilik').get_data(as_text=True)
        self.assertIn('Linkten+ ücretsiz dönem koşulları', terms)
        self.assertIn('ödeme veya kart bilgisi istenmez', terms)
        self.assertIn('abonelik bilgileri', privacy)
        self.assertIn('abonelik durum e-postalarının', privacy)

    def test_minimal_editorial_email_templates(self):
        import linkten.mailer as mailer
        sub_html = mailer.subscription_email_template('activated', display_name='Arda <Test>', period_end=1800000000)
        self.assertIn('email-logo.png?v=3', sub_html)
        self.assertIn('Arda &lt;Test&gt;', sub_html)
        self.assertIn('ayarlar#abonelik', sub_html)
        self.assertIn('Aboneliği yönet', sub_html)
        code_html = mailer.email_html_template('482916', 'register')
        self.assertIn('email-logo.png?v=3', code_html)
        self.assertIn('482916', code_html)
        self.assertIn('15 dk geçerli', code_html)


if __name__ == '__main__':
    unittest.main()
