"""Exercise the exact built static page over a temporary loopback-only socket."""
import http.client
from pathlib import Path
import re
import threading
import unittest

from build_preview import ROUTE, render
from serve_preview import PreviewServer


class PreviewRoute(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = render()
        cls.server = PreviewServer(cls.page)
        cls.worker = threading.Thread(target=cls.server.serve_forever, kwargs={"poll_interval": .05}, daemon=True)
        cls.worker.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.worker.join(3)
        cls.server.server_close()

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection(*self.server.server_address, timeout=3)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            response = conn.getresponse()
            return response.status, response.headers, response.read()
        finally:
            conn.close()

    def test_get_exact_self_contained_page(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        status, header, body = self.request("GET", ROUTE)
        self.assertEqual((status, body), (200, self.page))
        self.assertEqual(header["Content-Type"], "text/html; charset=utf-8")
        self.assertEqual(int(header["Content-Length"]), len(body))
        self.assertIsNone(header["Set-Cookie"])
        self.assertIsNone(header["WWW-Authenticate"])
        self.assertNotRegex(body.lower(), rb'<(?:link|script)[^>]*\b(?:src|href)=')
        self.assertNotRegex(body.lower(), rb'<(?:input|textarea)\b')
        self.assertEqual(len(re.findall(rb"<script>", body)), 1)

    def test_head_identical_headers_and_empty_body(self):
        status, header, body = self.request("HEAD", ROUTE)
        self.assertEqual((status, int(header["Content-Length"]), body), (200, len(self.page), b""))

    def test_unsupported_methods_never_write_or_return_data(self):
        for method in ("POST", "PUT", "PATCH", "DELETE", "OPTIONS", "TRACE", "CONNECT"):
            with self.subTest(method=method):
                status, header, body = self.request(method, ROUTE, body=b"host-only fixture")
                self.assertEqual((status, header["Allow"], body), (405, "GET, HEAD", b""))
        self.assertEqual(self.request("GET", ROUTE)[2], self.page)

    def test_unknown_paths_or_body_not_served(self):
        for path in ("/", "/favicon.ico", ROUTE + "?demo=1", ROUTE + "/", "//loom/config", "/loom/%63onfig",
                     "http://127.0.0.1" + ROUTE):
            with self.subTest(path=path):
                self.assertEqual(self.request("GET", path)[0], 404)
        self.assertEqual(self.request("GET", ROUTE, body=b"host-only fixture")[0], 400)
        self.assertEqual(self.request("GET", ROUTE, headers={"Transfer-Encoding": "chunked"})[0], 400)


if __name__ == "__main__":
    unittest.main()
