import unittest
from pathlib import Path

from linkten.download_errors import classify_download_error
from linkten.media import estimate_sizes, output_options, summarize_video_formats, tiktok_video_format


class TikTokFixesTests(unittest.TestCase):
    def test_tiktok_video_output_options_prefer_v16_and_omit_chunk_range(self):
        args = output_options(Path('out'), 'best', 'video', '20M', 'TikTok')
        self.assertNotIn('--http-chunk-size', args)
        fmt = args[args.index('-f') + 1]
        self.assertTrue(fmt.startswith('bv*[format_id$=-0]+ba/b[format_id$=-0]/'))
        self.assertTrue(fmt.endswith('/bv*+ba/b'))

    def test_tiktok_height_selector_prefers_mirror_with_generic_fallback(self):
        fmt0 = tiktok_video_format(720, '-0')
        fmt1 = tiktok_video_format(720, '-1')
        self.assertIn('[width<=720][aspect_ratio<1][format_id$=-0]', fmt0)
        self.assertIn('[height<=720][format_id$=-1]', fmt1)
        self.assertTrue(fmt1.endswith('/bv*[height<=720]+ba/b[width<=720][aspect_ratio<1]/b[height<=720]/b'))
        raw_fmt = tiktok_video_format(1280, '-0', raw_height=True)
        self.assertIn('[height<=1280][format_id$=-0]', raw_fmt)
        self.assertNotIn('aspect_ratio<1', raw_fmt)

    def test_portrait_9_16_videos_use_short_edge_for_web_qualities_and_preserve_raw_for_shortcut(self):
        info = {
            'title': 'Portrait Reel',
            'duration': 20,
            'formats': [
                {'width': 360, 'height': 640, 'vcodec': 'avc1', 'acodec': 'none', 'ext': 'mp4', 'filesize': 900_000},
                {'width': 720, 'height': 1280, 'vcodec': 'avc1', 'acodec': 'none', 'ext': 'mp4', 'filesize': 2_500_000},
                {'width': 1080, 'height': 1920, 'vcodec': 'avc1', 'acodec': 'none', 'ext': 'mp4', 'filesize': 5_200_000},
                {'width': None, 'height': None, 'vcodec': 'none', 'acodec': 'mp4a', 'ext': 'm4a', 'filesize': 320_000},
            ],
        }
        web = summarize_video_formats(info, select_quality=False)
        self.assertEqual(web['max_height'], 1080)
        self.assertEqual(web['qualities'], ['best', 360, 480, 720, 1080])
        self.assertEqual(web['estimates']['video']['1080'], 5_520_000)
        self.assertEqual(web['estimates']['video']['720'], 2_820_000)

        shortcut = summarize_video_formats(info, select_quality=True)
        self.assertEqual(shortcut['max_height'], 1920)
        self.assertEqual(shortcut['qualities'], ['best', 640, 1280, 1920])
        self.assertEqual(shortcut['estimates']['video']['1280'], 2_820_000)

        yt_args = output_options(Path('out'), 1080, 'video', '20M', 'YouTube')
        self.assertIn('[width<=1080][aspect_ratio<1]', yt_args[yt_args.index('-f') + 1])

    def test_non_tiktok_platforms_keep_chunk_size(self):
        args = output_options(Path('out'), 720, 'video', '20M', 'YouTube')
        self.assertIn('--http-chunk-size', args)

    def test_tiktok_specific_error_codes_do_not_fall_through_to_unknown(self):
        region = classify_download_error('ERROR: [TikTok] 7709: Video not available, status code 10231')
        self.assertEqual(region.code, 'region')
        blocked = classify_download_error('ERROR: [TikTok] 7429: Your IP address is blocked from accessing this post')
        self.assertEqual(blocked.code, 'platform_blocked')
        unavail = classify_download_error('ERROR: [TikTok] 7000: Video not available')
        self.assertEqual(unavail.code, 'unavailable')


if __name__ == '__main__':
    unittest.main()
