"""Session activity, expiration/revocation boundaries and TLS cookie regressions."""
import ast
from http.cookies import SimpleCookie
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from linkten.accounts import Accounts


class ActivityTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.store=Accounts(Path(self.temp.name)/'accounts.sqlite3')
        self.member=self.store.create('activity@example.invalid','activity-password',True)
        self.token=self.store.login('activity@example.invalid','activity-password',True)

    def tearDown(self):
        if self.store._conn is not None:self.store._conn.close()
        self.temp.cleanup()

    def seen(self):
        with self.store.db() as db:
            return db.execute('SELECT last_seen,expires FROM browser_sessions WHERE token_hash=?',(self.store.digest(self.token),)).fetchone()

    def test_activity_is_throttled_and_remember_stays_persistent(self):
        first=self.seen()['last_seen']
        with patch('linkten.accounts.time.time',return_value=first+301):
            self.assertIsNotNone(self.store.authenticate(self.token))
        self.assertEqual(self.seen()['last_seen'],first+301)
        for elapsed in (302,304,310,599):
            with patch('linkten.accounts.time.time',return_value=first+elapsed):
                self.assertIsNotNone(self.store.authenticate(self.token))
        self.assertEqual(self.seen()['last_seen'],first+301)
        with patch('linkten.accounts.time.time',return_value=first+606):
            self.assertIsNotNone(self.store.authenticate(self.token))
        self.assertEqual(self.seen()['last_seen'],first+606)
        self.assertIsNone(self.seen()['expires'])

    def test_legacy_null_activity_is_filled(self):
        with self.store.db() as db:db.execute('UPDATE browser_sessions SET last_seen=NULL')
        with patch('linkten.accounts.time.time',return_value=2000000000):
            self.assertIsNotNone(self.store.authenticate(self.token))
        self.assertEqual(self.seen()['last_seen'],2000000000)

    def test_expired_or_disabled_session_is_not_touched(self):
        first=self.seen()['last_seen']
        with self.store.db() as db:db.execute('UPDATE browser_sessions SET expires=?',(first+1,))
        with patch('linkten.accounts.time.time',return_value=first+400):
            self.assertIsNone(self.store.authenticate(self.token))
        self.assertEqual(self.seen()['last_seen'],first)
        with self.store.db() as db:
            db.execute('UPDATE browser_sessions SET expires=NULL')
            db.execute('UPDATE members SET video_access=0')
        with patch('linkten.accounts.time.time',return_value=first+400):
            self.assertIsNone(self.store.authenticate(self.token))
        self.assertEqual(self.seen()['last_seen'],first)

    def test_revoked_session_cannot_refresh_activity_or_authenticate(self):
        self.assertIsNotNone(self.store.authenticate(self.token))
        self.store.logout(self.token)
        self.assertIsNone(self.store.authenticate(self.token))
        self.assertIsNone(self.seen())


class DashboardCookieTests(unittest.TestCase):
    def test_login_and_deletion_cookies_always_secure(self):
        # Load the pure cookie helper without importing production-only RPC/AI modules.
        path=Path(__file__).parents[1]/'dashboard/gateway_core.py'
        tree=ast.parse(path.read_text(encoding='utf-8'))
        helper=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='session_cookie')
        namespace={};exec(compile(ast.Module(body=[helper],type_ignores=[]),str(path),'exec'),namespace)
        for token,age in [('test-token',604800),('',0)]:
            cookie=SimpleCookie();cookie.load(namespace['session_cookie'](token,age))
            value=cookie['dash_token']
            self.assertTrue(value['secure']);self.assertTrue(value['httponly'])
            self.assertEqual(value['samesite'],'Lax');self.assertEqual(value['path'],'/dashboard')
            self.assertEqual(value['max-age'],str(age))


if __name__=='__main__':unittest.main()
