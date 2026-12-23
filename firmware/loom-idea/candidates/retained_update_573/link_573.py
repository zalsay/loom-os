"""Offline re-link of the existing 572 recipe, with a safer versioned short path."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import sys

CAND = Path(__file__).resolve().parent
OLD = CAND.with_name("factory_setup_572") / "measure_nand_572.py"
PIN = "b3d7a98b07a11e10194802c008cba02a716b43571e5c6701cd27ba6c44e8b065"


def link(source_map, output):
    data = OLD.read_bytes()
    if sha256(data).hexdigest() != PIN:
        raise ValueError("572 recipe changed")
    source = data.decode()
    anchor = '"import nand_assets_572 as solid_assets"'
    if source.count(anchor) != 1:
        raise ValueError("572 import anchor drift")
    text = source.replace(anchor, '"import nand_assets_573 as solid_assets"', 1)
    scope = {"__file__": str(OLD), "__name__": "pinned_572_link_recipe"}
    sys.path.insert(0, str(CAND))
    try:
        exec(compile(text, OLD, "exec"), scope)
        scope["run"](source_map, output)
    finally:
        sys.path.remove(str(CAND))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("sealed_sta_map", type=Path)
    p.add_argument("fresh_local_output", type=Path)
    a = p.parse_args()
    link(a.sealed_sta_map.absolute(), a.fresh_local_output.absolute())
