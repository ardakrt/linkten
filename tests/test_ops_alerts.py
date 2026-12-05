"""Unit tests for plain-Turkish Telegram alerts in ops/ops_alerts.py."""
import importlib.util
import pathlib
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location('ops_alerts_under_test', ROOT / 'ops' / 'ops_alerts.py')
ops_alerts = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ops_alerts)


class PlainTurkishAlertsTests(unittest.TestCase):
    def test_connection_refused_message_is_plain_turkish_without_raw_exception(self):
        sent = []
        state = ops_alerts.update(
            'Linkten',
            {'local_http': ('error', 'URLError: <urlopen error [Errno 111] Connection refused>', 1)},
            {},
            lambda text: (sent.append(text), True)[1],
            now=1764898676,
        )
        self.assertEqual(len(sent), 1)
        msg = sent[0]
        self.assertIn('🔴 Sorun var · Linkten Uygulama Bağlantısı', msg)
        self.assertIn('Önem: Yüksek (Hata)', msg)
        self.assertIn('Neresi: Linkten uygulama sunucusu', msg)
        self.assertIn('Sorun: Uygulama şu an bağlantı kabul etmiyor.', msg)
        self.assertIn('Olası neden:', msg)
        self.assertNotIn('URLError', msg)
        self.assertNotIn('Errno 111', msg)
        self.assertNotIn('Art arda kontrol', msg)
        self.assertNotIn('Geçen süre: 0 dk 0 sn', msg)

        # Recovery produces a clean green message with outage duration
        sent.clear()
        ops_alerts.update(
            'Linkten',
            {'local_http': ('ok', 'HTTP 200 · 18 ms', 1)},
            state,
            lambda text: (sent.append(text), True)[1],
            now=1764898676 + 302,
        )
        self.assertEqual(len(sent), 1)
        rec = sent[0]
        self.assertIn('🟢 Düzeldi · Linkten Uygulama Bağlantısı', rec)
        self.assertIn('Normal çalışıyor (18 ms yanıt).', rec)
        self.assertIn('Kesinti süresi: 5 dk 2 sn', rec)

    def test_secret_redaction_and_all_check_keys_have_human_names(self):
        redacted = ops_alerts.safe_text('Bearer sk_live_abc123 123456789:ABCDEFGH_abcdefgh1234567890')
        self.assertNotIn('sk_live_abc123', redacted)
        self.assertNotIn('ABCDEFGH_abcdefgh', redacted)

        for key in (
            'service', 'local_http', 'public_https', 'tls', 'disk', 'memory',
            'akis_backup', 'worker_tunnel', 'download_probe',
            'jellyfin', 'backup', 'jellyfin_backup', 'drive',
        ):
            self.assertIn(key, ops_alerts.NAMES)
            self.assertIn(key, ops_alerts.WHERE_LABELS)

    def test_status_text_renders_clean_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp) / 'alerts.json'
            ops_alerts.publish(
                'Linkten',
                {
                    'service': ('ok', 'active', 1),
                    'worker_tunnel': ('error', 'tünel inactive', 1),
                },
                p,
                lambda _msg: True,
                now=1764899000,
            )
            txt = ops_alerts.status_text([('Linkten', p)], now=1764899060)
            self.assertIn('AWS İndirme Motoru', txt)
            self.assertIn('AWS indirme sunucusuna giden bağlantı kopmuş.', txt)
            self.assertIn('Servis tekrar normal çalışıyor.', txt)


if __name__ == '__main__':
    unittest.main()
