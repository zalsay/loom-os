"""Correlate archived IDEA 508 startup receipts without contacting the board."""

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from loom_idea_startup_evidence import boot_id, hex_identity, load_json, positive_counter


ELF_508 = "a33c309bc97eb9ef1ca14cb9b9acc3336750f3b41d57316c647f2ecfaed815cd"
VIBE_041 = "6c526a66344c1e28ef95c76ff98df71dd6afae7c944209166c17ae6ac8910cb0"
BOARD = {
    "board_id": "esp-mosaico", "chip_target": "esp32s31", "product_contract": "esp-mosaico/v2",
    "layout_id": "mosaico-retained-test-2m-v2", "recovery_abi": 2,
}
CONFIRMED_APP = {
    "project": "loom_idea_display_compile", "version": "0.1.0", "mode": "normal",
    "running": "main_app", "next": "main_app", "image_state": 2, "ota_writer": False,
    "ota_execution": "recovery", "last_good": 0x210000, "target": 0, "crash_recovery_pending": 0,
}


def has(row, fields):
    return isinstance(row, dict) and all(type(row.get(key)) is type(value) and row[key] == value
                                        for key, value in fields.items())


def identity(row, *, mode, elf, version):
    if not has(row, {**BOARD, "firmware_mode": mode, "firmware_sha256": elf, "app_version": version,
                     "crash_count": 0}):
        raise ValueError("wrong board, mode, image, or crash count")
    device, boot, uptime = row.get("device_id"), boot_id(row), row.get("uptime_us")
    if not hex_identity(device, 32) or boot is None or not positive_counter(uptime):
        raise ValueError("missing exact device, Boot ID, or uptime")
    return device, boot, uptime


def initial_launcher(row, boot):
    fields = dict(view=1, outcome=0, action=0, boot=boot, revision=1, ticket=0)
    return has(row, fields) and row.keys() == fields.keys()


def correlate(before, first, launcher, install, *, same_image=False, launcher_again=None):
    """Validate cold Launcher state, not the reason the device restarted."""
    if not isinstance(before, dict) or not isinstance(install, dict):
        raise ValueError("expected startup evidence objects")
    if same_image:
        previous = identity(before.get("status"), mode="normal", elf=ELF_508, version="0.1.0")
        home = before.get("receipt")
        if (not has(home, dict(view=5, outcome=3, action=3, boot=previous[1]))
                or not all(type(home.get(key)) is int and 0 < home[key] <= 0xFFFFFFFF
                           for key in ("revision", "ticket"))):
            raise ValueError("same-image check requires the confirmed pre-restart Home receipt")
    else:
        previous = identity(before.get("status"), mode="recovery", elf=VIBE_041, version="0.4.1")

    device, boot, uptime = identity(first, mode="normal", elf=ELF_508, version="0.1.0")
    if device != previous[0] or boot == previous[1]:
        raise ValueError("expected the same board and a new Boot ID")
    if not initial_launcher(launcher, boot):
        raise ValueError("expected untouched Launcher at revision 1 and ticket 0")
    if same_image and not initial_launcher(launcher_again, boot):
        raise ValueError("expected a second untouched Launcher receipt on the same new boot")

    after = identity(install.get("post_status"), mode="normal", elf=ELF_508, version="0.1.0")
    if (not has(install, {"confirmed": True, "read_only": True})
            or not has(install.get("state"), CONFIRMED_APP)
            or after[:2] != (device, boot) or after[2] <= uptime):
        raise ValueError("confirmed main_app or progressing uptime on the new boot is missing")

    return {
        "launcher_auto_started": True,
        "transition": "same_508_image" if same_image else "retained_vibe_to_508",
        "launcher_revision": 1,
        "launcher_ticket": 0,
        "restart_cause": "not_inferred",
        "runtime_demo": "not_tested",
        "physical_display": "review_separately",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path, help="archived VIBE.BASELINE.json or FINAL.json")
    parser.add_argument("first", type=Path, help="first normal-mode Iris STATUS on the new boot")
    parser.add_argument("launcher", type=Path, help="first decoded Launcher QUERY receipt")
    parser.add_argument("install", type=Path, help="confirmed installation state and later STATUS")
    parser.add_argument("--same-image", action="store_true", help="require exact IDEA 508 before and after")
    parser.add_argument("--launcher-again", type=Path, help="required second Launcher QUERY for a same-image run")
    args = parser.parse_args()
    if args.same_image != (args.launcher_again is not None):
        parser.error("use --same-image and --launcher-again together")
    try:
        result = correlate(
            *(load_json(path) for path in (args.before, args.first, args.launcher, args.install)),
            same_image=args.same_image,
            launcher_again=load_json(args.launcher_again) if args.launcher_again else None,
        )
    except (OSError, ValueError, RecursionError) as exc:
        detail = str(exc) if type(exc) is ValueError or isinstance(exc, json.JSONDecodeError) else "unreadable evidence"
        parser.exit(1, f"IDEA 508 boot evidence not accepted: {detail}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
