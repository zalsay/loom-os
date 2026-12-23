import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import live_capture_split as split


class SplitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = self.enterContext(tempfile.TemporaryDirectory())
        repo = Path(self.tmp).resolve()
        self.root = repo / "执行记录" / "test"
        self.root.mkdir(parents=True)
        self.enterContext(patch.object(split.capture, "REPO", repo))
        self.enterContext(patch.object(split, "baseline", return_value={"head": "demo"}))
        self.enterContext(patch.object(split.capture, "wait_flag", side_effect=AssertionError("must not poll")))
        self.enterContext(patch.object(split.SplitSession, "verify_capture_windows"))
        self.enterContext(patch.object(split.SplitSession, "pair", autospec=True, side_effect=self.fake_pair))
        self.enterContext(patch.object(split.SplitSession, "start_screen_compression"))
        self.npy = ["/fixed/test"]
        self.events = []
        self.config = {
            "seconds": 60, "window_id": 133, "window_title": "Loom test",
            "question": "workflow", "ffmpeg": str(repo / "ffmpeg"), "task": self.npy,
            "camera_source": "quicktime_window", "camera_window_id": 100,
            "camera_window_title": "录影", "camera_window_owner": "QuickTime Player",
            "camera_name": "FaceTime高清相机", "audio": False, "preserve_screen_source": False,
        }
        (repo / "ffmpeg").touch()
        self.put("setup.json", self.config)

    def put(self, name, data):
        (self.root / name).write_text(json.dumps(data))

    def get(self, name):
        return json.loads((self.root / name).read_bytes())

    def fake_pair(self, obj, label, duration, uri, task=False):
        self.events.append((label, task, obj.c["camera_window_id"]))
        self.assertIsNone(uri)
        if task:
            self.assertEqual(duration, 60)
            obj.state["recordings"][label] = {"task_exit": 0}
            return
        self.assertEqual(duration, 8)
        folder = self.root / "preflight"
        folder.mkdir()
        row = {"requested_seconds": 8, "recorder_exits": [0, 0], "files": split.MOVS,
               "camera_device": {"window_id": obj.c["camera_window_id"]}}
        for role, name in split.MOVS.items():
            p = self.root / name
            p.write_bytes(b"synthetic source")
            row[role] = {**split.fingerprint(p), "audio": False, "decode": "PASS"}
        for n in split.FRAMES:
            (folder / n).write_text(n)
        obj.state["recordings"][label] = row

    def short(self):
        self.assertEqual(split.SplitSession.short(self.root, self.npy, lambda: None), 0)
        self.assertEqual(self.get("session.json")["status"], split.SHORT_COMPLETE)

    def review(self, **changes):
        self.put("FORMAL.REVIEW.json", {
            "session_id": self.root.name,
            "preflight_session_sha256": split.fingerprint(self.root / "session.json")["sha256"],
            "preflight_quicktime_exited": True, "preflight_camera_window_id": 100,
            "formal_camera_window_id": 101,
            "preflight_frames": {n: split.fingerprint(self.root / "preflight" / n)["sha256"] for n in split.FRAMES},
            **changes,
        })

    def formal(self):
        return split.SplitSession.formal(self.root, self.npy, lambda: None)

    def test_short_returns_without_review_or_formal_dispatch(self):
        self.short()
        self.assertEqual(self.events, [("preflight", False, 100)])
        self.assertFalse((self.root / "formal.lock").exists())
        self.assertFalse((self.root / "FORMAL.REVIEW.json").exists())

    def test_formal_after_long_gap_and_replay_rejected(self):
        self.short()
        state = self.get("session.json")
        state["preflight_finished_at"] = "2000-01-01T00:00:00+00:00"
        self.put("session.json", state)
        self.review()
        self.assertEqual(self.formal(), 0)
        self.assertEqual(self.get("session.json")["status"], "media-validated")
        with self.assertRaisesRegex(ValueError, "not a completed short"):
            self.formal()
        self.assertEqual(self.events, [("preflight", False, 100), ("formal", True, 101)])

    def test_missing_review(self):
        self.short()
        with self.assertRaises(FileNotFoundError):
            self.formal()
        self.assertFalse((self.root / "formal.lock").exists())

    def test_review_rejects_other_session_snapshot(self):
        self.short()
        self.review(preflight_session_sha256="0" * 64)
        with self.assertRaisesRegex(ValueError, "review does not match"):
            self.formal()

    def test_reuse_of_camera_window_rejected(self):
        self.short()
        self.review(formal_camera_window_id=100)
        with self.assertRaisesRegex(ValueError, "fresh window"):
            self.formal()

    def test_frame_tampering_rejected(self):
        self.short()
        self.review()
        (self.root / "preflight" / "OTTY-screen-1.jpg").write_text("different")
        with self.assertRaisesRegex(ValueError, "changed review frame"):
            self.formal()

    def test_source_tampering_rejected(self):
        self.short()
        self.review()
        (self.root / split.MOVS["camera"]).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "changed short media"):
            self.formal()

    def test_altered_argv_rejected(self):
        self.short()
        self.review()
        self.put("setup.json", {**self.config, "task": ["/not-the-task"]})
        with self.assertRaisesRegex(ValueError, "unexpected task"):
            self.formal()

    def test_workspace_drift_rejected(self):
        self.short()
        self.review()
        with patch.object(split, "baseline", return_value={"head": "another"}):
            with self.assertRaisesRegex(ValueError, "workspace drift"):
                self.formal()

    def test_formal_claim_is_exclusive(self):
        self.short()
        self.review()
        (self.root / "formal.lock").touch()
        with self.assertRaises(FileExistsError):
            self.formal()
        self.assertEqual(len(self.events), 1)

    def test_failed_formal_window_consumes_attempt_without_dispatch(self):
        self.short()
        self.review()
        with patch.object(split.SplitSession, "verify_capture_windows", side_effect=ValueError("wrong window")):
            self.assertEqual(self.formal(), 1)
        self.assertTrue((self.root / "formal.lock").exists())
        self.assertEqual(self.get("session.json")["status"], "failed")
        self.assertEqual(len(self.events), 1)
