"""Pure backup-readiness helpers. No serial, network, reset or flash operations."""
import re

VID = 0x303A
PID = 0x0020
CAPACITY = 0x1000000


def usb_devices(tree):
    """Sanitize IOKit data: never return names, serial numbers or unrelated IDs."""
    if not isinstance(tree, list):
        raise ValueError("invalid_ioreg_root")
    stack = list(tree)
    matches = []
    count = 0
    while stack:
        node = stack.pop()
        count += 1
        if count > 10000 or not isinstance(node, dict):
            raise ValueError("invalid_or_excessive_ioreg_nodes")
        children = node.get("IORegistryEntryChildren", [])
        if not isinstance(children, list):
            raise ValueError("invalid_ioreg_children")
        stack.extend(children)
        if (type(node.get("idVendor")) is int and
                type(node.get("idProduct")) is int and
                node["idVendor"] == VID and node["idProduct"] == PID):
            matches.append({"vid": VID, "pid": PID})
    return matches


def serial_candidates(ports):
    """Enumeration metadata only; a match is NOT proof of ROM mode or identity."""
    result = []
    seen = set()
    for p in ports:
        if (type(p.vid) is not int or type(p.pid) is not int or
                p.vid != VID or p.pid != PID):
            continue
        if (not isinstance(p.device, str) or
                not re.fullmatch(r"/dev/cu\.usbmodem[A-Za-z0-9_-]{1,64}", p.device)):
            raise ValueError("unexpected_matched_port_path")
        if p.device in seen:
            raise ValueError("duplicate_port_metadata")
        seen.add(p.device)
        result.append({"path": p.device, "vid": VID, "pid": PID,
                       "rom_mode": "not_proven", "device_identity": "not_proven"})
    return sorted(result, key=lambda x: x["path"])


def nor_read_plan(capacity=CAPACITY, chunk_bytes=0x10000):
    """Review-only plan for the historical 16MiB NOR, not a live-capacity claim."""
    if type(capacity) is not int or capacity != CAPACITY:
        raise ValueError("live_capacity_must_be_confirmed_16MiB")
    if (type(chunk_bytes) is not int or chunk_bytes < 4096 or
            chunk_bytes > 0x10000 or chunk_bytes % 4096 or capacity % chunk_bytes):
        raise ValueError("invalid_chunk_size")
    chunks = [{"offset": o, "bytes": chunk_bytes}
              for o in range(0, capacity, chunk_bytes)]
    return {"mode": "review_only", "range": [0, capacity], "chunks": chunks,
            "capacity_source": "historical_requires_live_confirmation",
            "passes": 2, "bytes_per_pass": capacity,
            "ROM_payload_limit": 64, "ROM_commands_per_pass_minimum": capacity // 64,
            "pilot_bytes": 4096, "pilot_before_full_backup": True,
            "duration": "unknown_measure_bounded_pilot_first",
            "full_backup_execution_authorized": False,
            "requires": ["confirmed_single_ROM_device_and_free_port",
                         "current_security_and_flash_capacity",
                         "no_reset_before_or_after_no_stub",
                         "explicit_pilot_and_total_time_limits",
                         "private_0700_directory_0600_exclusive_files",
                         "exact_chunk_sizes_sha256_and_second_read_equality",
                         "whole_range_reassembly_and_second_pass_hash"],
            "includes_external_NAND": False, "restore_verified": False,
            "execution_commands": [], "deployment_ready": False}
