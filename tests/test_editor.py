import json
import sys
import threading
import unittest
import http.client
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'escaparate'))
import biblioteca
import server


class EditorTests(unittest.TestCase):
    def test_custom_region(self):
        region = biblioteca.clean_region({'role': 'custom', 'value': 'Bienvenidos',
            'x': 10, 'y': 10, 'w': 40, 'h': 15, 'align': 'center', 'tone': 'light'}, 0)
        self.assertEqual(region['value'], 'Bienvenidos')
        self.assertEqual(region['align'], 'center')

    def test_preview_does_not_save(self):
        httpd = ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            before = server.load_playlist()['program']
            body = json.dumps({'loop': [{'source': 'tienda', 'pick': 'aleatorio',
                'count': 5, 'duration': 5}]}).encode()
            conn = http.client.HTTPConnection('127.0.0.1', httpd.server_port)
            conn.request('POST', '/api/program/preview', body, {'Content-Type': 'application/json'})
            response = conn.getresponse()
            self.assertEqual(response.status, 200)
            result = json.loads(response.read())
            conn.close()
            self.assertLessEqual(len(result['items']), 5)
            self.assertTrue(all(s['duration'] == 5 for s in result['items']))
            self.assertEqual(before, server.load_playlist()['program'])
        finally:
            httpd.shutdown()
            httpd.server_close()
            thread.join()


if __name__ == '__main__':
    unittest.main()
