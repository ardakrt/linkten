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
