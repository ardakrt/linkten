import copy
import unittest
from linkten.ios_media import native_format


class NativeFormatTests(unittest.TestCase):
    def setUp(self):
        self.video=dict(format_id='vp9',vcodec='vp09',acodec='none',
            width=1920,height=1080,fps=60,dynamic_range='SDR',ext='mp4')
        self.audio=dict(format_id='best-audio',vcodec='none',acodec='opus')
        self.native={**self.video,'format_id':'h264','vcodec':'avc1.64002a'}
        self.info=dict(requested_formats=[self.video,self.audio],formats=[self.native,self.video,self.audio])

    def test_equal_size_fps_sdr_keeps_exact_selected_audio(self):
        self.assertEqual(native_format(self.info),'h264+best-audio')

    def test_no_lower_resolution_or_frame_rate(self):
        for key,value in [('height',720),('width',1280),('fps',30),('fps',None)]:
            info=copy.deepcopy(self.info);info['formats'][0][key]=value
            with self.subTest(key=key,value=value):self.assertIsNone(native_format(info))

    def test_hdr_or_unknown_metadata_keeps_original_selection(self):
        for key,value in [('dynamic_range','HDR10'),('dynamic_range',None),('fps',None),('width',None)]:
            info=copy.deepcopy(self.info);info['requested_formats'][0][key]=value
            with self.subTest(key=key,value=value):self.assertIsNone(native_format(info))

    def test_muxed_alternative_cannot_replace_selected_audio(self):
        self.native['acodec']='aac'
        self.assertIsNone(native_format(self.info))

    def test_unknown_codec_and_missing_separate_formats_are_safe(self):
        self.info['formats'].insert(0,dict(vcodec=None))
        self.assertEqual(native_format(self.info),'h264+best-audio')
        self.assertIsNone(native_format({}))

    def test_format_ids_cannot_inject_selector_operators(self):
        self.native['format_id']='h264/bad'
        self.assertIsNone(native_format(self.info))

    def test_already_h264_retains_original_selection(self):
        self.video['vcodec']='avc1.64002a'
        self.assertIsNone(native_format(self.info))

    def test_fractional_broadcast_fps_matches_native_h264(self):
        self.video['fps']=59.94
        self.native['fps']=60
        self.assertEqual(native_format(self.info),'h264+best-audio')

    def test_single_muxed_non_h264_prefers_sdr_h264_mp4(self):
        muxed_av1=dict(format_id='av1-muxed',vcodec='av01.0.05M.08',acodec='mp4a.40.2',
                       width=1080,height=1920,fps=30,dynamic_range='SDR',ext='mp4')
        muxed_h264=dict(format_id='h264-muxed',vcodec='avc1.64002a',acodec='mp4a.40.2',
                        width=1080,height=1920,fps=30,dynamic_range='SDR',ext='mp4')
        self.assertEqual(native_format({**muxed_av1,'formats':[muxed_h264,muxed_av1]}),'h264-muxed')
