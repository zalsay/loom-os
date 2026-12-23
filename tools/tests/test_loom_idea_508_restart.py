import asyncio
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import loom_idea_508_restart as restart
from test_loom_idea_508_boot_report import DEVICE, NEW_BOOT, OLD_BOOT, status


OFF = dict(view=0, outcome=0, action=0, boot=NEW_BOOT, revision=0, ticket=0)
LAUNCHER = dict(OFF, view=1, revision=1)
HOME = dict(view=5, outcome=3, action=3, boot=OLD_BOOT, revision=28, ticket=11)


class RestartReadinessTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        timings = patch.multiple(restart, LAUNCHER_POLL_SECONDS=0.002, LAUNCHER_STABLE_SECONDS=0)
        timings.start()
        self.addCleanup(timings.stop)
        self.records = {}
        self.frames = []
        self.calls = 0
        self.reads = 0
        self.installs = 0
        self.boot = OLD_BOOT
        self.uptime = 50
        self.ack_error = None
        self.gate_limit = None
        self.post_boot = NEW_BOOT
        self.post_status = {}
        self.final_install = restart.proof.CONFIRMED_APP.copy()

    def gate(self, *_):
        if self.boot == NEW_BOOT and self.reads == self.gate_limit:
            raise ValueError("recording ended")

    def journal(self, key, value):
        self.assertNotIn(key, self.records)
        self.records[key] = value

    async def wait_pair(self, old, *, after):
        self.assertEqual(old, OLD_BOOT)
        return self.post_boot if after else OLD_BOOT

    async def take_status(self):
        self.uptime += 1
        row = status(self.boot, self.uptime)
        if self.boot == NEW_BOOT:
            row.update(self.post_status)
        return row

    async def installed(self):
        self.installs += 1
        return self.final_install if self.boot == NEW_BOOT else restart.proof.CONFIRMED_APP

    async def request_restart(self):
        self.assertEqual(self.records["RESTART.INTENT"]["max_calls"], 1)
        self.calls += 1
        self.boot, self.uptime = NEW_BOOT, 0
        if self.ack_error:
            raise self.ack_error
        return restart.DELAY

    async def checkpoint(self, name, receipt):
        self.frames.append((name, receipt))

    async def run_sequence(self, *receipts):
        async def query(boot):
            self.assertEqual(boot, self.boot)
            if boot == OLD_BOOT:
                return HOME
            item = receipts[min(self.reads, len(receipts) - 1)]
            self.reads += 1
            if isinstance(item, Exception):
                raise item
            return item

        return await restart.acceptance(dict(status=status(OLD_BOOT, 50), receipt=HOME),
            gate=self.gate, wait_pair=self.wait_pair, status=self.take_status, query=query,
            installed=self.installed, restart=self.request_restart,
            journal=self.journal, checkpoint=self.checkpoint)

    async def test_waits_through_off_then_requires_two_untouched_launcher_receipts(self):
        result = await self.run_sequence(OFF, OFF, LAUNCHER, LAUNCHER)
        self.assertTrue(result["launcher_auto_started"])
        self.assertTrue(result["restart_acknowledged"])
        self.assertEqual(self.records["AFTER.STATUS"]["device_id"], DEVICE)
        self.assertEqual(self.records["LAUNCHER.PROBE-001"], OFF)
        self.assertEqual(self.records["LAUNCHER.PROBE-002"], OFF)
        self.assertEqual(self.records["LAUNCHER.READ"], LAUNCHER)
        self.assertEqual(self.records["LAUNCHER.RECHECK"], LAUNCHER)
        self.assertTrue(self.records["INSTALLATION.READ"]["confirmed"])
        self.assertEqual(self.frames, [("HOME", HOME), ("POST-BOOT", None), ("LAUNCHER", LAUNCHER)])
        self.assertEqual((self.calls, self.reads, self.installs), (1, 4, 2))

    async def test_immediate_launcher_needs_no_polling(self):
        await self.run_sequence(LAUNCHER)
        self.assertEqual(self.reads, 2)
        self.assertNotIn("LAUNCHER.PROBE-001", self.records)

    async def test_only_exact_off_may_repeat(self):
        for change in ({"boot": OLD_BOOT}, {"view": 6}, {"view": 5}, {"revision": 1},
                       {"ticket": 1}, {"action": 3}, {"outcome": 3}, {"ticket": False},
                       {"unknown": 0}):
            with self.subTest(change=change):
                receipts = {}
                unexpected = dict(OFF, **change)
                async def query(_):
                    if receipts:
                        self.fail("unexpected state was queried again")
                    return unexpected

                with self.assertRaisesRegex(ValueError, "unexpected Launcher startup receipt"):
                    await restart.wait_launcher(NEW_BOOT, gate=lambda: None, query=query,
                                                journal=receipts.__setitem__)
                self.assertEqual(receipts, {"LAUNCHER.PROBE-001": unexpected})

    async def test_persistent_off_times_out_without_resend(self):
        with patch.object(restart, "LAUNCHER_READY_SECONDS", 0.03):
            with self.assertRaisesRegex(ValueError, "Launcher did not become ready"):
                await self.run_sequence(OFF)
        self.assertEqual(self.calls, 1)
        self.assertGreaterEqual(self.reads, 1)
        self.assertEqual(self.installs, 1)
        self.assertNotIn("LAUNCHER.READ", self.records)

    async def test_stalled_query_is_cancelled_at_readiness_deadline(self):
        async def stalled(_):
            await asyncio.Event().wait()

        with patch.object(restart, "LAUNCHER_READY_SECONDS", 0.03):
            with self.assertRaisesRegex(ValueError, "Launcher did not become ready"):
                await asyncio.wait_for(restart.wait_launcher(NEW_BOOT, gate=lambda: None, query=stalled,
                                       journal=self.journal), 1)
        self.assertFalse(self.records)

    async def test_recording_gate_failure_stops_polling(self):
        self.gate_limit = 1
        with self.assertRaisesRegex(ValueError, "recording ended"):
            await self.run_sequence(OFF, LAUNCHER)
        self.assertEqual((self.calls, self.reads), (1, 1))
        self.assertNotIn("LAUNCHER.READ", self.records)

    async def test_read_error_does_not_retry_or_resend(self):
        with self.assertRaisesRegex(ConnectionError, "link lost"):
            await self.run_sequence(ConnectionError("link lost"), LAUNCHER)
        self.assertEqual((self.calls, self.reads), (1, 1))

    async def test_usb_reconnect_without_a_new_boot_is_not_accepted(self):
        self.post_boot = OLD_BOOT
        with self.assertRaisesRegex(ValueError, "expected a new Boot ID"):
            await self.run_sequence(LAUNCHER)
        self.assertEqual((self.calls, self.reads), (1, 0))

    async def test_status_identity_change_stops_before_launcher_queries(self):
        self.post_status = {"crash_count": 1}
        with self.assertRaisesRegex(ValueError, "wrong board, mode, image, or crash count"):
            await self.run_sequence(LAUNCHER)
        self.assertEqual((self.calls, self.reads), (1, 0))

    async def test_launcher_must_stay_untouched_for_second_read(self):
        with self.assertRaisesRegex(ValueError, "second untouched Launcher"):
            await self.run_sequence(OFF, LAUNCHER, dict(LAUNCHER, revision=2))
        self.assertEqual((self.calls, self.reads), (1, 3))

    async def test_installation_still_must_be_confirmed(self):
        self.final_install["running"] = "recovery"
        with self.assertRaisesRegex(ValueError, "confirmed main_app or progressing uptime"):
            await self.run_sequence(OFF, LAUNCHER)
        self.assertEqual((self.calls, self.reads, self.installs), (1, 3, 2))

    async def test_uncertain_ack_remains_uncertain_even_with_launcher(self):
        self.ack_error = TimeoutError("no ack")
        result = await self.run_sequence(OFF, LAUNCHER)
        self.assertTrue(result["launcher_auto_started"])
        self.assertFalse(result["restart_acknowledged"])
        self.assertEqual(self.calls, 1)


if __name__ == "__main__":
    unittest.main()
