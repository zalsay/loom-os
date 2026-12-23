import json
from pathlib import Path
import tempfile
import unittest

import mosaico_sim_observation as observation


class ObservationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "GUI.json"
        self.expected = dict(session_id="synthetic", challenge="test-only", bundle_sha256="a"*64)
        self.note = dict(self.expected, source=observation.SOURCE,
                         observed_lines=observation.LINES,
                         actions=dict(open=1, back=1, settings=1, home=1), exit_code=0,
                         chinese_settings_readable=True, Run_reenabled=True, Stop_disabled=True,
                         automatic_return=True, Stop_clicked=False, physical_device_requests=0,
                         cleanup_warning="active_screen_deleted_upstream_unfixed")

    def write(self, note=None):
        self.path.write_text(json.dumps(self.note if note is None else note))

    def test_current_observation(self):
        self.write()
        value = observation.wait_for_observation(self.path, self.expected, 5, lambda: None, clock=lambda: 1)
        self.assertTrue(value["consumed_before_deadline"])
        self.assertFalse(value["evidence"]["production_runtime_verified"])
        self.assertFalse(value["evidence"]["cleanup_warning_fixed"])

    def test_wrong_identity_each_field(self):
        for key in self.expected:
            with self.subTest(key=key), self.assertRaises(ValueError):
                observation.validate(dict(self.note, **{key: "old"}), self.expected)

    def test_missing_or_reordered_lines(self):
        for lines in ([], list(reversed(observation.LINES)), observation.LINES[:-1]):
            with self.subTest(lines=lines), self.assertRaises(ValueError):
                observation.validate(dict(self.note, observed_lines=lines), self.expected)

    def test_every_visible_state_required(self):
        for key in ("chinese_settings_readable", "Run_reenabled", "Stop_disabled", "automatic_return"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                observation.validate(dict(self.note, **{key: False}), self.expected)

    def test_failed_exit_or_stop_or_hidden_warning_rejected(self):
        for patch in ({"exit_code": True}, {"exit_code": 1}, {"Stop_clicked": True},
                      {"cleanup_warning": "fixed"}, {"physical_device_requests": 1},
                      {"physical_device_requests": False},
                      {"actions": dict(open=True, back=1, settings=1, home=1)},
                      {"actions": dict(open=2, back=1, settings=1, home=1)}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                observation.validate(dict(self.note, **patch), self.expected)

    def test_late_file_never_consumed(self):
        self.write()
        self.assertEqual(observation.wait_for_observation(
            self.path, self.expected, 5, lambda: self.fail("late guard"), clock=lambda: 5),
            dict(status="ui_deadline_not_verified", evidence={}))

    def test_expiry_during_guard(self):
        self.write()
        ticks = iter([1, 5])
        value = observation.wait_for_observation(self.path, self.expected, 5,
            lambda: None, clock=lambda: next(ticks))
        self.assertEqual(value["status"], "ui_deadline_not_verified")

    def test_missing_file_times_out(self):
        now = [0]
        def pause(seconds): now[0] += seconds
        self.assertEqual(observation.wait_for_observation(self.path, self.expected, .3,
            lambda: None, clock=lambda: now[0], pause=pause)["status"], "ui_deadline_not_verified")

    def test_guard_failure_not_success(self):
        self.write()
        def fail(): raise RuntimeError("recording ended")
        with self.assertRaises(RuntimeError):
            observation.wait_for_observation(self.path, self.expected, 5, fail, clock=lambda: 1)

    def test_symlink_and_nonregular_rejected(self):
        target = self.path.with_name("target")
        target.write_text("{}")
        self.path.symlink_to(target)
        with self.assertRaises(OSError): observation.read_note(self.path)

    def test_duplicate_keys_and_oversized_and_invalid_json_rejected(self):
        for value in ('{"x":1,"x":2}', 'x'*16385, '{'):
            self.path.write_text(value)
            with self.subTest(value=value[:10]), self.assertRaises(ValueError):
                observation.read_note(self.path)


if __name__ == "__main__": unittest.main()
