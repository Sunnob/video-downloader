import unittest
from pathlib import Path

from linkdrop.core import (ValidationError, make_command, make_phone_command, make_probe_command,
                          normalize_url, platform_name, quality_options, single_video_info)


class MultisiteTests(unittest.TestCase):
    def test_instagram_post_reel_and_tracking_links(self):
        for value in ('https://www.instagram.com/reel/ABCde123456/?igsh=tracking',
                      'instagram.com/reels/ABCde123456/', 'https://m.instagram.com/reel/ABCde123456/'):
            self.assertEqual(normalize_url(value), 'https://www.instagram.com/reel/ABCde123456/')
        self.assertEqual(normalize_url('https://instagram.com/p/ABCde123456/'), 'https://www.instagram.com/p/ABCde123456/')
        self.assertEqual(platform_name(value), 'Instagram')

    def test_tiktok_video_and_share_links(self):
        for value, expected in (
            ('https://www.tiktok.com/@demo.user/video/1234567890123456789?lang=en', 'https://www.tiktok.com/@demo.user/video/1234567890123456789'),
            ('https://vm.tiktok.com/ZMabcd123/', 'https://vm.tiktok.com/ZMabcd123/'),
            ('vt.tiktok.com/ZSxyz123/?share_app_id=1', 'https://vt.tiktok.com/ZSxyz123/'),
            ('https://www.tiktok.com/t/ZSxyz123/', 'https://www.tiktok.com/t/ZSxyz123/'),
        ):
            self.assertEqual(normalize_url(value), expected)
            self.assertEqual(platform_name(value), 'TikTok')

    def test_profiles_fake_domains_and_embedded_credentials_are_rejected(self):
        for value in ('https://instagram.com/a_person/', 'https://tiktok.com/@a_person',
                      'https://tiktok.com.evil.test/@person/video/1234567890123456789',
                      'https://instagram.com@127.0.0.1/reel/ABCde123456/',
                      'https://instagram.com/stories/person/1234567890/',
                      'https://vm.tiktok.com/../private', 'https://instagram.com\\@127.0.0.1/reel/ABCde123456/'):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                normalize_url(value)

    def test_quality_list_uses_available_formats_and_portrait_short_edge(self):
        info = {'formats': [
            {'width': 1080, 'height': 1920, 'vcodec': 'h264'},
            {'width': 1920, 'height': 1080, 'vcodec': 'vp9'},
            {'width': 720, 'height': 1280, 'vcodec': 'h264'},
            {'width': 2560, 'height': 1440, 'vcodec': 'h264', 'has_drm': True},
            {'vcodec': 'none', 'height': None},
        ]}
        self.assertEqual(quality_options(info), ['best', '1080p', '720p'])
        self.assertEqual(quality_options({'width': 540, 'height': 960}), ['best', '540p'])
        self.assertEqual(quality_options({}), ['best'])

    def test_probe_does_not_download_and_limits_multi_clip_posts(self):
        command = make_probe_command(Path('tools'), 'https://instagram.com/p/ABCde123456/')
        self.assertIn('--skip-download', command)
        self.assertIn('--dump-single-json', command)
        self.assertEqual(command[command.index('--playlist-items') + 1], '1')

    def test_first_clip_metadata_and_missing_video(self):
        clip = {'formats': [{'height': 720, 'width': 1280, 'vcodec': 'h264'}]}
        self.assertEqual(single_video_info({'entries': [clip, {'id': 'second'}]}), clip)
        for value in (None, {}, {'entries': []}, {'formats': [{'vcodec': 'none'}]}):
            with self.assertRaises(ValidationError):
                single_video_info(value)

    def test_phone_command_enforces_actual_codec_conversion(self):
        command = make_phone_command(Path('tools'), Path('source odd & name.mkv'), Path('phone.mp4'))
        for value in ('libx264', 'aac', '+faststart', 'yuv420p'):
            self.assertTrue(any(value in part for part in command))
        self.assertNotIn('copy', command)
        self.assertIn('-n', command)
        self.assertIn('0:a:0?', command)

    def test_best_download_works_for_every_supported_source(self):
        for url in ('https://youtu.be/BaW_jenozKc', 'https://instagram.com/reel/ABCde123456/', 'https://vm.tiktok.com/ZMabcd123/'):
            command = make_command(Path('tools'), url, Path('output'), 'video', 'best')
            self.assertEqual(command[-1], normalize_url(url))
            self.assertIn('bv*+ba/b', command)

    def test_quality_specific_names_do_not_reuse_an_old_lower_quality_file(self):
        source = 'https://youtu.be/BaW_jenozKc'
        low = make_command(Path('tools'), source, Path('output'), 'video', '360p')
        high = make_command(Path('tools'), source, Path('output'), 'video', '1080p')
        self.assertNotEqual(low[low.index('--output') + 1], high[high.index('--output') + 1])


if __name__ == '__main__':
    unittest.main()
