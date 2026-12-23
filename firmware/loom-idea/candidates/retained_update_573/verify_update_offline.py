"""Build the read-only 573 update receipt. No code path can contact the board."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import re
from struct import iter_unpack
from subprocess import check_output, run
from tempfile import TemporaryDirectory

from nand_assets_573 import NAND_path

CAND = Path(__file__).resolve().parent
DEPS = CAND.parents[1] / ".deps/display-build-496-stable-display"
LFS = DEPS / "vendor/loom_frozen_components/joltwallet__littlefs/src/littlefs"
INPUTS = {
    "lfs.c": "a36d6a095785ddea9571d541d68d3e4ef01d5b255a99d17d3f07fb6ea60ea132",
    "lfs_util.c": "f2fbde533670560434bd9f5a547174cc7c5a4670a02c47b4bd85180dced8b2ec",
    "lfs.h": "b1befd7288d08815accc8f9af744c55686c0b9e3ac0061c32ceee38a1b3eb96d",
    "lfs_util.h": "548d46aa524dc7449e16739286c1a422a52f9de727ff0be0c2ffc5593f5ca981",
}
TABLE = "63913be3b471a966fc73ff1b6806da2ea9f76873da364baee8a31a92dcb79bee"
ALIGNED = "4374c13acac9472e1a6a9c5ff2ab2bf9ed4a48c4791e68f788a757b90eb6ef27"
ROLLBACK = "7df136eddf14ee283c217559462ccf6da181d6bcd4999616ca7044d5e4df6499"
SYSTEM = "260037e2545da19ec112f27b8674fd9a271bc39ccb0594ebfafaa42e9af1894b"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def checked(path, expected, size=None):
    require(path.is_file() and not path.is_symlink(), "expected regular offline artifact")
    payload = path.read_bytes()
    require((size is None or len(payload) == size)
            and sha256(payload).hexdigest() == expected, "offline artifact does not match seal")
    return payload


def slots(table):
    apps = []
    for magic, typ, sub, offset, size, label, flags in iter_unpack("<HBBII16sI", table):
        if magic != 0x50AA:
            break
        if typ == 0:
            apps.append((label.rstrip(b"\x00").decode("ascii"), sub, offset, size, flags))
    require(apps == [("vibe_mode", 0x20, 0x20000, 0x1c0000, 0),
                     ("main_app", 0x10, 0x210000, 0x1f0000, 0)],
            "sealed layout no longer matches")
    return apps


def check(link, archive, readback, baseline, previous):
    require(all(x.is_dir() and not x.is_symlink() for x in (link,archive)), "local directories only")
    for name, seal in INPUTS.items():
        checked(LFS/name, seal)
    blob = checked(DEPS/"build/partition_table/partition-table.bin", TABLE, 3072)
    require(sha256(blob.ljust(4096,b"\xff")).hexdigest()==ALIGNED, "padded layout diverged")
    app_slots=slots(blob)
    checked(previous, ROLLBACK, 1871312)

    source=link/"external-system"
    stamp=json.loads((source/"BUNDLE.json").read_bytes())
    path=NAND_path(bytes.fromhex(SYSTEM))
    name=path.rsplit("/",1)[1]
    require(re.fullmatch(r"system-[a-z2-7]{52}\.bin",name) is not None
            and stamp == dict(intended_read_only_nand_path=path, bytes=341517, sha256=SYSTEM,
                file=name, asset_count=74, staged_on_device=False, overwrites_previous_bundle=False,
                scoped_to_exact_build=True),"invalid release resource stamp")
    pack=source/name
    checked(pack, SYSTEM, 341517)
    image=json.loads(readback.read_bytes())
    require(image.get("verify_app_image") is True and image.get("gate_before_SYSTEM_mount") is True
            and image.get("pairing_code_retained") is True and image.get("production_ready") is False
            and image.get("boot_starts_wifi_or_http") is False and image.get("real_model_write_route") is False
            and image.get("exact_bundle_metadata_in_flash") is True
            and image.get("system_sha256")==SYSTEM and image.get("verified_system_assets")==74
            and image["system_bytes_verified"]==341517
            and image["retained_vibe_layout"]["partition_table_sha256"]==ALIGNED
            and 0 < image["main_app_bytes"] < app_slots[1][3]
            and image["main_app_bytes"]+image["spare_bytes"]==app_slots[1][3],
            "offline image/route receipt does not match scoped build")

    same=json.loads(baseline.read_bytes())
    require(all(same.get(k) is True for k in ("device_verified","normal_566","same_boot_throughout",
                    "packages_verified","inventory_verified")) and same.get("observed_crashes")==0
            and same.get("update_commands")==0,"read-only board baseline is incomplete")

    with TemporaryDirectory(prefix="loom573-littlefs-fixture-") as tmp:
        fixture=Path(tmp)/"littlefs-fixture"
        run(["/usr/bin/clang","-std=c11","-O2","-DLFS_NO_ERROR","-DLFS_NO_WARN","-DLFS_NO_DEBUG",
             "-Wall","-Wextra","-Werror","-I",LFS,CAND/"test_littlefs_stage.c",LFS/"lfs.c",
             LFS/"lfs_util.c","-o",fixture],check=True,timeout=35)
        evidence=[json.loads(row) for row in check_output([fixture,pack,name],timeout=40,
                                                          text=True).splitlines()]
    require(len(evidence)==5 and evidence[-1]["fault_cases_total"]==sum(
            run["fault_cases"] for run in evidence[:-1]),"incomplete fault-injection receipt")
    receipt=dict(offline_only=True, device_baseline_read_only=True, system_path=path,
                 required_resource_sha256=SYSTEM, asset_on_board=False,
                 filesystem_fixture=evidence, physical_power_cut_tested=False,
                 historical_image_sha256=ROLLBACK, automatic_566_rollback=False,
                 app_slots=[row[0] for row in app_slots], documented_normal_write_scope=["main_app"],
                 available_firmware_path_writes_resource=False, app_inbox_used=False,
                 wifi_runtime_ready=False, live_model_save=False, approved_asset_channel=False,
                 device_update_commands=0, production_ready=False,
                 reason=["no approved resource staging/readback path in retained Vibe or running 566",
                         "main_app-only image depends on external asset",
                         "requested on-board model configuration not implemented"])
    with (archive/"OFFLINE-UPDATE-GATE.json").open("x",encoding="utf-8") as dst:
        json.dump(receipt,dst,ensure_ascii=False,indent=2)
        dst.write("\n")
    print(json.dumps(receipt,ensure_ascii=False,indent=2))


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    for arg in ("link","archive","image_readback","live_read_only_baseline","sealed_566"):
        p.add_argument(arg,type=Path)
    a=p.parse_args()
    check(a.link,a.archive,a.image_readback,a.live_read_only_baseline,a.sealed_566)
