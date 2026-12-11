import unittest, tempfile, time
from pathlib import Path
from unittest.mock import patch
from linkten.accounts import Accounts

class EmailVerificationTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.store = Accounts(Path(self.folder.name) / 'test.sqlite3')

    def test_registration_code_flow(self):
        email = 'verifytest@example.com'
        # 1. Generate registration code
        code = self.store.create_email_code(email, 'register')
        self.assertEqual(len(code), 6)
        self.assertTrue(code.isdigit())

        # 2. Cannot request another code immediately (within 60 seconds)
        with self.assertRaises(ValueError) as ctx:
            self.store.create_email_code(email, 'register')
        self.assertIn('saniye bekle', str(ctx.exception))

        # 3. Wrong code decrements attempts
        with self.assertRaises(ValueError) as ctx:
            self.store.verify_email_code(email, '000000', 'register')
        self.assertIn('Kalan deneme hakkı: 4', str(ctx.exception))

        # 4. Valid code verification
        self.assertTrue(self.store.verify_email_code(email, code, 'register', consume=False))

        # 5. Create account using valid code
        uid = self.store.create(email, 'password123', approved=False, ip='1.2.3.4', code=code)
        self.assertTrue(self.store.exists(uid))
        self.assertTrue(self.store.authorized(uid))

        # 6. Cannot reuse verified code
        with self.assertRaises(ValueError):
            self.store.create(email, 'password123', code=code)

        # 7. Cannot request register code for already registered email
        with self.assertRaises(ValueError) as ctx:
            self.store.create_email_code(email, 'register')
        self.assertIn('zaten kayıtlı', str(ctx.exception))

    def test_password_reset_flow(self):
        email = 'resettest@example.com'
        # Cannot reset password for non-existent email
        with self.assertRaises(ValueError) as ctx:
            self.store.create_email_code(email, 'reset')
        self.assertIn('hesap bulunamadı', str(ctx.exception))

        # Create account
        uid = self.store.create(email, 'oldpassword123', approved=True)

        # Request reset code
        code = self.store.create_email_code(email, 'reset')
        self.assertEqual(len(code), 6)

        # Reset password with valid code
        self.assertTrue(self.store.reset_password(email, code, 'newpassword123'))

        # Verify old password fails and new password works
        with self.assertRaises(ValueError):
            self.store.login(email, 'oldpassword123', False)
        token = self.store.login(email, 'newpassword123', False)
        self.assertTrue(token)

    def test_invalid_password_does_not_consume_verification_code(self):
        email = 'keepcode@example.com'
        reg_code = self.store.create_email_code(email, 'register')
        with self.assertRaises(ValueError):
            self.store.create(email, 'short', approved=False, ip='1.2.3.5', code=reg_code)
        # Same valid code must still work once the user fixes their password.
        uid = self.store.create(email, 'valid-password-123', approved=False, ip='1.2.3.5', code=reg_code)
        self.assertTrue(self.store.exists(uid))

        reset_code = self.store.create_email_code(email, 'reset')
        with self.assertRaises(ValueError):
            self.store.reset_password(email, reset_code, 'short')
        self.assertTrue(self.store.reset_password(email, reset_code, 'new-valid-password-123'))

    def test_password_reset_link_token_flow(self):
        email = 'resetlink@example.com'
        with self.assertRaises(ValueError):
            self.store.create_password_reset_token(email)

        uid = self.store.create(email, 'oldpassword123', approved=True)
        sess_token = self.store.login(email, 'oldpassword123', False)
        self.assertIsNotNone(self.store.authenticate(sess_token))

        raw_token = self.store.create_password_reset_token(email)
        self.assertGreaterEqual(len(raw_token), 32)
        with self.store.db() as db:
            row = db.execute('SELECT token_hash, used FROM password_reset_tokens WHERE member_id=?', (uid,)).fetchone()
            self.assertIsNotNone(row)
            self.assertNotEqual(row['token_hash'], raw_token)
            self.assertEqual(row['used'], 0)

        # 60-second cooldown prevents immediate duplicate requests
        with self.assertRaises(ValueError):
            self.store.create_password_reset_token(email)

        # Read-only verification does not consume the token (prefetcher-safe)
        info1 = self.store.verify_password_reset_token(raw_token)
        info2 = self.store.verify_password_reset_token(raw_token)
        self.assertEqual(info1['email'], email)
        self.assertEqual(info2['member_id'], uid)

        # Invalid password must NOT consume the valid reset token
        with self.assertRaises(ValueError):
            self.store.reset_password_with_token(raw_token, 'short')
        self.assertEqual(self.store.verify_password_reset_token(raw_token)['member_id'], uid)

        # Valid reset consumes token, updates password, and revokes active sessions
        reset_uid = self.store.reset_password_with_token(raw_token, 'brand-new-password-456')
        self.assertEqual(reset_uid, uid)
        self.assertIsNone(self.store.authenticate(sess_token))
        with self.assertRaises(ValueError):
            self.store.verify_password_reset_token(raw_token)
        with self.assertRaises(ValueError):
            self.store.reset_password_with_token(raw_token, 'another-password-789')
        with self.assertRaises(ValueError):
            self.store.login(email, 'oldpassword123', False)
        self.assertTrue(self.store.login(email, 'brand-new-password-456', False))

        # Rollback removes unused token and frees quota
        rb_email = 'rollbacklink@example.com'
        self.store.create(rb_email, 'oldpassword123', approved=True)
        rb_tok = self.store.create_password_reset_token(rb_email)
        self.store.rollback_password_reset_token(rb_email, rb_tok)
        with self.assertRaises(ValueError):
            self.store.verify_password_reset_token(rb_tok)
        # Immediately allowed to issue a new one after rollback
        self.assertTrue(self.store.create_password_reset_token(rb_email))
