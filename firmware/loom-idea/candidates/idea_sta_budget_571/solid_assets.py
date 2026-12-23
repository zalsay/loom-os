"""Lossless, immutable SYSTEM stream for the offline image-size experiment."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import zlib

CAND = Path(__file__).resolve().parent
PROVIDER = "components/loom_system_assets/"
ASSETS_C = PROVIDER + "loom_system_assets.c"
ASSETS_H = PROVIDER + "loom_system_assets.h"
GENERATED = PROVIDER + "loom_system_assets_generated.h"


def deflate(raw):
    if os.getenv("LOOM_571_ZOPFLI") == "1":
        from importlib.metadata import version
        import zopfli.zlib
        if version("zopfli") != "0.2.3.post1":
            raise ValueError("expected previously pinned offline Zopfli wheel")
        body = zopfli.zlib.compress(raw, numiterations=15, blocksplittingmax=0)[2:-4]
        if zlib.decompress(body, wbits=-15) != raw:
            raise ValueError("Zopfli data verification failed")
        return body
    z = zlib.compressobj(9, wbits=-15)
    return z.compress(raw) + z.flush()


def digest(raw):
    return sha256(raw).hexdigest()


def rep(body, anchor, new):
    if body.count(anchor) != 1:
        raise ValueError("asset provider patch anchor mismatch")
    return body.replace(anchor, new, 1)


def make_header(files):
    if len(files) != 74 or any(not re.fullmatch(r"(?:[a-z0-9_]+/)*[a-z0-9_]+\.lua", n) for n in files):
        raise ValueError("expected exact named SYSTEM entries")
    uncompressed = b"".join(files.values())
    if not 0 < len(uncompressed) < 512 * 1024:
        raise ValueError("compressed source limit")
    compressed = deflate(uncompressed)
    assert zlib.decompress(compressed, wbits=-15) == uncompressed
    lines = [
        "/* 571 fixture: read-only pinned immutable flash bytes. */",
        "#pragma once",
        "#define LOOM_SYSTEM_ASSET_COUNT " + str(len(files)) + "U",
        "#define LOOM_SYSTEM_UNCOMPRESSED_BYTES " + str(len(uncompressed)) + "U",
        "#define LOOM_SYSTEM_COMPRESSED_BYTES " + str(len(compressed)) + "U",
        "static const unsigned char loom_system_deflate[] = {",
    ]
    for i in range(0, len(compressed), 18):
        lines.append("    " + ", ".join(f"0x{b:02x}" for b in compressed[i:i+18]) + ",")
    whole_digest = ", ".join(f"0x{b:02x}" for b in sha256(uncompressed).digest())
    lines.extend(["};", "static const unsigned char loom_system_whole_sha[32] = {" + whole_digest + "};",
                  "static const loom_system_asset_record_t loom_system_asset_records[] = {"])
    start = 0
    for key, raw in files.items():
        if not raw:
            raise ValueError("zero-length asset")
        fingerprint = ", ".join("0x%02x" % b for b in sha256(raw).digest())
        lines.append('    {"%s", %dU, %dU, {%s}},' % (key, start, len(raw), fingerprint))
        start += len(raw)
    assert start == len(uncompressed)
    return "\n".join([*lines, "};", ""]).encode("ascii"), compressed


def apply(changes, path):
    """Alter only this temporary link's generated provider and flash data."""
    manifest = json.loads((path / "generated/loom_system_assets_generated.json").read_text())
    if len(manifest["files"]) != 74:
        raise ValueError("unexpected SYSTEM fixture file count")
    body = {}
    for name, row in manifest["files"].items():
        file = path / "stage" / name
        if file.is_symlink() or not file.is_file():
            raise ValueError("missing regular SYSTEM source")
        raw = file.read_bytes()
        if row != dict(bytes=len(raw), sha256=digest(raw)):
            raise ValueError("SYSTEM data changed: " + name)
        body[name] = raw
    table, packed = make_header(body)
    source = changes[ASSETS_C].decode("ascii")
    source = rep(source, "#include <string.h>",
                 '#include <string.h>\n#include "loom_571_inflate.inc"')
    source = rep(source, "    const unsigned char *data;\n    size_t size;", "    size_t offset;\n    size_t size;")
    source = rep(source, '#include "loom_system_assets_generated.h"',
                 '#include "loom_system_assets_generated.h"\n#include "loom_571_cache.inc"')
    source = rep(source, '''        unsigned char digest[32];
        if (!loom_system_sha256(entry->data, entry->size, digest))''',
                 '''        if (entry->offset >= LOOM_SYSTEM_UNCOMPRESSED_BYTES ||
            entry->size > LOOM_SYSTEM_UNCOMPRESSED_BYTES - entry->offset)
            return LOOM_SYSTEM_INTEGRITY_ERROR;
        const unsigned char *system = loom_571_asset_bytes();
        if (!system) return LOOM_SYSTEM_INTEGRITY_ERROR;
        const unsigned char *bytes = system + entry->offset;
        unsigned char digest[32];
        if (!loom_system_sha256(bytes, entry->size, digest))''')
    changes[ASSETS_C] = rep(source, ".data = entry->data,", ".data = bytes,").encode("ascii")
    public_h = changes[ASSETS_H].decode("ascii")
    public_h = rep(public_h, "Success returns immutable image bytes, not a C string or a VFS handle.\n * This API has no writes, mounts, allocations, or DATA fallback of its own.",
                   "Success returns immutable bytes, not a C string or a VFS handle.\n"
                   " * A fixed authenticated SYSTEM cache is lazily materialized in PSRAM.\n"
                   " * There are no writes, mounts, or DATA fallbacks.")
    changes[ASSETS_H] = public_h.encode("ascii")
    changes[GENERATED] = table
    for f in ("loom_571_inflate.inc", "loom_571_cache.inc"):
        changes[PROVIDER + f] = (CAND / f).read_bytes()
    return len(packed)


if __name__ == "__main__":
    raise SystemExit("Use the controlled link and host fixture, not a standalone image.")
