"""Decode a saved diagnostic payload without device access."""
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import sys

from overlay494 import NAMES

spec = spec_from_file_location("_idea493_decode",
                               Path(__file__).resolve().parents[1] / "diagnostic_frame_493/decode.py")
wire = module_from_spec(spec)
spec.loader.exec_module(wire)
if len(wire.PHASES) != 30:
    raise ValueError("unexpected 493 phase namespace")
wire.PHASES += tuple(name.lower() for name in NAMES)
decode = wire.decode

if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: wire494.py SAVED_HEX_PAYLOAD")
    try:
        print(json.dumps(decode(bytes.fromhex(sys.argv[1])), sort_keys=True))
    except ValueError as exc:
        sys.exit(str(exc))
