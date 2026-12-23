from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import loom_idea_508_boot_report as report


DEVICE = "c" * 32
OLD_BOOT = 13501287052566261887
NEW_BOOT = OLD_BOOT + 1  # Must compare as integers, not floats.


def status(boot, uptime, *, mode="normal", elf=report.ELF_508, version="0.1.0"):
    return dict(report.BOARD, device_id=DEVICE, boot_id=boot, uptime_us=uptime, crash_count=0,
                firmware_mode=mode, firmware_sha256=elf, app_version=version)


class BootEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.home = dict(status=status(OLD_BOOT, 100000), receipt=dict(
            view=5, outcome=3, action=3, revision=28, ticket=11, boot=OLD_BOOT))
        self.vibe = dict(status=status(OLD_BOOT, 50, mode="recovery", elf=report.VIBE_041, version="0.4.1"))
        self.first = status(NEW_BOOT, 20)
        self.launcher = dict(view=1, outcome=0, action=0, boot=NEW_BOOT, revision=1, ticket=0)
        self.again = self.launcher.copy()
        self.install = dict(confirmed=True, read_only=True, state=report.CONFIRMED_APP.copy(),
                            post_status=status(NEW_BOOT, 100))

    def same_image(self):
        return report.correlate(self.home, self.first, self.launcher, self.install,
                                same_image=True, launcher_again=self.again)

    def test_distinguishes_recovery_transition_from_same_installed_image(self):
        result = report.correlate(self.vibe, self.first, self.launcher, self.install)
        self.assertEqual(result["transition"], "retained_vibe_to_508")
        result = self.same_image()
        self.assertEqual(result["transition"], "same_508_image")
        self.assertTrue(result["launcher_auto_started"])
        self.assertEqual(result["restart_cause"], "not_inferred")
        self.assertEqual(result["runtime_demo"], "not_tested")
        with self.assertRaisesRegex(ValueError, "wrong board, mode, image"):
            report.correlate(self.vibe, self.first, self.launcher, self.install,
                             same_image=True, launcher_again=self.again)

    def test_rejects_old_boot_or_different_board(self):
        for field, value in (("boot_id", OLD_BOOT), ("device_id", "b" * 32)):
            with self.subTest(field=field):
                original = self.first.copy()
                self.first[field] = value
                with self.assertRaisesRegex(ValueError, "same board and a new Boot ID"):
                    self.same_image()
                self.first = original

    def test_rejects_post_action_or_changed_launcher(self):
        for changes in (dict(ticket=1), dict(revision=2), dict(view=2), dict(ticket=False)):
            with self.subTest(changes=changes):
                original = self.launcher.copy()
                self.launcher.update(changes)
                with self.assertRaisesRegex(ValueError, "untouched Launcher"):
                    self.same_image()
                self.launcher = original
        self.again["revision"] = 2
        with self.assertRaisesRegex(ValueError, "second untouched Launcher"):
            self.same_image()

    def test_rejects_wrong_image_crash_fallback_or_stalled_uptime(self):
        for key, test_data in (("firmware_sha256", "b" * 64), ("crash_count", 1),
                               ("firmware_mode", "recovery")):
            with self.subTest(key=key):
                original = self.first.copy()
                self.first[key] = test_data
                with self.assertRaisesRegex(ValueError, "wrong board, mode, image"):
                    self.same_image()
                self.first = original
        for state_changes, post_changes in (({"next": "vibe_mode"}, {}), ({}, {"uptime_us": 20}),
                                             ({}, {"boot_id": OLD_BOOT})):
            with self.subTest(state=state_changes, post=post_changes):
                original = deepcopy(self.install)
                self.install["state"].update(state_changes)
                self.install["post_status"].update(post_changes)
                with self.assertRaisesRegex(ValueError, "confirmed main_app or progressing uptime"):
                    self.same_image()
                self.install = original


if __name__ == "__main__":
    unittest.main()
