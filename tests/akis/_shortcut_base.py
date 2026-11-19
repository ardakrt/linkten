"""Shared base fixture for Apple Shortcuts endpoint tests."""

import importlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from akis.accounts import Accounts


class ShortcutTestMixin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('SESSION_SECRET', 'test-only')
        os.environ.setdefault('DATA_DIR', tempfile.mkdtemp())
        with patch('threading.Thread.start'):
            cls.module = importlib.import_module('app')

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Accounts(Path(self.temp.name) / 'members.db')
        self.uid = self.store.create('shortcut@example.invalid', 'original-password', True)
        self.browser = self.store.login('shortcut@example.invalid', 'original-password', True)
        self.token = self.store.rotate_shortcut(self.uid)
        self.headers = {'Authorization': 'Bearer ' + self.token}
        self.client = self.module.app.test_client()
        self.base = 'https://video.ardakaratas.com.tr'
        for name, value in [('accounts', self.store), ('jobs', {}), ('DATA', Path(self.temp.name))]:
            p = patch.object(self.module, name, value)
            p.start()
            self.addCleanup(p.stop)

    def get(self, path, **kw):
        return self.client.get('/indir/api/' + path, base_url=self.base, **kw)

    def post(self, path, body, **kw):
        return self.client.post('/indir/api/' + path, base_url=self.base, json=body, **kw)
