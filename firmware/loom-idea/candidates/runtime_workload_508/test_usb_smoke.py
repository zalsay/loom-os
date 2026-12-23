import asyncio
from dataclasses import replace
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import usb_smoke as smoke

w = smoke.wire
HOME = w.Receipt(w.HOME, w.APPLIED, w.EXIT, 11, 8, 3)
# Expected firmware receipts, kept independent of the host scenario table.
TRANSITIONS = {
    4: ((5, 9), (7, 10), (1, 11), 4),
    1: ((1, 12), None, (2, 13), 5),
    2: ((2, 14), None, (1, 15), 6),
    3: ((1, 16), (4, 17), (5, 18), 7),
}


class FakeBoard:
    def __init__(self):
        self.current = HOME
        self.pending = []
        self.calls = []
        self.log = {}
        self.frames = []
        self.uptime = 100
        self.installed = True
        self.bad_boot = False
        self.bad_ack = False
        self.fail_demo = False
        self.timeout = False
        self.drift = False

    async def status(self):
        self.uptime += 1
        return dict(device_id="board", boot_id=12 if self.bad_boot else 11, uptime_us=self.uptime,
                    crash_count=0, firmware_sha256=smoke.ELF, firmware_mode="normal")

    async def installation(self):
        return self.installed

    async def rpc(self, service, method, payload):
        assert (service, method) == (w.SERVICE, w.METHOD)
        if payload == w.QUERY:
            if self.pending:
                self.current = self.pending.pop(0)
            row = self.current
        else:
            schema, action, pad, boot, rev = struct.unpack("<BBHQI", payload)
            assert (schema, pad, boot, rev) == (1, 0, 11, self.current.revision)
            self.calls.append(action)
            assert self.log[["", "OPEN_DEMO", "BACK", "EXIT", "REOPEN"][action] + ".INTENT"]["max_calls"] == 1
            if self.timeout:
                raise TimeoutError("submission outcome unknown")
            queued, moving, done, ticket = TRANSITIONS[action]
            row = w.Receipt(queued[0], w.QUEUED, action, boot, queued[1], ticket)
            if moving is not None:
                self.pending.append(w.Receipt(moving[0], w.RUNNING, action, boot, moving[1], ticket))
            outcome = smoke.ACTION_FAILED if action == smoke.OPEN_DEMO and self.fail_demo else w.APPLIED
            self.pending.append(w.Receipt(done[0], outcome, action, boot, done[1], ticket))
            if self.bad_ack:
                row = replace(row, ticket=ticket - 1)
        return struct.pack("<BBBBQIII", 1, row.view, row.outcome, row.action, row.boot,
                           row.revision, row.ticket, 0)

    def journal(self, key, body):
        assert key not in self.log
        self.log[key] = body

    def checkpoint(self, key, row):
        self.frames.append(key)
        if self.drift and key == "OPEN_DEMO":
            self.current = replace(row, revision=row.revision + 1)

    def run(self, baseline=HOME):
        return asyncio.run(smoke.cycle(baseline=baseline, device_id="board", uptime_floor=100,
            status=self.status, installed=self.installation, rpc=self.rpc, gate=lambda: None,
            journal=self.journal, checkpoint=self.checkpoint))


class SmokeTests(unittest.TestCase):
    def test_full_cycle(self):
        board = FakeBoard()
        self.assertEqual(board.run(), replace(HOME, revision=18, ticket=7))
        self.assertEqual(board.calls, [4, 1, 2, 3])
        self.assertEqual(board.frames, ["INITIAL", "REOPEN", "OPEN_DEMO", "BACK", "EXIT"])

    def test_reject_wrong_boot_installation_or_home(self):
        for setting, value in (("bad_boot", True), ("installed", False), ("current", replace(HOME, ticket=9))):
            with self.subTest(setting=setting):
                board = FakeBoard()
                setattr(board, setting, value)
                with self.assertRaises(w.VerificationError):
                    board.run()
                self.assertEqual(board.calls, [])

    def test_uncertain_or_stale_ack_stops_without_resend(self):
        for setting, expected in (("timeout", TimeoutError), ("bad_ack", w.VerificationError)):
            with self.subTest(setting=setting):
                board = FakeBoard()
                setattr(board, setting, True)
                with self.assertRaises(expected):
                    board.run()
                self.assertEqual(board.calls, [4])
                self.assertNotIn("REOPEN.APPLIED", board.log)

    def test_runtime_failure_preserved_at_demo(self):
        board = FakeBoard()
        board.fail_demo = True
        with self.assertRaisesRegex(w.VerificationError, "self-test failed"):
            board.run()
        self.assertEqual(board.calls, [4, 1])
        self.assertEqual(board.log["OPEN_DEMO.FAILED"]["outcome"], smoke.ACTION_FAILED)

    def test_view_drifts_after_demo(self):
        board = FakeBoard()
        board.drift = True
        with self.assertRaisesRegex(w.VerificationError, "view changed"):
            board.run()
        self.assertEqual(board.calls, [4, 1])


if __name__ == "__main__":
    unittest.main()
