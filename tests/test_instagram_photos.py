import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from linkten.instagram_photos import photo_entries,prepare_images

PHOTO=dict(id='photo',formats=[],thumbnails=[dict(url='https://cdn.example.invalid/image.jpg')])

class InstagramPhotoTests(unittest.TestCase):
    def test_single_photo_and_ordered_album(self):
        self.assertEqual(photo_entries(PHOTO),[PHOTO])
        self.assertEqual(photo_entries(dict(_type='playlist',entries=[PHOTO,{**PHOTO,'id':'second'}]))[1]['id'],'second')

    def test_videos_and_incomplete_video_metadata_are_not_photos(self):
        self.assertIsNone(photo_entries({**PHOTO,'formats':[dict(vcodec='avc1')]}))
        self.assertIsNone(photo_entries({**PHOTO,'duration':5}))
        self.assertIsNone(photo_entries(dict(thumbnails=None)))

    def test_mixed_and_oversized_albums_rejected_instead_of_dropping_items(self):
        for entries in ([PHOTO,{**PHOTO,'formats':[dict(vcodec='avc1')]}],[PHOTO]*21):
            with self.assertRaises(ValueError):photo_entries(dict(_type='playlist',entries=entries))

    def test_downloads_still_image_and_validates_jpeg(self):
        with tempfile.TemporaryDirectory() as folder:
            directory=Path(folder)
            def run(args):
                self.assertIn('--skip-download',args);self.assertIn('--write-thumbnail',args)
                self.assertEqual(args[args.index('-o')+1],str(directory/'photo-0.%(ext)s'))
                self.assertNotIn('--url',args)
                (directory/'photo-0.jpg').write_bytes(b'jpeg')
            with patch('linkten.instagram_photos.subprocess.run') as probe:
                probe.return_value.stdout=json.dumps(dict(streams=[dict(codec_name='mjpeg',width=720,height=711)]))
                items=prepare_images([PHOTO],directory,['yt-dlp','--','https://www.instagram.com/p/example/'],'/tools',run)
            self.assertEqual(items[0]['width'],720)
            self.assertEqual(items[0]['index'],0)

    def test_html_or_bad_image_cannot_become_a_completed_photo(self):
        with tempfile.TemporaryDirectory() as folder:
            directory=Path(folder)
            def run(args):(directory/'photo-0.jpg').write_bytes(b'not-a-photo')
            with patch('linkten.instagram_photos.subprocess.run') as probe:
                probe.return_value.stdout='{"streams": []}'
                with self.assertRaises(ValueError):prepare_images([PHOTO],directory,['yt-dlp','--','url'],'/tools',run)

    def test_existing_jpeg_suffix_is_canonicalized_and_validated(self):
        with tempfile.TemporaryDirectory() as folder:
            directory=Path(folder)
            def run(args):(directory/'photo-0.jpeg').write_bytes(b'jpeg')
            with patch('linkten.instagram_photos.subprocess.run') as probe:
                probe.return_value.stdout=json.dumps(dict(streams=[dict(codec_name='mjpeg',width=720,height=1280)]))
                self.assertEqual(prepare_images([PHOTO],directory,['yt-dlp','--','url'],'/tools',run)[0]['height'],1280)
            self.assertTrue((directory/'photo-0.jpg').exists())
            self.assertFalse((directory/'photo-0.jpeg').exists())

    def test_png_named_jpg_is_normalized_and_reverified(self):
        with tempfile.TemporaryDirectory() as folder:
            directory=Path(folder);calls=[]
            def run(args):
                calls.append(args)
                (directory/('photo-0-normalized.jpg' if Path(args[0]).name=='ffmpeg' else 'photo-0.jpg')).write_bytes(b'normalized' if Path(args[0]).name=='ffmpeg' else b'png')
            with patch('linkten.instagram_photos.subprocess.run') as probe:
                probe.side_effect=[type('Probe',(),{'stdout':json.dumps(dict(streams=[dict(codec_name=codec,width=827,height=305)]))})() for codec in ('png','mjpeg')]
                items=prepare_images([PHOTO],directory,['yt-dlp','--','url'],'/tools',run)
            self.assertEqual((items[0]['width'],items[0]['height']),(827,305))
            self.assertEqual((directory/'photo-0.jpg').read_bytes(),b'normalized')
            self.assertEqual(len(calls),2);self.assertFalse((directory/'photo-0-normalized.jpg').exists())

    def test_fake_photo_video_codec_is_not_converted(self):
        with tempfile.TemporaryDirectory() as folder:
            directory=Path(folder);calls=[]
            def run(args):calls.append(args);(directory/'photo-0.jpg').write_bytes(b'video')
            with patch('linkten.instagram_photos.subprocess.run') as probe:
                probe.return_value.stdout=json.dumps(dict(streams=[dict(codec_name='h264',width=720,height=1280)]))
                with self.assertRaises(ValueError):prepare_images([PHOTO],directory,['yt-dlp','--','url'],'/tools',run)
            self.assertEqual(len(calls),1)
