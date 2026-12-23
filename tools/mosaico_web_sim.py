#!/usr/bin/env python3
"""Isolated official ESP-Claw application simulator; never a board emulator.

Download only public runtime code from the upstream deployment, pin its bytes,
and serve an explicit allowlist on loopback. No project/data directory serving,
device calls, uploads, production credentials, or hardware-health claims.
"""
import argparse
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import threading
from urllib.parse import urlsplit

UPSTREAM = "https://simulator.esp-claw.com"
SOURCE_REF = "62aaeed7de8f3055615448620dd00ed39fd6af13"
FILES = {
    "esp_claw_sim.html": (2 * 1024 * 1024, "text/html; charset=utf-8"),
    "esp_claw_sim.js": (16 * 1024 * 1024, "text/javascript; charset=utf-8"),
    "esp_claw_sim.wasm": (64 * 1024 * 1024, "application/wasm"),
    "esp_claw_sim.data": (64 * 1024 * 1024, "application/octet-stream"),
}
CSP = ("default-src 'none'; script-src 'self' 'unsafe-inline' 'wasm-unsafe-eval'; "
       "style-src 'self' 'unsafe-inline'; connect-src 'self'; "
       "img-src 'self' data: blob:; font-src 'self' data:; "
       "worker-src 'self' blob:; frame-src 'self'; frame-ancestors 'self'; "
       "object-src 'none'; base-uri 'none'; form-action 'none'; media-src 'none'")
INDEX = b'''<!doctype html><meta charset="utf-8"><title>Loom application simulation</title>
<style>body{font:18px system-ui;background:#101418;color:#eee;max-width:850px;margin:60px auto;line-height:1.6}a{color:#eac37b}</style>
<h1>ESP-Claw application simulator</h1>
<p>Application-only Lua/LVGL/display simulation. Not ESP32-S31 firmware, Works,
NAND, HMAC, device HTTP control, or physical touch validation.</p>
<p>Official hosted build identity is unknown; local SHA-256 pins are not an upstream signature.</p>
<p>Runtime was not started by preparation or host tests. Opening the link below
executes the acquired official WASM/JavaScript locally.</p>
<p><a href="/runtime/esp_claw_sim.html">Open official runtime (after confirmation)</a></p>
<p>No production files are mounted. Browser camera/microphone and external network
are blocked by response policies. Local file upload should only use explicitly approved synthetic fixtures.</p>'''


def sha(data):
    return hashlib.sha256(data).hexdigest()


def safe_directory(directory):
    directory = Path(directory).absolute()
    if any(item.is_symlink() for item in (directory, *directory.parents)):
        raise ValueError("symlink directory rejected")
    return directory


def validate_asset(name, data):
    limit, _ = FILES[name]
    if not data or len(data) > limit:
        raise ValueError("empty or oversized runtime asset: " + name)
    if name.endswith(".wasm"):
        if data[:8] != b"\0asm\x01\0\0\0":
            raise ValueError("not a version-1 WASM module")
    elif name.endswith(".html"):
        for marker in (b"esp-claw-sim:ready", b"window.espClawSim", b"esp_claw_sim.js"):
            if marker not in data:
                raise ValueError("unexpected official runtime HTML")
    elif name.endswith(".js") and b"esp_claw_sim.wasm" not in data:
        raise ValueError("unexpected runtime JavaScript")


def fetch(directory):
    directory = safe_directory(directory)
    directory.mkdir(parents=True, exist_ok=False)
    records = {}
    for name, (limit, _) in FILES.items():
        output = directory / name
        headers = directory / (name + ".headers")
        url = UPSTREAM + "/runtime/" + name
        # Use the normal configured HTTPS transport. Never disable TLS or add
        # authentication; never download installers or execute downloaded code.
        proc = subprocess.run([
            "/usr/bin/curl", "--fail", "--silent", "--show-error", "--location",
            "--proto", "=https", "--proto-redir", "=https", "--max-redirs", "2",
            "--connect-timeout", "5", "--max-time", "30", "--max-filesize", str(limit),
            "--dump-header", str(headers), "--output", str(output),
            "--write-out", "%{url_effective}\n%{http_code}\n%{content_type}\n", url,
        ], capture_output=True, text=True, timeout=33, check=True)
        lines = proc.stdout.strip().splitlines()
        effective = urlsplit(lines[0])
        if (effective.scheme, effective.netloc) != ("https", "simulator.esp-claw.com"):
            raise ValueError("unexpected upstream redirect")
        if lines[1] != "200":
            raise ValueError("runtime did not return HTTP 200")
        data = output.read_bytes()
        validate_asset(name, data)
        records[name] = dict(bytes=len(data), sha256=sha(data), source=url,
                             effective_url=lines[0], content_type=lines[2:])
        print("PINNED", name, len(data), records[name]["sha256"], flush=True)
    manifest = dict(schema=1, kind="official_public_application_simulator",
                    upstream=UPSTREAM, source_documentation_ref=SOURCE_REF,
                    hosted_build_commit="unknown", locally_built=False,
                    upstream_signature_verified=False, runtime_executed=False,
                    device_verified=False, files=records)
    with (directory / "manifest.json").open("x") as stream:
        json.dump(manifest, stream, ensure_ascii=False, indent=2)
    return manifest


def verify(directory):
    directory = safe_directory(directory)
    manifest_path = directory / "manifest.json"
    if manifest_path.is_symlink():
        raise ValueError("symlink manifest rejected")
    manifest = json.loads(manifest_path.read_text())
    if (manifest.get("schema") != 1 or manifest.get("upstream") != UPSTREAM
            or set(manifest.get("files", {})) != set(FILES)):
        raise ValueError("invalid simulator manifest")
    assets = {}
    for name, entry in manifest["files"].items():
        path = directory / name
        if path.is_symlink() or not path.is_file():
            raise ValueError("invalid runtime path")
        if path.stat().st_size > FILES[name][0]:
            raise ValueError("oversized runtime file")
        data = path.read_bytes()
        validate_asset(name, data)
        if len(data) != entry["bytes"] or sha(data) != entry["sha256"]:
            raise ValueError("runtime integrity mismatch: " + name)
        assets[name] = data
    return manifest, assets


def make_server(directory, port=18763):
    _, assets = verify(directory)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.respond(False)

        def do_HEAD(self):
            self.respond(True)

        def respond(self, head):
            expected_host = "127.0.0.1:" + str(self.server.server_port)
            origin = self.headers.get("Origin")
            if self.headers.get("Host") != expected_host or origin not in (None, "http://" + expected_host):
                self.send_error(403)
                return
            parsed = urlsplit(self.path)
            route = parsed.path
            if route == "/":
                data, mime = INDEX, "text/html; charset=utf-8"
            elif route.startswith("/runtime/") and route[9:] in assets:
                name = route[9:]
                data, mime = assets[name], FILES[name][1]
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", CSP)
            self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=(), usb=(), serial=()")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            if not head:
                self.wfile.write(data)

    # Bytes are verified and held in memory; later on-disk changes are never
    # served. No request path is translated to a filesystem path.
    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("fetch", "verify", "serve"))
    parser.add_argument("directory", type=Path)
    parser.add_argument("--seconds", type=int, default=600)
    args = parser.parse_args()
    if args.action == "fetch":
        fetch(args.directory)
    elif args.action == "verify":
        manifest, _ = verify(args.directory)
        print(json.dumps(manifest, ensure_ascii=False, indent=2))
    else:
        if not 1 <= args.seconds <= 1800:
            parser.error("serve duration must be 1..1800 seconds")
        server = make_server(args.directory)
        timer = threading.Timer(args.seconds, server.shutdown)
        timer.daemon = True
        timer.start()
        print("APPLICATION ONLY: http://127.0.0.1:18763/ ; expires in", args.seconds, "seconds", flush=True)
        try:
            server.serve_forever(poll_interval=0.2)
        except KeyboardInterrupt:
            pass
        finally:
            timer.cancel()
            server.server_close()


if __name__ == "__main__":
    main()
