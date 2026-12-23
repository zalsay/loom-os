"""No guest execution. Synthetic bytes test host integrity and isolation only."""
import http.client
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mosaico_web_sim as sim


class SimulatorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name).resolve() / "runtime"
        self.directory.mkdir()
        self.assets = {
            "esp_claw_sim.html": b"esp-claw-sim:ready window.espClawSim esp_claw_sim.js",
            "esp_claw_sim.js": b"esp_claw_sim.wasm",
            "esp_claw_sim.wasm": b"\0asm\x01\0\0\0",
            "esp_claw_sim.data": b"synthetic fonts",
        }
        for name, data in self.assets.items():
            (self.directory / name).write_bytes(data)
        self.manifest = dict(schema=1, upstream=sim.UPSTREAM, files={
            name: dict(bytes=len(data), sha256=sim.sha(data)) for name, data in self.assets.items()})
        self.save_manifest()

    def save_manifest(self):
        (self.directory / "manifest.json").write_text(json.dumps(self.manifest))

    def server(self):
        server = sim.make_server(self.directory, 0)
        worker = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        worker.start()
        self.addCleanup(worker.join, 2)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server

    def request(self, server, path, method="GET", headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=2)
        try:
            connection.request(method, path, headers=headers or {})
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    def test_verify_all_assets(self):
        self.assertEqual(sim.verify(self.directory)[1], self.assets)

    def test_byte_tampering_rejected(self):
        (self.directory / "esp_claw_sim.js").write_bytes(b"esp_claw_sim.wasm changed")
        with self.assertRaisesRegex(ValueError, "integrity"):
            sim.verify(self.directory)

    def test_missing_file_rejected(self):
        (self.directory / "esp_claw_sim.data").unlink()
        with self.assertRaises(ValueError):
            sim.verify(self.directory)

    def test_extra_manifest_route_rejected(self):
        self.manifest["files"]["private.txt"] = {}
        self.save_manifest()
        with self.assertRaises(ValueError):
            sim.verify(self.directory)

    def test_unexpected_upstream_rejected(self):
        self.manifest["upstream"] = "https://example.invalid"
        self.save_manifest()
        with self.assertRaises(ValueError):
            sim.verify(self.directory)

    def test_symlink_asset_rejected(self):
        target = self.directory / "esp_claw_sim.js"
        target.unlink()
        target.symlink_to(self.directory / "esp_claw_sim.data")
        with self.assertRaises(ValueError):
            sim.verify(self.directory)

    def test_symlink_directory_rejected(self):
        link = Path(self.temp.name) / "link"
        link.symlink_to(self.directory)
        with self.assertRaises(ValueError):
            sim.verify(link)

    def test_symlink_manifest_rejected(self):
        manifest = self.directory / "manifest.json"
        manifest.rename(self.directory / "saved.json")
        manifest.symlink_to(self.directory / "saved.json")
        with self.assertRaises(ValueError):
            sim.verify(self.directory)

    def test_invalid_wasm_rejected(self):
        with self.assertRaises(ValueError):
            sim.validate_asset("esp_claw_sim.wasm", b"<html>not wasm</html>")

    def test_empty_asset_rejected(self):
        for name in sim.FILES:
            with self.subTest(name=name), self.assertRaises(ValueError):
                sim.validate_asset(name, b"")

    def test_fetch_never_adopts_existing_directory(self):
        with self.assertRaises(FileExistsError):
            sim.fetch(self.directory)

    def test_wrong_html_rejected(self):
        with self.assertRaises(ValueError):
            sim.validate_asset("esp_claw_sim.html", b"<html>gateway error</html>")

    def test_wrong_javascript_rejected(self):
        with self.assertRaises(ValueError):
            sim.validate_asset("esp_claw_sim.js", b"<!doctype html>")

    def test_loopback_exact_routes_and_policies(self):
        server = self.server()
        self.assertEqual(server.server_address[0], "127.0.0.1")
        for name, data in self.assets.items():
            code, headers, body = self.request(server, "/runtime/" + name)
            self.assertEqual(code, 200)
            self.assertEqual(data, body)
            self.assertEqual(headers["Content-Security-Policy"], sim.CSP)
            self.assertIn("camera=()", headers["Permissions-Policy"])
            self.assertEqual(headers["Cross-Origin-Resource-Policy"], "same-origin")

    def test_index_does_not_start_runtime(self):
        code, _, body = self.request(self.server(), "/")
        self.assertEqual(code, 200)
        self.assertNotIn(b"<script", body)
        self.assertNotIn(b"<iframe", body)

    def test_path_traversal_and_unlisted_files_rejected(self):
        server = self.server()
        for path in ("/manifest.json", "/runtime/../manifest.json", "/runtime/%2e%2e/AGENTS.md", "/.secrets/tp-link-onvif.md", "/runtime/esp_claw_sim.js.headers"):
            with self.subTest(path=path):
                self.assertEqual(self.request(server, path)[0], 404)

    def test_host_and_origin_rejected(self):
        server = self.server()
        for headers in ({"Host": "evil.invalid"}, {"Origin": "https://evil.invalid"}):
            self.assertEqual(self.request(server, "/", headers=headers)[0], 403)

    def test_post_rejected(self):
        self.assertEqual(self.request(self.server(), "/", "POST")[0], 501)

    def test_head_has_no_body(self):
        code, headers, body = self.request(self.server(), "/runtime/esp_claw_sim.wasm", "HEAD")
        self.assertEqual(code, 200)
        self.assertEqual(body, b"")
        self.assertEqual(int(headers["Content-Length"]), 8)

    def test_served_bytes_frozen_after_start(self):
        server = self.server()
        (self.directory / "esp_claw_sim.js").write_bytes(b"tampered after startup")
        self.assertEqual(self.request(server, "/runtime/esp_claw_sim.js")[2], self.assets["esp_claw_sim.js"])

    def test_embedded_query_works_without_extra_route(self):
        self.assertEqual(self.request(self.server(), "/runtime/esp_claw_sim.html?embedded=1&v=display-1")[0], 200)


if __name__ == "__main__":
    unittest.main()
