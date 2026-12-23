"""Build 569 in the existing sealed S31 link chain, without accessing a device."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import stability_patch as change
import trace

p = trace.sealed
b566, b565, b562 = p.b566, p.b565, p.b562
need, pin, sha = p.need, p.pin, p.sha
BINARY = "loom-idea-569-main-app.bin"
LINK_RECIPE = trace.CAND.with_name("launcher_autostart_504") / "verify.py"


def link_with_widgets(base, stock, files, work, source, overlay, pack):
    parent_pin = b565.pin
    path = stock.LUA_MOD + change.WIDGET

    def add_object(filename, digest):
        pinned = parent_pin(filename, digest)
        if filename == LINK_RECIPE:
            return change.patch(pinned, '        "main/main.c": "main",',
                '        "main/main.c": "main",\n'
                f'        "{path}": "lua_module_lvgl",')
        return pinned

    b565.pin = add_object
    try:
        b565.link_app(base, stock, files, work, source, overlay, pack)
    finally:
        b565.pin = parent_pin


def build(out):
    state, pack, _ = b562.native_base()
    overlay, sdk, script = (state[k] for k in ("overlay", "SDK", "RECIPE"))
    need(Path(sys.executable) == sdk and not sys.flags.optimize, "pinned IDF Python required")
    pin(script, "b413157de169365e9e42626249fb78a494e22072cde9e94b2d4663563342373b")
    rec = overlay.load("recipe569", script)
    rec.checked(rec.PINS)
    recipe, slot, _ = rec.load_recipe()
    recipe.toolchain_checks()
    base, stock, native_556 = overlay.patches()
    prior_556 = json.loads(pin(b562.PRIOR / "RESULT.json", b562.RESULT_SHA))
    need({k: sha(v) for k, v in native_556.items()} == prior_556["generated_sha256"], "556 native baseline changed")
    native_565 = b565.patches.native(b562.changes.native(native_556))
    native_566 = b566.fix.native(native_565)
    widget_path = stock.LUA_MOD + change.WIDGET
    header_path = stock.LUA_MOD + change.STABLE
    with TemporaryDirectory(prefix="loom-569-stable-") as tmp:
        work = Path(tmp).resolve()
        source = work / "assets"
        previous, prior_image, rows, system = trace.baseline_568(source)
        need(previous["vibe_baseline"] == slot and (recipe.MAIN, recipe.LIMIT) == (0x210000, 2031616),
             "sealed partition layout changed")
        need(previous["home_title"] == {"new_offset": 24, "old_offset": 8, "owner_only": True},
             "568 title clearance changed")
        need(previous["static_route_enabled"] is False, "568 static scope changed")
        changed_kit = change.ui_kit(system["api/ui.lua"])
        system["api/ui.lua"] = changed_kit
        rows["api/ui.lua"] = dict(bytes=len(changed_kit), sha256=sha(changed_kit))
        (source / "api/ui.lua").write_bytes(changed_kit)
        public = p.resources.decode_image(prior_image)
        blob = p.resources.encode(public)
        need(sha(blob) == previous["preview"]["bundle_sha256"], "568 preview data changed")
        files = dict(native_566)
        files[p.NATIVE_MAIN] += b'\n/* Linked flash data only; not exposed to the firmware runtime. */\n#include "loom_config_preview_568.inc"\n'
        files[p.FIRMWARE_HEADER] = p.resources.c_header(blob)
        files[widget_path] = change.widget(pin(base / widget_path, change.NATIVE_PIN))
        files[header_path] = (trace.CAND / change.STABLE).read_bytes()
        pack.PINS = tuple((name, row["bytes"], row["sha256"]) for name, row in rows.items())
        link_with_widgets(base, stock, files, work, source, overlay, pack)
        elf = work / "s31" / (recipe.NAME + ".elf")
        symbols, section, addr = p.inspect_elf(elf, blob)
        need(any(s == "loom_stationary_press_569" or s.startswith("loom_stationary_press_569.") for s in symbols),
             "new optional LVGL press style not linked")
        boot_calls = b566.boot_review(base, elf, symbols)
        need(boot_calls == previous["pairing_boot_calls"], "568 pairing boot changed")
        target = work / BINARY
        tool = [str(sdk), "-I", "-B", "-m", "esptool", "--chip", "esp32s31"]
        subprocess.run([*tool, "elf2image", *recipe.FLAGS, "-o", target, elf], timeout=20, check=True, cwd=work)
        info = subprocess.check_output([*tool, "image-info", target], timeout=10, cwd=work)
        raw = target.read_bytes()
        app = rec.image_info(recipe, target, elf, sha(elf.read_bytes()))
        need(app["partition"] == "main_app" and app["offset"] == recipe.MAIN
             and len(raw) < recipe.LIMIT and b"(valid)" in info and p.resources.decode_image(raw) == public,
             "invalid 569 image or preview readback failed")
        p.verify_flash_mapping(raw, addr, blob)
        for name, val in system.items():
            need(val in raw and bytes.fromhex(rows[name]["sha256"]) in raw, "missing SYSTEM payload: " + name)
        need(b"/nand/loom-os/state/loom-usb-install-v1" in raw and b"install_key1\0" not in raw and
             b"loom-pkgs" in raw, "568 owner policy changed")
        pin(trace.ARCH / trace.BINARY, trace.IMAGE_PIN)
        manifest = pack.manifest_bytes(pack.describe(rows))
        result = dict(candidate="569", based_on="568", sealed_568_sha256=trace.IMAGE_PIN,
                      app=app, vibe_baseline=slot, intended_partition="main_app", other_partition_artifacts=False,
                      partition_free_bytes=recipe.LIMIT - len(raw), delta_bytes=len(raw) - len(prior_image),
                      system_files=len(rows), modified_lua=["api/ui.lua"], modified_native=[widget_path, header_path],
                      pairing_boot_calls=boot_calls, pairing_boot_persistent_io=0, wifi_or_http_start_symbols=[],
                      static_route_enabled=False, home_title=previous["home_title"],
                      preview={**p.resources.metadata(public), "flash_section": section, "flash_vaddr": hex(addr),
                               "bundle_bytes": len(blob), "bundle_sha256": sha(blob), "identical_to_568": True},
                      stable_press_opt_in="shared Loom kit only; LVGL pressed recolor + focus and scrolling retained",
                      page_motion="opt-in opacity fade; coordinates are final on first frame",
                      device_requests=0, installed=False, deployment_ready=False)
        report = (json.dumps(result, sort_keys=True, indent=2) + "\n").encode()
        out.mkdir(mode=0o700)
        for name, data in ((BINARY, raw), ("image-info.txt", info), ("SYSTEM-ASSETS.json", manifest), ("RESULT.json", report)):
            with (out / name).open("xb") as stream:
                stream.write(data)
        p.resources.extract(out / BINARY, out / "offline-preview")
        print(report.decode(), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("new_output", type=Path)
    a = parser.parse_args()
    if a.new_output.exists() or a.new_output.is_symlink():
        parser.error("new output directory required")
    build(a.new_output.absolute())
