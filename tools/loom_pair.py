"""Pair locally over a trusted LAN; never put a code/token in CLI arguments."""
import argparse
import getpass
import ipaddress
import json
import os
from pathlib import Path
import re
import urllib.parse
import urllib.request


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def endpoint(device):
    parsed = urllib.parse.urlsplit(device)
    if (parsed.scheme not in ("http", "https") or parsed.username or parsed.password
            or parsed.path not in ("", "/") or parsed.query or parsed.fragment):
        raise ValueError("device must be an IP origin without credentials or a path")
    address = ipaddress.ip_address(parsed.hostname or "")
    if not address.is_private or address.is_unspecified or address.is_multicast:
        raise ValueError("only a private LAN address is accepted")
    # Validate the port before transmitting the code.
    _ = parsed.port
    return device.rstrip("/") + "/api/lua/loom_control/pair"


def save_credential(path, device, token):
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9]{4}", token):
        raise ValueError("invalid credential response")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        json.dump({"schema": 1, "device": device, "token": token}, stream)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())


def pair(device, code, output):
    url = endpoint(device)
    if not isinstance(code, str) or not re.fullmatch(r"[0-9]{4}", code):
        raise ValueError("code must contain exactly four digits")
    output = Path(output)
    if output.exists() or output.is_symlink() or not output.parent.is_dir():
        raise ValueError("output must be a new file in an existing private directory")
    if output.parent.is_symlink() or output.parent.stat().st_mode & 0o077:
        raise ValueError("output parent directory must be private (mode 700)")
    request = urllib.request.Request(url, data=json.dumps({"code": code}).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    # One attempt only. A timeout may have consumed the one-use code.
    with opener.open(request, timeout=5) as response:
        body = response.read(4097)
    if len(body) > 4096:
        raise ValueError("oversized pairing response")
    value = json.loads(body)
    if not isinstance(value, dict) or value.get("ok") is not True:
        raise ValueError("pairing was not accepted")
    save_credential(output, device, value.get("token"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", required=True, help="trusted LAN origin, e.g. http://10.0.0.129")
    parser.add_argument("--output", required=True, type=Path, help="new file inside a private directory")
    args = parser.parse_args()
    code = getpass.getpass("设备上显示的 4 位一次性码（不回显）: ")
    try:
        pair(args.device, code, args.output)
    except Exception:
        raise SystemExit("配对或保存失败；未自动重试。请在设备上重新发起配对。") from None
    print("配对成功，凭据已保存为仅当前用户可读写的文件。")


if __name__ == "__main__":
    main()
