"""Build 568 from sealed 566: inert web files in flash plus only the Loom OS logo nudge."""
import argparse
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

import layout as ui
import resources

CAND = Path(__file__).resolve().parent
PARENT = CAND.with_name("paired_install_566")
PINS_566 = {
    "build.py": "7d63dd813652ccbc39ec77feabe11a5f66608ca8a83eacb0e1e575826a26699d",
    "storage_patch.py": "d76074cc225848cb869f8f2fa4badd74c8c88cec61920e5f48253f83c141a7ef",
    "sealed.py": "965ae50d5d4fb15bc59dca7a0be796f978d761f7e88ebe842163326a8f54a73e",
}
for path, sha in PINS_566.items():
    resources.need(resources.digest((PARENT / path).read_bytes()) == sha, "566 recipe changed: " + path)
sys.path.insert(0, str(PARENT))
try:
    import sealed
    parent_spec = spec_from_file_location("locked_build_566", PARENT / "build.py")
    b566 = module_from_spec(parent_spec)
    parent_spec.loader.exec_module(b566)
finally:
    sys.path.remove(str(PARENT))

b565, b562 = b566.b565, b566.b562
need, pin, sha = b566.need, b566.pin, b566.sha
ARCH = b562.ARCHIVE / "2026-12-18-ep04-idea-566-paired-readonly-boot-candidate"
BINARY = "loom-idea-568-main-app.bin"
NATIVE_MAIN = "main/main.c"
FIRMWARE_HEADER = "main/loom_config_preview_568.inc"
NO_NETWORK = re.compile(r"^(?:https?_server_(?:start|init)|httpd_(?:ssl_)?(?:start|register_uri_handler)|esp_wifi_(?:init|start|connect)|esp_netif_create_default_wifi_(?:sta|ap))$")


def baseline():
    for path, digest in b566.STATIC_PINS.items():
        pin(path, digest)
    pin(b565.ARCH / "loom-idea-562-main-app.bin", b565.IMAGE_PIN)
    old = json.loads(pin(ARCH / "RESULT.json", sealed.RECEIPT_SHA))
    image = pin(ARCH / b566.BINARY, sealed.IMAGE_SHA)
    need(old["candidate"] == "566" and old["app"]["embedded_elf_sha256"] == sealed.ELF_SHA
         and len(image) == sealed.IMAGE_BYTES, "566 baseline identity mismatch")
    manifest = pin(ARCH / "SYSTEM-ASSETS.json", b566.MANIFEST)
    return old, image, manifest, json.loads(manifest)["files"]


def collect_system(source, static, prior_image, original, shift):
    rows, materialized = {}, {}
    for name, review in original.items():
        raw = b565.body_562(name, static)
        patch = {"ui/launcher.lua": b565.patches.launcher, "main.lua": b565.patches.entry,
                 "core/ui_runtime.lua": b565.patches.runtime}.get(name)
        if patch:
            raw = patch(raw)
        need(raw in prior_image and review == dict(bytes=len(raw), sha256=sha(raw)), "566 SYSTEM drift: " + name)
        if shift and name in ("main.lua", "core/ui_runtime.lua"):
            raw = ui.entry(raw) if name == "main.lua" else ui.runtime(raw)
        row = dict(bytes=len(raw), sha256=sha(raw))
        rows[name], materialized[name] = row, raw
        out = source / name
        out.parent.mkdir(exist_ok=True, parents=True)
        out.write_bytes(raw)
    need({name for name in rows if rows[name] != original[name]} ==
         ({"main.lua", "core/ui_runtime.lua"} if shift else set()), "unexpected SYSTEM delta")
    return rows, materialized


def inspect_elf(elf, blob):
    from elftools.elf.elffile import ELFFile
    with elf.open("rb") as stream:
        ef = ELFFile(stream)
        syms = {s.name: s for s in ef.get_section_by_name(".symtab").iter_symbols()
                if s["st_shndx"] != "SHN_UNDEF"}
        network = sorted(name for name in syms if NO_NETWORK.fullmatch(name))
        need(not network, "unexpected Wi-Fi start or HTTP registration in 568 image: " + str(network))
        sym = syms["loom_config_preview_568"]
        section = ef.get_section(sym["st_shndx"])
        start = sym["st_value"] - section["sh_addr"]
        need(section.name == ".flash.rodata" and section["sh_flags"] & 6 == 2
             and start >= 0 and sym["st_info"]["type"] == "STT_OBJECT" and sym["st_size"] == len(blob)
             and section.data()[start:start + len(blob)] == blob, "preview is not a data object in flash rodata")
        return set(syms), section.name, sym["st_value"]


def verify_flash_mapping(raw, addr, blob):
    from esptool.bin_image import LoadFirmwareImage
    from esptool.targets.esp32s31 import ESP32S31ROM
    low, high = ESP32S31ROM.DROM_MAP_START, ESP32S31ROM.DROM_MAP_END
    # S31 flash.rodata may inherit a writable ELF flag from adjacent section inputs.
    # Verify the actual app image maps these bytes from SPI flash, not as RAM data.
    iv = LoadFirmwareImage("esp32s31", raw)
    mapped = [seg for seg in iv.segments if low <= seg.addr <= addr and
              addr + len(blob) <= seg.addr + len(seg.data) <= high]
    need(len(mapped) == 1, "preview was not mapped as flash-backed data")
    start = addr - mapped[0].addr
    need(mapped[0].data[start:start + len(blob)] == blob, "preview flash mapping mismatch")


def build(out):
    previous, prior_image, _, original = baseline()
    state, pack, static = b562.native_base()
    overlay, sdk, script = (state[k] for k in ("overlay", "SDK", "RECIPE"))
    need(Path(sys.executable) == sdk and not sys.flags.optimize, "pinned IDF Python required")
    pin(script, "b413157de169365e9e42626249fb78a494e22072cde9e94b2d4663563342373b")
    rec = overlay.load("recipe568", script)
    rec.checked(rec.PINS)
    recipe, slot, _ = rec.load_recipe()
    need(previous["vibe_baseline"] == slot and (recipe.MAIN, recipe.LIMIT) == (0x210000, 2031616),
         "sealed partition layout changed")
    recipe.toolchain_checks()
    base, stock, native_556 = overlay.patches()
    prior_556 = json.loads(pin(b562.PRIOR / "RESULT.json", b562.RESULT_SHA))
    need({k: sha(v) for k, v in native_556.items()} == prior_556["generated_sha256"], "556 native baseline changed")
    native_565 = b565.patches.native(b562.changes.native(native_556))
    native_566 = b566.fix.native(native_565)
    need(sorted(k for k in native_566 if native_566[k] != native_565.get(k)) == previous["modified_native"],
         "566 native storage scope changed")
    public = resources.read_static()
    blob = resources.encode(public)
    files = dict(native_566)
    files[NATIVE_MAIN] += b'\n/* Linked flash data only; not exposed to the firmware runtime. */\n#include "loom_config_preview_568.inc"\n'
    files[FIRMWARE_HEADER] = resources.c_header(blob)
    with TemporaryDirectory(prefix="loom-568-preview-") as tmp:
        work = Path(tmp).resolve()
        source = work / "assets"
        rows, system = collect_system(source, static, prior_image, original, shift=True)
        pack.PINS = tuple((name, row["bytes"], row["sha256"]) for name, row in rows.items())
        b565.link_app(base, stock, files, work, source, overlay, pack)
        elf = work / "s31" / (recipe.NAME + ".elf")
        symbols, resource_section, resource_addr = inspect_elf(elf, blob)
        boot_calls = b566.boot_review(base, elf, symbols)
        need(boot_calls == previous["pairing_boot_calls"], "566 pairing boot changed")
        image = work / BINARY
        tool = [str(sdk), "-I", "-B", "-m", "esptool", "--chip", "esp32s31"]
        subprocess.run([*tool, "elf2image", *recipe.FLAGS, "-o", image, elf], timeout=20, check=True, cwd=work)
        info = subprocess.check_output([*tool, "image-info", image], timeout=10, cwd=work)
        raw = image.read_bytes()
        app = rec.image_info(recipe, image, elf, sha(elf.read_bytes()))
        need(app["partition"] == "main_app" and app["offset"] == recipe.MAIN
             and len(raw) < recipe.LIMIT and b"(valid)" in info and resources.decode_image(raw) == public,
             "invalid 568 image or preview readback failed")
        verify_flash_mapping(raw, resource_addr, blob)
        for name, val in system.items():
            need(val in raw and bytes.fromhex(rows[name]["sha256"]) in raw, "missing SYSTEM payload: " + name)
        need(b"/nand/loom-os/state/loom-usb-install-v1" in raw and b"install_key1\0" not in raw and
             b"loom-pkgs" in raw, "566 owner policy changed")
        manifest = pack.manifest_bytes(pack.describe(rows))
        pin(ARCH / b566.BINARY, sealed.IMAGE_SHA)
        result = dict(candidate="568", based_on="566", sealed_566_sha256=sealed.IMAGE_SHA,
                      app=app, vibe_baseline=slot, intended_partition="main_app", other_partition_artifacts=False,
                      partition_free_bytes=recipe.LIMIT - len(raw), delta_bytes=len(raw) - len(prior_image),
                      system_files=len(rows), modified_lua=["core/ui_runtime.lua", "main.lua"],
                      modified_native=[NATIVE_MAIN, FIRMWARE_HEADER], pairing_boot_calls=boot_calls,
                      pairing_boot_persistent_io=0, wifi_or_http_start_symbols=[], static_route_enabled=False,
                      static_route_blocker="566 compiled owner has no Wi-Fi/HTTP serving runtime; old Claw console not included",
                      preview={**resources.metadata(public), "flash_section": resource_section, "flash_vaddr": hex(resource_addr),
                               "bundle_bytes": len(blob), "bundle_sha256": sha(blob), "bytes_verified_from_image": True},
                      home_title=dict(old_offset=ui.PREVIOUS_PX, new_offset=ui.TITLE_PX, owner_only=True),
                      device_requests=0, installed=False, deployment_ready=False)
        report = (json.dumps(result, sort_keys=True, indent=2) + "\n").encode()
        out.mkdir(mode=0o700)
        for name, data in ((BINARY, raw), ("image-info.txt", info), ("SYSTEM-ASSETS.json", manifest), ("RESULT.json", report)):
            with (out / name).open("xb") as stream:
                stream.write(data)
        resources.extract(out / BINARY, out / "offline-preview")
        print(report.decode(), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("new_output", type=Path)
    args = p.parse_args()
    if args.new_output.exists() or args.new_output.is_symlink():
        p.error("new output directory required")
    build(args.new_output.absolute())
