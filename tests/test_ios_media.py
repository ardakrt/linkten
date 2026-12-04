import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
from linkten.ios_media import prepare_photos

H264 = [dict(codec_type='video',codec_name='h264',pix_fmt='yuv420p',width=1080,height=1920),
        dict(codec_type='audio',codec_name='aac')]
VP9 = [dict(codec_type='video',codec_name='vp9',pix_fmt='yuv420p',width=1080,height=1920),
       dict(codec_type='audio',codec_name='aac')]

class IOSMediaTests(unittest.TestCase):
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory();self.addCleanup(self.directory.cleanup)
        self.file=Path(self.directory.name)/'video.mp4';self.file.write_bytes(b'original')

    def test_compatible_file_is_not_reencoded(self):
        with patch('linkten.ios_media.inspect_streams',return_value=H264):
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
        with patch('linkten.ios_media.inspect_streams',side_effect=[VP9,H264]):
            self.assertTrue(prepare_photos(self.file,'/tools',run))
        self.assertEqual(self.file.read_bytes(),b'converted')

    def test_compatible_video_is_copied_when_only_audio_needs_conversion(self):
        source=[H264[0],dict(codec_type='audio',codec_name='opus')]
        def run(args):
            self.assertEqual(args[args.index('-c:v')+1],'copy')
            self.assertEqual(args[args.index('-c:a')+1],'aac')
            self.assertNotIn('-vf',args)
            Path(args[-1]).write_bytes(b'converted')
        with patch('linkten.ios_media.inspect_streams',side_effect=[source,H264]):
            self.assertTrue(prepare_photos(self.file,'/tools',run))

    def test_preparation_prioritizes_latency_without_lowering_resolution_or_fps(self):
        def run(args):
            self.assertEqual(args[args.index('-preset')+1], 'ultrafast')
            self.assertEqual(args[args.index('-crf')+1], '23')
            self.assertEqual(args[args.index('-coder')+1], '1')
            self.assertEqual(args[args.index('-deblock')+1], '0:0')
            self.assertEqual(args[args.index('-c:a')+1], 'copy')
            self.assertNotIn('-maxrate', args)
            self.assertNotIn('-vf', args)
            self.assertNotIn('-s', args)
            self.assertNotIn('-r', args)
            Path(args[-1]).write_bytes(b'converted')
        with patch('linkten.ios_media.inspect_streams',side_effect=[VP9,H264]):
            self.assertTrue(prepare_photos(self.file,'/tools',run))

    def test_video_without_audio_does_not_require_an_audio_stream(self):
        def run(args):
            self.assertIn('0:a:0?',args)
            Path(args[-1]).write_bytes(b'converted')
        with patch('linkten.ios_media.inspect_streams',side_effect=[[VP9[0]],[H264[0]]]):
            self.assertTrue(prepare_photos(self.file,'/tools',run))

    def test_instagram_reduces_transfer_size_without_scaling_or_retiming(self):
        source=[dict(VP9[0], bit_rate='2772000', duration='8.0'), VP9[1]]
        def run(args):
            self.assertEqual(args[args.index('-preset')+1],'ultrafast')
            self.assertEqual(args[args.index('-crf')+1],'23')
            self.assertEqual(args[args.index('-coder')+1],'1')
            self.assertEqual(args[args.index('-deblock')+1],'0:0')
            self.assertEqual(args[args.index('-maxrate')+1],'4574k')
            self.assertEqual(args[args.index('-bufsize')+1],'9148k')
            self.assertEqual(args[args.index('-c:a')+1],'copy')
            for option in ('-vf','-s','-r'):self.assertNotIn(option,args)
            Path(args[-1]).write_bytes(b'converted')
        with patch('linkten.ios_media.inspect_streams',side_effect=[source,H264]):
            self.assertTrue(prepare_photos(self.file,'/tools',run,platform='Instagram'))

    def test_rate_cap_falls_back_to_file_size_and_clamps_bounds(self):
        low_source=[dict(VP9[0], duration='10.0'), VP9[1]]
        self.file.write_bytes(b'0' * 100000)
        seen=[]
        def run(args):
            seen.append((args[args.index('-maxrate')+1], args[args.index('-bufsize')+1]))
            Path(args[-1]).write_bytes(b'converted')
        with patch('linkten.ios_media.inspect_streams',side_effect=[low_source,H264]):
            self.assertTrue(prepare_photos(self.file,'/tools',run))
        high_source=[dict(VP9[0], bit_rate='25000000'), VP9[1]]
        self.file.write_bytes(b'original')
        with patch('linkten.ios_media.inspect_streams',side_effect=[high_source,H264]):
            self.assertTrue(prepare_photos(self.file,'/tools',run))
        self.assertEqual(seen,[('2200k','4400k'),('24000k','48000k')])

    def test_instagram_compatible_mp4_still_skips_encoding(self):
        with patch('linkten.ios_media.inspect_streams',return_value=H264):
            self.assertFalse(prepare_photos(self.file,'/tools',lambda _:self.fail('Already compatible'),platform='Instagram'))

    def test_bad_output_preserves_source_and_removes_partial(self):
        def run(args):Path(args[-1]).write_bytes(b'bad')
        with patch('linkten.ios_media.inspect_streams',side_effect=[VP9,VP9]):
            with self.assertRaises(ValueError):prepare_photos(self.file,'/tools',run)
        self.assertEqual(self.file.read_bytes(),b'original')
        self.assertFalse(self.file.with_name('iphone-ready.mp4').exists())

    def test_cancelled_conversion_preserves_source(self):
        def run(args):
            Path(args[-1]).write_bytes(b'partial')
            raise InterruptedError('Cancelled')
        with patch('linkten.ios_media.inspect_streams',return_value=VP9):
            with self.assertRaises(InterruptedError):prepare_photos(self.file,'/tools',run)
        self.assertEqual(self.file.read_bytes(),b'original')
        self.assertFalse(self.file.with_name('iphone-ready.mp4').exists())

    def test_fixed_height_prefers_same_resolution_h264(self):
        from linkten.ios_media import native_format_for_height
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
        from linkten.ios_media import native_format_for_height
        formats=[dict(format_id='av1',ext='mp4',height=1080,vcodec='av01.0.08M.08',acodec='opus'),
                 dict(format_id='h264',ext='mp4',height=1080,vcodec='avc1.640028',acodec='mp4a.40.2')]
        self.assertEqual(native_format_for_height(dict(formats=formats),1080),'h264')

    def test_instagram_progressive_720_skips_transcode_only_for_non_hfr_720p(self):
        import base64, json
        from linkten.ios_media import native_format, native_format_for_height
        def make_url(tag):
            efg = base64.urlsafe_b64encode(json.dumps({'vencode_tag': tag}).encode()).decode().rstrip('=')
            return f'https://cdn.example/v.mp4?efg={efg}'
        prog = dict(format_id='1', ext='mp4', width=None, height=None, vcodec=None, acodec=None,
                    url=make_url('xpv_progressive.INSTAGRAM.CLIPS.C3.720.dash_baseline_1_v1'))
        vp_540 = dict(format_id='v540', ext='mp4', width=540, height=960, vcodec='vp09', acodec='none', dynamic_range='SDR')
        vp_720 = dict(format_id='v720', ext='mp4', width=720, height=1280, vcodec='vp09', acodec='none', dynamic_range='SDR',
                      url=make_url('ig-xpvds.clips.igwww-C3.dash_r2evevp9_q90'))
        vp_1080 = dict(format_id='v1080', ext='mp4', width=1080, height=1920, vcodec='vp09', acodec='none', dynamic_range='SDR',
                       url=make_url('ig-xpvds.clips.igwww-C3.dash_r2evevp9-hfr_q90'))
        audio = dict(format_id='a', ext='m4a', vcodec='none', acodec='mp4a.40.5')
        # 1080p Reel: 720p choice uses native progressive '1'; 1080p & 540p & best keep VP9 (never downgrade).
        reel_1080 = dict(requested_formats=[vp_1080, audio], formats=[prog, vp_540, vp_720, vp_1080, audio])
        self.assertEqual(native_format_for_height(reel_1080, 1280), '1')
        self.assertIsNone(native_format_for_height(reel_1080, 1920))
        self.assertIsNone(native_format_for_height(reel_1080, 960))
        self.assertIsNone(native_format(reel_1080))
        # 720p-max Reel: both 'best' (with fps=None) and 720p pick progressive '1'.
        reel_720 = dict(requested_formats=[vp_720, audio], formats=[prog, vp_540, vp_720, audio])
        self.assertEqual(native_format(reel_720), '1')
        self.assertEqual(native_format_for_height(reel_720, 1280), '1')
        # Landscape 1280x720 also matches 720p short side.
        land_720 = dict(requested_formats=[dict(vp_720, width=1280, height=720), audio],
                        formats=[prog, dict(vp_720, width=1280, height=720), audio])
        self.assertEqual(native_format_for_height(land_720, 720), '1')
        # HFR (60fps) 720p must never drop to 30fps progressive '1'.
        hfr_720 = dict(vp_720, url=make_url('ig-xpvds.clips.igwww-C3.dash_r2evevp9-hfr_q90'))
        self.assertIsNone(native_format_for_height(dict(formats=[prog, hfr_720, audio]), 1280))


    def test_hevc_hvc1_sdr_skips_reencoding_and_hev1_remuxes_copy(self):
        hevc_hvc1 = [
            dict(codec_type='video', codec_name='hevc', codec_tag_string='hvc1', pix_fmt='yuv420p', width=720, height=1280),
            dict(codec_type='audio', codec_name='aac'),
        ]
        with patch('linkten.ios_media.inspect_streams', return_value=hevc_hvc1):
            self.assertFalse(prepare_photos(self.file, '/tools', lambda _: self.fail('Should not re-encode hvc1')))

        hevc_hev1 = [
            dict(codec_type='video', codec_name='hevc', codec_tag_string='hev1', pix_fmt='yuv420p', width=720, height=1280),
            dict(codec_type='audio', codec_name='aac'),
        ]
        def run_remux(args):
            self.assertEqual(args[args.index('-c:v') + 1], 'copy')
            self.assertEqual(args[args.index('-tag:v') + 1], 'hvc1')
            self.assertNotIn('libx264', args)
            Path(args[-1]).write_bytes(b'remuxed')
        with patch('linkten.ios_media.inspect_streams', side_effect=[hevc_hev1, hevc_hvc1]):
            self.assertTrue(prepare_photos(self.file, '/tools', run_remux))
        self.assertEqual(self.file.read_bytes(), b'remuxed')

    def test_hevc_10bit_still_transcodes_to_yuv420p_h264(self):
        hevc_10 = [
            dict(codec_type='video', codec_name='hevc', codec_tag_string='hvc1', pix_fmt='yuv420p10le', width=1080, height=1920),
            dict(codec_type='audio', codec_name='aac'),
        ]
        def run_x264(args):
            self.assertIn('libx264', args)
            self.assertEqual(args[args.index('-pix_fmt') + 1], 'yuv420p')
            Path(args[-1]).write_bytes(b'x264')
        with patch('linkten.ios_media.inspect_streams', side_effect=[hevc_10, H264]):
            self.assertTrue(prepare_photos(self.file, '/tools', run_x264))

    def test_native_format_upgrades_opus_to_aac_and_accepts_sdr_hevc(self):
        from linkten.ios_media import instant_qualities, native_format, native_format_for_height
        yt_formats = [
            dict(format_id='140', ext='m4a', vcodec='none', acodec='mp4a.40.2'),
            dict(format_id='251', ext='webm', vcodec='none', acodec='opus'),
            dict(format_id='137', ext='mp4', width=1920, height=1080, fps=30, vcodec='avc1.640028', acodec='none', dynamic_range='SDR'),
            dict(format_id='248', ext='webm', width=1920, height=1080, fps=30, vcodec='vp9', acodec='none', dynamic_range='SDR'),
        ]
        yt_info = dict(requested_formats=[yt_formats[3], yt_formats[1]], formats=yt_formats)
        self.assertEqual(native_format(yt_info), '137+140')

        tt_formats = [
            dict(format_id='h264_540p', ext='mp4', width=576, height=1024, vcodec='h264', acodec='aac', dynamic_range='SDR'),
            dict(format_id='bytevc1_720p', ext='mp4', width=720, height=1280, vcodec='h265', acodec='aac', dynamic_range='SDR'),
        ]
        tt_info = dict(requested_formats=[tt_formats[1]], formats=tt_formats)
        self.assertIsNone(native_format(tt_info))
        self.assertEqual(native_format_for_height(tt_info, 1280), 'bytevc1_720p')
        self.assertEqual(instant_qualities(tt_info, ['best', 1280, 1024]), [])

if __name__=='__main__':unittest.main()
