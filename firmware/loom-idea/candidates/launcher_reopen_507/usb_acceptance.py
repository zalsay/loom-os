"""Fixed Mac-side acceptance sequence. An authorized caller supplies paired Iris.

This module never opens a port or touches installation/reboot APIs. The caller
must bind its callbacks to the verified USB control/data pair, the exact 507
package and a live recorder. Visual confirmation is distinct from device proof.
"""
import asyncio
from dataclasses import dataclass
import re
import struct

SERVICE, METHOD = 0x4C4F, 1
QUERY = b"\x01"
LAUNCHER, CLOSING, HOME, OPENING = 1, 4, 5, 7
EXIT, REOPEN = 3, 4
NONE, QUEUED, RUNNING, APPLIED = 0, 1, 2, 3
STEPS = (
    ("EXIT", EXIT, LAUNCHER, CLOSING, HOME, "IDEA Home"),
    ("REOPEN", REOPEN, HOME, OPENING, LAUNCHER, "Loom Launcher"),
    ("EXIT_AGAIN", EXIT, LAUNCHER, CLOSING, HOME, "IDEA Home"),
)
MAX_COUNTER = (1 << 32) - 1
MAX_BOOT = (1 << 64) - 1


class VerificationError(Exception):
    pass


def need(condition, message):
    if not condition:
        raise VerificationError(message)


@dataclass(frozen=True)
class Receipt:
    view: int
    outcome: int
    action: int
    boot: int
    revision: int
    ticket: int


def decode(raw, boot):
    need(isinstance(raw, bytes) and len(raw) == 24, "wrong 507 status length")
    schema, view, outcome, action, actual, revision, ticket, padding = struct.unpack("<BBBBQIII", raw)
    need(schema == 1 and 0 < actual == boot and not padding
         and view <= OPENING and outcome <= 6 and action <= REOPEN,
         "invalid 507 schema, boot, or status fields")
    need((ticket > 0 and action > 0 and outcome > 0) or ticket == action == outcome == 0,
         "incoherent 507 receipt")
    return Receipt(view, outcome, action, actual, revision, ticket)


async def verify(*, device_id, elf_sha256, boot, status, installation, rpc, gate, observe, journal):
    """Call once after installation confirmation; abort on any uncertainty.

    status/installation/rpc/gate/observe are awaited; journal is synchronous
    and must persist records without overwriting another attempt. An observe
    callback gets the exact checkpoint key, scene and immutable UI receipt.
    It returns True only for the matching camera observation. The caller owns
    the one-shot attempt lock and must not retry the sequence on failure.
    """
    need(bool(device_id) and isinstance(elf_sha256, str) and
         re.fullmatch(r"[0-9a-f]{64}", elf_sha256) and type(boot) is int and 0 < boot <= MAX_BOOT,
         "verified package, device and boot identity required")
    uptime = 0

    async def state():
        nonlocal uptime
        await gate()
        row = await asyncio.wait_for(status(), 5)
        new = row.get("uptime_us")
        need(row.get("device_id") == device_id and row.get("firmware_sha256") == elf_sha256
             and row.get("boot_id") in (boot, str(boot)) and row.get("firmware_mode") == "normal"
             and type(new) is int and new >= uptime and new > 0 and row.get("crash_count") == 0,
             "device, boot, image, uptime or crash counter changed")
        uptime = new
        return row

    async def exchange(body=QUERY):
        await gate()
        return decode(await asyncio.wait_for(rpc(SERVICE, METHOD, body), 3), boot)

    async def visual(key, scene, receipt):
        need(await asyncio.wait_for(observe(key, scene, receipt), 45) is True,
             f"{key}: exact visual checkpoint not confirmed")

    await state()
    await gate()
    installed = await asyncio.wait_for(installation(), 4)
    need(installed is True, "current main_app installation is unconfirmed")
    await state()
    current = await exchange()
    need((current.view, current.outcome, current.action, current.ticket) == (LAUNCHER, NONE, 0, 0)
         and 0 < current.revision <= MAX_COUNTER - 9, "expected fresh 507 Launcher")
    journal("INITIAL", current)
    await visual("INITIAL", "Loom Launcher", current)

    for key, action, source, working, target, scene in STEPS:
        await state()
        need(await exchange() == current and current.view == source, "view changed between actions")
        ticket, rev = current.ticket + 1, current.revision
        body = struct.pack("<BBHQI", 1, action, 0, boot, rev)
        journal(key + ".INTENT", current)
        ack = await exchange(body)  # sole submission; timeout or rejection never resends
        need(ack == Receipt(source, QUEUED, action, boot, rev + 1, ticket),
             f"{key}: queued acknowledgement did not match")
        journal(key + ".QUEUED", ack)
        loop = asyncio.get_running_loop()
        until = loop.time() + 8
        for _ in range(36):
            left = until - loop.time()
            need(left > 0, f"{key}: no completion receipt; do not resend")
            row = await asyncio.wait_for(exchange(), left)
            need(row.ticket == ticket and row.action == action, f"{key}: action identity changed")
            if row.outcome == APPLIED:
                need(row.view == target and row.revision == rev + 3, f"{key}: wrong completion state")
                current = row
                journal(key + ".APPLIED", row)
                break
            need((row.view == source and row.revision == rev + 1 and row.outcome in (QUEUED, RUNNING))
                 or (row.view == working and row.revision == rev + 2 and row.outcome == RUNNING),
                 f"{key}: rejected, expired, or unexpected intermediate status")
            await asyncio.sleep(min(0.2, max(0, until - loop.time())))
        else:
            raise VerificationError(f"{key}: no completion receipt; do not resend")
        # Preserve board evidence even if the camera review then times out.
        journal(key + ".BOARD", await state())
        await visual(key, scene, current)
        journal(key + ".VISUAL", current)

    after = await state()
    need(await exchange() == current, "IDEA Home did not remain in the verified state")
    journal("FINAL", after)
    return current
