"""573 link recipe: use the full pinned SHA in a LittleFS-compatible name."""
from base64 import b32encode
from hashlib import sha256
from pathlib import Path

CAND = Path(__file__).resolve().parent
OLD = CAND.with_name("factory_setup_572") / "nand_assets_572.py"
PIN = "0325decd7e8e95a7dfce908a3c04ddb8be50b1c26525727dc5e6a842cb45600a"
PREFIX = "/nand/loom-os/system-bundles/"


def NAND_path(digest: bytes) -> str:
    if type(digest) is not bytes or len(digest) != 32:
        raise ValueError("expected full SHA-256")
    # No truncation; the complete SHA stays in the firmware hash check as well.
    name = "system-" + b32encode(digest).decode("ascii").rstrip("=").lower() + ".bin"
    if len(name) != 63:
        raise ValueError("unexpected LittleFS component")
    return PREFIX + name


def apply(changes, work):
    data = OLD.read_bytes()
    if sha256(data).hexdigest() != PIN:
        raise ValueError("572 source changed")
    source = data.decode()
    anchor = '    path = NAND_PREFIX + "system-" + full + ".bin"'
    if source.count(anchor) != 1:
        raise ValueError("572 path-generation anchor drift")
    modified = source.replace(anchor, '    path = NAND_path(bytes.fromhex(full))', 1)
    scope = {"__file__": str(OLD), "__name__": "pinned_572_short_name", "NAND_path": NAND_path}
    exec(compile(modified, OLD, "exec"), scope)
    return scope["apply"](changes, work)
