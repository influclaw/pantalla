import http.client
import json
import sys
import tempfile
import threading
import unittest
from contextlib import ExitStack
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'escaparate'))
import server


class UploadTests(unittest.TestCase):
    def test_entities(self):
        self.assertEqual(server.plain_text('Dise&amp;ntilde;o y sofistificaci&oacute;n'), 'Diseño y sofistificación')

    def test_upload_and_retrieve(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as tmp, ExitStack() as stack:
            root = Path(tmp)
            for key, value in {'DATA': root, 'UPLOADS': root / 'uploads',
                    'PLAYLIST_PATH': root / 'playlist.json', 'CONFIG_PATH': root / 'config.json',
                    'STATUS_PATH': root / 'status.json'}.items():
                stack.enter_context(patch.object(server, key, value))
            httpd = ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            try:
                binary = b'\x89PNG\r\n\x1a\n' + bytes(range(256)) + b'\r\n'
                body = (b'--testboundary\r\nContent-Disposition: form-data; name="file"; filename="foto.png"\r\n'
                        b'Content-Type: image/png\r\n\r\n' + binary +
                        b'\r\n--testboundary\r\nContent-Disposition: form-data; name="title"\r\n\r\nFoto de prueba'
                        b'\r\n--testboundary--\r\n')
                conn = http.client.HTTPConnection('127.0.0.1', httpd.server_port)
                conn.request('POST', '/api/upload', body, {'Content-Type': 'multipart/form-data; boundary=testboundary'})
                response = conn.getresponse()
                self.assertEqual(response.status, 200)
                item = json.loads(response.read())['item']
                self.assertEqual(item['title'], 'Foto de prueba')
                conn.request('GET', item['image'], headers={'Range': 'bytes=0-7'})
                response = conn.getresponse()
                self.assertEqual(response.status, 206)
                self.assertEqual(response.read(), binary[:8])
                conn.close()
                self.assertEqual(next((root / 'uploads').iterdir()).read_bytes(), binary)
            finally:
                httpd.shutdown()
                httpd.server_close()
                thread.join()
