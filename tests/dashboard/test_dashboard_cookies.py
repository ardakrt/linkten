"""Dashboard cookie security regression extracted from session hardening checks."""

import ast
from http.cookies import SimpleCookie
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]


class DashboardCookieTests(unittest.TestCase):
    def test_login_and_deletion_cookies_always_secure(self):
        # Load the pure cookie helper without importing production-only RPC/AI modules.
        path = ROOT / 'dashboard' / 'gateway_core.py'
        tree = ast.parse(path.read_text(encoding='utf-8'))
        helper = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'session_cookie')
        namespace = {}
        exec(compile(ast.Module(body=[helper], type_ignores=[]), str(path), 'exec'), namespace)
        for token, age in [('test-token', 604800), ('', 0)]:
            cookie = SimpleCookie()
            cookie.load(namespace['session_cookie'](token, age))
            value = cookie['dash_token']
            self.assertTrue(value['secure'])
            self.assertTrue(value['httponly'])
            self.assertEqual(value['samesite'], 'Lax')
            self.assertEqual(value['path'], '/dashboard')
            self.assertEqual(value['max-age'], str(age))


if __name__ == '__main__':
    unittest.main()
