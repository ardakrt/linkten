import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
from ios_media import prepare_photos

H264 = [dict(codec_type='video',codec_name='h264',pix_fmt='yuv420p',width=1080,height=1920),
        dict(codec_type='audio',codec_name='aac')]
VP9 = [dict(codec_type='video',codec_name='vp9',pix_fmt='yuv420p',width=1080,height=1920),
       dict(codec_type='audio',codec_name='aac')]

class IOSMediaTests(unittest.TestCase):
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory();self.addCleanup(self.directory.cleanup)
        self.file=Path(self.directory.name)/'video.mp4';self.file.write_bytes(b'original')

    def test_compatible_file_is_not_reencoded(self):
        with patch('ios_media.inspect_streams',return_value=H264):
            self.assertFalse(prepare_photos(self.file,'/tools',lambda _:self.fail('Should not encode')))
        self.assertEqual(self.file.read_bytes(),b'original')

    def test_vp9_conversion_preserves_resolution_and_replaces_only_after_probe(self):
        def run(args):
            self.assertIn('libx264',args);self.assertNotIn('-s',args)
            self.assertNotIn('-r',args)
            self.assertEqual(args[args.index('-crf')+1],'18')
            self.assertEqual(args[args.index('-c:a')+1],'copy')
            self.assertEqual(self.file.read_bytes(),b'original')
            Path(args[-1]).write_bytes(b'converted')
        with patch('ios_media.inspect_streams',side_effect=[VP9,H264]):
            self.assertTrue(prepare_photos(self.file,'/tools',run))
        self.assertEqual(self.file.read_bytes(),b'converted')

    def test_compatible_video_is_copied_when_only_audio_needs_conversion(self):
        source=[H264[0],dict(codec_type='audio',codec_name='opus')]
        def run(args):
            self.assertEqual(args[args.index('-c:v')+1],'copy')
            self.assertEqual(args[args.index('-c:a')+1],'aac')
            self.assertNotIn('-vf',args)
            Path(args[-1]).write_bytes(b'converted')
        with patch('ios_media.inspect_streams',side_effect=[source,H264]):
            self.assertTrue(prepare_photos(self.file,'/tools',run))

    def test_video_without_audio_does_not_require_an_audio_stream(self):
        def run(args):
            self.assertIn('0:a:0?',args)
            Path(args[-1]).write_bytes(b'converted')
        with patch('ios_media.inspect_streams',side_effect=[[VP9[0]],[H264[0]]]):
            self.assertTrue(prepare_photos(self.file,'/tools',run))

    def test_bad_output_preserves_source_and_removes_partial(self):
        def run(args):Path(args[-1]).write_bytes(b'bad')
        with patch('ios_media.inspect_streams',side_effect=[VP9,VP9]):
            with self.assertRaises(ValueError):prepare_photos(self.file,'/tools',run)
        self.assertEqual(self.file.read_bytes(),b'original')
        self.assertFalse(self.file.with_name('iphone-ready.mp4').exists())

    def test_cancelled_conversion_preserves_source(self):
        def run(args):
            Path(args[-1]).write_bytes(b'partial')
            raise InterruptedError('Cancelled')
        with patch('ios_media.inspect_streams',return_value=VP9):
            with self.assertRaises(InterruptedError):prepare_photos(self.file,'/tools',run)
        self.assertEqual(self.file.read_bytes(),b'original')
        self.assertFalse(self.file.with_name('iphone-ready.mp4').exists())

if __name__=='__main__':unittest.main()
