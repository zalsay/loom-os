"""All transports below are fakes; no USB enumeration or serial construction."""
from collections import deque
import hashlib
import json
import os
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

from tools import mosaico_ram_reader as m

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "firmware/.build-cache/idf-tools/python_env/idf6.2_py3.12_env/lib/python3.12/site-packages"
RAW = (SITE / "esptool/targets/stub_flasher/2/esp32s31.json").read_bytes()
REFERENCE = bytes(range(256)) * 16  # public fixture, NOT session299 NOR content
SHA = hashlib.sha256(REFERENCE).hexdigest()
OK = bytes(4)


class Clock:
    now = 100.0
    def __call__(self): return self.now


class Fake:
    port_name = "/dev/cu.usbmodem_FAKE"
    def __init__(self, clock):
        self.clock = clock
        self.calls, self.acks, self.timeouts = [], [], []
        self.responses = 0
        self.closed = 0
        self.flags = self.crypt = 0
        self.chip = 32
        self.jedec = 0x1840C8
        self.busy = False
        self.frames = deque([b"OHAI", REFERENCE, hashlib.md5(REFERENCE).digest(), REFERENCE, hashlib.md5(REFERENCE).digest()])
        self.fail_at = self.bad_status_at = self.short_status_at = None
        self.sync_val = 1
        self.late_at = None
        self.close_fails = False

    def command(self, op, payload, checksum, timeout):
        self.calls.append((op, payload, checksum))
        self.timeouts.append(timeout)
        n = len(self.calls)
        if n == self.late_at: self.clock.now += 100
        if n == self.fail_at: raise TimeoutError("fake bounded command timeout")
        if n == self.bad_status_at: return 0, b"\x01\x02\x00\x00"
        if n == self.short_status_at: return 0, b"\x00"
        if op == 0x08: return self.sync_val, OK
        if op == 0x14:
            return 0, struct.pack("<IB7sII", self.flags, self.crypt, bytes(7), self.chip, 0) + OK
        if op == 0x0A:
            address, = struct.unpack("<I", payload)
            values = {0x20501018: 0x12000000, 0x20501020: 0x60000000,
                      0x20501000: (1 << 18) if self.busy else 0, 0x20501058: self.jedec}
            return values[address], OK
        return 0, bytes(2) if op == 0xD2 else OK

    def response(self, timeout):
        self.responses += 1
        self.timeouts.append(timeout)
        return 1, OK

    def read(self, timeout):
        self.timeouts.append(timeout)
        item = self.frames.popleft()
        if isinstance(item, BaseException): raise item
        return item

    def write(self, payload, timeout):
        self.timeouts.append(timeout)
        self.acks.append(payload)

    def close(self):
        self.closed += 1
        if self.close_fails: raise OSError("fake close failure")


class ReaderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.parent = Path(self.temp.name).resolve()
        self.parent.chmod(0o700)
        self.clock = Clock()
        self.io = Fake(self.clock)
        self.inventory = lambda: m.Inventory(self.clock(), (m.Port(self.io.port_name, 0x303A, 0x0020, False),))
        self.reader = self.make()

    def make(self, **kw):
        args = dict(io=self.io, raw_artifact=RAW, reference=REFERENCE, reference_sha256=SHA,
                    inventory=lambda: self.inventory(), output=self.parent / "pilot", clock=self.clock)
        args.update(kw)
        return m.PilotReader(**args)

    def run_ok(self): return self.reader.run(ram_execution_authorized=True)

    def rejected(self):
        with self.assertRaises((m.Rejected, TimeoutError, OSError)): self.run_ok()
        self.assertEqual(self.io.closed, 1)

    def test_fixed_complete_wire_and_private_readbacks(self):
        result = self.run_ok()
        self.assertEqual(result["passes"], 2)
        self.assertFalse(result["deployment_ready"])
        self.assertFalse(result["reference_is_session299"])
        self.assertEqual(self.reader.state, "verified")
        self.assertEqual(self.io.closed, 1)
        # Independently derive the expected wire transcript, including every byte.
        expected = [(8, b"\x07\x07\x12\x20" + b"\x55" * 32, 0), (0x14, b"", 0), (0x0D, bytes(8), 0)]
        def rd(off): expected.append((0x0A, struct.pack("<I", 0x20501000 + off), 0))
        def wr(off, val): expected.append((9, struct.pack("<IIII", 0x20501000 + off, val, 0xFFFFFFFF, 0), 0))
        rd(0x18); rd(0x20)
        for off, val in ((0x28, 23), (0x18, 0x90000000), (0x20, 0x7000009F), (0x58, 0), (0, 0x40000)): wr(off, val)
        rd(0); rd(0x58); wr(0x18, 0x12000000); wr(0x20, 0x60000000)
        import base64
        obj = json.loads(RAW)
        for key, addr in (("text", 0x2F001000), ("data", 0x2F01CDB8)):
            data = base64.b64decode(obj[key])
            expected.append((5, struct.pack("<IIII", len(data), (len(data) + 2047) // 2048, 2048, addr), 0))
            for seq, start in enumerate(range(0, len(data), 2048)):
                part = data[start:start + 2048]
                chk = 0xEF
                for byte in part: chk ^= byte
                expected.append((7, struct.pack("<IIII", len(part), seq, 0, 0) + part, chk))
        expected.append((6, struct.pack("<II", 0, 0x2F00238C), 0))
        expected.extend([(0xD2, struct.pack("<IIII", 0x2000, 4096, 4096, 64), 0)] * 2)
        self.assertEqual(self.io.calls, expected)
        self.assertEqual(self.io.responses, 7)
        self.assertEqual(self.io.acks, [struct.pack("<I", 4096)] * 2)
        self.assertTrue(all(0 < t <= 2 for t in self.io.timeouts))
        self.assertEqual((self.parent / "pilot").stat().st_mode & 0o777, 0o700)
        for i in (1, 2):
            path = self.parent / "pilot" / f"pass{i}.bin"
            self.assertEqual(path.read_bytes(), REFERENCE)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertNotIn(REFERENCE.hex(), repr(self.reader.trace))

    def test_default_authorization_rejected(self):
        with self.assertRaises(m.Rejected): self.reader.run()
        self.assertEqual(self.io.calls, [])
        self.assertEqual(self.io.closed, 1)

    def test_artifact_digest_drift(self):
        self.reader = self.make(raw_artifact=RAW[:-1] + bytes([RAW[-1] ^ 1]))
        self.rejected(); self.assertEqual(self.io.calls, [])

    def test_wrong_baseline_sha(self):
        self.reader = self.make(reference_sha256="0" * 64)
        self.rejected(); self.assertEqual(self.io.calls, [])

    def test_wrong_baseline_size(self):
        self.reader = self.make(reference=REFERENCE[:-1])
        self.rejected(); self.assertEqual(self.io.calls, [])

    def test_stale_or_future_inventory(self):
        for stamp in (97, 101):
            with self.subTest(stamp=stamp):
                self.inventory = lambda: m.Inventory(stamp, (m.Port(self.io.port_name, 0x303A, 0x0020, False),))
                self.reader = self.make(output=self.parent / str(stamp)); self.io.closed = 0
                self.rejected(); self.assertEqual(self.io.calls, [])

    def test_nonunique_wrong_vid_pid_busy_wrong_path(self):
        valid = m.Port(self.io.port_name, 0x303A, 0x0020, False)
        cases = [(), (valid, valid), (m.Port(valid.path, 1, 32, False),),
                 (m.Port(valid.path, valid.vid, 1, False),), (m.Port(valid.path, valid.vid, valid.pid, True),),
                 (m.Port("/dev/cu.other", valid.vid, valid.pid, False),)]
        for i, ports in enumerate(cases):
            with self.subTest(i=i):
                self.inventory = lambda: m.Inventory(self.clock(), ports)
                self.reader = self.make(output=self.parent / str(i)); self.io.closed = 0
                self.rejected(); self.assertEqual(self.io.calls, [])

    def test_existing_output_is_not_overwritten(self):
        target = self.parent / "pilot"; target.mkdir(); (target / "keep").write_bytes(b"preserve")
        self.rejected(); self.assertEqual(self.io.calls, [])
        self.assertEqual((target / "keep").read_bytes(), b"preserve")

    def test_symlink_output_is_rejected(self):
        (self.parent / "pilot").symlink_to(self.parent, target_is_directory=True)
        self.rejected(); self.assertEqual(self.io.calls, [])

    def test_parent_must_be_private(self):
        self.parent.chmod(0o755)
        self.rejected(); self.assertEqual(self.io.calls, [])

    def test_parent_must_be_canonical(self):
        link = self.parent / "link"; link.symlink_to(self.parent, target_is_directory=True)
        self.reader = self.make(output=link / "pilot")
        self.rejected(); self.assertEqual(self.io.calls, [])

    def test_existing_stub_rejected_without_second_sync(self):
        self.io.sync_val = 0; self.rejected()
        self.assertEqual([x[0] for x in self.io.calls], [8])

    def test_bad_extra_sync_response(self):
        self.io.response = lambda timeout: (0, OK)
        self.rejected(); self.assertEqual(len(self.io.calls), 1)

    def test_secure_boot_and_secure_download_rejected(self):
        for flag in (1, 4):
            with self.subTest(flag=flag):
                self.io = Fake(self.clock); self.io.flags = flag
                self.reader = self.make(output=self.parent / str(flag)); self.rejected()
                self.assertEqual([x[0] for x in self.io.calls], [8, 0x14])

    def test_odd_encryption_count_rejected(self):
        self.io.crypt = 7; self.rejected()
        self.assertEqual(len(self.io.calls), 2)

    def test_wrong_chip_rejected(self):
        self.io.chip = 9; self.rejected(); self.assertEqual(len(self.io.calls), 2)

    def test_capacity_drift_prevents_ram_upload(self):
        self.io.jedec = 0x1740C8; self.rejected()
        self.assertNotIn(5, [x[0] for x in self.io.calls])

    def test_busy_jedec_has_ten_polls_no_reissue(self):
        self.io.busy = True; self.rejected()
        triggers = [x for x in self.io.calls if x[0] == 9 and struct.unpack("<IIII", x[1])[:2] == (0x20501000, 1 << 18)]
        self.assertEqual(len(triggers), 1)
        polls = [x for x in self.io.calls if x[0] == 10 and x[1] == struct.pack("<I", 0x20501000)]
        self.assertEqual(len(polls), 10)

    def test_command_timeout_never_retried(self):
        self.io.fail_at = 16; self.rejected()
        self.assertEqual(len(self.io.calls), 16)

    def test_total_deadline_checked_after_command(self):
        self.io.late_at = 3; self.rejected(); self.assertEqual(len(self.io.calls), 3)

    def test_invalid_deadlines_before_commands(self):
        for i, seconds in enumerate((0, -1, 61, float("inf"), float("nan"))):
            self.reader = self.make(seconds=seconds, output=self.parent / str(i)); self.io.closed = 0
            self.rejected(); self.assertEqual(self.io.calls, [])

    def test_short_status_fail_closed(self):
        self.io.short_status_at = 2; self.rejected(); self.assertEqual(len(self.io.calls), 2)

    def test_bad_status_fail_closed(self):
        self.io.bad_status_at = 3; self.rejected(); self.assertEqual(len(self.io.calls), 3)

    def test_mem_end_ack_failure_not_swallowed(self):
        self.io.fail_at = 22; self.rejected()
        self.assertEqual(self.io.calls[-1][0], 6)
        self.assertTrue(self.reader.start_attempted)

    def test_missing_ohai_prevents_reads(self):
        self.io.frames[0] = b"bad"; self.rejected()
        self.assertNotIn(0xD2, [x[0] for x in self.io.calls])

    def test_short_or_long_nor_frame_no_ack(self):
        for length in (0, 4095, 4097):
            self.io = Fake(self.clock); self.io.frames[1] = b"x" * length
            self.reader = self.make(output=self.parent / str(length)); self.rejected()
            self.assertEqual(self.io.acks, [])

    def test_bad_digest_no_second_read(self):
        self.io.frames[2] = bytes(16); self.rejected()
        self.assertEqual([x[0] for x in self.io.calls].count(0xD2), 1)

    def test_wrong_digest_size(self):
        self.io.frames[2] = bytes(15); self.rejected()

    def test_data_timeout_no_retry(self):
        self.io.frames[1] = TimeoutError("fake frame timeout"); self.rejected()
        self.assertEqual([x[0] for x in self.io.calls].count(0xD2), 1)

    def test_baseline_mismatch_preserved_privately(self):
        changed = bytes(4096)
        self.io.frames[1] = changed; self.io.frames[2] = hashlib.md5(changed).digest()
        self.rejected()
        self.assertEqual((self.parent / "pilot/pass1.bin").read_bytes(), changed)
        self.assertFalse((self.parent / "pilot/pass2.bin").exists())

    def test_second_pass_mismatch_preserves_first(self):
        self.io.frames[3] = bytes(4096); self.io.frames[4] = hashlib.md5(bytes(4096)).digest()
        self.rejected(); self.assertEqual((self.parent / "pilot/pass1.bin").read_bytes(), REFERENCE)
        self.assertTrue((self.parent / "pilot/pass2.bin").is_file())

    def test_controller_cannot_be_reused(self):
        self.run_ok(); count = len(self.io.calls)
        with self.assertRaises(m.Rejected): self.run_ok()
        self.assertEqual(len(self.io.calls), count); self.assertEqual(self.io.closed, 1)

    def test_close_failure_not_success(self):
        self.io.close_fails = True; self.rejected()
        self.assertEqual(self.reader.state, "close_failed_unknown_device_state")

    def test_file_fsync_failure_prevents_device_commands(self):
        with patch.object(m.os, "fsync", side_effect=OSError("fake disk failure")):
            self.rejected()
        self.assertEqual(self.io.calls, [])

    def test_reject_write_erase_reset_nand_arbitrary_register(self):
        self.reader.deadline = self.clock() + 30
        for state in ("new", "jedec", "upload", "read1", "verified"):
            self.reader.state = state
            for op in (2, 3, 4, 0xD0, 0xD1, 0xD8, 0x0D, 9, 5, 7, 6, 0xD2):
                with self.subTest(state=state, op=op), self.assertRaises(m.Rejected):
                    self.reader._command(op, bytes(16))
        self.assertEqual(self.io.calls, [])

    def test_order_payload_checksum_ram_range_rejection(self):
        self.reader.deadline = self.clock() + 30; self.reader.state = "upload"
        expected = struct.pack("<IIII", 7512, 4, 2048, 0x2F001000)
        self.reader._expect(5, expected)
        for op, data, chk in ((7, bytes(16), 0), (5, expected[:-1] + b"x", 0), (5, expected, 1)):
            with self.assertRaises(m.Rejected): self.reader._command(op, data, chk)
        self.assertEqual(self.io.calls, [])

    def test_private_file_duplicate_never_overwrites(self):
        out = m.PrivateOutput(self.parent / "pilot")
        try:
            out.save_pass(1, REFERENCE)
            with self.assertRaises(FileExistsError): out.save_pass(1, bytes(4096))
            self.assertEqual((self.parent / "pilot/pass1.bin").read_bytes(), REFERENCE)
        finally: out.close()

    def test_private_file_symlink_rejected(self):
        out = m.PrivateOutput(self.parent / "pilot")
        try:
            (self.parent / "pilot/pass1.bin").symlink_to(self.parent / "untouched")
            with self.assertRaises(FileExistsError): out.save_pass(1, REFERENCE)
            self.assertFalse((self.parent / "untouched").exists())
        finally: out.close()

    def test_failure_at_every_command_stops_at_that_command(self):
        for point in range(1, 25):
            with self.subTest(point=point):
                self.io = Fake(self.clock); self.io.fail_at = point
                self.reader = self.make(output=self.parent / str(point)); self.rejected()
                self.assertEqual(len(self.io.calls), point)
                self.assertNotEqual(self.reader.state, "verified")

    def test_ack_failure_prevents_digest_and_second_read(self):
        def fail_ack(payload, timeout): raise TimeoutError("fake ACK failure")
        self.io.write = fail_ack
        self.rejected()
        self.assertEqual([x[0] for x in self.io.calls].count(0xD2), 1)
        self.assertFalse((self.parent / "pilot/pass1.bin").exists())

    def test_total_deadline_applies_to_data_and_ack(self):
        original = self.io.write
        def late_ack(payload, timeout):
            original(payload, timeout); self.clock.now += 100
        self.io.write = late_ack
        self.rejected()
        self.assertEqual([x[0] for x in self.io.calls].count(0xD2), 1)


class AdapterTests(unittest.TestCase):
    def test_adapter_type_rejected_without_serial_open(self):
        with self.assertRaises(m.Rejected): m.EsptoolIO(object())

    def test_adapter_restores_read_write_timeout_and_only_closes(self):
        from esptool.targets.esp32s31 import ESP32S31ROM
        from types import SimpleNamespace
        from unittest.mock import Mock
        loader = object.__new__(ESP32S31ROM)
        port = SimpleNamespace(port="/dev/cu.usbmodem_FAKE", is_open=True, timeout=9, write_timeout=8, close=Mock())
        loader._port = port
        loader.command = Mock(return_value=(1, OK))
        loader.read = Mock(side_effect=TimeoutError("fake"))
        loader.write = Mock()
        adapter = m.EsptoolIO(loader)
        adapter.command(8, b"abc", 0, 0.5)
        self.assertEqual((port.timeout, port.write_timeout), (9, 8))
        with self.assertRaises(TimeoutError): adapter.read(0.5)
        self.assertEqual((port.timeout, port.write_timeout), (9, 8))
        adapter.response(0.4); adapter.write(b"ack", 0.3); adapter.close()
        port.close.assert_called_once_with()
        loader.command.assert_any_call(timeout=0.4)
        self.assertFalse(hasattr(port, "dtr")); self.assertFalse(hasattr(port, "rts"))


if __name__ == "__main__":
    unittest.main()
