import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import loom_idea_startup_evidence as evidence


ELF = "a1" * 32
DEVICE = "1a" * 16
BOOT = (1 << 63) + 1
LINE = "I (420) lua_lvgl_evt: launcher_startup_selftest_observed; not OTA acceptance\n"


class StartupEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.before = dict(device_id=DEVICE, boot_id=BOOT - 1, boot_id_text=str(BOOT - 1),
                           mode="develop", stale=False, firmware_mode="recovery")
        self.after = dict(self.before, boot_id=BOOT, boot_id_text=str(BOOT),
                          firmware_mode="normal", firmware_sha256=ELF, uptime_us=700_000)
        self.event = dict(kind="log", source="stdout", device_id=DEVICE, boot_id=BOOT,
                          monotonic_us=420_500, text=LINE, dropped_bytes=0, flags=0)

    def test_new_boot_same_device_and_full_elf_without_ota_authority(self):
        result = evidence.correlate(self.before, self.after, [self.event], ELF)
        # Assert the exact public schema, not substrings shared by synthetic IDs.
        self.assertEqual(result, {
            "launcher_startup_observed": True,
            "candidate_elf_sha256": ELF,
            "ota_acceptance_verified": False,
            "deployment_ready": False,
        })

    def test_wrong_board_and_old_boot_status(self):
        for delta in (dict(device_id="2b" * 16),
                      dict(boot_id=BOOT - 1, boot_id_text=str(BOOT - 1))):
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                evidence.correlate(self.before, {**self.after, **delta}, [self.event], ELF)

    def test_wrong_truncated_build_and_non_live_status(self):
        for delta in (dict(firmware_sha256="b2" * 32), dict(firmware_sha256=ELF[:16]),
                      dict(firmware_mode="recovery"), dict(stale=True), dict(mode="observe")):
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                evidence.correlate(self.before, {**self.after, **delta}, [self.event], ELF)
        with self.assertRaises(ValueError):
            evidence.correlate(self.before, self.after, [self.event], ELF[:16])

    def test_boot_id_must_retain_precision(self):
        for bad in (float(BOOT), str(BOOT), True, 0, 1 << 64, BOOT - 1):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                evidence.correlate(self.before, dict(self.after, boot_id=bad), [self.event], ELF)

    def test_wrong_board_old_boot_raw_console_and_unbound_records(self):
        for delta in (dict(device_id="2b" * 16), dict(boot_id=BOOT - 1), dict(boot_id=None),
                      dict(source="console"), dict(kind="console_raw")):
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                evidence.correlate(self.before, self.after, [{**self.event, **delta}], ELF)

    def test_no_substring_partial_line_duplicate_or_healthy_substitution(self):
        for events in (
            [],
            [dict(self.event, text=LINE.strip())],
            [dict(self.event, text="prefix " + LINE)],
            [dict(self.event, text=LINE.replace("lua_lvgl_evt", "other"))],
            [dict(self.event, text="HEALTHY\n")],
            [self.event, self.event],
        ):
            with self.subTest(events=events), self.assertRaises(ValueError):
                evidence.correlate(self.before, self.after, events, ELF)

    def test_future_event_or_missing_timestamp_rejected(self):
        for stamp in (700_001, None, True, 0):
            with self.subTest(stamp=stamp), self.assertRaises(ValueError):
                evidence.correlate(self.before, self.after, [dict(self.event, monotonic_us=stamp)], ELF)

    def test_cli_uses_saved_raw_json_preserving_u64(self):
        with tempfile.TemporaryDirectory() as directory:
            files = [Path(directory) / name for name in ("before.json", "after.json", "logs.json")]
            for path, value in zip(files, [self.before, self.after, [self.event]]):
                path.write_text(json.dumps(value), encoding="utf-8")
            with patch.object(sys, "argv", ["evidence", "--elf-sha256", ELF, *map(str, files)]):
                with contextlib.redirect_stdout(io.StringIO()) as out:
                    evidence.main()
            self.assertTrue(json.loads(out.getvalue())["launcher_startup_observed"])

    def test_json_limits_and_duplicate_key_rejection(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.json"
            for text in ('{"boot_id":1,"boot_id":2}', " " * (evidence.MAX_INPUT + 1)):
                path.write_text(text, encoding="utf-8")
                with self.assertRaises(ValueError):
                    evidence.load_json(path)
