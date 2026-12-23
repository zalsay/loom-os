from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import shutil
import struct
import sys
import tempfile
import unittest
from types import ModuleType
from unittest.mock import AsyncMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import loom_idea_smoke as smoke
from live_capture_split import MOVS


class DeveloperSmokeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.archive = Path(tmp.name).resolve()
        self.prior = self.archive / smoke.REFERENCE
        self.prior.mkdir()
        reference = smoke.ARCHIVE / smoke.REFERENCE
        for path in reference.glob("*.json"):
            shutil.copyfile(path, self.prior / path.name)
        archive_patch = patch.object(smoke, "ARCHIVE", self.archive)
        archive_patch.start()
        self.addCleanup(archive_patch.stop)
        self.root = smoke.session_path("fixture-next-508")
        smoke.prepare(self.root, self.prior, 133, 1001, Path(sys.executable))
        self.plan, self.cfg = smoke.plan_for(self.root)

    def update(self, root, name, update):
        path = root / name
        data = json.loads(path.read_bytes())
        update(data)
        path.write_text(json.dumps(data))

    def short_fixture(self):
        folder = self.root / "preflight"
        folder.mkdir()
        (self.root / "session.lock").touch()
        for name in smoke.FRAMES:
            (folder / name).write_bytes(b"fixture frame")
        short = dict(requested_seconds=8, recorder_exits=[0, 0], files=MOVS,
                     camera_device={"window_id": 1001})
        for role, rel in short["files"].items():
            path = self.root / rel
            path.write_bytes(b"fixture movie")
            short[role] = dict(decode="PASS", audio=False, **smoke.fingerprint(path))
        smoke.write(self.root, "session.json", dict(session_id=self.root.name, status="preflight-complete",
                    config=self.cfg, recordings={"preflight": short}))

    def authorize_fixture(self):
        self.short_fixture()
        auth = smoke.record_review(self.root, self.cfg, 1002)
        return auth, smoke.confirmation(auth)

    def active_fixture(self):
        auth, _ = self.authorize_fixture()
        smoke.write(self.root, "AUTHORIZATION.json", auth)
        (self.root / "formal.lock").touch()
        now = datetime.now(timezone.utc)
        formal = dict(started_at=(now - timedelta(seconds=2)).isoformat(),
                      both_ready_at=(now - timedelta(seconds=1)).isoformat(), task_started_at=now.isoformat(),
                      screen_pid=21, camera_pid=22, ready_screencapture_pids=[21, 22],
                      requested_seconds=smoke.SECONDS, files={"screen": "原始素材/OTTY-screen.mov",
                                                             "camera": "原始素材/MAC-camera.mov"})
        self.update(self.root, "session.json", lambda state: state.update(
            status="recording", formal_config={**self.cfg, "camera_window_id": 1002},
            preflight_review=smoke.read(self.root, "FORMAL.REVIEW.json"),
            recordings={**state["recordings"], "formal": formal}))

    def test_plan_is_local_and_cannot_overwrite_previous_session(self):
        self.assertEqual(self.plan["baseline"]["receipt"]["ticket"], 7)
        self.assertEqual(self.plan["actions"], ["REOPEN", "OPEN_DEMO", "BACK", "EXIT"])
        self.assertEqual({p.name for p in self.root.iterdir()}, {"setup.json", "PLAN.json"})
        with self.assertRaises(FileExistsError):
            smoke.prepare(self.root, self.prior, 133, 1001, Path(sys.executable))
        with self.assertRaises(ValueError):
            smoke.session_path("../another-session")

    def test_report_requires_all_same_boot_receipts(self):
        self.assertEqual(smoke.report(self.prior)["receipt"]["revision"], 18)
        self.update(self.prior, "BACK.BOARD.json", lambda row: row.update(boot_id=1))
        with self.assertRaisesRegex(ValueError, "board status mismatch: BACK"):
            smoke.report(self.prior)

    def test_modified_plan_and_review_are_rejected(self):
        _, code = self.authorize_fixture()
        (self.root / "preflight/OTTY-screen-1.jpg").write_bytes(b"changed since review")
        with self.assertRaisesRegex(ValueError, "changed review frame"):
            smoke.formal(self.root, self.cfg, code)
        self.update(self.root, "setup.json", lambda value: value.update(window_id=555))
        with self.assertRaisesRegex(ValueError, "tools changed"):
            smoke.plan_for(self.root)

    def test_formal_requires_matching_confirmation_and_claims_once(self):
        _, code = self.authorize_fixture()
        with self.assertRaisesRegex(ValueError, "explicit confirmation"):
            smoke.formal(self.root, self.cfg, "old confirmation")
        self.assertFalse((self.root / "AUTHORIZATION.json").exists())
        with patch.object(smoke, "PYTHON", Path(sys.executable)), patch.object(smoke, "IRIS", self.archive), \
             patch.object(smoke, "check_otty"), patch.object(smoke.SplitSession, "formal", return_value=0) as capture:
            self.assertEqual(smoke.formal(self.root, self.cfg, code), 0)
            with self.assertRaisesRegex(ValueError, "consumed"):
                smoke.formal(self.root, self.cfg, code)
            capture.assert_called_once()

    def test_live_requires_both_recorders_with_exact_argv(self):
        self.active_fixture()
        with patch.object(smoke, "require_process_argv") as identity:
            smoke.recording_gate(self.root, self.cfg, 68)
            self.assertEqual([c.args[0] for c in identity.call_args_list], [21, 22])
            self.assertIn("1002", identity.call_args_list[1].args[1])
        self.update(self.root, "session.json",
                    lambda state: state["recordings"]["formal"].update(ready_screencapture_pids=[21]))
        board = AsyncMock()
        with self.assertRaisesRegex(ValueError, "not active"):
            smoke.execute(self.root, self.plan, self.cfg, board)
        board.assert_not_awaited()
        self.assertFalse((self.root / "attempt.lock").exists())

    def test_dispatch_failure_preserves_intent_and_never_retries(self):
        async def timeout(plan, gate, journal, checkpoint):
            journal("REOPEN.INTENT", {"receipt": plan["baseline"]["receipt"], "max_calls": 1})
            raise TimeoutError

        board = AsyncMock(side_effect=timeout)
        with patch.object(smoke, "recording_gate"):
            self.assertEqual(smoke.execute(self.root, self.plan, self.cfg, board), 1)
            with self.assertRaisesRegex(ValueError, "already has a result"):
                smoke.execute(self.root, self.plan, self.cfg, board)
        board.assert_awaited_once()
        self.assertEqual(smoke.read(self.root, "RESULT.json")["intents"], ["REOPEN"])
        self.assertEqual(smoke.read(self.root, "RESULT.json")["runtime_self_test"], "not_verified")

    def test_successful_dispatch_registers_a_complete_report(self):
        baseline = self.plan["baseline"]
        status = baseline["status"].copy()
        device, boot = status["device_id"], status["boot_id"]
        ports = {role: f"/dev/cu.usbmodem{device[-12:]}{suffix}" for role, suffix in (("control", 1), ("data", 3))}
        state = smoke.receipt(baseline["receipt"])
        submissions = []

        def descriptor(path):
            role = next(role for role, endpoint in ports.items() if path == endpoint)
            return dict(path=path, vid=0x303A, pid=0x4002, link_role=role,
                        product="Loom IDEA compile candidate", location="mock:usb", serial_number="mock")

        async def board_status(target):
            self.assertEqual(target, device)
            status["uptime_us"] += 1
            return status.copy()

        async def rpc(target, service, method, payload, *, deadline_ms):
            nonlocal state
            self.assertEqual((target, method), (device, 1))
            if service == 0x1200:
                self.assertEqual(payload, b"")
                return json.dumps(dict(project="loom_idea_display_compile", version="0.1.0",
                    mode="normal", ota_writer=False, ota_execution="recovery", running="main_app",
                    next="main_app", image_state=2, last_good=0x210000, target=0,
                    crash_recovery_pending=0)).encode()
            self.assertEqual(service, smoke.wire.SERVICE)
            row = state
            if payload != smoke.wire.QUERY:
                _, action, reserved, sent_boot, revision = struct.unpack("<BBHQI", payload)
                key = {4: "REOPEN", 1: "OPEN_DEMO", 2: "BACK", 3: "EXIT"}[action]
                self.assertEqual((sent_boot, reserved, revision), (boot, 0, state.revision))
                submissions.append(key)
                saved_ack = smoke.receipt(smoke.read(self.prior, f"{key}.ACK.json"))
                saved_applied = smoke.receipt(smoke.read(self.prior, f"{key}.APPLIED.json"))
                row = replace(saved_ack, revision=saved_ack.revision + 10, ticket=saved_ack.ticket + 4)
                state = replace(saved_applied, revision=saved_applied.revision + 10, ticket=saved_applied.ticket + 4)
            return struct.pack("<BBBBQIII", 1, row.view, row.outcome, row.action, row.boot,
                               row.revision, row.ticket, 0)

        def process(argv, **options):
            if argv[0] == "/usr/sbin/lsof":
                self.assertEqual(argv[2:], list(ports.values()))
                return Mock(returncode=1, stdout=b"", stderr=b"")
            self.assertEqual(argv[0], "/usr/sbin/screencapture")
            Path(argv[-1]).write_bytes(b"\xff\xd8" + b"f" * 4096)
            return Mock(returncode=0)

        hub = Mock(add_usb=AsyncMock(), close=AsyncMock(), status=AsyncMock(side_effect=board_status),
                   rpc=AsyncMock(side_effect=rpc))
        hub.list_devices.return_value = [{"device_id": device, **{
            role + "_link": dict(device_id=device, boot_id=boot, endpoint=path) for role, path in ports.items()}}]
        discovery, api = ModuleType("iris_gateway.discovery"), ModuleType("iris_gateway.hub")
        discovery.resolve_usb_port, discovery.usb_endpoint = descriptor, lambda row: row["path"]
        api.IrisHub = Mock(return_value=hub)
        self.active_fixture()
        with patch.object(smoke, "require_process_argv"), patch.object(smoke.subprocess, "run", side_effect=process), \
             patch.dict(sys.modules, {"iris_gateway.discovery": discovery, "iris_gateway.hub": api}):
            self.assertEqual(smoke.execute(self.root, self.plan, self.cfg), 0)
        self.assertEqual(submissions, smoke.ACTIONS)
        hub.close.assert_awaited_once()
        self.assertEqual(smoke.report(self.root)["receipt"]["revision"], 28)
        self.assertEqual(smoke.read(self.root, "RESULT.json")["frames_saved"], ["INITIAL", *smoke.ACTIONS])


if __name__ == "__main__":
    unittest.main()
