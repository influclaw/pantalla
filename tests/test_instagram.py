import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'escaparate'))
import instagram_api


class InstagramTests(unittest.TestCase):
    def test_pagination_rejects_other_hosts(self):
        with patch.object(instagram_api, '_request', return_value={'data': [], 'paging': {'next': 'https://example.org/'}}):
            with self.assertRaises(ValueError):
                instagram_api.posts('test')

    def test_carousel_and_video(self):
        result = instagram_api.to_posts([{'id': '123', 'permalink': 'https://www.instagram.com/p/ABC123/',
            'caption': 'Pieza', 'children': {'data': [
                {'media_type': 'IMAGE', 'media_url': 'https://example.org/a.jpg'},
                {'media_type': 'VIDEO', 'media_url': 'https://example.org/b.mp4'}]}}])
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0]['shortcode'], 'ABC123-1')
        self.assertTrue(result[1]['is_video'])
        self.assertTrue(result[1]['video_url'])


if __name__ == '__main__':
    unittest.main()
