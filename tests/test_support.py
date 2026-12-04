import os
import pathlib
import unittest
from unittest.mock import patch

os.environ.setdefault('SESSION_SECRET', 'test-secret-key-32-bytes-minimum!')
if not os.environ.get('DATA_DIR'):
    import atexit, shutil, tempfile
    _test_data_dir = tempfile.mkdtemp(prefix='linkten-test-')
    os.environ['DATA_DIR'] = _test_data_dir
    atexit.register(shutil.rmtree, _test_data_dir, ignore_errors=True)
os.environ.setdefault('AKIS_SKIP_WORKERS', '1')
import linkten.app as main_app
from linkten import mailer


class SupportPageTests(unittest.TestCase):
    def test_support_page_public_all_locales(self):
        client = main_app.app.test_client()
        expected = {
            'tr': ('Doğrudan İletişim Kartı', 'İndirme neden başarısız oluyor?', 'Şarkı bul / Spotify indirmeleri nasıl çalışır?'),
            'en': ('Direct Contact Card', 'Why does a download fail?', 'How do Find Track / Spotify downloads work?'),
            'de': ('Direkte Kontaktkarte', 'Warum schlägt ein Download fehl?', 'Wie funktionieren Song finden / Spotify-Downloads?'),
            'es': ('Tarjeta de Contacto Directo', '¿Por qué falla una descarga?', '¿Cómo funciona Buscar canción / descargas de Spotify?'),
            'fr': ('Carte de contact direct', 'Pourquoi un téléchargement échoue-t-il ?', 'Comment fonctionnent Trouver un titre / les téléchargements Spotify ?'),
            'pt': ('Cartão de Contato Direto', 'Por que o download falha?', 'Como funcionam Buscar música / downloads do Spotify?'),
        }
        for lang, (sec_heading, q1, q5) in expected.items():
            client.set_cookie('linkten_lang', lang, path='/')
            res = client.get('/indir/destek')
            self.assertEqual(res.status_code, 200)
            body = res.get_data(as_text=True)
            self.assertIn(f'<html lang="{lang}">', body)
            self.assertIn('destek@linkten.app', body)
            self.assertIn('mailto:destek@linkten.app', body)
            self.assertIn('id="supportContactForm"', body)
            self.assertIn(sec_heading, body)
            self.assertIn(q1, body)
            self.assertIn(q5, body)
            self.assertIn('ayarlar#baglantilar', body)
            self.assertIn('ayarlar#guvenlik', body)
            self.assertNotIn('/indir/', body)

    def test_support_trailing_slash_redirects(self):
        client = main_app.app.test_client()
        res = client.get('/indir/destek/')
        self.assertEqual(res.status_code, 301)
        self.assertTrue(res.headers.get('Location', '').endswith('../destek'))

    def test_footers_contain_support_link(self):
        root = pathlib.Path(__file__).resolve().parents[1]
        for fn in ('index.html', 'history.html', 'settings.html', 'profile.html'):
            html_text = (root / 'static' / fn).read_text(encoding='utf-8')
            self.assertIn('href="destek" data-i18n="common.support"', html_text, fn)
        pv_text = (root / 'linkten' / 'profile_view.py').read_text(encoding='utf-8')
        self.assertIn('<a href="destek">{supp_lbl}</a>', pv_text)

    def test_support_api_validation_and_delivery(self):
        client = main_app.app.test_client()
        client.set_cookie('linkten_lang', 'tr', path='/')

        bad_email = client.post('/indir/api/support', json={'email': 'not-an-email', 'topic': 'download', 'message': 'Bu mesaj yeterince uzun.'})
        self.assertEqual(bad_email.status_code, 400)

        short_msg = client.post('/indir/api/support', json={'email': 'user@example.com', 'topic': 'download', 'message': 'kısa'})
        self.assertEqual(short_msg.status_code, 400)

        with patch.object(mailer, 'send_email', return_value=(True, 'SENT')) as mocked_send:
            ok = client.post(
                '/indir/api/support',
                json={
                    'email': 'ali@example.com',
                    'topic': 'shortcut',
                    'message': 'iPhone kestirmesi v16 kurarken hata alıyorum.',
                },
                environ_base={'REMOTE_ADDR': '198.51.100.42'},
            )
            self.assertEqual(ok.status_code, 200)
            data = ok.get_json()
            self.assertTrue(data.get('ok'))
            mocked_send.assert_called_once()
            args, kwargs = mocked_send.call_args
            self.assertEqual(args[0], 'destek@linkten.app')
            self.assertIn('[Linkten Destek]', args[1])
            self.assertIn('iPhone kestirmesi v16 kurarken hata alıyorum.', args[2])
            self.assertEqual(kwargs.get('reply_to'), 'ali@example.com')

        with patch.object(mailer, 'send_email') as mocked_honeypot:
            hp = client.post(
                '/indir/api/support',
                json={'email': 'bot@example.com', 'topic': 'other', 'message': 'spam message test', 'website': 'https://spam.example'},
                environ_base={'REMOTE_ADDR': '198.51.100.43'},
            )
            self.assertEqual(hp.status_code, 200)
            mocked_honeypot.assert_not_called()

    def test_support_api_translated_response(self):
        client = main_app.app.test_client()
        client.set_cookie('linkten_lang', 'en', path='/')
        res = client.post('/indir/api/support', json={'email': 'bad', 'topic': 'download', 'message': 'long enough message here'})
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.get_json().get('error'), 'Enter a valid email address.')

    def test_support_api_rate_limit(self):
        client = main_app.app.test_client()
        ip = f'198.51.100.{int.from_bytes(os.urandom(1), "big") % 150 + 50}'
        with patch.object(mailer, 'send_email', return_value=(True, 'SENT')):
            for idx in range(3):
                r = client.post(
                    '/indir/api/support',
                    json={'email': f'limit-{ip}@example.com', 'topic': 'other', 'message': f'Deneme destek talebi {idx} detayli.'},
                    environ_base={'REMOTE_ADDR': ip},
                )
                self.assertEqual(r.status_code, 200)
            r4 = client.post(
                '/indir/api/support',
                json={'email': f'limit-{ip}@example.com', 'topic': 'other', 'message': 'Dorduncu destek talebi detayli.'},
                environ_base={'REMOTE_ADDR': ip},
            )
            self.assertEqual(r4.status_code, 429)


if __name__ == '__main__':
    unittest.main()

