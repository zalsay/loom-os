"""Offline 524 main_app build with boot-local Launcher trace."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

CAND = Path(__file__).resolve().parent
ROOT = CAND.parents[3]
ARCHIVE = ROOT / "copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录"
PKG = ARCHIVE / "2026-12-14-ep04-idea-519-app-package"
RECIPE = ARCHIVE / "2026-12-06-ep04-idea-504-app-package-r2/record.py"
SDK = ROOT / "firmware/.build-cache/idf-tools/python_env/idf6.2_py3.12_env/bin/python"
IMAGE = "loom-idea-524-main-app.bin"

sys.path[:0] = [str(CAND), str(ROOT / "tools")]
import overlay
link = overlay.load("resident_link_519", overlay.PARENT / "link.py")
if link.overlay is not overlay:
    raise ImportError("524 overlay was not selected")
from pack_loom_app import pack

def need(value, reason):
    if not value: raise ValueError(reason)

def pin(path, digest):
    raw = path.read_bytes()
    need(not path.is_symlink() and sha256(raw).hexdigest() == digest, "changed sealed input: " + str(path))
    return raw

def build(output):
    need(Path(sys.executable) == SDK and not sys.flags.optimize, "SDK Python with assertions required")
    prior = json.loads(pin(PKG / "RESULT.json", "614d5d240e09cdc600a16657912a223b93e01bad73b4b77bd2a00f5940799d3d"))
    need(prior["passed"] and prior["app"]["partition"] == "main_app", "519 package receipt invalid")
    pin(PKG / "loom-idea-519-main-app.bin", prior["app"]["sha256"])
    pin(RECIPE, "b413157de169365e9e42626249fb78a494e22072cde9e94b2d4663563342373b")
    recipe_mod = overlay.load("recipe524", RECIPE)
    recipe_mod.checked(recipe_mod.PINS)
    recipe, layout, _ = recipe_mod.load_recipe()
    need(layout == prior["vibe_baseline"] and (recipe.MAIN, recipe.LIMIT) == (0x210000, 2031616), "layout changed")
    cfg = (recipe_mod.BUILD/"config/sdkconfig.h").read_text()
    need("#define CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE 1\n" in cfg
         and "#define CONFIG_ESP_MOSAICO_APP_AUTO_ACCEPT " not in cfg
         and "#define CONFIG_ESP_IRIS_MAX_RPC_HANDLERS 8\n" in cfg, "profile changed")
    files = overlay.patches()[2]
    previous = overlay.parent.patches()[2]
    need(set(previous) <= set(files) and
         {k for k in previous if previous[k] != files[k]} == {overlay.RUNNER, overlay.MAIN, overlay.PLATFORM},
         "unexpected 519 delta")
    recipe.toolchain_checks()
    binding = link.pack_runtime.collect()
    with TemporaryDirectory(prefix="loom-524-app-") as folder:
        work = Path(folder).resolve()
        package = pack(ROOT / "examples/org.loom-os.hello", work / "packages")
        hello = pin(package, prior["package"]["sha256"])
        link.link(work)
        elf = work / "s31" / (recipe.NAME + ".elf")
        image = work / IMAGE
        tool = [str(SDK), "-I", "-B", "-m", "esptool", "--chip", "esp32s31"]
        subprocess.run([*tool, "elf2image", *recipe.FLAGS, "-o", image, elf], cwd=work, check=True, timeout=15)
        raw = image.read_bytes()
        info = subprocess.check_output([*tool, "image-info", image], cwd=work, timeout=10)
        app = recipe_mod.image_info(recipe, image, elf, sha256(elf.read_bytes()).hexdigest())
        from elftools.elf.elffile import ELFFile
        with elf.open("rb") as stream:
            symbols = {s.name for s in ELFFile(stream).get_section_by_name(".symtab").iter_symbols()
                       if s["st_shndx"] != "SHN_UNDEF"}
        need({"loom_trace_record", "rpc"} <= symbols and
             b'[string "/system/main.lua"]:' in raw and b"Runtime did not provide a resident loop" in raw
             and b"loom-pkgs" in raw and b"/nand/loom-os/packages" in raw, "trace or Runtime absent")
        need(hello not in raw and len(raw) < recipe.LIMIT, "package bundled into main_app")
        need(b"(valid)" in info and app["embedded_elf_sha256"].encode() in info
             and app["sdk_image_sha256"].encode() in info and files == overlay.patches()[2],
             "image-info or source mismatch")
        for name, meta in binding["files"].items():
            need(pin(ROOT/name, meta["sha256"]) in raw and bytes.fromhex(meta["sha256"]) in raw,
                 "missing SYSTEM asset: " + name)
        output.mkdir(mode=0o700)
        for name, body in ((IMAGE, raw), (package.name, hello), ("image-info.txt", info)):
            with (output / name).open("xb") as dest:
                dest.write(body)
            pin(output/name, sha256(body).hexdigest())
        report = dict(passed=True, app=app, previous_519=prior["app"],
                      modules=overlay.modules(), vibe_baseline=layout,
                      generated_sha256={n:sha256(v).hexdigest() for n,v in files.items()},
                      trace_rpc_method=5, trace_selector=3, trace_wire_bytes=36, trace_memory_only=True,
                      source_bytes=binding["source_bytes"], runtime_pin=binding["pin_sha256"],
                      device_requests=0, installed=False, deployment_ready=False,
                      hello=dict(name=package.name, bytes=len(hello), sha256=sha256(hello).hexdigest(),
                                 target="/nand/loom-os/packages/" + package.name, transfer_verified=False))
        (output / "RESULT.json").write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps(app, indent=2))

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink(): parser.error("new output directory required")
    build(args.output.absolute())
