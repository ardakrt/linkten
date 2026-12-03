import json
import tempfile
import time
import unittest
from pathlib import Path

from linkten.accounts import Accounts
from linkten.member_data import delete_account, export_member


class AccountDataTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.store = Accounts(Path(self.folder.name) / 'members.sqlite3')
        self.email = 'data-owner@example.com'
        self.password = 'correct-horse-battery'
        self.member = self.store.create(self.email, self.password, approved=True)
        with self.store.db() as db:
            db.execute("INSERT INTO download_history(job_id,member_id,title,platform,url,thumbnail,quality,size,downloaded,mode,download_name) "
                       "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                       ('a' * 32, self.member, 'Test video', 'YouTube', 'https://example.com/v', '', '720', 12, time.time(), 'video', 'test.mp4'))
            db.execute("INSERT INTO job_metrics(job_id,member_id,platform,created,status,mode,size,downloaded) VALUES (?,?,?,?,?,?,?,?)",
                       ('a' * 32, self.member, 'YouTube', time.time(), 'complete', 'video', 12, 1))
            db.execute("INSERT INTO transfer_events(id,member_id,job_id,bytes,created) VALUES (?,?,?,?,?)",
                       ('t1', self.member, 'a' * 32, 12, time.time()))
            db.execute("INSERT INTO browser_sessions(token_hash,member_id,remember,expires,created,device,last_seen) VALUES (?,?,?,?,?,?,?)",
                       (self.store.digest('session-token'), self.member, 0, None, time.time(), 'Test cihazı', time.time()))
            db.execute("INSERT INTO shortcut_keys(member_id,token_hash,created) VALUES (?,?,?)",
                       (self.member, self.store.digest('akis_test'), time.time()))
            db.execute("INSERT INTO membership_audit(member_id,action,created) VALUES (?,?,?)",
                       (self.member, 'create', time.time()))
        self.store.create_email_code(self.email, 'reset')

    def test_export_contains_personal_data_but_no_secrets(self):
        data = export_member(self.store, self.member)
        raw = json.dumps(data, ensure_ascii=False)
        self.assertEqual(data['account']['email'], self.email)
        self.assertEqual(data['download_history'][0]['title'], 'Test video')
        self.assertEqual(data['transfer_events'][0]['bytes'], 12)
        self.assertEqual(data['shortcut']['enabled'], True)
        for secret in ('password_hash', 'token_hash', 'code_hash', self.store.digest('session-token')):
            self.assertNotIn(secret, raw)
        self.assertNotIn(self.password, raw)

    def test_wrong_password_does_not_delete(self):
        with self.assertRaises(ValueError):
            delete_account(self.store, self.member, 'wrong-password')
        self.assertTrue(self.store.exists(self.member))

    def test_delete_cascades_and_cleans_identifiers(self):
        delete_account(self.store, self.member, self.password)
        self.assertFalse(self.store.exists(self.member))
        with self.store.db() as db:
            for table, column, value in (
                ('browser_sessions', 'member_id', self.member),
                ('download_history', 'member_id', self.member),
                ('job_metrics', 'member_id', self.member),
                ('transfer_events', 'member_id', self.member),
                ('shortcut_keys', 'member_id', self.member),
                ('membership_audit', 'member_id', self.member),
                ('email_codes', 'email', self.email),
            ):
                count = db.execute(f'SELECT COUNT(*) FROM {table} WHERE {column}=?', (value,)).fetchone()[0]
                self.assertEqual(count, 0, table)

    def test_admin_delete_cleans_same_rows(self):
        self.store.manage(self.member, 'delete')
        self.assertFalse(self.store.exists(self.member))
        with self.store.db() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM email_codes WHERE email=?', (self.email,)).fetchone()[0], 0)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM membership_audit WHERE member_id=?', (self.member,)).fetchone()[0], 0)

    def test_maintenance_drops_expired_codes(self):
        with self.store.db() as db:
            db.execute('UPDATE email_codes SET expires=?', (time.time() - 90000,))
        self.store.maintenance()
        with self.store.db() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM email_codes WHERE email=?', (self.email,)).fetchone()[0], 0)


if __name__ == '__main__':
    unittest.main()
