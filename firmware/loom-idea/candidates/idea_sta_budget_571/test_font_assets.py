"""Lossless native font handoff, no resource pruning, fonts measured separately."""
import argparse
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import json
import shutil

import font_assets as compress

CAND = Path(__file__).resolve().parent
BASE = CAND.parents[1] / ".deps/display-build-496-stable-display"
LVGL = BASE / "vendor/loom_frozen_components/lvgl__lvgl"


def test(out):
    report = {}
    with TemporaryDirectory(prefix="loom571-font-host-") as tmp:
        path = Path(tmp)
        for f in ("loom_571_inflate.inc", "loom_571_font_decoder.inc"):
            shutil.copyfile(CAND / f, path / f)
        options = ["/usr/bin/clang", "-std=c11", "-Wall", "-Wextra", "-Werror",
                   "-DLV_CONF_SKIP=1", "-DLV_LVGL_H_INCLUDE_SIMPLE", "-DLV_FONT_MONTSERRAT_14=1",
                   "-DLV_FONT_MONTSERRAT_36=1", "-I", LVGL, "-I", path]
        objs = []
        for point in (14, 36):
            fname = f"lv_font_montserrat_{point}"
            code = (LVGL / f"src/font/{fname}.c").read_bytes()
            packed, raw, deflated = compress.compress(code, point)
            for mode, body in (("old", code), ("packed", packed)):
                name = f"{mode}-{point}"
                src = path / (name + ".c")
                obj = path / (name + ".o")
                src.write_bytes(body)
                flags = ["-D" + fname + "=baseline_" + str(point)] if mode=="old" else [
                         "-include", CAND / "font_fixture.h"]
                subprocess.run([*options, *flags, "-c", src, "-o", obj], timeout=20, check=True)
                objs.append(obj)
            report[str(point)] = dict(bitmap_bytes=len(raw), compressed_bytes=len(deflated))
        exe = path / "check"
        subprocess.run([*options, CAND / "test_fonts.c", *objs, "-lz", "-o", exe], check=True, timeout=20)
        subprocess.run([exe], check=True, timeout=5)
    out.write_text(json.dumps(dict(glyph_planes=report, exact_host_byte_readback=True,
                       firmware_rendered=False, device_requests=0), indent=2)+"\n")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("new_report", type=Path)
    a=p.parse_args()
    if a.new_report.exists():
        p.error("new report path required")
    test(a.new_report)
