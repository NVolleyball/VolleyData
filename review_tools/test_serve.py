"""验证跨请求的视频读取、报告隔离和审批持久化；测试数据留在自己的运行目录。"""
import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest

from serve import ReviewServer, write_json


class ReviewTests(unittest.TestCase):
    def setUp(self):
        parent = Path(__file__).resolve().parents[1] / 'experiments/20261201_review_tools_ssh/tests'
        parent.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=parent)
        self.root = Path(self.temp.name)
        (self.root / 'review').mkdir()
        (self.root / 'review/index.html').write_text('<h1>测试</h1>')
        self.media = bytes(range(256)) * 4000
        (self.root / 'video.mp4').write_bytes(self.media)
        (self.root / 'review/video.mp4').symlink_to(self.root / 'video.mp4')
        (self.root / 'empty.txt').touch()
        write_json(self.root / 'review/approval.json', {'status': 'pending'})
        self.registry = self.root / 'reports.json'
        write_json(self.registry, {'test': {'root': str(self.root), 'title': '测试',
                   'entry': 'review/index.html', 'approval': 'review/approval.json'}})
        self.server = ReviewServer(('127.0.0.1', 0), self.registry)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.origin = f'http://127.0.0.1:{self.server.server_port}'

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.temp.cleanup()

    def request(self, path, method='GET', payload=None, headers=None):
        client = http.client.HTTPConnection('127.0.0.1', self.server.server_port)
        body = json.dumps(payload) if payload is not None else None
        client.request(method, path, body, headers or {})
        response = client.getresponse()
        result = response.status, dict(response.getheaders()), response.read()
        client.close()
        return result

    def test_video_seek_ranges_and_head(self):
        for value, expected in [('bytes=0-1023', self.media[:1024]),
                                ('bytes=900000-', self.media[900000:]),
                                ('bytes=-77', self.media[-77:])]:
            status, headers, body = self.request('/r/test/review/video.mp4', headers={'Range': value})
            self.assertEqual(status, 206)
            self.assertEqual(body, expected)
            self.assertEqual(int(headers['Content-Length']), len(expected))
            self.assertEqual(headers['Accept-Ranges'], 'bytes')
        status, headers, body = self.request('/r/test/review/video.mp4', 'HEAD')
        self.assertEqual((status, len(body)), (200, 0))
        self.assertEqual(int(headers['Content-Length']), len(self.media))

    def test_bad_ranges_and_empty_file(self):
        for value in ['bytes=999999999-', 'bytes=-0', 'bytes=4-2', 'bytes=0-1,4-5']:
            status, headers, _ = self.request('/r/test/video.mp4', headers={'Range': value})
            self.assertEqual(status, 416)
            self.assertEqual(headers['Content-Range'], f'bytes */{len(self.media)}')
        self.assertEqual(self.request('/r/test/empty.txt')[2], b'')
        self.assertEqual(self.request('/r/test/empty.txt', headers={'Range': 'bytes=0-'})[0], 416)

    def test_save_reload_conflict_and_origin(self):
        path = '/api/test/approval'
        state = json.loads(self.request(path)[2])
        self.assertEqual(state['document']['status'], 'pending')
        payload = {'revision': state['revision'], 'document': {'status': 'needs_work', 'note': '自动测试，不是人类验收'}}
        headers = {'Content-Type': 'application/json', 'Origin': self.origin}
        self.assertEqual(self.request(path, 'POST', payload, headers)[0], 200)
        self.assertEqual(json.loads(self.request(path)[2])['document'], payload['document'])
        self.assertEqual(json.loads((self.root / 'review/approval.json').read_text()), payload['document'])
        self.assertEqual(self.request(path, 'POST', payload, headers)[0], 409)
        self.assertEqual(self.request(path, 'POST', payload, {**headers, 'Origin': 'https://example.com'})[0], 403)
        self.assertEqual(self.request(path, 'POST', [], headers)[0], 400)

    def test_portal_registration_and_path_boundaries(self):
        status, _, body = self.request('/')
        self.assertEqual(status, 200)
        self.assertIn(b'/r/test/review/index.html', body)
        self.assertEqual(self.request('/r/test/review/index.html')[0], 200)
        self.assertEqual(self.request('/r/test/review')[0], 302)
        self.assertEqual(self.request('/r/test/review/')[0], 200)
        self.assertEqual(self.request('/r/test/%2e%2e/secret')[0], 400)
        self.assertEqual(self.request('/r/missing/review/index.html')[0], 404)
        self.assertEqual(self.request('/', headers={'Host': 'evil.example'})[0], 403)
        reports = json.loads(self.registry.read_text())
        reports['second'] = {**reports['test'], 'title': '第二份报告'}
        write_json(self.registry, reports)
        self.assertEqual(self.request('/r/second/review/index.html')[0], 200)


if __name__ == '__main__':
    unittest.main()
