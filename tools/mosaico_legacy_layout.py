"""Offline, snapshot-specific Mosaico legacy-layout planning. Never flashes.

The only accepted field metadata is session219's verified 3072-byte table.
Generated CSV/defaults are review inputs, not an activated build profile or a
deployment authorization. No serial, HTTP, subprocess, or esptool execution.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import struct


TABLE_OFFSET = 0x9000
TABLE_BYTES = 0xC00
FLASH_BYTES = 0x1000000  # session210 observation, not a fresh capacity probe
SECTOR_BYTES = 0x1000
FIELD_SHA256 = "a60962b2f15187efcc4cf168455c9e5a6e5c5144920cb0fc9ff748ce4e48eaec"
FIELD_ROWS = (
    ("nvs", 1, 2, 0xA000, 0x6000, 0),
    ("otadata", 1, 0, 0x10000, 0x2000, 0),
    ("phy_init", 1, 1, 0x12000, 0x1000, 0),
    ("factory", 0, 0, 0x20000, 0x7D0000, 0),
    ("ui_apps", 1, 0x41, 0x7F0000, 0x320000, 0),
    ("system", 1, 0x83, 0xB10000, 0x2EE000, 0),
)
ROW_KEYS = ("name", "type", "subtype", "offset", "size", "flags")
REPO = Path(__file__).resolve().parents[1]


class PlanError(ValueError):
    pass


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def parse_table(raw):
    """Strict structural check, separate from the snapshot identity check."""
    if not isinstance(raw, bytes) or len(raw) != TABLE_BYTES:
        raise PlanError("exact_3072_bytes_required")
    rows = []
    for pos in range(0, len(raw), 32):
        record = raw[pos:pos + 32]
        if record[:16] == b"\xeb\xeb" + b"\xff" * 14:
            if not rows or record[16:] != hashlib.md5(raw[:pos]).digest():
                raise PlanError("table_md5_mismatch")
            trailer = raw[pos + 32:]
            if len(trailer) < 32 or trailer != b"\xff" * len(trailer):
                raise PlanError("terminator_or_trailer_invalid")
            break
        magic, kind, subtype, offset, size, label, flags = struct.unpack("<HBBII16sI", record)
        if magic != 0x50AA or kind not in (0, 1) or flags & ~3:
            raise PlanError("partition_record_invalid")
        name_bytes, _, padding = label.partition(b"\0")
        if padding.strip(b"\0") or not re.fullmatch(rb"[A-Za-z0-9_-]{1,16}", name_bytes):
            raise PlanError("partition_label_invalid")
        if offset < TABLE_OFFSET + SECTOR_BYTES or offset % SECTOR_BYTES:
            raise PlanError("partition_start_invalid")
        if not size or size % SECTOR_BYTES or offset + size > FLASH_BYTES:
            raise PlanError("partition_range_invalid")
        if kind == 0 and offset % 0x10000:
            raise PlanError("application_alignment_invalid")
        rows.append(dict(zip(ROW_KEYS, (name_bytes.decode("ascii"), kind, subtype, offset, size, flags))))
    else:
        raise PlanError("table_md5_missing")
    if not any(row["type"] == 0 for row in rows):
        raise PlanError("application_missing")
    if len({row["name"] for row in rows}) != len(rows):
        raise PlanError("duplicate_partition")
    ordered = sorted(rows, key=lambda row: row["offset"])
    if any(a["offset"] + a["size"] > b["offset"] for a, b in zip(ordered, ordered[1:])):
        raise PlanError("partition_overlap")
    return rows


def verify_field_table(raw):
    rows = parse_table(raw)
    if sha256(raw) != FIELD_SHA256:
        raise PlanError("not_session219_metadata")
    if tuple(tuple(row[key] for key in ROW_KEYS) for row in rows) != FIELD_ROWS:
        raise PlanError("not_reviewed_six_partition_layout")
    return rows


def regular_file(path, limit):
    """No symlink traversal, special files, or unbounded input reads."""
    path = Path(os.path.abspath(path))
    for parent in (*reversed(path.parents), path):
        info = parent.lstat()
        if stat.S_ISLNK(info.st_mode):
            raise PlanError("symlink_input")
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= limit:
        raise PlanError("input_type_or_size_invalid")
    return path


def load_field_table(path):
    path = regular_file(path, TABLE_BYTES)
    if stat.S_IMODE(path.stat().st_mode) != 0o600:
        raise PlanError("metadata_mode_not_0600")
    if stat.S_IMODE(path.parent.stat().st_mode) != 0o700:
        raise PlanError("metadata_parent_not_0700")
    raw = path.read_bytes()
    return verify_field_table(raw)


def no_duplicate_keys(pairs):
    data = {}
    for key, value in pairs:
        if key in data:
            raise PlanError("duplicate_json_key")
        data[key] = value
    return data


def intersect(start, end, region_start, region_size):
    return start < region_start + region_size and region_start < end


def assess_candidate(build_dir, rows, *, flasher_args=None):
    """Inventory existing images and erase-sector intersections, not new offsets."""
    root = Path(os.path.abspath(build_dir))
    args_path = regular_file(flasher_args if flasher_args is not None else root / "flasher_args.json", 64 * 1024)
    try:
        args = json.loads(args_path.read_text(encoding="utf-8"), object_pairs_hook=no_duplicate_keys)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise PlanError("invalid_flasher_json") from exc
    files = args.get("flash_files") if isinstance(args, dict) else None
    if not isinstance(files, dict) or not 1 <= len(files) <= 16:
        raise PlanError("flash_files_invalid")
    regions = [
        {"name": "retained_boot_prefix", "offset": 0, "size": TABLE_OFFSET},
        {"name": "retained_partition_table", "offset": TABLE_OFFSET, "size": SECTOR_BYTES},
        *rows,
    ]
    images = []
    seen_offsets = set()
    for address, name in files.items():
        if not isinstance(address, str) or not re.fullmatch(r"0x[0-9a-fA-F]{1,8}", address):
            raise PlanError("flash_offset_invalid")
        offset = int(address, 16)
        if offset in seen_offsets:
            raise PlanError("duplicate_numeric_offset")
        seen_offsets.add(offset)
        if not isinstance(name, str) or "\\" in name or not re.fullmatch(r"[A-Za-z0-9_./-]+", name):
            raise PlanError("image_path_invalid")
        relative = PurePosixPath(name)
        if relative.is_absolute() or any(part in ("", ".", "..") for part in name.split("/")):
            raise PlanError("image_path_invalid")
        image = regular_file(root / name, FLASH_BYTES)
        size = image.stat().st_size
        end = offset + size
        if end > FLASH_BYTES:
            raise PlanError("candidate_outside_flash")
        erase_start = offset // SECTOR_BYTES * SECTOR_BYTES
        erase_end = (end + SECTOR_BYTES - 1) // SECTOR_BYTES * SECTOR_BYTES
        hits = [region["name"] for region in regions
                if intersect(erase_start, erase_end, region["offset"], region["size"])]
        images.append({
            "file": name, "offset": offset, "bytes": size,
            "sha256": sha256(image.read_bytes()),
            "erase_start": erase_start, "erase_end_exclusive": erase_end,
            "intersects_field_regions": hits,
        })
    return {
        "flasher_args_sha256": sha256(args_path.read_bytes()),
        "images": sorted(images, key=lambda item: item["offset"]),
        "original_extra_esptool_args": args.get("extra_esptool_args"),
        "usable_as_legacy_update": False,
        "reason": "existing_images_not_rebuilt_or_verified_for_factory_layout",
    }


def csv_text(rows):
    text = "# REVIEW INPUT ONLY - not an activated build or flash authorization.\n"
    text += "# Session219 table @0x9000; keep existing bootloader/table/NVS/OTA/PHY.\n"
    text += "# Name, Type, SubType, Offset, Size, Flags\n"
    for row in rows:
        if row["flags"] != 0:
            raise PlanError("unreviewed_partition_flags")
        text += "{name},0x{type:02x},0x{subtype:02x},0x{offset:x},0x{size:x},\n".format(**row)
    return text


def defaults_text():
    return """# REVIEW INPUT ONLY. This file alone DOES NOT enable legacy compatibility.
# Must use an isolated source/build tree, not the existing immutable caches.
CONFIG_PARTITION_TABLE_CUSTOM=y
CONFIG_PARTITION_TABLE_CUSTOM_FILENAME="partitions.legacy.csv"
CONFIG_PARTITION_TABLE_FILENAME="partitions.legacy.csv"
CONFIG_PARTITION_TABLE_OFFSET=0x9000
CONFIG_ESPTOOLPY_FLASHSIZE_16MB=y
CONFIG_ESPTOOLPY_FLASHSIZE="16MB"
"""


def build_plan(rows, candidate):
    by_name = {row["name"]: row for row in rows}
    return {
        "schema": 1, "mode": "offline_legacy_layout_review_only",
        "metadata_sha256": FIELD_SHA256, "partition_table_offset": TABLE_OFFSET,
        "flash_capacity_source": "session210_historical_not_fresh",
        "field_partitions": rows, "candidate_assessment": candidate,
        "future_update_scope_after_all_gates": [
            {"partition": name, "offset": by_name[name]["offset"],
             "max_bytes": by_name[name]["size"], "rebuilt_image": None}
            for name in ("factory", "ui_apps", "system")
        ],
        "retain_without_writing": ["bootloader", "partition_table", "nvs", "otadata", "phy_init", "unallocated_nor"],
        "required_build_changes_not_implemented": [
            "replace_retained_recovery_CMake_in_isolated_legacy_profile",
            "factory_health_receipt_instead_of_OTA0_receipt",
            "disable_unsupported_vibe_and_OTA_paths_in_legacy_profile",
            "NAND_mount_must_not_autoformat_on_failure",
            "review_and_gate_NAND_seed_overwrite_before_first_boot",
            "validate_resource_ABI_NAND_driver_and_old_bootloader_new_app_contract",
            "separate_legacy_packaging_from_recovery_required_build_driver",
        ],
        "backup_gates": {
            "nor_backup": "not_done_metadata_only_is_not_backup",
            "nand_backup": "not_done_independent_of_16MB_NOR",
            "existing_owned_backup": "single_bound_Lua_only_not_all_Works_or_config",
            "HTTP_visible_backup": "partial_scope_no_hidden_UTF8_or_complete_restore_guarantee",
            "restore_validation": "not_done_no_restore_command_authorized",
            "ROM_no_stub_full_flash": "needs_separate_chunk_budget_recording_and_failure_plan_no_auto_read",
        },
        "device_operations": 0, "serial_opens": 0, "http_requests": 0,
        "firmware_build": "not_run", "deployment_ready": False,
        "execution_authorized": False, "flash_commands": [],
        "Runtime": "not_verified", "physical_tap": "not_verified", "autostart": "not_verified",
    }


def write_review_bundle(destination, rows, plan):
    """Exclusive new directory. Never adopts or overwrites an existing bundle."""
    destination = Path(os.path.abspath(destination))
    parent = destination.parent
    for ancestor in (*reversed(parent.parents), parent):
        if not stat.S_ISDIR(ancestor.lstat().st_mode) or ancestor.is_symlink():
            raise PlanError("output_parent_invalid")
    destination.mkdir(mode=0o700, exist_ok=False)
    payloads = {
        "partitions.legacy.csv": csv_text(rows),
        "sdkconfig.legacy.defaults": defaults_text(),
        "BUILD.PLAN.json": json.dumps(plan, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    }
    for name, payload in payloads.items():
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(destination / name, flags, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
    return {name: sha256((destination / name).read_bytes()) for name in payloads}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metadata", type=Path, required=True, help="local session219 private metadata")
    parser.add_argument("--candidate-build", type=Path, required=True, help="local build with flasher_args.json")
    parser.add_argument("--candidate-args", type=Path, help="separate local flasher_args.json for archived artifacts")
    parser.add_argument("--output-dir", type=Path, required=True, help="new exclusive review-only output directory")
    args = parser.parse_args(argv)
    try:
        rows = load_field_table(args.metadata)
        candidate = assess_candidate(args.candidate_build, rows, flasher_args=args.candidate_args)
        plan = build_plan(rows, candidate)
        outputs = write_review_bundle(args.output_dir, rows, plan)
    except (OSError, PlanError) as exc:
        print(json.dumps({"status": "offline_plan_failed", "error_type": type(exc).__name__}))
        return 1
    print(json.dumps({"status": "review_inputs_prepared_not_buildable_yet", "outputs": outputs,
                      "deployment_ready": False, "device_operations": 0}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
