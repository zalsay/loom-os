"""One fixed IDEA 508 smoke cycle over an externally authorized USB transport."""
import asyncio
from dataclasses import asdict
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import struct
import sys

_wire_path = Path(__file__).resolve().parents[1] / "launcher_reopen_507/usb_acceptance.py"
if sha256(_wire_path.read_bytes()).hexdigest() != "9c2b2b3932f72035835be47c28287a07130ab95767205093dc02ff10ee56cf5c":
    raise ValueError("sealed Launcher wire decoder changed")
_spec = spec_from_file_location("loom_idea_508_wire", _wire_path)
wire = module_from_spec(_spec)
sys.modules[_spec.name] = wire
_spec.loader.exec_module(wire)

ELF = "a33c309bc97eb9ef1ca14cb9b9acc3336750f3b41d57316c647f2ecfaed815cd"
DEMO, OPEN_DEMO, BACK, ACTION_FAILED = 2, 1, 2, 6
STEPS = (
    ("REOPEN", wire.REOPEN, wire.HOME, wire.OPENING, wire.LAUNCHER, 3),
    ("OPEN_DEMO", OPEN_DEMO, wire.LAUNCHER, None, DEMO, 2),
    ("BACK", BACK, DEMO, None, wire.LAUNCHER, 2),
    ("EXIT", wire.EXIT, wire.LAUNCHER, wire.CLOSING, wire.HOME, 3),
)


async def cycle(*, baseline, device_id, uptime_floor, status, installed, rpc, gate, journal, checkpoint):
    """Verify one already-confirmed 508 boot. No port opening, upload or reset.

    The caller owns the attempt lock, live recording and transport lifetime.
    A submission intent is durable before sending; any uncertainty stops the
    cycle without resending or attempting recovery. Board and visual evidence
    are separate; checkpoint saves frames but does not imply human review.
    """
    need, receipt = wire.need, wire.Receipt
    need(isinstance(baseline, receipt) and bool(device_id) and type(uptime_floor) is int and uptime_floor > 0
         and 0 < baseline.boot <= wire.MAX_BOOT
         and (baseline.view, baseline.outcome, baseline.action) == (wire.HOME, wire.APPLIED, wire.EXIT)
         and 0 < baseline.revision <= wire.MAX_COUNTER - 10 and 0 < baseline.ticket <= wire.MAX_COUNTER - 4,
         "a confirmed Home receipt with counter headroom is required")
    boot, uptime = baseline.boot, uptime_floor

    async def state():
        nonlocal uptime
        gate()
        row = await asyncio.wait_for(status(), 5)
        value = row.get("uptime_us")
        need(row.get("device_id") == device_id and row.get("boot_id") in (boot, str(boot))
             and row.get("firmware_sha256") == ELF and row.get("firmware_mode") == "normal"
             and type(row.get("crash_count")) is int and row["crash_count"] == 0
             and type(value) is int and value >= uptime, "508 identity, boot, uptime or crash count changed")
        uptime = value
        return row

    async def exchange(payload=wire.QUERY):
        gate()
        raw = await asyncio.wait_for(rpc(wire.SERVICE, wire.METHOD, payload), 3)
        return wire.decode(raw, boot)

    first = await state()
    gate()
    need(await asyncio.wait_for(installed(), 4) is True and await exchange() == baseline,
         "installed 508 is not at the approved Home receipt")
    journal("BASELINE", dict(status=first, receipt=asdict(baseline)))
    checkpoint("INITIAL", baseline)
    current = baseline
    for key, action, source, intermediate, target, delta in STEPS:
        await state()
        need(current.view == source and await exchange() == current, f"{key}: view changed before submission")
        rev, ticket = current.revision, current.ticket + 1
        desired = receipt(target, wire.APPLIED, action, boot, rev + delta, ticket)
        queued = receipt(source, wire.QUEUED, action, boot, rev + 1, ticket)
        journal(f"{key}.INTENT", dict(receipt=asdict(current), max_calls=1))
        ack = await exchange(struct.pack("<BBHQI", 1, action, 0, boot, rev))
        journal(f"{key}.ACK", asdict(ack))
        need(ack == queued, f"{key}: unexpected queue acknowledgement; no resend")
        async with asyncio.timeout(8):
            while True:
                row = await exchange()
                if row == desired:
                    break
                if key == "OPEN_DEMO" and row == receipt(DEMO, ACTION_FAILED, action, boot, rev + delta, ticket):
                    journal("OPEN_DEMO.FAILED", asdict(row))
                    need(False, "on-device Runtime self-test failed; left Demo visible")
                normal = row in (queued, receipt(source, wire.RUNNING, action, boot, rev + 1, ticket))
                if intermediate is not None:
                    normal = normal or row == receipt(intermediate, wire.RUNNING, action, boot, rev + 2, ticket)
                if not normal:
                    journal(f"{key}.UNEXPECTED", asdict(row))
                    need(False, f"{key}: completion mismatch; no resend")
                await asyncio.sleep(0.2)
        journal(f"{key}.APPLIED", asdict(desired))
        proof = await state()
        journal(f"{key}.BOARD", proof)
        checkpoint(key, desired)
        current = desired

    last = await state()
    need(await exchange() == current and last["uptime_us"] > first["uptime_us"],
         "final Home or progressing uptime not verified")
    journal("FINAL", dict(status=last, receipt=asdict(current)))
    return current
