import importlib
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from linkten.accounts import Accounts


class ProfileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('SESSION_SECRET','test-only')
        os.environ.setdefault('DATA_DIR',tempfile.mkdtemp())
        with patch('threading.Thread.start'):
            cls.module=importlib.import_module('app')

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.store=Accounts(Path(self.temp.name)/'members.db')
        self.uid=self.store.create('profile@example.invalid','original-password',True)
        self.token=self.store.login('profile@example.invalid','original-password',True)
        self.other=self.store.login('profile@example.invalid','original-password',True)
        patcher=patch.object(self.module,'accounts',self.store);patcher.start();self.addCleanup(patcher.stop)

    def test_name_is_private_and_additive_migration_preserves_sessions(self):
        self.store.update_profile(self.uid,self.token,dict(action='name',display_name=' Arda '))
        reopened=Accounts(self.store.path)
        self.assertEqual(reopened.profile(self.uid)['display_name'],'Arda')
        self.assertTrue(reopened.authenticate(self.other))
        self.assertNotIn('password_hash',reopened.profile(self.uid))
        with self.assertRaises(ValueError):
            reopened.update_profile(self.uid,self.token,dict(action='name',display_name='x'*81))

    def test_credentials_reauthenticate_and_revoke_only_other_devices(self):
        for action,values in [('email',dict(email='changed@example.invalid')),('password',dict(new_password='replacement-password'))]:
            with self.assertRaises(ValueError):
                self.store.update_profile(self.uid,self.token,dict(action=action,current_password='wrong',**values))
        code=self.store.create_email_code('changed@example.invalid','change-email',member_id=self.uid)
        self.store.update_profile(self.uid,self.token,dict(action='email',email='changed@example.invalid',current_password='original-password',code=code))
        self.assertIsNone(self.store.authenticate(self.other))
        self.assertTrue(self.store.authenticate(self.token))
        self.store.update_profile(self.uid,self.token,dict(action='password',new_password='replacement-password',current_password='original-password'))
        with self.assertRaises(ValueError):self.store.login('changed@example.invalid','original-password',True)
        self.assertTrue(self.store.login('changed@example.invalid','replacement-password',True))

    def test_duplicate_and_cross_account_token_cannot_change_account(self):
        uid=self.store.create('other@example.invalid','original-password',True)
        token=self.store.login('other@example.invalid','original-password',True)
        with self.assertRaises(ValueError):self.store.update_profile(self.uid,token,dict(action='name',display_name='Wrong'))
        with self.assertRaises(ValueError):self.store.update_profile(self.uid,self.token,dict(action='email',email='other@example.invalid',current_password='original-password'))
        self.assertEqual(self.store.profile(self.uid)['email'],'profile@example.invalid')
        self.assertTrue(self.store.authenticate(token))
        self.assertEqual(self.store.profile(uid)['display_name'],'')

    def test_http_auth_csrf_and_member_scoping(self):
        self.store.trust_ip(self.uid,'127.0.0.1')
        client=self.module.app.test_client();base='https://linkten.app'
        self.assertEqual(client.get('/indir/api/profile',base_url=base).status_code,401)
        client.post('/indir/api/login',base_url=base,json=dict(email='profile@example.invalid',password='original-password',remember=True))
        self.assertEqual(client.get('/indir/api/profile',base_url=base).json['profile']['email'],'profile@example.invalid')
        response=client.post('/indir/api/profile',base_url=base,json=dict(action='email',email='changed@example.invalid',current_password='wrong'))
        self.assertEqual(response.status_code,400)
        self.assertTrue(client.get('/indir/api/session',base_url=base).json['authenticated'])
        response=client.post('/indir/api/profile',base_url=base,headers={'Origin':'https://evil.invalid'},json=dict(action='name',display_name='Bad'))
        self.assertEqual(response.status_code,403)
        response=client.post('/indir/api/profile',base_url=base,json=dict(action='name',display_name='Arda',approved=False))
        self.assertEqual(response.status_code,200)
        self.assertTrue(self.store.authorized(self.uid))


if __name__=='__main__':unittest.main()
