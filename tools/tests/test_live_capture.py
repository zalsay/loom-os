import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

SCRIPT = Path(__file__).resolve().parents[1] / "live_capture.py"
spec = importlib.util.spec_from_file_location("live_capture", SCRIPT)
capture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(capture)


class CaptureTests(unittest.TestCase):
    def test_camera_video_only_finite_no_overwrite(self):
        argv = capture.camera_argv("ffmpeg", "rtsp://10.0.0.13:554/stream1", 30, "out.mp4", "progress")
        self.assertIn("-an", argv)
        self.assertIn("-n", argv)
        self.assertNotIn("-y", argv)
        self.assertEqual(argv[argv.index("-allowed_media_types") + 1], "video")
        self.assertEqual(argv[argv.index("-t") + 1], "30")
        self.assertEqual(argv[argv.index("-c:v") + 1], "copy")

    def test_camera_target_cannot_drift(self):
        for uri in ("rtsp://10.0.0.14/stream1", "rtsp://user:secret@10.0.0.13:554/stream1", "file:///tmp/a"):
            with self.assertRaises(ValueError):
                capture.camera_argv("ffmpeg", uri, 30, "out", "progress")

    def test_avfoundation_is_local_video_only_finite_and_non_overwriting(self):
        argv = capture.camera_argv("ffmpeg", None, 30, "MAC-camera.mp4", "MAC-progress.txt",
                                   source="avfoundation", camera_index=2,
                                   camera_name="FaceTime HD Camera", video_size="1280x720", framerate=30)
        self.assertEqual(argv[argv.index("-f") + 1], "avfoundation")
        self.assertEqual(argv[argv.index("-i") + 1], "2:none")
        self.assertEqual(argv[argv.index("-video_size") + 1], "1280x720")
        self.assertEqual(argv[argv.index("-framerate") + 1], "30")
        self.assertEqual(argv[argv.index("-c:v") + 1], "libx264")
        self.assertEqual(argv[argv.index("-threads") + 1], "2")
        self.assertEqual(argv[argv.index("-pix_fmt") + 1], "yuv420p")
        self.assertEqual(argv[argv.index("-t") + 1], "30")
        self.assertEqual(argv[argv.index("-progress") + 1], "MAC-progress.txt")
        self.assertIn("-an", argv)
        self.assertIn("-n", argv)
        self.assertNotIn("-y", argv)
        self.assertNotIn("-rtsp_transport", argv)
        self.assertNotIn("-timeout", argv)
        self.assertNotIn("http://", " ".join(argv))
        self.assertNotIn("FaceTime HD Camera", argv)

    def test_avfoundation_requires_explicit_safe_enumerated_parameters(self):
        good = {"seconds": 30, "window_id": 123, "window_title": "Loom test", "question": "双路录像？",
                "ffmpeg": str(SCRIPT), "task": ["python3", "-V"], "camera_source": "avfoundation",
                "camera_index": 2, "camera_name": "FaceTime HD Camera", "video_size": "1280x720",
                "framerate": 30}
        capture.validate_config(good)
        for changes in ({"camera_index": -1}, {"camera_index": "2"}, {"camera_index": True},
                        {"camera_name": ""}, {"camera_name": "camera\nname"},
                        {"camera_name": "Capture screen 0"},
                        {"video_size": "1280x720 -i foo"}, {"video_size": "99999x720"},
                        {"framerate": 0}, {"framerate": 121}, {"framerate": float("nan")},
                        {"framerate": "30"}, {"camera_source": "auto"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                capture.validate_config(dict(good, **changes))

    def test_camera_branch_names_and_metadata_are_explicit(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            self.assertEqual(capture.camera_recording_paths("avfoundation", folder),
                             (folder / "MAC-camera.mp4", folder / "MAC-progress.txt"))
            self.assertEqual(capture.camera_recording_paths("tp_rtsp", folder),
                             (folder / "TP-camera.mp4", folder / "TP-progress.txt"))
        mac = capture.camera_recording_metadata({"camera_source": "avfoundation", "camera_index": 2,
                                                 "camera_name": "FaceTime HD Camera", "video_size": "1280x720",
                                                 "framerate": 30})
        self.assertIn("no ONVIF/RTSP/network access", mac["camera_mode"])
        self.assertEqual(mac["camera_device"]["audio_index"], "none")
        self.assertEqual(mac["camera_device"]["video_index"], 2)
        old = capture.camera_recording_metadata({})
        self.assertEqual(old["camera_source"], "tp_rtsp")
        self.assertEqual(old["camera_mode"], "local RTSP recording, not SD recording")

    def test_quicktime_window_config_is_distinct_exact_and_device_specific(self):
        good = {"seconds": 30, "window_id": 703, "window_title": "Loom test", "question": "镜头画面？",
                "ffmpeg": str(SCRIPT), "task": ["python3", "-V"], "camera_source": "quicktime_window",
                "camera_window_id": 2151, "camera_window_title": "录影",
                "camera_window_owner": "QuickTime Player", "camera_name": "FaceTime高清相机"}
        capture.validate_config(good)
        for changes in ({"camera_window_id": 0}, {"camera_window_id": 703},
                        {"camera_window_id": "2151"}, {"camera_window_title": "录制"},
                        {"camera_window_owner": "Otty"}, {"camera_name": "Capture screen 0"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                capture.validate_config(dict(good, **changes))

    def test_quicktime_window_uses_finite_video_only_screencapture_and_mov_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            camera, progress = capture.camera_recording_paths("quicktime_window", folder)
            self.assertEqual(camera, folder / "MAC-camera.mov")
            self.assertIsNone(progress)
        argv = capture.window_argv(2151, 30, "MAC-camera.mov")
        self.assertEqual(argv[argv.index("-l") + 1], "2151")
        self.assertEqual(argv[argv.index("-V") + 1], "30")
        self.assertEqual(argv[-1], "MAC-camera.mov")
        self.assertNotIn("-g", argv)
        self.assertNotIn("-G", argv)
        self.assertNotIn("-R", argv)
        self.assertNotIn("-i", argv)
        meta = capture.camera_recording_metadata({"camera_source": "quicktime_window", "camera_index": 0,
                                                  "camera_name": "FaceTime高清相机", "camera_window_id": 2151,
                                                  "camera_window_title": "录影", "camera_window_owner": "QuickTime Player"})
        self.assertEqual(meta["camera_source"], "quicktime_window")
        self.assertIn("preview window image", meta["camera_mode"])
        self.assertIn("no audio", meta["camera_mode"])
        self.assertIn("not native camera stream", meta["camera_mode"])
        self.assertFalse(meta["camera_device"]["audio"])

    def test_replaykit_readiness_is_bound_to_each_recorder_pid(self):
        lines = ["screencapture[703:abc] recordingOutputTimerDidUpdate",
                 "screencapture[2151:def] recordingOutputTimerDidUpdate"]
        self.assertTrue(capture.recorder_ready_from_log(703, lines))
        self.assertTrue(capture.recorder_ready_from_log(2151, lines))
        self.assertFalse(capture.recorder_ready_from_log(9, lines))

    def test_window_only_no_audio(self):
        argv = capture.window_argv(123, 30, "out.mov")
        self.assertEqual(argv[argv.index("-l") + 1], "123")
        self.assertEqual(argv[argv.index("-V") + 1], "30")
        self.assertNotIn("-g", argv)
        self.assertNotIn("-G", argv)
        self.assertNotIn("-R", argv)

    def test_parse_media(self):
        m = capture.metadata("Duration: 00:00:30.01\n Stream #0:0: Video: h264 (Main), yuv420p, 1280x720, 25 fps\n")
        self.assertEqual(m["width"], 1280)
        self.assertEqual(m["duration"], 30.01)
        self.assertFalse(m["audio"])
        self.assertTrue(capture.metadata("Duration: 00:00:30.01\nVideo: h264, 1280x720, 25 fps\nStream #0:1: Audio: aac")["audio"])

    def test_invalid_media(self):
        for text in ("", "Duration: N/A\nVideo: h264", "Duration: 00:00:01.00\nVideo: h264"):
            with self.assertRaises(ValueError):
                capture.metadata(text)

    def test_config_bounds_and_argv(self):
        c = {"seconds": 30, "window_id": 123, "window_title": "Loom test", "question": "双路录像？", "ffmpeg": str(SCRIPT), "task": ["python3", "-V"]}
        capture.validate_config(c)
        capture.validate_config(dict(c, preserve_screen_source=True))
        for changes in ({"seconds": 0}, {"seconds": 601}, {"task": "echo unsafe"}, {"window_id": 0}, {"window_title": "Otty"}):
            with self.assertRaises(ValueError):
                capture.validate_config(dict(c, **changes))
        for value in ("true", 1, None):
            with self.assertRaises(ValueError):
                capture.validate_config(dict(c, preserve_screen_source=value))

    def test_preserve_screen_source_skips_automatic_compression_only_when_enabled(self):
        state = {"status": "media-validated", "recordings": {"formal": {"screen": {"decode": "PASS"}}}}
        self.assertTrue(capture.should_start_screen_compression({}, state))
        self.assertTrue(capture.should_start_screen_compression({"preserve_screen_source": False}, state))
        self.assertTrue(capture.should_start_screen_compression({}, dict(state, status="task-failed")))
        self.assertFalse(capture.should_start_screen_compression({"preserve_screen_source": True}, state))
        self.assertFalse(capture.should_start_screen_compression({}, dict(state, status="failed")))

    def test_preserve_screen_source_is_recorded_accurately_in_operation_notes(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(capture, "REPO", Path(tmp).resolve()):
            root = Path(tmp) / "执行记录" / "preserve-source"
            session = capture.Session(root)
            session.state["config"] = {"preserve_screen_source": True, "question": "原片保留？"}
            session.write_state()
            note = (root / "操作说明.md").read_text()
            self.assertIn("preserve_screen_source=true", note)
            self.assertIn("窗口 MOV（含短测和 QuickTime 相机预览）", note)
            self.assertIn("不启动自动转码或删除", note)
            self.assertNotIn("不长期保留原片", note)

    def test_default_operation_notes_describe_mp4_and_verified_mov_cleanup(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(capture, "REPO", Path(tmp).resolve()):
            session = capture.Session(Path(tmp) / "执行记录" / "default-mp4")
            note = (session.root / "操作说明.md").read_text()
            for text in ("默认自动转码", "压缩素材/MAC-camera.mp4", "压缩素材/preflight/",
                         "自动删除对应 MOV", "转码失败保留对应 MOV"):
                self.assertIn(text, note)

    def test_setup_timeout_before_config_is_reported_without_masking_original_error(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(capture, "REPO", Path(tmp).resolve()), \
                patch.object(capture, "wait_flag", side_effect=TimeoutError("setup flag timed out")):
            session = capture.Session(Path(tmp) / "执行记录" / "setup-timeout")
            self.assertEqual(session.execute(), 1)
            self.assertEqual(session.state["status"], "failed")
            self.assertIn("setup flag timed out", session.state["error"])
            self.assertNotIn("AttributeError", session.state["error"])

    def test_session_refuses_outside_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                capture.Session(Path(tmp))

    def test_no_session_reuse_or_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(capture, "REPO", Path(tmp).resolve()):
            root = Path(tmp) / "执行记录" / "unique-test"
            capture.Session(root)
            before = (root / "session.json").read_bytes()
            with self.assertRaises(FileExistsError):
                capture.Session(root)
            self.assertEqual((root / "session.json").read_bytes(), before)

    def test_finished_task_passes(self):
        task = Mock(returncode=0)
        task.poll.return_value = 0
        self.assertEqual(capture.await_task(task, [], 1), 0)

    def test_task_stops_when_recorder_ends(self):
        task = Mock()
        task.poll.return_value = None
        recorder = Mock()
        recorder.poll.return_value = 1
        with patch.object(capture, "stop_owned") as stop:
            self.assertEqual(capture.await_task(task, [recorder], 1), "RECORDER_ENDED")
            stop.assert_called_once_with(task)

    def test_task_timeout_stops_only_own_task(self):
        task = Mock()
        task.poll.return_value = None
        with patch.object(capture, "stop_owned") as stop:
            self.assertEqual(capture.await_task(task, [], 0), "TIMEOUT")
            stop.assert_called_once_with(task)


if __name__ == "__main__":
    unittest.main()
