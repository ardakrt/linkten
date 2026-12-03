import unittest
from linkten.download_settings import settings


class DownloadSettingsTests(unittest.TestCase):
    def test_names_cannot_be_paths_or_header_injection(self):
        for name in ('../secret','a\\b','bad\r\nname','a:b','CON','nul.txt','x'*101,None):
            with self.subTest(name=name), self.assertRaises(ValueError):settings({'download_name':name})
        self.assertEqual(settings({'download_name':'  Tatil Ã¶zeti  '})['download_name'],'Tatil Ã¶zeti')


