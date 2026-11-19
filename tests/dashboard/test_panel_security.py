import ast
import concurrent.futures
import hashlib
import http.client
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import importlib.util
import json
from pathlib import Path
import secrets
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import urllib.parse
import __future__

ROOT=Path(__file__).parents[2]
spec=importlib.util.spec_from_file_location('panel_security',ROOT/'dashboard/panel_security.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'security.sqlite3';self.store=m.Security(self.path,'real-password')
    def login(self,ip='192.0.2.1'):
        return self.store.attempt(True,ip,'Test browser')['token']
    def test_persistent_hashed_sessions_and_revocation(self):
        a=self.login();b=self.login();reopened=m.Security(self.path,'real-password')
        self.assertIsNotNone(reopened.authenticate(a))
        items=reopened.view(a)['items'];self.assertEqual(len(items),2)
        self.assertNotIn(a,json.dumps(items));self.assertNotIn(a,self.path.read_bytes().decode(errors='ignore'))
        reopened.revoke(a,'others');self.assertIsNone(self.store.authenticate(b));self.assertIsNotNone(self.store.authenticate(a))
        self.store.revoke(a,'all');self.assertIsNone(reopened.authenticate(a))
    def test_password_change_invalidates_existing_sessions(self):
        a=self.login();changed=m.Security(self.path,'new-password')
        self.assertIsNone(changed.authenticate(a));self.assertIsNone(self.store.authenticate(a))
        b=changed.attempt(True,'192.0.2.1','Test')['token'];self.assertIsNotNone(changed.authenticate(b))
    def test_lock_survives_restart_ipv6_grouping_and_recovers(self):
        now=time.time()
        with patch.object(m.time,'time',return_value=now):
            for n in range(5):self.store.attempt(False,'2001:db8::'+str(n),'bad')
            reopened=m.Security(self.path,'real-password')
            self.assertTrue(reopened.attempt(True,'2001:db8::99','ok')['locked'])
            self.assertIn('token',reopened.attempt(True,'2001:db8:1::99','ok'))
        with patch.object(m.time,'time',return_value=now+901):
            self.assertIn('token',reopened.attempt(True,'2001:db8::99','ok'))
    def test_expiry_and_activity(self):
        a=self.login();first=self.store.authenticate(a)['seen']
        with patch.object(m.time,'time',return_value=first+301):self.store.authenticate(a)
        self.assertEqual(self.store.authenticate(a)['seen'],first+301)
        with patch.object(m.time,'time',return_value=first+m.LIFETIME+1):self.assertIsNone(self.store.authenticate(a))
    def test_no_unauthenticated_revoke_or_secret_audit(self):
        a=self.login();before=self.store.view(a)
        with self.assertRaises(PermissionError):self.store.revoke('fake','all')
        with self.assertRaises(ValueError):self.store.revoke(a,'wrong')
        self.assertEqual(len(self.store.view(a)['items']),len(before['items']))
        self.assertNotIn('real-password',json.dumps(before))
    def test_parallel_failures_are_serialized(self):
        def attempt(_):return self.store.attempt(False,'192.0.2.2','bad')
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:list(pool.map(attempt,range(6)))
        self.assertTrue(self.store.attempt(True,'192.0.2.2','ok')['locked'])
    def test_ipv4_mapped_ipv6_uses_same_bucket(self):
        self.assertEqual(m.bucket('::ffff:192.0.2.1'),m.bucket('192.0.2.1'))
        self.assertEqual(m.bucket('bad input'),'unknown')


class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.store=m.Security(self.root/'security.sqlite3','test-password')
        password=self.root/'password';password.write_text('test-password')
        (self.root/'dashboard.js').write_text('test script')
        tree=ast.parse((ROOT/'dashboard/gateway_core.py').read_text(encoding='utf-8'))
        names={'Handler','session_cookie','legacy_cookie_clear','get_client_ip','cookie_token','check_login'}
        nodes=[n for n in tree.body if isinstance(n,(ast.FunctionDef,ast.ClassDef)) and n.name in names]
        namespace={'BaseHTTPRequestHandler':BaseHTTPRequestHandler,'security':lambda:self.store,'_lock':threading.RLock(),'time':time,'json':json,'urllib':__import__('urllib'),'secrets':secrets,'SESSION_SEC':m.LIFETIME,'ADMIN_PASS_FILE':password,'LOGIN_PAGE':'<html>__ERR__</html>','HTML_PAGE':'<html>Private dashboard</html>','Path':lambda *p:self.root/Path(*p).name}
        exec(compile(ast.Module(body=nodes,type_ignores=[]),'gateway_fixture','exec',flags=__future__.annotations.compiler_flag),namespace)
        namespace['Handler'].log_message=lambda *args:None
        self.server=ThreadingHTTPServer(('127.0.0.1',0),namespace['Handler']);self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
    def tearDown(self):
        self.server.shutdown();self.server.server_close();self.thread.join();self.temp.cleanup()
    def req(self,path,method='GET',body=None,headers=None):
        headers={'Host':'panel.test',**(headers or {})}
        con=http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=5)
        con.request(method,path,body,headers);res=con.getresponse();data=res.read();status=res.status;hs=res.headers;con.close();return status,hs,data
    def login(self):
        status,headers,_=self.req('/dashboard/login','POST',urllib.parse.urlencode({'user':'arda','pw':'test-password'}))
        self.assertEqual(status,302)
        values=headers.get_all('Set-Cookie');self.assertEqual(len(values),2)
        self.assertIn('Max-Age=0',values[0]);cookie=SimpleCookie();cookie.load(values[-1])
        self.assertEqual(cookie['dash_token']['path'],'/dashboard');self.assertTrue(cookie['dash_token']['secure'])
        return 'dash_token='+cookie['dash_token'].value
    def test_asset_and_security_authentication(self):
        for p in ('/dashboard/security','/dashboard/assets/dashboard.js'):
            self.assertEqual(self.req(p)[0],401)
        cookie=self.login()
        self.assertEqual(self.req('/dashboard/assets/dashboard.js',headers={'Cookie':cookie})[0],200)
        self.assertEqual(self.req('/dashboard/security',headers={'Cookie':cookie})[0],200)
    def test_logout_requires_post_and_exact_origin(self):
        cookie=self.login();headers={'Cookie':cookie}
        self.assertEqual(self.req('/dashboard/logout',headers=headers)[0],405)
        self.assertEqual(self.req('/dashboard/logout','POST',headers=headers)[0],403)
        self.assertEqual(self.req('/dashboard/logout','POST',headers={**headers,'Origin':'https://evil.test'})[0],403)
        self.assertEqual(self.req('/dashboard/security',headers=headers)[0],200)
        self.assertEqual(self.req('/dashboard/logout','POST',headers={**headers,'Origin':'https://panel.test'})[0],303)
        self.assertEqual(self.req('/dashboard/security',headers=headers)[0],401)
    def test_revoke_others_json_and_csrf(self):
        cookie=self.login();other=self.login();body=json.dumps({'mode':'others'})
        headers={'Cookie':cookie,'Origin':'https://panel.test','Content-Type':'application/json'}
        self.assertEqual(self.req('/dashboard/security/revoke','POST',body,{**headers,'Origin':'https://evil.test'})[0],403)
        self.assertEqual(self.req('/dashboard/security/revoke','POST',body,headers)[0],200)
        self.assertEqual(self.req('/dashboard/security',headers={'Cookie':other})[0],401)
        self.assertEqual(self.req('/dashboard/security',headers={'Cookie':cookie})[0],200)
    def test_unicode_bad_login_is_rejected_without_server_error(self):
        self.assertEqual(self.req('/dashboard/login','POST',urllib.parse.urlencode({'user':'kullanıcı','pw':'yanlış'}))[0],200)


if __name__=='__main__':unittest.main()
