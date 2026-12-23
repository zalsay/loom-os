"""Offline S31 ELF link with current SYSTEM and resident owner."""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
import overlay

sys.path.insert(0, str(overlay.PROJECT / "tools"))
import pack_runtime


def link(work):
    base, stock, files = overlay.patches()
    binding = pack_runtime.collect()
    stage = work / "stage"
    pack_runtime.copy_to(stage, overlay.ROOT, binding)
    generated = work / "generated"
    pack_runtime.generate_embedded(stage, generated)
    component = "components/loom_system_assets/"
    # Quoted includes must resolve next to this TU before cached IDF headers.
    for name in ("loom_system_assets.c", "loom_system_sha256.h", "include/loom_system_assets.h"):
        files[component + Path(name).name] = (overlay.PROJECT / "profiles/display" / component / name).read_bytes()
    header = "loom_system_assets_generated.h"
    files[component + header] = (generated / header).read_bytes()
    # Add the provider to the existing plan without editing the 504 candidate.
    previous = overlay.CAND.with_name("launcher_autostart_504")
    source = (previous / "verify.py").read_text()
    seam = '        "main/main.c": "main",'
    assert source.count(seam) == 1
    source = source.replace(seam, seam + '\n        "components/loom_system_assets/loom_system_assets.c": "loom_system_assets",')
    helper = work / "link_helper.py"
    helper.write_text(source)
    sys.modules["overlay"] = overlay.load("launcher504", previous / "overlay.py")
    try:
        linker = overlay.load("link517", helper)
    finally:
        sys.modules["overlay"] = overlay
    assert linker.BASE == base
    linker.link(work, stock, files)
    image = (work / "s31" / linker.ELF).read_bytes()
    for name in binding["files"]:
        if (stage / name).read_bytes() not in image:
            raise ValueError("missing current SYSTEM source in ELF: " + name)
    assert b"Runtime did not provide a resident loop" in image
    assert b"esp_iris_file_volume_register_deferred" in image
    assert b"loom-pkgs" in image and b"/nand/loom-os/packages" in image
    print("PASS S31 resident entry + Iris packages volume and all", len(binding["files"]),
          "current SYSTEM files", binding["pin_sha256"])


if __name__ == "__main__":
    with TemporaryDirectory(prefix="loom-517-link-") as temp:
        link(Path(temp).resolve())
