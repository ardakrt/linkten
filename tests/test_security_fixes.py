"""Regression coverage for the confirmed October security findings; no live APIs."""
import importlib
import os
import sqlite3
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from linkten.accounts import Accounts
from linkten.job_state import JobState, JobQueue


class AccountSecurityFixTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.store = Accounts(Path(self.folder.name) / 'members.db')
        self.addCleanup(self.close_store)

    def close_store(self):
        if self.store._conn is not None:
            self.store._conn.close()
            self.store._conn = None

    def member(self, email='owner@example.invalid'):
        uid = self.store.create(email, 'original-password', True)
        return uid, self.store.login(email, 'original-password', True)

    def test_failed_code_attempts_persist_and_lock_even_correct_code(self):
        for purpose in ('register', 'reset'):
            email = purpose + '@example.invalid'
            if purpose == 'reset':
                self.member(email)
            code = self.store.create_email_code(email, purpose)
            for expected in range(1, 6):
                with self.assertRaises(ValueError):
                    self.store.verify_email_code(email, '000000', purpose)
                with closing(sqlite3.connect(self.store.path)) as db:
                    self.assertEqual(db.execute('SELECT attempts FROM email_codes WHERE email=?', (email,)).fetchone()[0], expected)
            with self.assertRaises(ValueError):
                self.store.verify_email_code(email, code, purpose)

    def test_code_consumption_is_atomic(self):
        email = 'atomic@example.invalid'
        code = self.store.create_email_code(email, 'register')
        def consume(_):
            try:
                return self.store.verify_email_code(email, code, 'register')
            except ValueError:
                return False
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(list(pool.map(consume, range(2))).count(True), 1)

    def test_unverified_email_cannot_reserve_victim_google_account(self):
        uid, token = self.member()
        with self.assertRaises(ValueError):
            self.store.update_profile(uid, token, dict(action='email', email='victim@example.invalid', current_password='original-password'))
        self.assertEqual(self.store.profile(uid)['email'], 'owner@example.invalid')
        victim = self.store.login_oauth('victim@example.invalid', subject='victim-google-id')
        self.assertNotEqual(self.store.authenticate(victim)['id'], uid)

    def test_email_change_code_is_bound_to_member_and_purpose(self):
        uid, token = self.member()
        other, _ = self.member('other@example.invalid')
        code = self.store.create_email_code('new@example.invalid', 'change-email', member_id=other)
        payload = dict(action='email', email='new@example.invalid', current_password='original-password', code=code)
        with self.assertRaises(ValueError):
            self.store.update_profile(uid, token, payload)
        self.assertEqual(self.store.profile(uid)['email'], 'owner@example.invalid')
        code = self.store.create_email_code('own-new@example.invalid', 'change-email', member_id=uid)
        self.store.update_profile(uid, token, dict(payload, email='own-new@example.invalid', code=code))
        self.assertEqual(self.store.profile(uid)['email'], 'own-new@example.invalid')
        with self.assertRaises(ValueError):
            self.store.verify_email_code('own-new@example.invalid', code, 'change-email', member_id=uid)

    def test_legacy_unverified_address_reclaims_sessions_and_password(self):
        uid, token = self.member('victim@example.invalid')
        key = self.store.rotate_shortcut(uid)
        with self.store.db() as db:
            db.execute('UPDATE members SET email_verified=0 WHERE id=?', (uid,))
        victim = self.store.login_oauth('victim@example.invalid', subject='victim-google-id')
        self.assertEqual(self.store.authenticate(victim)['id'], uid)
        self.assertIsNone(self.store.authenticate(token))
        self.assertIsNone(self.store.authenticate_shortcut(key))
        with self.assertRaises(ValueError):
            self.store.login('victim@example.invalid', 'original-password', True)

    def test_google_subject_is_stable_and_cannot_be_replaced_by_email_match(self):
        token = self.store.login_oauth('google@example.invalid', subject='original-google-id')
        uid = self.store.authenticate(token)['id']
        moved = self.store.login_oauth('renamed@example.invalid', subject='original-google-id')
        self.assertEqual(self.store.authenticate(moved)['id'], uid)
        with self.assertRaises(PermissionError):
            self.store.login_oauth('google@example.invalid', subject='different-google-id')

    def test_legacy_migration_distrusts_unverified_profile_email_changes(self):
        uid, token = self.member()
        safe, safe_token = self.member('safe@example.invalid')
        with self.store.db() as db:
            members = db.execute('SELECT id,email,password_hash,approved,video_access,created,last_login FROM members').fetchall()
            sessions = db.execute('SELECT token_hash,member_id,remember,expires,created FROM browser_sessions').fetchall()
        legacy = Path(self.folder.name) / 'legacy.db'
        with closing(sqlite3.connect(legacy)) as db:
            db.executescript('''
                CREATE TABLE members(id TEXT PRIMARY KEY,email TEXT UNIQUE NOT NULL,password_hash TEXT NOT NULL,
                    approved INTEGER NOT NULL,video_access INTEGER NOT NULL,created REAL NOT NULL,last_login REAL);
                CREATE TABLE browser_sessions(token_hash TEXT PRIMARY KEY,member_id TEXT NOT NULL,
                    remember INTEGER NOT NULL,expires REAL,created REAL NOT NULL);
                CREATE TABLE membership_audit(id INTEGER PRIMARY KEY,member_id TEXT,action TEXT NOT NULL,created REAL NOT NULL);
            ''')
            db.executemany('INSERT INTO members VALUES (?,?,?,?,?,?,?)',members)
            db.executemany('INSERT INTO browser_sessions VALUES (?,?,?,?,?)',sessions)
            db.execute("INSERT INTO membership_audit(member_id,action,created) VALUES (?,'profile-email',?)", (uid,time.time()))
            db.commit()
        self.close_store()
        self.store = Accounts(legacy)
        with self.store.db() as db:
            rows = dict(db.execute('SELECT id,email_verified FROM members').fetchall())
        self.assertEqual(rows[uid], 0)
        self.assertEqual(rows[safe], 1)
        self.assertTrue(self.store.authenticate(safe_token))
        self.assertIsNone(self.store.authenticate(token))
        with self.assertRaises(ValueError):
            self.store.login('owner@example.invalid', 'original-password', True)


class GuestSecurityFixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('SESSION_SECRET', 'test-only')
        os.environ.setdefault('DATA_DIR', tempfile.mkdtemp())
        with patch('threading.Thread.start'):
            cls.module = importlib.import_module('linkten.app')

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        root = Path(self.folder.name)
        self.store = Accounts(root / 'members.db')
        self.jobs = {}
        self.state = JobState(root / 'jobs.db')
        self.queue = JobQueue(self.jobs, self.state)
        for name, value in [('accounts',self.store),('DATA',root),('jobs',self.jobs),('state',self.state),('work',self.queue)]:
            patcher = patch.object(self.module,name,value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(self.close_store)
        self.url = 'https://www.youtube.com/watch?v=jNQXAC9IVRw'
        patcher = patch.object(self.module,'validate_url',return_value=(self.url,'YouTube'))
        patcher.start()
        self.addCleanup(patcher.stop)

    def close_store(self):
        if self.store._conn is not None:
            self.store._conn.close()

    def submit(self, ip='198.51.100.77', batch=False):
        return self.module.app.test_client().post('/indir/api/batch' if batch else '/indir/api/inspect',
            json={'urls':[self.url]} if batch else {'url':self.url}, environ_overrides={'REMOTE_ADDR':ip})

    def test_cookie_reset_cannot_bypass_ip_pending_limit_including_batch(self):
        self.assertEqual(self.submit().status_code,202)
        self.assertEqual(self.submit(batch=True).status_code,202)
        self.assertEqual(self.submit().status_code,429)
        self.assertTrue(all(j.get('_guest_network') for j in self.jobs.values()))

    def test_ipv6_addresses_share_the_same_64_bit_network_budget(self):
        self.assertEqual(self.submit('2001:db8:1::1').status_code,202)
        self.assertEqual(self.submit('2001:db8:1::2').status_code,202)
        self.assertEqual(self.submit('2001:db8:1::3').status_code,429)

    def test_global_guest_cap_reserves_capacity_for_members(self):
        for i in range(self.module.GUEST_GLOBAL_PENDING):
            self.assertEqual(self.submit('198.51.100.'+str(i+1)).status_code,202)
        self.assertEqual(self.submit('203.0.113.2').status_code,429)
        uid = self.store.create('member@example.invalid','original-password',True)
        client = self.module.app.test_client()
        self.assertEqual(client.post('/indir/api/login',json={'email':'member@example.invalid','password':'original-password'}).status_code,200)
        self.assertEqual(client.post('/indir/api/inspect',json={'url':self.url}).status_code,202)

    def test_cookie_reset_cannot_reset_hourly_network_budget(self):
        for _ in range(10):
            self.assertEqual(self.submit().status_code,202)
            for job in self.jobs.values():
                job['status']='error'
                self.queue.discard(job['id'])
        self.assertEqual(self.submit().status_code,429)

    def test_email_change_http_flow_requires_login_password_and_scoped_code(self):
        guest = self.module.app.test_client()
        self.assertEqual(guest.post('/indir/api/auth/send-code',json={'email':'new@example.invalid','purpose':'change-email'}).status_code,401)
        uid = self.store.create('owner@example.invalid','original-password',True)
        client = self.module.app.test_client()
        self.assertEqual(client.post('/indir/api/login',json={'email':'owner@example.invalid','password':'original-password'}).status_code,200)
        with patch.object(self.module,'send_verification_email',return_value=(True,'SENT')) as send:
            result = client.post('/indir/api/auth/send-code',json={'email':'new@example.invalid','purpose':'change-email'})
        self.assertEqual(result.status_code,200)
        code = send.call_args.args[1]
        body = {'action':'email','email':'new@example.invalid','current_password':'original-password'}
        self.assertEqual(client.post('/indir/api/profile',json=body).status_code,400)
        self.assertEqual(self.store.profile(uid)['email'],'owner@example.invalid')
        self.assertEqual(client.post('/indir/api/profile',json=dict(body,code=code)).status_code,200)
        self.assertEqual(self.store.profile(uid)['email'],'new@example.invalid')


if __name__ == '__main__':
    unittest.main()
