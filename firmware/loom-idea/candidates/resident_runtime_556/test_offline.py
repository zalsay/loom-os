"""Regression tests for the exact 556 candidate and 557 recording entry point.

Run with the pinned Iris Python (-I -B). No serial, camera, network or OTA.
"""
from contextlib import redirect_stdout
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[4]
ARCHIVE = ROOT / "copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录"
ENTRY = ARCHIVE / "2026-12-18-ep04-idea-557-update-556/record.py"


def offline_guard(event, args):
    if event in ("subprocess.Popen", "os.system", "socket.connect", "socket.bind") or (
            event == "open" and str(args[0]).startswith("/dev/")):
        raise AssertionError(f"unexpected external access: {event}")


if __name__ == "__main__":
    sys.addaudithook(offline_guard)

spec = spec_from_file_location("candidate_557", ENTRY)
session = module_from_spec(spec)
spec.loader.exec_module(session)


class Candidate(unittest.TestCase):
    def test_offline_cli(self):
        output = StringIO()
        with redirect_stdout(output), patch.object(session, "check", side_effect=AssertionError("hardware preflight called")):
            self.assertEqual(session.main(["offline"]), 0)
        receipt = json.loads(output.getvalue())
        self.assertEqual((receipt["verified_assets"], receipt["bytes"], receipt["headroom"]), (74, 1785584, 246032))
        self.assertEqual(receipt["image"], session.BIN_SHA)
        self.assertEqual(receipt["device_requests"], 0)
        self.assertIs(receipt["installed"], False)

    def test_rejected_555_cannot_substitute_for_556(self):
        old = ARCHIVE / "2026-12-18-ep04-idea-555-runtime-candidate/loom-idea-555-main-app.bin"
        self.assertNotEqual(sha256(old.read_bytes()).hexdigest(), session.BIN_SHA)
        with patch.object(session, "PKG", old.parent), patch.dict(session.bundle, {"file":old.name}):
            with self.assertRaisesRegex(ValueError, "sealed input changed"):
                session.inputs()

    def test_changed_asset_is_rejected(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "api/agent.lua";path.parent.mkdir();path.write_text("-- changed")
            with patch.object(session, "ROOT", Path(d)), self.assertRaisesRegex(ValueError, "sealed input changed"):
                session.inputs()

    def test_formal_never_creates_consent(self):
        with TemporaryDirectory() as d:
            home = Path(d)
            (home / "setup.json").write_text("{}");(home / "PLAN.json").write_text("{}")
            with patch.object(session, "HERE", home), patch.object(session, "plan", return_value={}), \
                    patch.object(session, "check", side_effect=AssertionError("hardware preflight called")):
                with self.assertRaises(FileNotFoundError): session.main(["formal", session.digest(home / "PLAN.json")])
            self.assertFalse((home/"AUTHORIZATION.json").exists())

    def test_approval_binds_image_plan_and_review_before_recording(self):
        with TemporaryDirectory() as d, patch.object(session, "HERE", Path(d)):
            home = Path(d)
            for name in ("setup", "PLAN", "FORMAL.REVIEW", "session"):
                (home / f"{name}.json").write_text("{}")
            plan = session.digest(home / "PLAN.json")
            review = session.digest(home / "FORMAL.REVIEW.json")
            with patch.object(session, "plan", return_value={}), patch.object(session.previous, "review_gate") as reviewed:
                for tokens in (["0"*64, plan, review], [session.BIN_SHA, "0"*64, review], [session.BIN_SHA, plan, "0"*64]):
                    with self.assertRaisesRegex(ValueError, "authorization does not match"):
                        session.main(["authorize-one-556", *tokens])
                    self.assertFalse((home / "AUTHORIZATION.json").exists())
                reviewed.assert_not_called()
                self.assertEqual(session.main(["authorize-one-556",session.BIN_SHA,plan,review]), 0)
                reviewed.assert_called_once()
                with self.assertRaises(FileExistsError):
                    session.main(["authorize-one-556",session.BIN_SHA,plan,review])
                (home / "FORMAL.REVIEW.json").write_text('{"changed":true}')
                with patch.object(session, "check", side_effect=AssertionError("hardware preflight called")):
                    with self.assertRaisesRegex(ValueError, "stale"):
                        session.main(["formal",plan])


if __name__ == "__main__":
    unittest.main()
