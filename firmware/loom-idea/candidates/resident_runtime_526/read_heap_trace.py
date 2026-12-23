"""Decode 526 boot-local heap evidence on the already paired Iris session."""
import asyncio
from struct import Struct

from loom_idea_startup_evidence import boot_id, hex_identity, positive_counter
from overlay import PREVIOUS, load

legacy = load("resident_524_reader", PREVIOUS / "trace_reader.py")
QUERY = b"\x04"
HEAP = Struct("<IIIII")
WIRE_BYTES = legacy.WIRE.size + HEAP.size


def decode(raw, boot, modules):
    if type(raw) is not bytes or len(raw) != WIRE_BYTES or raw[0] != 2 or raw[2] > 1:
        raise ValueError("invalid heap trace schema")
    record = legacy.decode(b"\x01" + raw[1:2] + b"\x00" + raw[3:legacy.WIRE.size], boot, modules)
    failed, intr, intr_max, psram, psram_max = HEAP.unpack_from(raw, legacy.WIRE.size)
    has_heap = bool(raw[2])
    if (has_heap != (record["stage"] == "no_vm" or record["lua_status"] == 4)
            or (not has_heap and any((failed, intr, intr_max, psram, psram_max)))
            or (record["stage"] == "no_vm" and failed)
            or intr_max > intr or psram_max > psram):
        raise ValueError("incoherent heap trace")
    return dict(record, heap=(dict(failed_bytes=failed or None, internal_free=intr,
                internal_largest=intr_max, psram_free=psram, psram_largest=psram_max) if has_heap else None))


async def read_trace(hub, *, status, gate, device, boot, elf, modules):
    if not hex_identity(device, 32) or not hex_identity(elf, 64) or not positive_counter(boot):
        raise ValueError("expected verified device/boot/ELF")

    async def check():
        gate()
        row = await asyncio.wait_for(status(hub), 5)
        if (row.get("device_id") != device or boot_id(row) != boot or row.get("firmware_sha256") != elf
                or row.get("firmware_mode") != "normal" or row.get("crash_count") != 0
                or not positive_counter(row.get("uptime_us")) or row.get("stale", False) is not False):
            raise ValueError("trace identity changed")
        return row["uptime_us"]

    before = await check()
    gate()
    raw = await asyncio.wait_for(hub.rpc(device, legacy.SERVICE, legacy.METHOD, QUERY, deadline_ms=1500), 3)
    after = await check()
    if after <= before:
        raise ValueError("uptime did not advance")
    return dict(**decode(raw, boot, modules), device_id=device, firmware_sha256=elf,
                before_us=before, after_us=after)
