"""Offline, disposable lower bound for adding STA to the sealed 569 S31 link."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

CAND = Path(__file__).resolve().parent
sys.path.insert(0, str(CAND.with_name("button_stability_569")))
import build_569 as old

p, t = old.p, old.trace
APP = old.BINARY
ARCH = t.ARCH.with_name("2026-12-18-ep04-idea-569-stable-buttons-candidate")
PIN = "caf118b0e3ea7f14a0e6a4b5c295e9a07fb8d4d5f68333af6b857eb95a306dd3"
# Reference the vendor entry points but never execute them; no HTTP code,
# form/UI, callbacks, or connection state manager is included in this estimate.
SYMBOLS = ("esp_netif_init", "esp_event_loop_create_default", "esp_netif_create_default_wifi_sta",
           "esp_wifi_init", "esp_wifi_set_storage", "esp_wifi_set_mode", "esp_wifi_set_config",
           "esp_wifi_start", "esp_wifi_connect", "esp_wifi_stop")


def measure(out):
    existing = p.pin(ARCH / APP, PIN)
    state, pack, _ = old.b562.native_base()
    overlay, sdk, script = (state[k] for k in ("overlay", "SDK", "RECIPE"))
    p.need(Path(sys.executable) == sdk and not sys.flags.optimize, "pinned IDF Python required")
    p.pin(script, "b413157de169365e9e42626249fb78a494e22072cde9e94b2d4663563342373b")
    rec = overlay.load("recipe570_sta_size_only", script)
    rec.checked(rec.PINS)
    recipe, _, _ = rec.load_recipe()
    recipe.toolchain_checks()
    base, stock, native_556 = overlay.patches()
    native_565 = old.b565.patches.native(old.b562.changes.native(native_556))
    files = old.b566.fix.native(native_565)
    widget = stock.LUA_MOD + old.change.WIDGET
    header = stock.LUA_MOD + old.change.STABLE
    files[widget] = old.change.widget(p.pin(base / widget, old.change.NATIVE_PIN))
    files[header] = (t.CAND / old.change.STABLE).read_bytes()
    with TemporaryDirectory(prefix="loom-570-sizing-") as tmp:
        work = Path(tmp).resolve()
        source = work / "assets"
        _, prior, rows, system = t.baseline_568(source)
        kit = old.change.ui_kit(system["api/ui.lua"])
        (source / "api/ui.lua").write_bytes(kit)
        rows["api/ui.lua"] = dict(bytes=len(kit), sha256=p.sha(kit))
        pack.PINS = tuple((name, row["bytes"], row["sha256"]) for name, row in rows.items())
        files[p.FIRMWARE_HEADER] = p.resources.c_header(p.resources.encode(p.resources.decode_image(prior)))
        declarations = "".join(f"extern void {name}(void);\n" for name in SYMBOLS)
        add = ('\n/* Link-size diagnostic only; never invokes any network function. */\n'
               '#include "loom_config_preview_568.inc"\n' + declarations +
               '__attribute__((used, retain, section(".rodata.loom_sta_sizing_only")))\n'
               'static void (*const loom_sta_sizing_only[])(void) = {' + ", ".join(SYMBOLS) + '};\n')
        files[p.NATIVE_MAIN] += add.encode()
        old.link_with_widgets(base, stock, files, work, source, overlay, pack)
        elf = work / "s31" / (recipe.NAME + ".elf")
        from elftools.elf.elffile import ELFFile
        with elf.open("rb") as stream:
            sym = {s.name for s in ELFFile(stream).get_section_by_name(".symtab").iter_symbols() if s["st_shndx"] != "SHN_UNDEF"}
        p.need(set(SYMBOLS) <= sym and "loom_sta_sizing_only" in sym, "sizing references optimized away")
        image = work / "disposable-size-probe.bin"
        tool = [str(sdk), "-I", "-B", "-m", "esptool", "--chip", "esp32s31"]
        subprocess.run([*tool, "elf2image", *recipe.FLAGS, "-o", image, elf], timeout=20, check=True, cwd=work)
        est = image.stat().st_size
        result = dict(baseline_bytes=len(existing), sta_lower_bound_image_bytes=est, main_app_capacity_bytes=recipe.LIMIT,
                      bridge_or_ui_included=False, http_included=False, devices_accessed=0, network_operations=0,
                      fits=est<=recipe.LIMIT, remaining_bytes=recipe.LIMIT-est, sta_linked_functions=SYMBOLS)
        raw = json.dumps(result, indent=2) + "\n"
        with out.open("x") as stream:
            stream.write(raw)
        print(raw, flush=True)


if __name__=="__main__":
    q=argparse.ArgumentParser(description=__doc__)
    q.add_argument("new_report", type=Path)
    a=q.parse_args()
    measure(a.new_report.absolute())
