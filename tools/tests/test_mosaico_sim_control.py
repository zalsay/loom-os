import concurrent.futures
import http.client
import json
from pathlib import Path
import threading
import time
import unittest
from unittest.mock import patch
import mosaico_sim_control as sim


def command(id_=1, module="runtime", action="status", params=None):
    return dict(id=id_, module=module, action=action, params=params or {})


class ControlTests(unittest.TestCase):
    def test_bundle_fixed_real_modules_no_production_entry(self):
        data, manifest = sim.build()
        self.assertFalse(manifest["production_entry_included"])
        self.assertFalse(manifest["native_touch_emulated"])
        self.assertEqual(set(manifest["inputs"]), set(sim.MODULES.values()) | {sim.ENTRY})
        self.assertIn(b'require_touch = true', data)
        self.assertIn(b'control.dispatch(request.module', data)
        self.assertIn(b'assert(os.remove(REQUEST))', data)
        self.assertNotIn(b'package.preload["loom_touch"]', data)

    def test_command_surface(self):
        for module, action in sim.SURFACE:
            params = {"title": "test"} if action == "set_title" else ({"x": 2, "y": 3} if action == "tap" else {})
            self.assertEqual(sim.validate_command(command(module=module, action=action, params=params))["module"], module)

    def test_invalid_commands(self):
        bad = [command(True), command(0), command(-1), command(2147483648),
            command(module="os", action="execute"), command(params={"path": "bad"}),
            {**command(), "eval": "bad"}, command(params={"x": float("nan")}),
            command(module="ui", action="set_title", params={"title": "\nsecret"}),
            command(module="input", action="tap", params={"x": True, "y": 0}),
            command(module="input", action="tap", params={"x": 480, "y": 0})]
        for value in bad:
            with self.subTest(value=value), self.assertRaises(ValueError): sim.validate_command(value)

    def test_duplicate_and_nonfinite_json(self):
        for data in [b'{"id":1,"id":2}', b'{"x":NaN}', b'{"x":Infinity}']:
            with self.assertRaises(ValueError): sim.strict_json(data)

    def test_finite_budget(self):
        for value in (0, 901, True, float("inf")):
            with self.assertRaises(ValueError): sim.Mailbox(value)

    def test_no_browser_no_enqueue(self):
        box = sim.Mailbox()
        with self.assertRaises(RuntimeError): box.submit(command())
        self.assertEqual(box.last_id, 0)

    def test_one_browser(self):
        box = sim.Mailbox(); box.claim("first")
        with self.assertRaises(RuntimeError): box.claim("second")
        with self.assertRaises(PermissionError): box.next("second")

    def test_at_most_once_delivery_and_replay(self):
        box = sim.Mailbox(); box.claim("browser")
        with concurrent.futures.ThreadPoolExecutor() as pool:
            future = pool.submit(box.submit, command())
            until = time.monotonic() + 1
            while box.pending is None and time.monotonic() < until: time.sleep(.001)
            self.assertEqual(box.next("browser")["command"]["id"], 1)
            self.assertIsNone(box.next("browser")["command"])
            reply = dict(id=1, generation=1, ok=True, scope="application_simulation_only")
            with self.assertRaises(ValueError): box.finish("browser", 1, {**reply, "id": 2})
            box.finish("browser", 1, reply)
            self.assertEqual(future.result(timeout=1), reply)
        with self.assertRaises(PermissionError): box.submit(command())

    def test_busy_rejected_without_reserving_new_id(self):
        box = sim.Mailbox(); box.claim("browser")
        with concurrent.futures.ThreadPoolExecutor() as pool:
            f = pool.submit(box.submit, command(), .05)
            while box.pending is None: time.sleep(.001)
            with self.assertRaises(RuntimeError): box.submit(command(2))
            self.assertEqual(box.last_id, 1)
            with self.assertRaises(TimeoutError): f.result(timeout=1)

    def test_timeout_poison_not_automatic_retry(self):
        box = sim.Mailbox(); box.claim("browser")
        with self.assertRaises(TimeoutError): box.submit(command(), .001)
        with self.assertRaises(RuntimeError): box.submit(command(2))
        self.assertTrue(box.poisoned)

    def test_closed_browser_and_submit(self):
        box = sim.Mailbox(); box.claim("browser"); box.close()
        self.assertTrue(box.next("browser")["closed"])
        with self.assertRaises(RuntimeError): box.submit(command())


class HttpTests(unittest.TestCase):
    def setUp(self):
        assets = {"esp_claw_sim.html": b"<html><body>esp-claw-sim:ready</body></html>",
                  "esp_claw_sim.js": b"wasm", "esp_claw_sim.wasm": b"wasm", "esp_claw_sim.data": b"data"}
        with patch.object(sim, "verify", return_value=({}, assets)):
            self.server = sim.make_server(Path("unused"), port=0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True); self.thread.start()

    def tearDown(self):
        self.server.mailbox.close(); self.server.shutdown(); self.server.server_close(); self.thread.join(2)

    def request(self, method, path, data=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=6)
        value = json.dumps(data).encode() if data is not None else None
        h = {"Content-Type": "application/json"}; h.update(headers or {})
        connection.request(method, path, body=value, headers=h)
        result = connection.getresponse(); status, body = result.status, result.read()
        connection.close(); return status, body

    def test_asset_allowlist_and_derived_html(self):
        status, body = self.request("GET", "/runtime/esp_claw_sim.html")
        self.assertEqual(status, 200); self.assertIn(b"loom_control_bridge.js", body)
        for route in ("/", "/runtime/../AGENTS.md", "/runtime/esp_claw_sim.html?x=1", "/api/restart"):
            self.assertIn(self.request("GET", route)[0], (403, 404))

    def test_origin_host_fetch_rejections(self):
        for headers in ({"Origin": "https://example.test"}, {"Host": "evil.test"}, {"Sec-Fetch-Site": "cross-site"}):
            self.assertEqual(self.request("GET", "/runtime/esp_claw_sim.html", headers=headers)[0], 403)

    def test_auth_roles_separated(self):
        route = "/bridge/hello"; box = self.server.mailbox
        for key in ("bad", box.control_key):
            self.assertEqual(self.request("POST", route, {"client": "browser"}, {"Authorization": "Bearer " + key})[0], 401)
        self.assertEqual(self.request("POST", route, {"client": "browser"}, {"Authorization": "Bearer " + box.browser_key})[0], 200)

    def test_http_actual_exchange(self):
        box = self.server.mailbox; b = {"Authorization": "Bearer " + box.browser_key}
        c = {"Authorization": "Bearer " + box.control_key}
        self.assertEqual(self.request("POST", "/bridge/hello", {"client": "browser"}, b)[0], 200)
        with concurrent.futures.ThreadPoolExecutor() as pool:
            f = pool.submit(self.request, "POST", "/api/sim/control", command(), c)
            until = time.monotonic() + 1
            while box.pending is None and time.monotonic() < until: time.sleep(.001)
            self.assertEqual(json.loads(self.request("POST", "/bridge/next", {"client": "browser"}, b)[1])["command"], command())
            value = dict(id=1, ok=True, generation=1, scope="application_simulation_only")
            self.assertEqual(self.request("POST", "/bridge/result", {"client": "browser", "id": 1, "value": value}, b)[0], 200)
            self.assertEqual(f.result(timeout=2), (200, json.dumps(value).encode()))
        self.assertEqual(self.request("POST", "/api/sim/control", command(), c)[0], 403)

    def test_bad_surface_no_delivery(self):
        box = self.server.mailbox; box.claim("browser")
        status, _ = self.request("POST", "/api/sim/control", command(module="os", action="execute"),
            {"Authorization": "Bearer " + box.control_key})
        self.assertEqual(status, 400); self.assertIsNone(box.pending)


if __name__ == "__main__": unittest.main()
