"""Fixed S31 RAM/NOR pilot controller. Importing this module never opens a device.

No CLI, serial discovery, reset, high-level attach_flash, or general command API.
The caller must separately authorize RAM execution and supply an already-open IO,
fresh port inventory and a trusted 4 KiB baseline. This is a host guard, not a
hardware write barrier or a sandbox against hostile Python/transport code.
"""
from __future__ import annotations

import base64
from collections import deque
from dataclasses import dataclass
import hashlib
import hmac
import json
import math
import os
from pathlib import Path
import stat
import struct
import time
from typing import Protocol

ARTIFACT_SHA = "bccb338d09714d35283048936056adc2ba4d2172a694ad1f79a08ed04cc242ad"
SEGMENTS = (
    ("text", 0x2F001000, 7512, "07b269c22986503ca7205de5a239afe8f1c8be671d880dc3b609ecff2468fcc6"),
    ("data", 0x2F01CDB8, 204, "b21c9ad844b7fc48ff80c91e92c70fc9f4549db2afd68ddc9973c68ad54d35fc"),
)
ENTRY, BLOCK = 0x2F00238C, 0x800
OFFSET, SIZE, CAPACITY = 0x2000, 4096, 16 * 1024 * 1024
BASELINE_299_SHA = "e29b4819c4a47383c006b18a735a140b869a55d94b726ab99646b554fdb22b90"
SPI = 0x20501000


class Rejected(RuntimeError):
    """Fail closed, with no retry. Error messages never contain read bytes."""


class IO(Protocol):
    port_name: str

    def command(self, op, payload, checksum, timeout): ...
    def response(self, timeout): ...
    def read(self, timeout): ...
    def write(self, payload, timeout): ...
    def close(self): ...


@dataclass(frozen=True)
class Port:
    path: str
    vid: int
    pid: int
    occupied: bool


@dataclass(frozen=True)
class Inventory:
    observed_monotonic: float
    ports: tuple[Port, ...]


def artifact(raw: bytes):
    """Pin the entire JSON, then independently verify decoded segment metadata."""
    if len(raw) != 10432 or hashlib.sha256(raw).hexdigest() != ARTIFACT_SHA:
        raise Rejected("artifact JSON drift")
    obj = json.loads(raw)
    if obj["entry"] != ENTRY or obj["bss_start"] != 0x2F00A000:
        raise Rejected("artifact entry/BSS drift")
    result = []
    for name, address, size, digest in SEGMENTS:
        data = base64.b64decode(obj[name], validate=True)
        if obj[name + "_start"] != address or len(data) != size or hashlib.sha256(data).hexdigest() != digest:
            raise Rejected("artifact segment drift")
        result.append((address, data))
    return tuple(result)


class PrivateOutput:
    """New child of a private, non-symlink directory; preserve partials on failure."""
    def __init__(self, path: Path):
        path = Path(path).absolute()
        # Resolve every ancestor before opening: reject symlink traversal, even /tmp.
        if path.parent.resolve() != path.parent:
            raise Rejected("output parent must be canonical")
        self.parent_fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        self.fd = None
        try:
            if stat.S_IMODE(os.fstat(self.parent_fd).st_mode) != 0o700:
                raise Rejected("output parent must be 0700")
            os.mkdir(path.name, 0o700, dir_fd=self.parent_fd)
            os.fsync(self.parent_fd)
            self.fd = os.open(path.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=self.parent_fd)
            os.fchmod(self.fd, 0o700)
        except BaseException:
            self.close()
            raise

    def save_pass(self, index: int, data: bytes):
        if index not in (1, 2) or len(data) != SIZE:
            raise Rejected("output range")
        fd = os.open(f"pass{index}.bin", os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=self.fd)
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w+b", closefd=False) as stream:
                if stream.write(data) != SIZE:
                    raise Rejected("short private write")
                stream.flush()
                os.fsync(fd)
                stream.seek(0)
                if stream.read() != data:
                    raise Rejected("private readback mismatch")
            os.fsync(self.fd)
        finally:
            os.close(fd)

    def close(self):
        try:
            if self.fd is not None:
                os.close(self.fd)
                self.fd = None
        finally:
            if self.parent_fd is not None:
                os.close(self.parent_fd)
                self.parent_fd = None


class PilotReader:
    """Single use; only the compiled-in upload and two fixed reads are possible.

    IO must honor each timeout. A separate ordinary-process supervisor is still
    required for a hard wall-clock bound and real port acquisition; no such live
    launcher is supplied here. A failure after MEM_END leaves device state unknown.
    """
    def __init__(self, io: IO, raw_artifact: bytes, reference: bytes, reference_sha256: str,
                 inventory, output: Path, *, clock=time.monotonic, seconds=30):
        self.io, self.inventory, self.output, self.clock = io, inventory, output, clock
        self.raw_artifact, self.reference, self.reference_sha256 = bytes(raw_artifact), bytes(reference), reference_sha256
        self.seconds = seconds
        self.state, self.used = "new", False
        self.trace = []  # metadata only, no RAM/NOR contents or full port identifier
        self.start_attempted = False
        self._expected = deque()

    def _expect(self, op, payload=b"", checksum=0):
        self._expected.append((op, payload, checksum))

    def _timeout(self):
        left = self.deadline - self.clock()
        if left <= 0:
            raise TimeoutError("pilot total deadline")
        return min(2.0, left)

    def _command(self, op, payload=b"", checksum=0, size=0, *, stub=False):
        # This private method is only called by the fixed state machine below.
        allowed = {"sync": {0x08}, "security": {0x14}, "jedec": {0x0D, 0x09, 0x0A},
                   "upload": {0x05, 0x07}, "start": {0x06}, "read1": {0xD2}, "read2": {0xD2}}
        if op not in allowed.get(self.state, set()):
            raise Rejected("command/state rejected")
        if not self._expected or (op, payload, checksum) != self._expected[0]:
            raise Rejected("command payload/order rejected")
        self._expected.popleft()
        self.trace.append({"op": op, "payload_bytes": len(payload), "state": self.state})
        value, data = self.io.command(op, payload, checksum, self._timeout())
        self._timeout()
        status_len = 2 if stub else 4
        if len(data) != size + status_len or data[size] != 0:
            raise Rejected("command response/status rejected")
        return value, data[:size]

    def _reg_read(self, offset):
        if offset not in (0, 0x18, 0x20, 0x58):
            raise Rejected("register read rejected")
        value, _ = self._command(0x0A, struct.pack("<I", SPI + offset))
        return value

    def _reg_write(self, offset, value):
        # Exact values, not merely an address whitelist. Saved USR/USR2 restoration
        # is permitted only after the bounded JEDEC sequence has completed.
        self._command(0x09, struct.pack("<IIII", SPI + offset, value, 0xFFFFFFFF, 0))

    def _jedec(self):
        # Direct low-level ROM attach: do not call cmds.attach_flash (XMC/reset).
        self._expect(0x0D, struct.pack("<II", 0, 0))
        for offset in (0x18, 0x20):
            self._expect(0x0A, struct.pack("<I", SPI + offset))
        self._command(0x0D, struct.pack("<II", 0, 0))
        usr, usr2 = self._reg_read(0x18), self._reg_read(0x20)
        for offset, value in ((0x28, 23), (0x18, 0x90000000), (0x20, 0x7000009F), (0x58, 0), (0, 1 << 18)):
            self._expect(0x09, struct.pack("<IIII", SPI + offset, value, 0xFFFFFFFF, 0))
            self._reg_write(offset, value)
        for _ in range(10):  # status polls only, never reissue the JEDEC command
            self._expect(0x0A, struct.pack("<I", SPI))
            if self._reg_read(0) & (1 << 18) == 0:
                break
        else:
            raise Rejected("JEDEC did not complete")
        self._expect(0x0A, struct.pack("<I", SPI + 0x58))
        value = self._reg_read(0x58)
        self._expect(0x09, struct.pack("<IIII", SPI + 0x18, usr, 0xFFFFFFFF, 0))
        self._expect(0x09, struct.pack("<IIII", SPI + 0x20, usr2, 0xFFFFFFFF, 0))
        self._reg_write(0x18, usr)
        self._reg_write(0x20, usr2)
        if value != 0x1840C8:
            raise Rejected("JEDEC identity/capacity mismatch")

    def _read_pass(self, index, output):
        self.state = f"read{index}"
        self._expect(0xD2, struct.pack("<IIII", OFFSET, SIZE, SIZE, 64))
        self._command(0xD2, struct.pack("<IIII", OFFSET, SIZE, SIZE, 64), stub=True)
        data = self.io.read(self._timeout())
        self._timeout()
        if len(data) != SIZE:
            raise Rejected("NOR frame length")
        self.io.write(struct.pack("<I", SIZE), self._timeout())
        self._timeout()
        digest = self.io.read(self._timeout())
        self._timeout()
        if len(digest) != 16 or not hmac.compare_digest(digest, hashlib.md5(data).digest()):
            raise Rejected("NOR transport digest")
        # Preserve an MD5-valid mismatch privately, never overwrite or auto-retry.
        output.save_pass(index, data)
        self._timeout()
        if data != self.reference or hashlib.sha256(data).hexdigest() != self.reference_sha256:
            raise Rejected("NOR baseline mismatch")

    def run(self, *, ram_execution_authorized=False):
        if self.used:
            raise Rejected("controller already consumed")
        self.used = True
        output = None
        error = None
        try:
            if ram_execution_authorized is not True:
                raise Rejected("separate RAM execution authorization required")
            if not math.isfinite(self.seconds) or not 0 < self.seconds <= 60:
                raise Rejected("deadline out of bounds")
            self.deadline = self.clock() + self.seconds
            segments = artifact(self.raw_artifact)
            if len(self.reference) != SIZE or hashlib.sha256(self.reference).hexdigest() != self.reference_sha256:
                raise Rejected("baseline metadata mismatch")
            current = self.inventory()
            self._timeout()
            if not isinstance(current, Inventory) or not 0 <= self.clock() - current.observed_monotonic <= 2:
                raise Rejected("port inventory stale")
            if len(current.ports) != 1:
                raise Rejected("port inventory not unique")
            port = current.ports[0]
            if (port.vid, port.pid, port.occupied) != (0x303A, 0x0020, False) or port.path != self.io.port_name or not port.path.startswith("/dev/cu.usbmodem"):
                raise Rejected("port identity/occupancy mismatch")
            output = PrivateOutput(self.output)
            self.state = "sync"
            self._expect(0x08, b"\x07\x07\x12\x20" + b"\x55" * 32)
            val, _ = self._command(0x08, b"\x07\x07\x12\x20" + b"\x55" * 32)
            if val == 0:
                raise Rejected("already running stub; no reconnect/reset")
            for _ in range(7):
                val, data = self.io.response(self._timeout())
                self._timeout()
                if val == 0 or len(data) != 4 or data[0] != 0:
                    raise Rejected("SYNC response rejected")
            self.state = "security"
            self._expect(0x14)
            _, info = self._command(0x14, size=20)
            flags, crypt = struct.unpack_from("<IB", info)
            chip_id, _ = struct.unpack_from("<II", info, 12)
            if chip_id != 32 or flags & 5 or crypt.bit_count() % 2:
                raise Rejected("chip/security protection mismatch")
            self.state = "jedec"
            self._jedec()
            self.state = "upload"
            for address, data in segments:
                header = struct.pack("<IIII", len(data), math.ceil(len(data) / BLOCK), BLOCK, address)
                self._expect(0x05, header)
                self._command(0x05, header)
                for seq, start in enumerate(range(0, len(data), BLOCK)):
                    chunk = data[start:start + BLOCK]
                    checksum = 0xEF
                    for byte in chunk:
                        checksum ^= byte
                    payload = struct.pack("<IIII", len(chunk), seq, 0, 0) + chunk
                    self._expect(0x07, payload, checksum)
                    self._command(0x07, payload, checksum)
            self.state = "start"
            self.start_attempted = True  # uncertain from the moment MEM_END may be sent
            self._expect(0x06, struct.pack("<II", 0, ENTRY))
            self._command(0x06, struct.pack("<II", 0, ENTRY))
            if self.io.read(self._timeout()) != b"OHAI":
                raise Rejected("RAM entry acknowledgement missing")
            self._timeout()
            self._read_pass(1, output)
            self._read_pass(2, output)
            self.state = "verified"
            result = dict(status="fixed_pilot_verified_against_supplied_baseline", bytes_per_pass=SIZE, passes=2,
                          reference_sha256=self.reference_sha256, reference_is_session299=self.reference_sha256 == BASELINE_299_SHA,
                          deployment_ready=False, exit_policy="close_only_stub_may_remain_running")
        except BaseException as exc:
            self.state = "failed_unknown_device_state" if self.trace else "rejected_before_device_commands"
            error = exc
        finally:
            try:
                if output is not None:
                    output.close()
            except BaseException as exc:
                self.state = "output_close_failed_unknown_device_state"
                if error is None:
                    error = exc
            finally:
                try:
                    self.io.close()  # no reset, flash_finish, DTR, RTS, or retry
                except BaseException as exc:
                    self.state = "close_failed_unknown_device_state"
                    if error is None:
                        error = exc
        if error is not None:
            raise error
        return result


class EsptoolIO:
    """Adapter for an already-open 5.6.0 S31 ROM loader, NOT a live launcher.

    Constructing the loader/opening CDC may change control lines; the future live
    launcher must independently review that and supervise a hard deadline. This
    adapter has only been tested with fake loaders, not connected hardware.
    """
    def __init__(self, loader):
        from importlib.metadata import version
        from esptool.targets.esp32s31 import ESP32S31ROM
        if version("esptool") != "5.6.0" or type(loader) is not ESP32S31ROM or loader.IS_STUB or not loader._port.is_open:
            raise Rejected("unsupported already-open loader")
        self.loader = loader
        self.port_name = loader._port.port

    def _call(self, timeout, fn, *args):
        port = self.loader._port
        old = (port.timeout, port.write_timeout)
        try:
            port.timeout = port.write_timeout = timeout
            return fn(*args)
        finally:
            port.timeout, port.write_timeout = old

    def command(self, op, payload, checksum, timeout):
        return self._call(timeout, lambda: self.loader.command(op, payload, checksum, timeout=timeout))

    def response(self, timeout):
        return self._call(timeout, lambda: self.loader.command(timeout=timeout))

    def read(self, timeout):
        return self._call(timeout, self.loader.read)

    def write(self, payload, timeout):
        return self._call(timeout, self.loader.write, payload)

    def close(self):
        self.loader._port.close()
