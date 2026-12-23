"""Verify the literal compressed assets and fail-closed provider on the host."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

import budget_detail as detail
import solid_assets as solid

CAND = Path(__file__).resolve().parent


def tests(out):
    probe = detail.load_probe()
    with TemporaryDirectory(prefix="loom-571-compression-host-") as scratch:
        path = Path(scratch).resolve()
        dest = path / "stage"
        _, _, _, assets = probe.t.baseline_568(dest)
        assets["api/ui.lua"] = probe.old.change.ui_kit(assets["api/ui.lua"])
        (dest / "api/ui.lua").write_bytes(assets["api/ui.lua"])
        metadata = {name:dict(bytes=len(raw), sha256=solid.digest(raw)) for name, raw in assets.items()}
        (path / "generated").mkdir()
        (path / "generated/loom_system_assets_generated.json").write_text(json.dumps(dict(files=metadata)))
        profile = CAND.parents[1] / "profiles/display/components/loom_system_assets"
        files = {
            solid.ASSETS_C: (profile / "loom_system_assets.c").read_bytes(),
            solid.ASSETS_H: (profile / "include/loom_system_assets.h").read_bytes(),
        }
        packed = solid.apply(files, path)
        for name, body in files.items():
            (path / Path(name).name).write_bytes(body)
        shutil.copyfile(profile / "loom_system_sha256.h", path / "loom_system_sha256.h")
        (path / "fixture.c").write_bytes((CAND / "test_solid_host.c").read_bytes())
        binary = path / "check"
        subprocess.run(["/usr/bin/clang", "-std=c11", "-Wall", "-Wextra", "-Werror",
                        "-DLOOM_SYSTEM_HOST_SHA256=1", "-I", path, path / "fixture.c",
                        "-lz", "-o", binary], check=True, timeout=30)
        subprocess.run([binary, dest], check=True, timeout=20)
        out.write_text(json.dumps(dict(files_verified=len(assets), immutable_cache_bytes=sum(len(v) for v in assets.values()),
                          compressed_stream_bytes=packed, uses_pinned_psram_rom_decoder_on_s31=True,
                          host_codec="zlib with bounded raw DEFLATE",
                          cases=["allocation failure", "bounded short output", "corrupt output hash",
                                 "invalid name", "all 74 custody hashes", "byte-for-byte readback",
                                 "stable repeated view pointer"],
                          device_requests=0, firmware_booted=False), indent=2)+"\n")


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("new_report", type=Path)
    a=p.parse_args()
    if a.new_report.exists():
        p.error("new report path required")
    tests(a.new_report)
