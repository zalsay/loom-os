"""Fault-directed contract checks: no hardware, SDK session or I/O."""
import asyncio
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import usb_acceptance as usb

BOOT, ELF = 726, "9" * 64


class Board:
    def __init__(self, fault):
        self.fault, self.sends, self.evidence = fault, [], {}
        self.view, self.action, self.outcome, self.ticket, self.revision = 1, 0, 0, 0, 1
        self.pending = 0
        self.uptime = 0

    async def status(self):
        self.uptime += 1
        return dict(device_id="fixture", boot_id=BOOT + int(self.fault == "reboot" and len(self.sends) == 2),
                    firmware_sha256="8" * 64 if self.fault == "506" else ELF,
                    uptime_us=self.uptime, crash_count=0, firmware_mode="normal")

    async def installation(self):
        return self.fault != "unconfirmed"

    async def gate(self):
        pass

    async def observe(self, key, scene, receipt):
        assert scene in ("Loom Launcher", "IDEA Home") and receipt.boot == BOOT
        return not (self.fault == "camera" and key == "EXIT_AGAIN")

    def journal(self, key, value):
        assert key not in self.evidence
        self.evidence[key] = value

    async def rpc(self, service, method, body):
        assert (service, method) == (0x4C4F, 1)
        if body != usb.QUERY:
            schema, action, padding, boot, rev = struct.unpack("<BBHQI", body)
            assert (schema, padding, boot, rev) == (1, 0, BOOT, self.revision)
            assert (self.view, action) in ((1, 3), (5, 4))
            self.sends.append(action)
            if self.fault == "no_ack" and action == 4:
                raise TimeoutError("reply lost after dispatch")
            self.ticket += 1
            self.revision += 1
            self.action, self.outcome, self.pending = action, 1, 2
        elif self.pending:
            if self.pending == 2:
                self.revision += 1
                self.view = 7 if self.action == 4 else 4
                self.outcome = 5 if self.fault == "expired" and self.action == 4 else 2
            else:
                self.revision += 1
                self.view, self.outcome = (1 if self.action == 4 else 5), 3
                if self.fault == "stale" and self.action == 4:
                    self.revision -= 1
            self.pending -= 1
        return struct.pack("<BBBBQIII", 1, self.view, self.outcome, self.action, BOOT,
                           self.revision, self.ticket, 0)


async def check(fault, expected):
    board = Board(fault)
    try:
        receipt = await usb.verify(device_id="fixture", elf_sha256=ELF, boot=BOOT, status=board.status,
                                   installation=board.installation, rpc=board.rpc, gate=board.gate,
                                   observe=board.observe, journal=board.journal)
    except (usb.VerificationError, TimeoutError):
        assert fault, "normal cycle must succeed"
    else:
        assert not fault and (receipt.view, receipt.ticket, receipt.revision) == (5, 3, 10)
        assert "FINAL" in board.evidence
    assert board.sends == expected
    if fault == "camera":
        assert "EXIT_AGAIN.APPLIED" in board.evidence and "EXIT_AGAIN.BOARD" in board.evidence
        assert "EXIT_AGAIN.VISUAL" not in board.evidence


if __name__ == "__main__":
    for label, submissions in (
        (None, [3, 4, 3]), ("506", []), ("unconfirmed", []), ("no_ack", [3, 4]),
        ("expired", [3, 4]), ("stale", [3, 4]), ("reboot", [3, 4]), ("camera", [3, 4, 3]),
    ):
        asyncio.run(check(label, submissions))
    print("PASS Mac 507 acceptance: same boot cycle and seven controlled stop cases; no device I/O", flush=True)
