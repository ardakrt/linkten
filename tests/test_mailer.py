import os
import unittest
from unittest.mock import patch

import linkten.mailer as mailer


class MailerTests(unittest.TestCase):
    def test_missing_smtp_fails_closed(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith('SMTP_')}
        env.pop('SMTP_DEV_MOCK', None)
        with patch.dict(os.environ, env, clear=True):
            ok, reason = mailer.send_email('user@example.com', 'Test', 'Test body')
        self.assertFalse(ok)
        self.assertIn('SMTP', reason)

    def test_dev_mock_is_explicit(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith('SMTP_')}
        env['SMTP_DEV_MOCK'] = '1'
        with patch.dict(os.environ, env, clear=True):
            ok, reason = mailer.send_email('user@example.com', 'Test', 'Test body')
        self.assertTrue(ok)
        self.assertEqual(reason, 'DEV_MOCK')


if __name__ == '__main__':
    unittest.main()
