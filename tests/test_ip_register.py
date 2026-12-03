import unittest, tempfile
from pathlib import Path
from linkten.accounts import Accounts

class IpRegisterTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.store = Accounts(Path(self.folder.name) / 'test.sqlite3')

    def test_max_two_accounts_per_ip(self):
        ip = '203.0.113.195'
        uid1 = self.store.create('user1@example.com', 'password123', approved=True, ip=ip)
        uid2 = self.store.create('user2@example.com', 'password123', approved=True, ip=ip)
        self.assertTrue(self.store.exists(uid1))
        self.assertTrue(self.store.exists(uid2))
        with self.assertRaises(ValueError) as ctx:
            self.store.create('user3@example.com', 'password123', approved=True, ip=ip)
        self.assertIn('en fazla 2 hesap', str(ctx.exception))
        # Different IP should succeed
        uid3 = self.store.create('user3@example.com', 'password123', approved=True, ip='203.0.113.196')
        self.assertTrue(self.store.exists(uid3))
