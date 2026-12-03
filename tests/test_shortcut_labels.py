import unittest
from linkten.media import shortcut_quality_labels


class ShortcutLabelTests(unittest.TestCase):
    def test_portrait_and_landscape_use_same_quality_name(self):
        self.assertEqual(shortcut_quality_labels([
            dict(width=1080,height=1920,vcodec='h264'),
            dict(width=1920,height=1080,vcodec='h264'),
            dict(width=720,height=1280,vcodec='h264'),
            dict(width=540,height=960,vcodec='h264'),
            dict(width=360,height=640,vcodec='h264'),
        ]),{'1080p':1920,'720p':1280,'540p':960,'360p':640})

    def test_missing_dimensions_audio_and_duplicate_formats(self):
        self.assertEqual(shortcut_quality_labels([
            dict(height=720,vcodec='h264'),
            dict(width=1280,height=720,vcodec='av1'),
            dict(width=720,height=1280,vcodec='none'),
            dict(width=720,height=0,vcodec='h264'),
        ]),{'720p':720})
