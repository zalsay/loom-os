"""Build the 519 diagnostic main_app image with the USB Iris packages volume."""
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
IMAGE = "loom-idea-519-main-app.bin"

sys.path[:0] = [str(CAND), str(ROOT / "tools")]
import link
import overlay
from pack_loom_app import pack

def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def pinned(path, expected):
    data = path.read_bytes()
    require(not path.is_symlink() and sha256(data).hexdigest() == expected, "input changed: " + str(path))
    return data


def check():
    require(Path(sys.executable) == SDK and not sys.flags.optimize, "use SDK Python without -O")
    prior = json.loads(pinned(PREV / "RESULT.json",
        "81e1ffc39b812faeae327ba39c34e4b10fc7de42a3fa6d50119ee4b058646571"))
    baseline = json.loads(pinned(ARCHIVE / "2026-12-14-ep04-idea-517-app-package/RESULT.json",
        "a405cce25399b67fa48b68806ac28fae95b735e2415f1304b919b489cb849f6f"))
    host = json.loads(pinned(HOST / "RESULT.json",
        "06f2134392584de69a4a757b33cc0fd52e30a9295b6d317444d9db0a8f3504f8"))
    inbox = json.loads(pinned(ARCHIVE / "2026-12-14-ep04-idea-518-inbox/RESULT.json",
        "206429d1f2e99d468fb275c5c76277c16a71c342fe50e347d91e644a3c9fe4a1"))
    host_parent = overlay.PARENT.with_name("resident_runtime_517")
    for name, digest in host["source_sha256"].items():
        pinned(host_parent / name, digest)
    for name, digest in inbox["source_sha256"].items():
        if name in ("host_sha256.h", "loom_packages.inc", "test_volume.c"):
            pinned(CAND / name, digest)
    pinned(PREV / "loom-idea-512-main-app.bin", prior["app"]["sha256"])
    pinned(RECIPE, "b413157de169365e9e42626249fb78a494e22072cde9e94b2d4663563342373b")
    workflow = overlay.load("image_checks_504", RECIPE)
    workflow.checked(workflow.PINS)
    recipe, layout, _ = workflow.load_recipe()
    require(prior["passed"] and layout == prior["vibe_baseline"] and
            (recipe.MAIN, recipe.LIMIT) == (0x210000, 2031616), "wrong retained layout")
    config = (workflow.BUILD / "config/sdkconfig.h").read_text()
    require("#define CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE 1" in config and
            "#define CONFIG_ESP_MOSAICO_APP_AUTO_ACCEPT " not in config, "rollback config drift")
    binding = link.pack_runtime.collect()
    require(inbox["host_iris_io"] and inbox["host_lifecycle"] and host["s31_link"] and
            inbox["runtime_pin"] == host["runtime_pin"] == binding["pin_sha256"] and
            inbox["media_sha256"][HELLO + ".json"] == host["media_sha256"][HELLO + ".json"],
            "host evidence drift")
    _, _, files = overlay.patches()
    generated = {n: sha256(v).hexdigest() for n, v in files.items()}
    previous = baseline["generated_sha256"]
    require(generated.keys() == previous.keys() and
            {k for k in generated if generated[k] != previous[k]} ==
            {overlay.MAIN, "main/loom_launcher_runner.inc"},
            "unexpected change from 517")
    return workflow, recipe, prior, host, binding, generated


def verify_bin(raw, hello, binding):
    require(b"Runtime did not provide a resident loop" in raw and b"loom-pkgs" in raw
            and b"/nand/loom-os/packages" in raw and hello not in raw, "wrong image contents")
    for name, meta in binding["files"].items():
        data = pinned(ROOT / name, meta["sha256"])
        require(data in raw and bytes.fromhex(meta["sha256"]) in raw, "missing SYSTEM asset: " + name)


def build(output):
    workflow, recipe, prior, host, binding, generated = check()
    recipe.toolchain_checks()
    with TemporaryDirectory(prefix="loom-519-app-") as folder:
        work = Path(folder).resolve()
        package = pack(ROOT / "examples" / HELLO, work / "packages")
        hello = pinned(package, host["media_sha256"][package.name])
        link.link(work)
        elf = work / "s31" / (recipe.NAME + ".elf")
        image = work / IMAGE
        tool = [str(SDK), "-I", "-B", "-m", "esptool", "--chip", "esp32s31"]
        subprocess.run([*tool, "elf2image", *recipe.FLAGS, "-o", image, elf], cwd=work, timeout=15, check=True)
        app = workflow.image_info(recipe, image, elf, sha256(elf.read_bytes()).hexdigest())
        raw = pinned(image, app["sha256"])
        require(app["project"] == recipe.NAME and app["app_version"] == prior["app"]["app_version"] and app["sha256"] != prior["app"]["sha256"], "unexpected application identity")
        verify_bin(raw, hello, binding)
        require(check()[4:] == (binding, generated), "source drift during link")
        info = subprocess.check_output([*tool, "image-info", image], cwd=work, timeout=10)
        require(b"(valid)" in info and app["embedded_elf_sha256"].encode() in info and
                app["sdk_image_sha256"].encode() in info, "image-info mismatch")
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
                      loom_app=dict(name=package.name, bytes=len(hello), sha256=sha256(hello).hexdigest(),
                                    target="/nand/loom-os/packages/" + package.name, transfer_verified=False))
        (output / "RESULT.json").write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps(app, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        parser.error("use a new output directory")
    build(args.output.absolute())
