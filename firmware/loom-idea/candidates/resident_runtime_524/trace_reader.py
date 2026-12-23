"""One guarded, read-only exchange on an already paired Iris control hub."""
import asyncio
from struct import Struct

from loom_idea_startup_evidence import boot_id, hex_identity, positive_counter

SERVICE, METHOD, QUERY = 0x4c4f, 5, b"\x03"
WIRE = Struct("<BBHQiiiiII")
STAGES = ("idle", "vm", "display", "bind", "setup", "frame", "admitted", "no_system",
          "no_vm", "display_error", "bind_error", "setup_error", "frame_rejected",
          "loop_error", "bad_return", "cleanup_error", "exited")


def decode(raw, boot, modules):
    if type(raw) is not bytes or len(raw) != WIRE.size:
        raise ValueError("invalid trace size")
    schema, stage, reserved, actual, native, status, top, kind, module, line = WIRE.unpack(raw)
    if (schema != 1 or stage >= len(STAGES) or reserved or not positive_counter(boot)
            or actual != boot or module > len(modules) or line > 65535
            or bool(module) != bool(line) or (module and kind != 4)):
        raise ValueError("invalid trace fields or boot")
    name = STAGES[stage]
    if name in ("setup_error", "loop_error"):
        if native or not 2 <= status <= 6 or top < 0 or not -1 <= kind <= 8 or (top == 0) != (kind == -1):
            raise ValueError("incoherent Lua failure")
    elif (status, top, kind) != (0, 0, -1):
        raise ValueError("unexpected Lua data")
    if (native and name not in ("display_error", "bind_error", "cleanup_error", "bad_return")
            or not native and name in ("display_error", "bind_error")):
        raise ValueError("unexpected native result")
    return dict(boot_id=actual, stage=name, native=native, lua_status=status, top=top,
                lua_type=kind, module_hint=modules[module-1] if module else None, line_hint=line)


async def read_trace(hub, *, status, gate, device, boot, elf, modules):
    """Use status(hub) and gate() from the supervised caller. Never reconnect."""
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
    raw = await asyncio.wait_for(hub.rpc(device, SERVICE, METHOD, QUERY, deadline_ms=1500), 3)
    after = await check()
    if after <= before:
        raise ValueError("uptime did not advance")
    return dict(**decode(raw, boot, modules), device_id=device, firmware_sha256=elf,
                before_us=before, after_us=after)
