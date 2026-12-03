import unittest
from linkten.photo_extract import image_metadata,mobile_post_url

class PhotoMetadataTests(unittest.TestCase):
    def test_mobile_redirect_normalization_is_limited_to_tiktok_posts(self):
        self.assertEqual(mobile_post_url('https://m.tiktok.com/v/123456.html?share=1'),'https://www.tiktok.com/@/video/123456')
        for url in ('https://evil.invalid/v/123.html','https://m.tiktok.com/@user',
                    'http://m.tiktok.com/v/123.html','https://m.tiktok.com/v/not-id.html'):
            self.assertIsNone(mobile_post_url(url))
    def test_twitter_and_tiktok_images_keep_order(self):
        messages=[(2,{}),(3,'https://cdn.example/1.jpg',{'extension':'jpg'}),
                  (3,'https://cdn.example/2.webp',{'type':'image','extension':'webp'})]
        result=image_metadata(messages,'https://x.com/user/status/1')
        self.assertEqual([e['id'] for e in result['entries']],['0','1'])
        self.assertEqual(result['entries'][1]['thumbnails'][0]['url'],'https://cdn.example/2.webp')

    def test_video_or_mixed_album_is_not_silently_saved_as_cover(self):
        video=(3,'https://cdn.example/video.mp4',{'extension':'mp4'})
        image=(3,'https://cdn.example/photo.jpg',{'extension':'jpg'})
        for messages in ([video],[video,image],[(3,'http://cdn.example/a.jpg',{'extension':'jpg'})]):
            with self.assertRaises(ValueError):image_metadata(messages,'https://x.com/user/status/1')

    def test_extensionless_png_cdn_keeps_actual_format_hint(self):
        info=image_metadata([(3,'https://pbs.twimg.com/media/id?format=png&name=orig',{'extension':'png'})],'https://x.com/u/status/1')
        self.assertEqual(info['entries'][0]['thumbnails'][0]['ext'],'png')
