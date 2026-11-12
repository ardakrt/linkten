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
            self.assertEqual(args[args.index('-crf')+1],'23')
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

    def test_preparation_prioritizes_latency_without_lowering_resolution_or_fps(self):
        def run(args):
            self.assertEqual(args[args.index('-preset')+1], 'superfast')
            self.assertEqual(args[args.index('-crf')+1], '23')
            self.assertEqual(args[args.index('-bf')+1], '0')
            self.assertEqual(args[args.index('-weightp')+1], '0')
            self.assertEqual(args[args.index('-sc_threshold')+1], '0')
            self.assertEqual(args[args.index('-c:a')+1], 'copy')
            self.assertNotIn('-maxrate', args)
            self.assertNotIn('-vf', args)
            self.assertNotIn('-s', args)
            self.assertNotIn('-r', args)
            Path(args[-1]).write_bytes(b'converted')
        with patch('ios_media.inspect_streams',side_effect=[VP9,H264]):
            self.assertTrue(prepare_photos(self.file,'/tools',run))

    def test_video_without_audio_does_not_require_an_audio_stream(self):
        def run(args):
            self.assertIn('0:a:0?',args)
            Path(args[-1]).write_bytes(b'converted')
        with patch('ios_media.inspect_streams',side_effect=[[VP9[0]],[H264[0]]]):
            self.assertTrue(prepare_photos(self.file,'/tools',run))

    def test_instagram_reduces_transfer_size_without_scaling_or_retiming(self):
        source=[dict(VP9[0], bit_rate='2772000', duration='8.0'), VP9[1]]
        def run(args):
            self.assertEqual(args[args.index('-preset')+1],'superfast')
            self.assertEqual(args[args.index('-crf')+1],'23')
            self.assertEqual(args[args.index('-bf')+1],'0')
            self.assertEqual(args[args.index('-maxrate')+1],'4574k')
            self.assertEqual(args[args.index('-bufsize')+1],'9148k')
            self.assertEqual(args[args.index('-c:a')+1],'copy')
            for option in ('-vf','-s','-r'):self.assertNotIn(option,args)
            Path(args[-1]).write_bytes(b'converted')
        with patch('ios_media.inspect_streams',side_effect=[source,H264]):
            self.assertTrue(prepare_photos(self.file,'/tools',run,platform='Instagram'))

    def test_rate_cap_falls_back_to_file_size_and_clamps_bounds(self):
        low_source=[dict(VP9[0], duration='10.0'), VP9[1]]
        self.file.write_bytes(b'0' * 100000)
        seen=[]
        def run(args):
            seen.append((args[args.index('-maxrate')+1], args[args.index('-bufsize')+1]))
            Path(args[-1]).write_bytes(b'converted')
        with patch('ios_media.inspect_streams',side_effect=[low_source,H264]):
            self.assertTrue(prepare_photos(self.file,'/tools',run))
        high_source=[dict(VP9[0], bit_rate='25000000'), VP9[1]]
        self.file.write_bytes(b'original')
        with patch('ios_media.inspect_streams',side_effect=[high_source,H264]):
            self.assertTrue(prepare_photos(self.file,'/tools',run))
        self.assertEqual(seen,[('2200k','4400k'),('24000k','48000k')])

    def test_instagram_compatible_mp4_still_skips_encoding(self):
        with patch('ios_media.inspect_streams',return_value=H264):
            self.assertFalse(prepare_photos(self.file,'/tools',lambda _:self.fail('Already compatible'),platform='Instagram'))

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

    def test_fixed_height_prefers_same_resolution_h264(self):
        from ios_media import native_format_for_height
        formats=[dict(format_id='140',ext='m4a',vcodec='none',acodec='mp4a.40.2'),
                 dict(format_id='251',ext='webm',vcodec='none',acodec='opus'),
                 dict(format_id='136',ext='mp4',height=720,vcodec='avc1.64001F',acodec='none'),
                 dict(format_id='398',ext='mp4',height=720,vcodec='av01.0.05M.08',acodec='none'),
                 dict(format_id='137',ext='mp4',height=1080,vcodec='avc1.640028',acodec='none'),
                 dict(format_id='399',ext='mp4',height=1080,vcodec='av01.0.08M.08',acodec='none')]
        self.assertEqual(native_format_for_height(dict(formats=formats),1080),'137+140')
        self.assertEqual(native_format_for_height(dict(formats=formats),900),'136+140')
        # No H264 at the best available height: keep the original selection (transcode path).
        vp9=[f for f in formats if f['format_id']!='137']
        self.assertIsNone(native_format_for_height(dict(formats=vp9),1080))
        self.assertIsNone(native_format_for_height(dict(formats=formats),'best'))

    def test_fixed_height_falls_back_to_muxed_h264_aac(self):
        from ios_media import native_format_for_height
        formats=[dict(format_id='av1',ext='mp4',height=1080,vcodec='av01.0.08M.08',acodec='opus'),
                 dict(format_id='h264',ext='mp4',height=1080,vcodec='avc1.640028',acodec='mp4a.40.2')]
        self.assertEqual(native_format_for_height(dict(formats=formats),1080),'h264')

if __name__=='__main__':unittest.main()
