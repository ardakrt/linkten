import unittest
from linkten.download_errors import classify_download_error,TransientError

class DownloadErrorTests(unittest.TestCase):
    def test_provider_reasons_and_retry_policy(self):
        cases=[('ERROR: Private video. Sign in if granted access','private',False),
               ('This content is only available for registered users who follow this account','private',False),
               ('Video has been removed by uploader','removed',False),
               ('HTTP Error 404: Not Found','unavailable',False),
               ('not available in your country','region',False),
               ('ERROR: [TikTok] 7709571592174472449: Video not available, status code 10231','region',False),
               ('cross_border_violation','region',False),
               ('ERROR: [TikTok] 7429346909242592544: Your IP address is blocked from accessing this post','platform_blocked',False),
               ('ERROR: [TikTok] 7000: Video not available','unavailable',False),
               ('HTTP Error 429: Too Many Requests','rate_limit',True),
               ('HTTP Error 503: Service Unavailable','platform_temporary',True),
               ('ConnectionError: connection reset','network',True),
               ('LoginRequired: use cookies for authentication','login_required',False),
               ("Sign in to confirm you're not a bot",'platform_blocked',False),
               ('HTTP Error 403: Forbidden','platform_blocked',False),
               ('Unsupported URL: https://example.invalid','unsupported',False),
               ('No video formats found!','no_media',False),
               ('Unexpected provider response','unknown',False)]
        for text,code,retryable in cases:
            with self.subTest(text=text):
                error=classify_download_error(text)
                self.assertEqual(error.code,code);self.assertEqual(error.retryable,retryable)
                self.assertEqual(isinstance(error,TransientError),retryable)
                self.assertNotIn('https://',str(error))

    def test_private_is_not_misclassified_from_generic_login_help(self):
        error=classify_download_error('Private video. Use --cookies-from-browser or --cookies for authentication.')
        self.assertEqual(error.code,'private')

    def test_photo_process_structured_error_uses_known_codes_only(self):
        self.assertEqual(classify_download_error('AKIS_ERROR {"code":"network"}').code,'network')
        self.assertEqual(classify_download_error('AKIS_ERROR {"code":"secret"}').code,'unknown')
        self.assertEqual(classify_download_error('AKIS_ERROR not-json').code,'unknown')
