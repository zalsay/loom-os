#!/usr/bin/env python3
"""SIMULATION ONLY: HTTP coordinates -> DOM PointerEvent -> native WASM LVGL.

Not the firmware HTTP worker, full Runtime, physical input, autostart or a device
server. No arbitrary Lua/path/eval, production files or outgoing connections.
"""
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import threading
import time
import mosaico_loom_ui_sim as bundle_base
from mosaico_web_sim import verify, CSP, FILES

ROOT = Path(__file__).resolve().parents[1]
MODULES = dict(bundle_base.MODULES, **{
    "core.runtime_control": "core/runtime_control.lua",
    "core.control_modules": "core/control_modules.lua",
})
ENTRY = "tools/mosaico_sim_pointer_v2.lua"
SURFACE = {("simulator", "start"): set(), ("simulator", "stop"): set(),
    ("sim_input", "status"): set(), ("sim_input", "tap"): {"x", "y", "hold_ms"},
    ("input", "status"): set(), ("input", "tap"): {"x", "y", "hold_ms"}}



def build():
    inputs, parts = {}, ["-- POINTER INPUT SIMULATION ONLY; NEVER DEPLOY\n"]
    for module, relative in MODULES.items():
        text, inputs[relative] = bundle_base.source(ROOT, relative)
        parts.append("assert(package.loaded[%s] == nil and package.preload[%s] == nil)\n" %
                     (json.dumps(module), json.dumps(module)))
        parts.append("package.preload[%s] = function(...)\n%s\nend\n" % (json.dumps(module), text))
    text, inputs[ENTRY] = bundle_base.source(ROOT, ENTRY); parts.append(text)
    data = "".join(parts).encode()
    return data, dict(schema=1, kind="pointer_event_simulation_only", inputs=inputs,
        bundle_sha256=hashlib.sha256(data).hexdigest(), production_entry_included=False,
        native_http_emulated=False, native_touch_emulated=False, production_data_mounted=False)


def validate_command(value):
    if (type(value) is not dict or set(value) != {"id", "module", "action", "params"} or
        type(value["id"]) is not int or not 1 <= value["id"] <= 2147483647 or
        type(value["module"]) is not str or type(value["action"]) is not str or
        type(value["params"]) is not dict):
        raise ValueError("invalid command")
    fields = SURFACE.get((value["module"], value["action"]))
    if fields is None or not set(value["params"]) <= fields: raise ValueError("surface denied")
    p = value["params"]
    if value["module"] in ("input", "sim_input") and value["action"] == "tap":
        if not {"x", "y"} <= set(p) or any(type(p[k]) is not int for k in p): raise ValueError("invalid tap")
        if not (0 <= p["x"] < 480 and 0 <= p["y"] < 480 and 16 <= p.get("hold_ms", 32) <= 250):
            raise ValueError("invalid tap")
    return value


class Mailbox:
    def __init__(self, seconds=600):
        if type(seconds) is not int or not 1 <= seconds <= 900: raise ValueError("finite budget required")
        self.control_key, self.browser_key = secrets.token_hex(32), secrets.token_hex(32)
        self.condition = threading.Condition()
        self.deadline = time.monotonic() + seconds
        self.client = None; self.pending = None; self.reply = None
        self.last_id = 0; self.taken = False; self.closed = False; self.poisoned = False

    def claim(self, client):
        if type(client) is not str or not 1 <= len(client) <= 64: raise ValueError("invalid client")
        with self.condition:
            if self.closed or time.monotonic() >= self.deadline: raise RuntimeError("closed")
            if self.client is not None: raise RuntimeError("browser already attached")
            self.client = client

    def next(self, client):
        with self.condition:
            if client != self.client or self.client is None: raise PermissionError("wrong browser")
            if self.closed or time.monotonic() >= self.deadline: return dict(closed=True, command=None)
            if self.pending and not self.taken:
                self.taken = True; return dict(closed=False, command=self.pending)
            return dict(closed=False, command=None)

    def finish(self, client, id_, value):
        with self.condition:
            if client != self.client or self.client is None: raise PermissionError("wrong browser")
            if (self.closed or not self.taken or self.reply is not None or not self.pending or
                type(id_) is not int or id_ != self.pending["id"]): raise RuntimeError("stale result")
            if (type(value) is not dict or type(value.get("ok")) is not bool or
                value.get("scope") != "application_simulation_only" or
                type(value.get("generation")) is not int or value["generation"] < 1 or
                (self.pending["module"] != "simulator" and value.get("id") != id_)):
                raise ValueError("invalid browser result")
            self.reply = value; self.condition.notify_all()

    def submit(self, value, timeout=4):
        command = validate_command(value)
        with self.condition:
            if self.closed or self.poisoned or time.monotonic() >= self.deadline: raise RuntimeError("session closed or outcome unknown")
            if self.client is None or self.pending is not None: raise RuntimeError("browser absent or busy")
            if command["id"] <= self.last_id: raise PermissionError("replayed command")
            self.last_id = command["id"] # reserve before browser execution; never reuse
            self.pending, self.reply, self.taken = command, None, False
            deadline = min(time.monotonic() + timeout, self.deadline)
            while self.reply is None and not self.closed:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    self.poisoned = True
                    raise TimeoutError("unknown_execution; do not retry")
                self.condition.wait(remaining)
            if self.closed: raise RuntimeError("closed")
            reply = self.reply
            self.pending, self.reply, self.taken = None, None, False
            return reply

    def close(self):
        with self.condition:
            self.closed = True; self.condition.notify_all()


def strict_json(data):
    def pairs(items):
        out = {}
        for k, v in items:
            if k in out: raise ValueError("duplicate JSON key")
            out[k] = v
        return out
    return json.loads(data, object_pairs_hook=pairs,
        parse_constant=lambda _: (_ for _ in ()).throw(ValueError("nonfinite JSON")))


def make_server(directory, port=18763, seconds=600):
    _, assets = verify(directory)
    bundle, manifest = build(); mailbox = Mailbox(seconds)
    bridge = (ROOT / "tools/mosaico_sim_pointer_bridge.js").read_bytes()
    original = assets["esp_claw_sim.html"]
    derived = original
    for method in ("setPointerCapture", "releasePointerCapture"):
        needle = ("Module.canvas." + method + "?.(t.pointerId)").encode()
        if derived.count(needle) != 1: raise ValueError("unsupported pointer capture shell")
        derived = derived.replace(needle, b"t.isTrusted&&" + needle)
    manifest["html_derivation"] = dict(
        original_sha256=hashlib.sha256(original).hexdigest(),
        capture_guarded_sha256=hashlib.sha256(derived).hexdigest(),
        guards=2, wasm_changed=False, native_touch_emulated=False)
    original = derived
    if original.count(b"</body>") != 1: raise ValueError("unexpected HTML boundary")
    injection = ('<meta name="loom-sim-bridge" content="' + mailbox.browser_key +
        '"><script src="loom_pointer_bridge.js"></script>').encode()
    assets["esp_claw_sim.html"] = original.replace(b"</body>", injection + b"</body>")
    assets["loom_pointer_bridge.js"] = bridge; assets["loom_pointer_sim.lua"] = bundle

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_): pass # never log credentials, URLs, private body or browser logs

        def allowed(self):
            host = "127.0.0.1:" + str(self.server.server_port)
            return (self.client_address[0] == "127.0.0.1" and
                self.headers.get_all("Host") == [host] and
                self.headers.get("Origin") in (None, "http://" + host) and
                self.headers.get("Sec-Fetch-Site") in (None, "same-origin", "none") and
                "?" not in self.path and "#" not in self.path)

        def reply(self, status, value, mime="application/json"):
            data = value if isinstance(value, bytes) else json.dumps(value, allow_nan=False).encode()
            self.send_response(status)
            for key, val in {"Content-Type": mime, "Content-Length": str(len(data)),
                "Cache-Control": "no-store", "Content-Security-Policy": CSP,
                "Permissions-Policy": "camera=(), microphone=(), geolocation=(), usb=(), serial=()",
                "Cross-Origin-Resource-Policy": "same-origin", "X-Content-Type-Options": "nosniff"}.items():
                self.send_header(key, val)
            self.end_headers(); self.wfile.write(data)

        def do_GET(self):
            if not self.allowed(): return self.reply(403, {})
            name = self.path.removeprefix("/runtime/")
            if not self.path.startswith("/runtime/") or name not in assets: return self.reply(404, {})
            mime = FILES[name][1] if name in FILES else ("text/javascript" if name.endswith(".js") else "text/plain")
            self.reply(200, assets[name], mime)

        def do_POST(self):
            self.connection.settimeout(3)
            if not self.allowed(): return self.reply(403, {})
            routes = {"/api/sim/control": "control", "/bridge/hello": "browser",
                "/bridge/next": "browser", "/bridge/result": "browser"}
            role = routes.get(self.path)
            if role is None: return self.reply(404, {})
            expected = mailbox.control_key if role == "control" else mailbox.browser_key
            if self.headers.get_all("Authorization") != ["Bearer " + expected]: return self.reply(401, {})
            try:
                lengths = self.headers.get_all("Content-Length")
                if (self.headers.get("Transfer-Encoding") is not None or not lengths or len(lengths) != 1 or
                    not lengths[0].isdigit() or not 1 <= int(lengths[0]) <= 4096 or
                    self.headers.get_all("Content-Type") != ["application/json"]): raise ValueError("invalid envelope")
                data = strict_json(self.rfile.read(int(lengths[0])))
                if role == "control": value = mailbox.submit(data)
                else:
                    if type(data) is not dict: raise ValueError("object required")
                    if self.path == "/bridge/hello" and set(data) == {"client"}:
                        mailbox.claim(data["client"]); value = dict(attached=True)
                    elif self.path == "/bridge/next" and set(data) == {"client"}: value = mailbox.next(data["client"])
                    elif self.path == "/bridge/result" and set(data) == {"client", "id", "value"}:
                        mailbox.finish(data["client"], data["id"], data["value"]); value = dict(accepted=True)
                    else: raise ValueError("invalid bridge message")
                self.reply(200, value)
            except PermissionError: self.reply(403, dict(error="permission denied"))
            except TimeoutError: self.reply(504, dict(error="unknown_execution; do not retry"))
            except (ValueError, UnicodeError, RecursionError): self.reply(400, dict(error="invalid request"))
            except RuntimeError: self.reply(409, dict(error="busy, closed or outcome unknown"))

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    server.mailbox, server.bundle_manifest = mailbox, manifest
    return server


