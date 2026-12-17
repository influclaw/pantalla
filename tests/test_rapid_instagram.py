import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'escaparate'))
import rapid_instagram as rapid


class RapidTests(unittest.TestCase):
    def test_reservation_survives_restart(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as tmp:
            state = Path(tmp) / 'state.json'
            self.assertTrue(rapid.reserve(state, 10000000))
            self.assertFalse(rapid.reserve(state, 10000000 + rapid.DAY - 1))
            self.assertTrue(rapid.reserve(state, 10000000 + rapid.DAY))
            self.assertEqual(rapid.budget(rapid.read_state(state), 10000000 + rapid.DAY)['remaining'], 47)

    def test_filters_and_sorts(self):
        now = 1800000000
        def row(code, age, username='detallsbymara'):
            return {'media': {'code': code, 'media_type': 2, 'taken_at': now-age,
                'user': {'username': username}, 'video_versions': [
                    {'width': 360, 'height': 640, 'url': 'https://scontent.cdninstagram.com/a.mp4'}]}}
        payload = {'status': 'ok', 'data': {'items': [row('OldCode', 40*rapid.DAY),
            row('FirstCode', 2*rapid.DAY), row('OtherCode', 10, 'other'), row('NewCode', 10)]}}
        self.assertEqual([x['code'] for x in rapid.recent_videos(payload, now)], ['NewCode', 'FirstCode'])
        with patch.object(rapid, 'download', return_value='rapid-NewCode.mp4'):
            items, failed = rapid.import_payload(payload, Path('.'), now)
            self.assertEqual(len(items), 2)
            self.assertEqual(failed, 0)
            self.assertTrue(items[0]['video'])

    def test_budget_limit(self):
        now = 1800000000
        info = rapid.budget({'attempts': [now - i for i in range(49)], 'last_attempt': now}, now)
        self.assertEqual(info['remaining'], 0)
        self.assertGreater(info['next_at'], now)
