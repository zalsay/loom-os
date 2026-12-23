"""Compute exact asset compression and a same-layout STA link budget, without hardware."""
import argparse
from collections import Counter
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import json
import re
import sys
from tempfile import TemporaryDirectory
import zlib

CAND = Path(__file__).resolve().parent
PROBE = CAND.with_name("config_local_570") / "measure_sta_budget.py"
PROBE_PIN = "94b48e57735a56d40408892c34a112008515f73c0a2ba330af3f643b84a326ac"


def load_probe():
    import hashlib
    if hashlib.sha256(PROBE.read_bytes()).hexdigest() != PROBE_PIN:
        raise ValueError("sealed 570 size probe changed")
    spec = spec_from_file_location("s31_size_probe_570", PROBE)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def pack_assets(probe):
    with TemporaryDirectory(prefix="loom-571-assets-") as tmp:
        _, _, manifest, files = probe.t.baseline_568(Path(tmp) / "assets")
        files["api/ui.lua"] = probe.old.change.ui_kit(files["api/ui.lua"])
        baseline = json.loads((probe.ARCH / "SYSTEM-ASSETS.json").read_text())["files"]
        sizes, compressed = Counter(), Counter()
        detail = {}
        for name, body in files.items():
            assert len(body) == baseline[name]["bytes"] and probe.p.sha(body) == baseline[name]["sha256"]
            z = zlib.compress(body, level=9, wbits=-15)
            assert zlib.decompress(z, wbits=-15) == body
            prefix = name.partition("/")[0]
            sizes[prefix] += len(body)
            compressed[prefix] += len(z)
            detail[name] = {"bytes": len(body), "deflate_bytes": len(z)}
        count = len(files)
        static = probe.p.resources.encode(probe.p.resources.decode_image((probe.ARCH / probe.APP).read_bytes()))
        static_n = len(static)
        raw_n, packed_n = sum(sizes.values()), sum(compressed.values())
        # Each file additionally needs a 32-bit compressed length in the existing record.
        table_extra = 4*count
        solid = b"".join(files.values())
        combined_data = zlib.compress(solid, level=9, wbits=-15)
        assert zlib.decompress(combined_data, wbits=-15) == solid
        offset = 0
        for name, body in files.items():
            assert solid[offset:offset + len(body)] == body and probe.p.sha(body) == baseline[name]["sha256"]
            offset += len(body)
        return dict(system_files=count, system_raw_bytes=raw_n, raw_deflate_bytes=packed_n,
                    solid_deflate_bytes=len(combined_data), solid_raw_reserve_bytes=len(solid),
                    solid_savings_before_decoder_bytes=len(solid)-len(combined_data),
                    per_file_size_metadata_bytes=table_extra, savings_before_decoder_bytes=raw_n-packed_n-table_extra,
                    preview_raw_bytes=static_n, preview_deflate_bytes=len(zlib.compress(static, level=9, wbits=-15)),
                    all_raw_system_and_preview_bytes=raw_n+static_n, files=detail)


def map_probe(probe, out, extra_symbols=()):
    # Run the sealed probe with three capture-only hooks in an independent module.
    # No app is deployed and the diagnostic bin still remains inside its temporary dir.
    src = PROBE.read_text()
    anchor = '        est = image.stat().st_size'
    stmt = '''
        from shutil import copyfile
        copyfile(work / "s31/504.map", out.parent / "sta.map")
        copyfile(elf, out.parent / "sta.elf")
        est = image.stat().st_size'''
    if src.count(anchor) != 1:
        raise ValueError("size probe capture anchor drift")
    src = src.replace(anchor, stmt).replace("http_included=False,",
                    'http_included=any(s.startswith("httpd_") for s in SYMBOLS),')
    exec(compile(src, str(PROBE), "exec"), probe.__dict__)
    probe.SYMBOLS += tuple(extra_symbols)
    probe.measure(out / "STA-BUDGET.json")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("new_output", type=Path)
    ap.add_argument("--map", action="store_true")
    a = ap.parse_args()
    a.new_output.mkdir(mode=0o700)
    probe = load_probe()
    result = pack_assets(probe)
    (a.new_output / "ASSET-BUDGET.json").write_text(json.dumps(result, indent=2) + "\n")
    print({k:v for k,v in result.items() if k!="files"}, flush=True)
    if a.map:
        map_probe(probe, a.new_output)
