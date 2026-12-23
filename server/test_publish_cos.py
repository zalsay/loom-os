"""Run with cos-python-sdk-v5 installed; no cloud access or credentials required."""
from io import BytesIO
import json
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

import requests
from publish_cos import COS, publish


def app(version):
    return json.dumps({"manifest": {"id": "org.test", "entry": "main.lua", "version": version,
                                     "name": "Test", "schema": 1, "api": "0.1", "min_loom_os": "0.1.0"},
                       "files": [{"path": "main.lua", "content": "return {}"}]}).encode()


class PublishTest(unittest.TestCase):
    @patch.dict("os.environ", COS_SECRET_ID="fixture", COS_SECRET_KEY="fixture", COS_SESSION_TOKEN="fixture")
    def test_sdk_transport(self):
        objects, writes = {}, []
        fail_package = False

        def send(request, **kwargs):
            url = urlsplit(request.url)
            self.assertEqual(url.hostname, "loom-1250000000.cos.ap-guangzhou.myqcloud.com")
            self.assertEqual(url.scheme, "https")
            self.assertIn("Authorization", request.headers)
            self.assertTrue(url.path.startswith("/store/"))
            r = requests.Response()
            r.url = request.url
            r.status_code = 200
            data = b""
            if request.method == "GET":
                if url.path in objects:
                    data = objects[url.path]
                else:
                    r.status_code = 404
                    data = b"<Error><Code>NoSuchKey</Code><Message>missing</Message></Error>"
            else:
                self.assertEqual(request.method, "PUT")
                headers = {k: v.decode() if isinstance(v, bytes) else v for k, v in request.headers.items()}
                self.assertEqual(headers["Content-Type"], "application/json")
                self.assertNotIn("x-cos-acl", request.headers)
                writes.append((url.path, headers["Cache-Control"]))
                if fail_package and not url.path.endswith("catalog.json"):
                    r.status_code = 403
                    data = b"<Error><Code>AccessDenied</Code><Message>denied</Message></Error>"
                else:
                    objects[url.path] = request.body
            r.headers["Content-Length"] = str(len(data))
            r.raw = BytesIO(data)
            return r

        with patch.object(requests.Session, "send", side_effect=send):
            store = COS("loom-1250000000", "ap-guangzhou", "store")
            item, = publish(store, [app("1.9.0")])
            self.assertEqual(writes[0][0], "/store/" + item["sha256"] + ".json")
            self.assertIn("immutable", writes[0][1])
            self.assertEqual(writes[1], ("/store/catalog.json", "no-store"))
            self.assertEqual(publish(store, [app("1.9.0")]), [])
            self.assertEqual(len(writes), 2)
            prior = store.catalog()
            fail_package = True
            with self.assertRaisesRegex(ValueError, "AccessDenied"):
                publish(store, [app("1.10.0")])
            self.assertEqual(store.catalog(), prior)
            fail_package = False
            publish(store, [app("1.10.0")])
            self.assertEqual(json.loads(store.catalog())["apps"][0]["version"], "1.10.0")
            with self.assertRaisesRegex(ValueError, "increment"):
                publish(store, [app("1.9.0")])


if __name__ == "__main__":
    unittest.main()
