"""Package and recover the four public, inert /loom/config preview files."""
from hashlib import sha256
import json
from pathlib import Path
from struct import pack, unpack_from

SOURCE = Path(__file__).resolve().parent.with_name("loom_config_preview") / "loom/config"
MAGIC = b"LOOM_CONFIG_PREVIEW_568\0"
LIMIT = 24576
PINS = {
    "index.html": ("text/html; charset=utf-8", "4cc70e9a639f997cf1ceb34eff0038d753a49a41bf88d506cc0a5acc1a67dcdb"),
    "config.css": ("text/css; charset=utf-8", "2367a2cf6f1b278eb03e0d464e7a89604a85e70264e3a54272d9a4293127d039"),
    "catalog.js": ("text/javascript; charset=utf-8", "a4042bda4af6cfd5099baba3bc67fc680d2969b3af092463ca3f250e947d1da8"),
    "config.js": ("text/javascript; charset=utf-8", "c390fc0a38fd8c04eae91b506e013d1bf84de1a47a93641265d4987165ae7a26"),
}


def need(condition, message):
    if not condition:
        raise ValueError(message)


def digest(body):
    return sha256(body).hexdigest()


def read_static(root=SOURCE):
    payloads = {}
    for name, (_, pin) in PINS.items():
        path = Path(root) / name
        need(path.is_file() and not path.is_symlink(), "expected regular preview file: " + name)
        body = path.read_bytes()
        need(digest(body) == pin, "preview file differs from reviewed 568 asset: " + name)
        payloads[name] = body
    return payloads


def metadata(payloads):
    need(tuple(payloads) == tuple(PINS), "unexpected preview file set")
    return {
        "schema": 1, "public_static_preview_only": True, "device_http_enabled": False,
        "files": [
            dict(path=name, mime=mime, bytes=len(payloads[name]), sha256=pin)
            for name, (mime, pin) in PINS.items()
        ],
    }


def encode(payloads):
    report = metadata(payloads)
    for row in report["files"]:
        need(digest(payloads[row["path"]]) == row["sha256"], "resource mismatch")
    manifest = json.dumps(report, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("ascii")
    blob = MAGIC + pack(">I", len(manifest)) + manifest + b"".join(payloads.values())
    need(len(blob) <= LIMIT, "preview pack exceeds flash budget")
    return blob


def decode_image(image):
    need(image.count(MAGIC) == 1, "expected one embedded preview")
    start = image.index(MAGIC)
    offset = start + len(MAGIC)
    need(offset + 4 <= len(image), "missing manifest length")
    manifest_len, = unpack_from(">I", image, offset)
    offset += 4
    need(0 < manifest_len < 2048 and offset + manifest_len <= len(image), "manifest length out of range")
    report = json.loads(image[offset:offset + manifest_len])
    offset += manifest_len
    rows = report.get("files") if isinstance(report, dict) else None
    need(isinstance(rows, list) and len(rows) == len(PINS), "unexpected embedded file count")
    payloads = {}
    for (name, (_, pin)), row in zip(PINS.items(), rows):
        need(isinstance(row, dict) and row.get("path") == name, "unexpected embedded file name/order")
        size = row.get("bytes")
        need(type(size) is int and 0 < size <= LIMIT and offset + size <= len(image),
             "invalid embedded file size")
        body = image[offset:offset + size]
        need(digest(body) == pin, "invalid embedded file bytes: " + name)
        payloads[name] = body
        offset += size
    need(report == metadata(payloads) and offset - start <= LIMIT, "embedded manifest mismatch")
    return payloads


def c_header(blob):
    lines = ["/* Generated read-only data; no runtime initialization or caller. */",
             '__attribute__((used, retain, section(".rodata.loom_config_preview"), aligned(4)))',
             'const unsigned char loom_config_preview_568[] = {']
    for start in range(0, len(blob), 20):
        lines.append("    " + ", ".join(f"0x{byte:02x}" for byte in blob[start:start + 20]) + ",")
    return ("\n".join([*lines, "};", ""])).encode("ascii")


def extract(image_path, output):
    payloads = decode_image(image_path.read_bytes())
    output.mkdir(mode=0o700)
    for name, body in payloads.items():
        with (output / name).open("xb") as stream:
            stream.write(body)


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("image", type=Path)
    p.add_argument("new_output", type=Path)
    args = p.parse_args()
    extract(args.image, args.new_output)
