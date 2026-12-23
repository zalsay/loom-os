"""Serve the single reviewed /loom/config preview on this Mac, not on the LAN."""
import argparse
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path

from build_preview import ROUTE, MAX_PAGE, render, sha


class Route(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *_args):
        # No client address, URL query, request contents, or credentials in logs.
        return

    def finish_response(self, code, *, page=False):
        self.close_connection = True
        self.send_response_only(code)
        self.send_header("Connection", "close")
        if code == 405:
            self.send_header("Allow", "GET, HEAD")
        if page:
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(self.server.preview) if page else 0))
        self.end_headers()

    def send_error(self, code, *_args):
        self.finish_response(405 if code == 501 else code)

    def do_GET(self):
        # BaseHTTPRequestHandler normalizes leading //; also bind the raw
        # request-target to precisely this path (no query, aliases or escapes).
        target = self.raw_requestline.split()
        if len(target) != 3 or target[1] != ROUTE.encode("ascii") or self.path != ROUTE:
            self.finish_response(404)
            return
        if self.headers.get_all("Transfer-Encoding") or self.headers.get_all("Content-Length") not in (None, ["0"]):
            self.finish_response(400)
            return
        self.finish_response(200, page=True)
        if self.command == "GET":
            self.wfile.write(self.server.preview)

    do_HEAD = do_GET


class PreviewServer(HTTPServer):
    request_queue_size = 4

    def __init__(self, preview, port=0):
        # Not a generic bind option: this host utility cannot listen on Wi-Fi.
        if not 0 < len(preview) <= MAX_PAGE:
            raise ValueError("preview has invalid size")
        self.preview = preview
        super().__init__(("127.0.0.1", port), Route)

    def get_request(self):
        conn, info = super().get_request()
        conn.settimeout(3.0)
        return conn, info


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--port", type=int, default=0)
    p.add_argument("--built", type=Path,
                   help="Optional exact output directory from build_preview.py")
    a = p.parse_args()
    if not 0 <= a.port <= 65535:
        p.error("port out of range")
    page = render()
    if a.built:
        candidate = (a.built / "index.html").read_bytes()
        receipt = json.loads((a.built / "RESULT.json").read_text())
        if sha(candidate) != receipt["sha256"] or candidate != page:
            p.error("built page differs from the reviewed preview")
        page = candidate
    with PreviewServer(page, a.port) as server:
        print(f"Mac only: http://127.0.0.1:{server.server_port}{ROUTE}  (Ctrl-C to stop)", flush=True)
        try:
            server.serve_forever(poll_interval=.2)
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
