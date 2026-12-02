"""The native management service returns failures under `message`."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json
import sys
import threading
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'trainer'))
from login_service import management_request


class Reply(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_GET(self):
        content = {
            '/error':dict(error='existing error'),
            '/message':dict(message='该角色正在游戏中，请先退出角色后操作，避免在线数据覆盖修改。'),
            '/empty':dict(), '/structured':dict(message={'private':'not a user-facing message'}),
            '/success':dict(ok=True),
        }.get(self.path)
        data = b'not JSON' if content is None else json.dumps(content,ensure_ascii=False).encode('utf-8')
        self.send_response(200 if self.path=='/success' else 400)
        self.send_header('Content-Length',str(len(data)))
        self.end_headers();self.wfile.write(data)


class ManagementErrorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server=ThreadingHTTPServer(('127.0.0.1',0),Reply)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True)
        cls.thread.start()
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.thread.join()
    def request(self,path,**options):
        return management_request(Path('.'),path,port=self.server.server_port,**options)
    def test_native_message_is_preserved(self):
        with self.assertRaisesRegex(ValueError,'请先退出角色'):
            self.request('/message')
    def test_existing_error_format_is_preserved(self):
        with self.assertRaisesRegex(ValueError,'existing error'):
            self.request('/error')
    def test_unrecognized_responses_keep_bounded_generic_error(self):
        for path in ('/empty','/structured','/invalid-json'):
            with self.subTest(path=path),self.assertRaisesRegex(ValueError,'HTTP 400'):
                self.request(path)
    def test_successful_json_and_binary_requests_are_unchanged(self):
        self.assertEqual(self.request('/success'),{'ok':True})
        self.assertEqual(json.loads(self.request('/success',binary=True)),{'ok':True})


if __name__=='__main__':unittest.main()
