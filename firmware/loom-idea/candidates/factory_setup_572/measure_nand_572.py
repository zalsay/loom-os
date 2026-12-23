"""Cross-link NAND preflight and the dormant STA/HTTP route, never flash it."""
import argparse
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys

CAND = Path(__file__).resolve().parent
MEASURE = CAND.with_name("idea_sta_budget_571") / "measure_opt.py"
PIN = "15eceb8a7c99187ebcddd9a73e7943d1766b0e70cc6683e9aa5ab622dc614ce3"


def run(previous_sta_map, out):
    data = MEASURE.read_bytes()
    if sha256(data).hexdigest() != PIN:
        raise ValueError("571 opt-in link recipe changed")
    s = data.decode("utf-8")
    changes = {
        "import solid_assets": "import nand_assets_572 as solid_assets",
        "solid_system_archive_actually_linked=with_compression": "external_system_bundle_actually_linked=with_compression",
        "size_mode=\"-Oz (selected C code)\",": "size_mode=\"-Oz; pinned NAND SYSTEM, existing lossless fonts and static resource\",",
        '            scope_path.write_bytes((work / "OPT-SCOPE.json").read_bytes())':
            '''            scope_path.write_bytes((work / "OPT-SCOPE.json").read_bytes())
            from shutil import copytree
            copytree(work / "external-system", out / "external-system")''',
    }
    for a,b in changes.items():
        if s.count(a) != 1:
            raise ValueError("571 measurement hook drift")
        s = s.replace(a,b,1)
    sys.path[:0] = [str(CAND), str(MEASURE.parent)]
    ns = {"__file__":str(MEASURE), "__name__":"nand_scope_572"}
    try:
        exec(compile(s, str(MEASURE), "exec"), ns)
        ns["measure"](out, previous_sta_map, True, True, True, True)
    finally:
        sys.path.remove(str(CAND))
        sys.path.remove(str(MEASURE.parent))


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("previous_sta_map",type=Path)
    p.add_argument("new_output",type=Path)
    a=p.parse_args()
    run(a.previous_sta_map.absolute(),a.new_output.absolute())
