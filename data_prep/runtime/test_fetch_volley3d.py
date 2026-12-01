"""检查下载器的区间续传不会跳过空洞，也不会把非 Range 响应拼进 ZIP。"""
import importlib.util
import io
import json
import os
import sys
import threading
import unittest
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location('fetch', Path(__file__).with_name('fetch_volley3d.py'))
fetch = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(fetch)
OUTPUT = Path(__file__).resolve().parents[2] / 'experiments/20261201_game_state_runtime_smoke/download-tests'


class RangeResumeTest(unittest.TestCase):
    def test_prefix_and_sparse_resume(self):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, 'w') as archive:
            archive.writestr('example.txt', bytes(range(256)) * 128)
        payload = stream.getvalue()
        zip_payload = payload

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                first, last = map(int, self.headers['Range'][6:].split('-'))
                self.send_response(206)
                self.send_header('Content-Range', f'bytes {first}-{last}/{len(payload)}')
                self.end_headers()
                self.wfile.write(payload[first:last+1])

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        url = f'http://127.0.0.1:{server.server_port}/test.zip'
        OUTPUT.mkdir(parents=True, exist_ok=True)
        try:
            for sparse, file_format in [(False, 'zip'), (True, 'zip'), (True, 'raw')]:
                payload = zip_payload if file_format == 'zip' else b'non-zip-model-bytes\n' * 2048
                with self.subTest(sparse=sparse, format=file_format), TemporaryDirectory(dir=OUTPUT) as folder:
                    root = Path(folder)
                    partial = root / 'volliq.zip.part'
                    partial.write_bytes(payload[:500])
                    if sparse:
                        # 中间空洞后存在一个已完成区间，不能用文件大小推断整体进度。
                        with partial.open('r+b') as file:
                            file.seek(1500)
                            file.write(payload[1500:2500])
                        fetch.save(root / 'volliq.ranges.json', {
                            'url': url, 'total_bytes': len(payload), 'prefix_bytes': 500,
                            'ranges': [[500, 1500, 0], [1500, 2500, 1000], [2500, len(payload), 0]]})
                    with patch.dict(os.environ, {'NO_PROXY': '127.0.0.1', 'no_proxy': '127.0.0.1'}), patch.object(fetch, 'URL', url), patch.object(fetch, 'SIZE', len(payload)), \
                            patch.object(sys, 'argv', ['fetch', '--directory', folder, '--workers', '3', '--format', file_format]):
                        fetch.main()
                    self.assertEqual((root / 'volliq.zip').read_bytes(), payload)
                    status = json.loads((root / 'volliq.zip.status.json').read_text())
                    self.assertEqual(status['bytes_received'], len(payload))
                    if file_format == 'zip':
                        self.assertEqual(status['zip_entries'], 1)
                    else:
                        self.assertEqual(status['status'], 'downloaded_size_checked')
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_reject_non_range_source(self):
        OUTPUT.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=OUTPUT) as folder:
            class Response:
                status_code = 200
                headers = {}

                def raise_for_status(self):
                    pass

            with patch.object(fetch.requests, 'get', return_value=Response()), \
                    patch.object(sys, 'argv', ['fetch', '--directory', folder]):
                with self.assertRaisesRegex(RuntimeError, '字节区间'):
                    fetch.main()
            self.assertFalse((Path(folder) / 'volliq.zip').exists())


if __name__ == '__main__':
    unittest.main()
