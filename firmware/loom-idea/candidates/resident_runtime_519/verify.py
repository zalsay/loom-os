"""Exercise the real Iris worker and pass its output directly to the resident VM."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

CAND = Path(__file__).resolve().parent
ROOT = CAND.parents[3]
IRIS = ROOT / "firmware/loom-idea/.deps/esp-mosaico-utils-c5688aec14fa943ecd3813338cf9b7030dc03734/ESP-Iris/components/esp_iris"
sys.path.insert(0, str(CAND.with_name("resident_runtime_517")))
import verify as resident


def transfer(work, package):
    data = work / "data"
    data.mkdir()
    shim = work / "psa"
    shim.mkdir()
    (shim / "crypto.h").write_bytes((CAND / "host_sha256.h").read_bytes())
    host = IRIS / "tools/tests/runtime_host"
    binary = work / "transfer"
    subprocess.run(["/usr/bin/clang", "-std=c11", "-D_POSIX_C_SOURCE=200809L", "-D_DARWIN_C_SOURCE",
                    "-Wall", "-Wextra", "-Werror", "-Wno-unused-parameter",
                    f'-DLOOM_DATA_PATH="{data}"', "-I", work, "-I", CAND, "-I", host, "-I", IRIS / "include",
                    "-I", IRIS / "src", "-include", host / "sdkconfig.h", CAND / "test_volume.c",
                    IRIS / "src/esp_iris_codec.c", "-o", binary], check=True, timeout=30)
    subprocess.run([binary], input=package.read_bytes(), check=True, timeout=10)
    inbox = data / "loom-os/packages"
    assert list(inbox.iterdir()) == [inbox / package.name]
    assert (inbox / package.name).read_bytes() == package.read_bytes()
    return data


def run(work, out, ffmpeg):
    package = resident.preview.pack(ROOT / "examples/org.loom-os.hello", work / "sender")
    data = transfer(work, package)
    binding = resident.pack.collect()
    resident.pack.copy_to(work / "stage", ROOT, binding)
    resident.pack.generate_embedded(work / "stage", work / "generated")
    binary = resident.compile_host(work)
    resident.driver(work)
    env = {**os.environ, "LOOM_PREVIEW_DATA": str(data)}
    env.pop("LOOM_REMOTE_EXIT", None)
    resident.preview.host.run(binary, work / "test.lua", work, env=env)
    assert (data / "loom-os/packages" / package.name).read_bytes() == package.read_bytes()
    out.mkdir(mode=0o700)
    resident.preview.export(work, out, ffmpeg)
    (out / package.name).write_bytes(package.read_bytes())
    report = dict(host_iris_io=True, host_lifecycle=True, device_requests=0, dual_recorded=False,
                  runtime_pin=binding["pin_sha256"], host_hash="CommonCrypto SHA-256",
                  source_sha256={p.name: sha256(p.read_bytes()).hexdigest() for p in CAND.iterdir()
                                 if p.suffix in (".py", ".inc", ".c", ".h")},
                  media_sha256={p.name: sha256(p.read_bytes()).hexdigest() for p in out.iterdir()})
    (out / "RESULT.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--ffmpeg", type=Path)
    args = parser.parse_args()
    if sys.flags.optimize or args.output.exists() or args.output.is_symlink():
        parser.error("use a new output directory and enable assertions")
    with TemporaryDirectory(prefix="loom-518-", dir="/private/tmp") as temp:
        run(Path(temp), args.output.absolute(), args.ffmpeg)
