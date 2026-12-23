"""Retain 526 resident owner, PSRAM, trace and package inbox with the 555 SYSTEM manifest."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

CAND = Path(__file__).resolve().parent
sys.path.insert(0, str(CAND.with_name("resident_runtime_526")))
import overlay

base_build = overlay.load("build_524_recipe", overlay.PREVIOUS / "build.py")
# build_524_recipe resolves the already loaded `overlay` as 526. The old
# build entry point is not called; the shared linker generates from 526.
link = base_build.link
need, pin, pack = base_build.need, base_build.pin, base_build.pack
ROOT, SDK, RECIPE = base_build.ROOT, base_build.SDK, base_build.RECIPE
SEALED = base_build.ARCHIVE / "2026-12-14-ep04-idea-524-boot-diagnostic-r2"
IMAGE = "loom-idea-556-main-app.bin"


def digest_map(files):
    return {name: sha256(raw).hexdigest() for name, raw in files.items()}


def build(output):
    need(Path(sys.executable) == SDK and not sys.flags.optimize, "SDK Python with assertions required")
    prior = json.loads(pin(SEALED / "RESULT.json", "e605a54749d6f13c0e583c787f1068e71ffe4358e97a98cc027f1c2d1bfc445a"))
    pin(SEALED / "package/loom-idea-524-main-app.bin", prior["app"]["sha256"])
    pin(RECIPE, "b413157de169365e9e42626249fb78a494e22072cde9e94b2d4663563342373b")
    recipe_mod = overlay.load("recipe526", RECIPE)
    recipe_mod.checked(recipe_mod.PINS)
    recipe, layout, _ = recipe_mod.load_recipe()
    need(layout == prior["vibe_baseline"] and (recipe.MAIN, recipe.LIMIT) == (0x210000, 2031616), "layout changed")
    cfg = (recipe_mod.BUILD / "config/sdkconfig.h").read_text()
    for option in ("CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE 1", "CONFIG_ESP_IRIS_MAX_RPC_HANDLERS 8",
                   "CONFIG_SPIRAM_BOOT_INIT 1", "CONFIG_SPIRAM_USE_CAPS_ALLOC 1"):
        need(f"#define {option}\n" in cfg, f"missing required SDK option: {option}")
    for option in ("CONFIG_ESP_MOSAICO_APP_AUTO_ACCEPT", "CONFIG_SPIRAM_USE_MALLOC",
                   "CONFIG_HEAP_ABORT_WHEN_ALLOCATION_FAIL"):
        need(f"#define {option} " not in cfg, f"unexpected SDK option: {option}")
    source = SEALED.with_name("2026-12-18-ep04-idea-555-runtime-candidate")
    manifest = pin(source / "SYSTEM-ASSETS.json", "49a4d35206893017128382c5a0096c47afaf7c63f9522a18f41b126f8ee8df0b")
    assets = json.loads(manifest)
    owner = SEALED.with_name("2026-12-14-ep04-idea-526-launcher-psram") / "package"
    prior = json.loads(pin(owner / "RESULT.json", "0f698bb65bba06624bf3cfd2c7eb5e2ae147f3eda5cb385ffe02337aa7bfe6b0"))
    pin(owner / "loom-idea-526-main-app.bin", prior["app"]["sha256"])
    need(layout == prior["vibe_baseline"], "526 layout mismatch")
    # Scope this resource selection to the standalone build process.
    link.pack_runtime.PINS = tuple((k, v["bytes"], v["sha256"]) for k, v in assets["files"].items())
    binding = link.pack_runtime.collect()
    need(binding["files"] == assets["files"] and binding["source_bytes"] == assets["source_bytes"], "SYSTEM drift")
    files = overlay.patches()[2]
    old = prior["generated_sha256"]
    generated = digest_map(files)
    need(generated.keys() == old.keys() and {k for k in old if old[k] != generated[k]} ==
         {"main/loom_trace_modules.inc"}, "526 owner drift")
    recipe.toolchain_checks()
    with TemporaryDirectory(prefix="loom-556-app-") as folder:
        work = Path(folder).resolve()
        package = pack(ROOT / "examples/org.loom-os.hello", work / "packages")
        hello = pin(package, prior["hello"]["sha256"])
        link.link(work)
        elf = work / "s31" / (recipe.NAME + ".elf")
        image = work / IMAGE
        tool = [str(SDK), "-I", "-B", "-m", "esptool", "--chip", "esp32s31"]
        subprocess.run([*tool, "elf2image", *recipe.FLAGS, "-o", image, elf], cwd=work, check=True, timeout=15)
        info = subprocess.check_output([*tool, "image-info", image], cwd=work, timeout=10)
        raw = image.read_bytes()
        app = recipe_mod.image_info(recipe, image, elf, sha256(elf.read_bytes()).hexdigest())
        from elftools.elf.elffile import ELFFile
        with elf.open("rb") as stream:
            symbols = {s.name for s in ELFFile(stream).get_section_by_name(".symtab").iter_symbols()
                       if s["st_shndx"] != "SHN_UNDEF"}
        need({"loom_launcher_psram", "lua_setallocf", "heap_caps_get_info", "loom_trace_record", "rpc"} <= symbols,
             "heap allocator or diagnostics absent")
        need(hello not in raw and len(raw) < recipe.LIMIT and b"loom-pkgs" in raw
             and b"Runtime did not provide a resident loop" in raw, "package boundary or Runtime changed")
        need(b"(valid)" in info and app["embedded_elf_sha256"].encode() in info
             and app["sdk_image_sha256"].encode() in info and files == overlay.patches()[2],
             "image-info or source mismatch")
        for name, meta in binding["files"].items():
            need(pin(ROOT / name, meta["sha256"]) in raw and bytes.fromhex(meta["sha256"]) in raw,
                 "missing SYSTEM asset: " + name)
        output.mkdir(mode=0o700)
        for name, body in ((IMAGE, raw), ("SYSTEM-ASSETS.json", manifest), (package.name, hello), ("image-info.txt", info)):
            with (output / name).open("xb") as dest:
                dest.write(body)
            pin(output / name, sha256(body).hexdigest())
        report = dict(passed=True, app=app, previous_526=prior["app"], vibe_baseline=layout,
                      generated_sha256=digest_map(files), runtime_pin=assets["pin_sha256"],
                      manifest_sha256=sha256(manifest).hexdigest(), verified_in_bin=len(binding["files"]),
                      file=IMAGE, transport="iris_recovery_ota", writes=["main_app"], system_ui="embedded",
                      modules=overlay.modules(), trace_rpc_method=5, trace_selector=4, trace_wire_bytes=56,
                      legacy_trace_selector=3, hello=prior["hello"], device_requests=0,
                      installed=False, deployment_ready=False)
        (output / "RESULT.json").write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps(app, indent=2), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        parser.error("new output directory required")
    build(args.output.absolute())
