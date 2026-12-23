"""Offline Loom Voice main_app candidate; does not deploy or contact devices."""
from contextlib import contextmanager
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import argparse
import json
from pathlib import Path
import shlex
import subprocess
import sys
from tempfile import TemporaryDirectory

CAND = Path(__file__).resolve().parent
PROJECT = CAND.parents[1]
ROOT = PROJECT.parents[1]
ARCHIVE = ROOT / "copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录"
SEALED = ARCHIVE / "2026-12-14-ep04-idea-526-launcher-psram/package"
RECIPE = ARCHIVE / "2026-12-06-ep04-idea-504-app-package-r2/record.py"
SDK = ROOT / "firmware/.build-cache/idf-tools/python_env/idf6.2_py3.12_env/bin/python"
sys.path[:0] = [str(PROJECT / "tools"), str(ROOT / "tools")]
import pack_runtime

PINS = {
    "api/ui.lua": (12292, "dc711c16525d3c3ca99ee6d9111608c72e93ec2d7503b4041a978a9eea8a9aed"),
    "main.lua": (10396, "359e1709281f5b45eaf6188684cbd60cb2eb1ba348e3759cf9d62ca0608d7278"),
    "ui/launcher.lua": (9143, "d4c791beb9ab817b5256f75a86b109006b5477048320e95e3a88a0210d5b17eb"),
}


def load(name, path):
    spec = spec_from_file_location(name, path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@contextmanager
def runtime_pins():
    previous = pack_runtime.PINS
    pack_runtime.PINS = tuple((name, *PINS.get(name, (size, digest))) for name, size, digest in previous)
    try:
        yield pack_runtime.collect()
    finally:
        pack_runtime.PINS = previous


def need(condition, reason):
    if not condition:
        raise ValueError(reason)


def pin(path, expected):
    data = path.read_bytes()
    need(not path.is_symlink() and sha256(data).hexdigest() == expected, f"Changed sealed input: {path}")
    return data


def patches(prior):
    owner = load("voice_526", CAND.with_name("resident_runtime_526") / "overlay.py")
    base, stock, files = owner.patches()
    need({name: sha256(data).hexdigest() for name, data in files.items()} == prior["generated_sha256"],
         "526 native baseline changed")
    entry = "main/loom_launcher_entry_499.inc"
    start = b"static int lua_launcher_execute("
    owner_set = b'    lua_setfield(vm, -2, "idea_owner");\n'
    need(files[entry].count(start) == files[entry].count(owner_set) == 1, "Unexpected Voice bind point")
    files[entry] = files[entry].replace(start, b'#include "loom_voice.inc"\n' + start)
    files[entry] = files[entry].replace(owner_set, owner_set + b"    loom_voice_bind(vm);\n")
    for name in ("loom_voice.inc", "voice_wire.h"):
        files["main/" + name] = (CAND / name).read_bytes()
    return base, stock, files


def link(work, base, stock, files, binding):
    stage = work / "stage"
    pack_runtime.copy_to(stage, ROOT, binding)
    generated = work / "generated"
    pack_runtime.generate_embedded(stage, generated)
    component = "components/loom_system_assets/"
    files = files.copy()
    for name in ("loom_system_assets.c", "loom_system_sha256.h", "include/loom_system_assets.h"):
        files[component + Path(name).name] = (PROJECT / "profiles/display" / component / name).read_bytes()
    name = "loom_system_assets_generated.h"
    files[component + name] = (generated / name).read_bytes()
    previous = CAND.with_name("launcher_autostart_504")
    helper_source = pin(previous / "verify.py", "6019d5f665a36ff5c700f9cc081e86ee837d7d5c6f572712028d276c0fdf888d").decode()
    seam = '        "main/main.c": "main",'
    need(helper_source.count(seam) == 1, "Missing asset plan anchor")
    helper_source = helper_source.replace(seam, seam +
        '\n        "components/loom_system_assets/loom_system_assets.c": "loom_system_assets",')
    # Import public include paths from the pinned compilation database. Never
    # modify the cached Ninja graph or archives.
    seam = '        if font:\n'
    need(helper_source.count(seam) == 1, "Missing compile anchor")
    helper_source = helper_source.replace(seam, '''        if name == stock.PLATFORM:
            flags.extend(VOICE_INCLUDES)
        if font:
''')
    db_name = "build/compile_commands.json"
    entries = json.loads(stock.pinned(base / db_name, stock.SOURCES[db_name]))
    suffixes = ("/esp_http_client.c", "/audio.c", "/wifi_default.c", "/esp_netif_sntp.c",
                "/esp_crt_bundle.c", "/nvs_api.cpp")
    includes = set()
    for suffix in suffixes:
        rows = [row for row in entries if row["file"].endswith(suffix)]
        need(len(rows) == 1, f"Missing Voice build dependency {suffix}")
        includes.update(arg for arg in shlex.split(rows[0]["command"]) if arg.startswith("-I"))
    helper = work / "link_helper.py"
    helper.write_text(helper_source)
    sys.modules["overlay"] = load("voice_launcher504", previous / "overlay.py")
    try:
        linker = load("voice_link528", helper)
    finally:
        del sys.modules["overlay"]
    need(linker.BASE == base, "Cached base mismatch")
    linker.VOICE_INCLUDES = sorted(includes)
    linker.link(work, stock, files)
    return work / "s31" / linker.ELF


def build(output):
    need(not sys.flags.optimize and Path(sys.executable) == SDK, "SDK Python with assertions required")
    prior = json.loads(pin(SEALED / "RESULT.json", "0f698bb65bba06624bf3cfd2c7eb5e2ae147f3eda5cb385ffe02337aa7bfe6b0"))
    pin(SEALED / "loom-idea-526-main-app.bin", prior["app"]["sha256"])
    pin(RECIPE, "b413157de169365e9e42626249fb78a494e22072cde9e94b2d4663563342373b")
    module = load("voice_recipe528", RECIPE)
    module.checked(module.PINS)
    recipe, layout, _ = module.load_recipe()
    need(layout == prior["vibe_baseline"] and (recipe.MAIN, recipe.LIMIT) == (0x210000, 2031616),
         "Vibe layout changed")
    recipe.toolchain_checks()
    old = pack_runtime.describe(pack_runtime.fingerprints())
    need(old["pin_sha256"] == prior["runtime_pin"], "526 SYSTEM baseline changed")
    with runtime_pins() as binding, TemporaryDirectory(prefix="loom-voice-528-") as folder:
        work = Path(folder).resolve()
        base, stock, files = patches(prior)
        elf = link(work, base, stock, files, binding)
        image = work / "loom-idea-528-main-app.bin"
        tool = [str(SDK), "-I", "-B", "-m", "esptool", "--chip", "esp32s31"]
        subprocess.run([*tool, "elf2image", *recipe.FLAGS, "-o", image, elf], check=True, timeout=20)
        raw = image.read_bytes()
        print(f"main_app: {len(raw)} / {recipe.LIMIT} bytes", flush=True)
        if len(raw) > recipe.LIMIT:
            # Preserve the build evidence, never retain an installable-looking .bin.
            output.mkdir(mode=0o700)
            result = dict(passed=False, reason="main_app_capacity", image_bytes=len(raw),
                          capacity_bytes=recipe.LIMIT, excess_bytes=len(raw) - recipe.LIMIT,
                          linked_image_sha256=sha256(raw).hexdigest(), previous_526=prior["app"],
                          runtime_pin=binding["pin_sha256"],
                          generated_sha256={name: sha256(data).hexdigest() for name, data in files.items()},
                          device_requests=0, cloud_requests=0, installed=False, deployment_ready=False)
            (output / "RESULT.json").write_text(json.dumps(result, indent=2) + "\n")
            raise SystemExit("Partition capacity check failed. No installable image exported.")
        info = subprocess.check_output([*tool, "image-info", image], timeout=15)
        app = module.image_info(recipe, image, elf, sha256(elf.read_bytes()).hexdigest())
        from elftools.elf.elffile import ELFFile
        with elf.open("rb") as stream:
            symbols = {s.name for s in ELFFile(stream).get_section_by_name(".symtab").iter_symbols()
                       if s["st_shndx"] != "SHN_UNDEF"}
        need({"loom_voice_worker", "esp_codec_dev_read", "esp_http_client_open",
              "esp_wifi_connect", "loom_launcher_psram", "rpc"} <= symbols, "Voice or 526 symbols missing")
        for name, meta in binding["files"].items():
            need(pin(ROOT / name, meta["sha256"]) in raw and bytes.fromhex(meta["sha256"]) in raw,
                 "Missing SYSTEM asset: " + name)
        need(b"(valid)" in info and app["sdk_image_sha256"].encode() in info
             and files == patches(prior)[2], "Image or sources changed during build")
        output.mkdir(mode=0o700)
        for name, data in ((image.name, raw), ("image-info.txt", info)):
            with (output / name).open("xb") as dest:
                dest.write(data)
        result = dict(passed=True, app=app, previous_526=prior["app"], vibe_baseline=layout,
                      runtime_pin=binding["pin_sha256"],
                      generated_sha256={name: sha256(data).hexdigest() for name, data in files.items()},
                      device_requests=0, cloud_requests=0, installed=False, deployment_ready=False)
        (output / "RESULT.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        parser.error("new output directory required")
    build(args.output.absolute())
