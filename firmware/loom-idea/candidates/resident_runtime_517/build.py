"""Offline 517 candidate: one main_app image and a separate Loom App package."""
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
PREV = ARCHIVE / "2026-12-12-ep04-idea-512-stable-pages"
HOST = ARCHIVE / "2026-12-14-ep04-idea-517-resident-runtime"
RECIPE = ARCHIVE / "2026-12-06-ep04-idea-504-app-package-r2/record.py"
SDK = ROOT / "firmware/.build-cache/idf-tools/python_env/idf6.2_py3.12_env/bin/python"
HELLO = "org.loom-os.hello"
IMAGE = "loom-idea-517-main-app.bin"

sys.path[:0] = [str(CAND), str(ROOT / "tools")]
import link
import overlay
from pack_loom_app import pack


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def pinned(path, expected):
    raw = path.read_bytes()
    require(not path.is_symlink() and sha256(raw).hexdigest() == expected, "input changed: " + path.name)
    return raw


def check():
    require(Path(sys.executable) == SDK and not sys.flags.optimize, "use SDK Python without -O")
    prior = json.loads(pinned(PREV / "RESULT.json",
        "81e1ffc39b812faeae327ba39c34e4b10fc7de42a3fa6d50119ee4b058646571"))
    host = json.loads(pinned(HOST / "RESULT.json",
        "06f2134392584de69a4a757b33cc0fd52e30a9295b6d317444d9db0a8f3504f8"))
    for name, digest in host["source_sha256"].items():
        pinned(CAND / name, digest)
    pinned(PREV / "loom-idea-512-main-app.bin", prior["app"]["sha256"])
    pinned(RECIPE, "b413157de169365e9e42626249fb78a494e22072cde9e94b2d4663563342373b")
    workflow = overlay.load("image_checks_504", RECIPE)
    workflow.checked(workflow.PINS)
    recipe, layout, _ = workflow.load_recipe()
    require(prior["passed"] and layout == prior["vibe_baseline"] and
            (recipe.MAIN, recipe.LIMIT) == (0x210000, 2031616), "wrong retained layout")
    config = (workflow.BUILD / "config/sdkconfig.h").read_text()
    require("#define CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE 1\n" in config and
            "#define CONFIG_ESP_MOSAICO_APP_AUTO_ACCEPT " not in config, "rollback configuration drift")
    binding = link.pack_runtime.collect()
    require(host["host_lifecycle"] and host["s31_link"] and host["runtime_pin"] == binding["pin_sha256"],
            "Runtime differs from the 517 host receipt")
    _, _, files = overlay.patches()
    generated = {name: sha256(data).hexdigest() for name, data in files.items()}
    previous = prior["generated_sha256"]
    require(generated.keys() == previous.keys() and
            {k for k in generated if generated[k] != previous[k]} ==
            {overlay.ENTRY, overlay.RUNNER, overlay.CONTROL}, "unexpected change from 512")
    return workflow, recipe, prior, host, binding, generated


def build(output):
    workflow, recipe, prior, host, binding, generated = check()
    recipe.toolchain_checks()
    with TemporaryDirectory(prefix="loom-517-app-") as folder:
        work = Path(folder).resolve()
        package = pack(ROOT / "examples" / HELLO, work / "packages")
        hello_hash = host["media_sha256"][package.name]
        hello = pinned(package, hello_hash)
        link.link(work)
        elf = work / "s31" / (recipe.NAME + ".elf")
        image = work / IMAGE
        tool = [str(SDK), "-I", "-B", "-m", "esptool", "--chip", "esp32s31"]
        subprocess.run([*tool, "elf2image", *recipe.FLAGS, "-o", image, elf],
                       cwd=work, timeout=15, check=True)
        app = workflow.image_info(recipe, image, elf, sha256(elf.read_bytes()).hexdigest())
        raw = pinned(image, app["sha256"])
        require(app["project"] == recipe.NAME and app["app_version"] == prior["app"]["app_version"]
                and app["sha256"] != prior["app"]["sha256"], "unexpected application identity")
        for name, meta in binding["files"].items():
            data = pinned(work / "stage" / name, meta["sha256"])
            require(data in raw and bytes.fromhex(meta["sha256"]) in raw, "missing SYSTEM asset: " + name)
        require(b"Runtime did not provide a resident loop" in raw and hello not in raw,
                "wrong resident entry or bundled test App")
        info = subprocess.check_output([*tool, "image-info", image], cwd=work, timeout=10)
        require(b"(valid)" in info and app["embedded_elf_sha256"].encode() in info and
                app["sdk_image_sha256"].encode() in info, "image-info mismatch")
        require(check()[4:] == (binding, generated), "source drift while linking")
        output.mkdir(mode=0o700)
        for name, body in ((IMAGE, raw), (package.name, hello), ("image-info.txt", info)):
            with (output / name).open("xb") as stream:
                stream.write(body)
            pinned(output / name, sha256(body).hexdigest())
        report = dict(passed=True, app=app, generated_sha256=generated,
                      vibe_baseline=prior["vibe_baseline"], historical_previous_app=prior["app"],
                      runtime_pin=binding["pin_sha256"], source_bytes=binding["source_bytes"],
                      verified_in_bin=len(binding["files"]), device_requests=0, installed=False,
                      deployment_ready=False, dual_recorded=False, live_rollback_verified=False,
                      loom_app=dict(name=package.name, bytes=len(hello), sha256=hello_hash,
                                    target="/nand/loom-os/packages/" + package.name,
                                    transfer_verified=False))
        with (output / "RESULT.json").open("x") as receipt:
            json.dump(report, receipt, indent=2)
        print(json.dumps(app, indent=2))
        print("PASS offline main_app + separate Hello; no device I/O")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        parser.error("use a new output directory")
    build(args.output.absolute())
