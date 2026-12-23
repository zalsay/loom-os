from __future__ import annotations

from contextlib import ExitStack
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mosaico_backup_preflight_transport as tool
from tools.tests.test_mosaico_owned_probe_deploy_v2 import FakeDevice, FakeResponse, Fixture, NONCE

ROOT = Path(__file__).resolve().parents[2]


class TransportTests(unittest.TestCase):
    def setUp(self):
        self.helpers = tool.shared._load_helpers()

    def fixture(self, root, operation="deploy"):
        f = Fixture(root, operation)
        old = f.session
        f.session = old.parent / ("2026-10-24-ep04-backup-preflight-" + operation + "-128")
        old.rename(f.session)
        state = json.loads((f.session / "session.json").read_bytes())
        state["session_id"] = f.session.name
        (f.session / "session.json").write_text(json.dumps(state))
        for directory in (f.session, f.session / "代码证据", f.session / "日志"):
            directory.chmod(0o700)
        for name in tool.REQUIRED_INPUTS:
            file = f.root / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes((ROOT / name).read_bytes())
        value = {"schema": 1, "nonce": NONCE, "operation": operation,
                 "inputs": {name: tool.sha((ROOT / name).read_bytes()) for name in tool.REQUIRED_INPUTS}}
        if operation == "deploy":
            rendered = tool.artifacts(NONCE)
            artifact_dir = f.session / "代码证据/artifacts"
            (artifact_dir / "scripts").mkdir(parents=True)
            artifact_dir.chmod(0o700)
            (artifact_dir / "scripts").chmod(0o700)
            for name, body in rendered.items():
                (artifact_dir / name).write_bytes(body)
                (artifact_dir / name).chmod(0o600)
            private = f.root / ".secrets/mosaico-backups" / f.session.name
            for directory in (f.root / ".secrets", private.parent, private):
                directory.mkdir(mode=0o700)
                directory.chmod(0o700)
            binding = tool.binding_bytes("/nand/private/source.lua", NONCE)
            f.binding = private / "binding.json"
            f.binding.write_bytes(binding)
            f.binding.chmod(0o600)
            value.update(artifacts={name: tool.sha(body) for name, body in rendered.items()},
                         private_binding_sha256=tool.sha(binding))
        f.manifest = f.session / "代码证据/reviewed-inputs.json"
        f.approval = f.session / "PARENT.APPROVED"
        f.operation = operation
        self.seal(f, value)
        return f

    def seal(self, f, value):
        f.manifest.write_bytes(tool.base.json_bytes(value))
        f.manifest.chmod(0o600)
        f.digest = tool.sha(f.manifest.read_bytes())
        f.approval.write_text(f.digest + "\n")
        f.approval.chmod(0o600)

    def perform(self, f, device):
        with ExitStack() as stack:
            for obj, attr, value in ((tool, "REPO", f.root), (tool, "EP04", f.ep04),
                    (tool.shared, "REPO", f.root), (tool.probe, "ROOT", f.root),
                    (tool.base, "__file__", str(f.root / "tools/mosaico_owned_backup.py")),
                    (tool.probe, "__file__", str(f.root / "tools/mosaico_backup_preflight.py")),
                    (tool.shared, "__file__", str(f.root / "tools/mosaico_owned_probe_deploy_v2.py")),
                    (tool.shared, "_load_helpers", lambda: self.helpers)):
                stack.enter_context(patch.object(obj, attr, value))
            return tool.perform(f.session, NONCE, f.digest, f.operation, device.factory)

    def test_exact_six_files_30_requests_eight_posts_launcher_last_no_exporter(self):
        with tempfile.TemporaryDirectory() as directory:
            f, device = self.fixture(Path(directory)), FakeDevice()
            with patch.object(tool.base, "render", side_effect=AssertionError("old renderer")), \
                 patch.object(tool.base, "deploy", side_effect=AssertionError("old deployer")):
                result = self.perform(f, device)
            self.assertEqual((result["requests"], result["writes_verified"]), (30, 8))
            self.assertEqual(result["phase"], "preflight_uploaded_not_run")
            self.assertFalse(result["backup_verified"])
            self.assertEqual(len(device.files), 6)
            self.assertEqual(sum(r[0] == "POST" for r in device.requests), 8)
            self.assertTrue(device.writes[-1][1].endswith("/launcher.json"))
            self.assertTrue(all("/export.lua" not in r[1] and "private/source" not in r[1] for r in device.requests))
            log = (f.session / "日志/backup-preflight-deploy.json").read_bytes()
            self.assertNotIn(b"private/source", log)
            self.assertEqual([x["state"] for x in json.loads(log)["post_attempts"]], ["verified"] * 8)

    def test_every_post_failure_stops_and_keeps_attempted_unknown(self):
        for index in range(1, 9):
            with self.subTest(index=index), tempfile.TemporaryDirectory() as directory:
                f, device = self.fixture(Path(directory)), FakeDevice(fail_write_at=index)
                with self.assertRaises(tool.Failure): self.perform(f, device)
                self.assertEqual(len(device.writes), index)
                log = json.loads((f.session / "日志/backup-preflight-deploy.json").read_bytes())
                self.assertEqual(log["phase"], "failed")
                self.assertEqual(log["post_attempts"][-1]["state"], "attempted_unknown")

    def test_all_remote_collisions_stop_before_any_post(self):
        for key in ("app", "binding", "output", "report", "diagnostic", "prefix"):
            with self.subTest(key=key), tempfile.TemporaryDirectory() as directory:
                f, device = self.fixture(Path(directory)), FakeDevice()
                path = tool.paths(NONCE)[key] if key != "prefix" else tool.paths(NONCE)["diagnostic"] + ".partial"
                device.files[path] = b"foreign"
                with self.assertRaises(tool.Failure): self.perform(f, device)
                self.assertEqual(device.writes, [])

    def test_per_request_pins_artifacts_approval_binding_and_gate(self):
        for change in ("input", "artifact", "approval", "binding", "gate"):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as directory:
                f = self.fixture(Path(directory))
                def revoke(count):
                    if count != 4: return
                    if change == "input": (f.root / tool.SELF).write_bytes(b"changed")
                    elif change == "artifact": (f.session / "代码证据/artifacts/launcher.json").write_bytes(b"changed")
                    elif change == "approval": f.approval.write_text("wrong\n")
                    elif change == "binding": f.binding.chmod(0o644)
                    else:
                        state = json.loads((f.session / "session.json").read_bytes())
                        state["status"] = "stopped"
                        (f.session / "session.json").write_text(json.dumps(state))
                device = FakeDevice(after_request=revoke)
                with self.assertRaises(tool.Failure): self.perform(f, device)
                self.assertEqual(len(device.requests), 4)
                self.assertEqual(device.writes, [])

    def test_local_symlink_hardlink_modes_and_binding_hash(self):
        for change in ("symlink", "hardlink", "file_mode", "directory_mode", "binding_hash"):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as directory:
                f, device = self.fixture(Path(directory)), FakeDevice()
                if change == "symlink":
                    old = f.binding.with_suffix(".old")
                    f.binding.rename(old)
                    f.binding.symlink_to(old)
                elif change == "hardlink": f.binding.with_suffix(".link").hardlink_to(f.binding)
                elif change == "file_mode": f.manifest.chmod(0o644)
                elif change == "directory_mode": f.binding.parent.chmod(0o755)
                else: f.binding.write_bytes(b"changed")
                with self.assertRaises(tool.Failure): self.perform(f, device)
                self.assertEqual(device.requests, [])

    def test_binding_duplicates_extra_fields_bool_schema_nonce_and_aliases_rejected(self):
        bodies = [b'{"schema":1,"nonce":"' + NONCE.encode() + b'","source":"/nand/x","source":"/nand/y"}\n']
        for field, value in (("schema", True), ("nonce", "f" * 12), ("extra", 1)):
            decoded = {"schema": 1, "nonce": NONCE, "source": "/nand/private/source.lua"}
            decoded[field] = value
            bodies.append(tool.base.json_bytes(decoded))
        for source in list(tool.paths(NONCE).values()) + [tool.paths(NONCE)["app"] + "/scripts/preflight.lua"]:
            bodies.append(tool.base.json_bytes({"schema": 1, "nonce": NONCE, "source": source}))
        for body in bodies:
            with self.subTest(hash=tool.sha(body)), tempfile.TemporaryDirectory() as directory:
                f, device = self.fixture(Path(directory)), FakeDevice()
                f.binding.write_bytes(body)
                value = json.loads(f.manifest.read_bytes())
                value["private_binding_sha256"] = tool.sha(body)
                self.seal(f, value)
                with self.assertRaises(tool.Failure): self.perform(f, device)
                self.assertEqual(device.requests, [])

    def test_invalid_manifest_operation_input_artifact_and_digest(self):
        for change in ("operation", "schema", "extra", "inputs", "artifacts", "digest"):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as directory:
                f, device = self.fixture(Path(directory)), FakeDevice()
                value = json.loads(f.manifest.read_bytes())
                if change == "operation": value["operation"] = "readback"
                elif change == "schema": value["schema"] = True
                elif change == "extra": value["unexpected"] = 0
                elif change in ("inputs", "artifacts"): value[change]["foreign"] = "0" * 64
                self.seal(f, value)
                if change == "digest": f.digest = "0" * 64
                with self.assertRaises(tool.Failure): self.perform(f, device)
                self.assertEqual(device.requests, [])

    def test_same_journal_cannot_repeat_deploy_or_readback(self):
        for operation in ("deploy", "readback"):
            with self.subTest(operation=operation), tempfile.TemporaryDirectory() as directory:
                f, device = self.fixture(Path(directory), operation), FakeDevice()
                device.files[tool.paths(NONCE)["diagnostic"]] = tool.probe.marker(NONCE, "PENDING")
                if operation == "deploy": device.files.clear()
                self.perform(f, device)
                before = len(device.requests)
                with self.assertRaises(tool.Failure): self.perform(f, device)
                self.assertEqual(len(device.requests), before)

    def test_readback_pending_started_and_all_completed_reports_one_get(self):
        bodies = [tool.probe.marker(NONCE, state) for state in ("PENDING", "STARTED")]
        for stage, codes in tool.probe.STAGES.items():
            outcome = "ready" if stage == "ready" else "rejected"
            bodies += [tool.probe.marker(NONCE, "COMPLETED") +
                       f"outcome={outcome}\nstage={stage}\ncode={code}\n".encode() for code in codes]
        for body in bodies:
            with self.subTest(hash=tool.sha(body)), tempfile.TemporaryDirectory() as directory:
                f, device = self.fixture(Path(directory), "readback"), FakeDevice()
                device.files[tool.paths(NONCE)["diagnostic"]] = body
                result = self.perform(f, device)
                self.assertEqual(result["requests"], 1)
                self.assertFalse(result["backup_verified"])
                self.assertTrue(result["do_not_click_again"])
                self.assertFalse((f.root / ".secrets").exists())
                self.assertEqual(len(device.requests), 1)
                self.assertEqual(device.requests[0][:2], ("GET", "/files" + tool.paths(NONCE)["diagnostic"][5:]))

    def test_report_foreign_nonce_duplicate_extra_reordered_unknown_and_oversize_rejected(self):
        pending = tool.probe.marker(NONCE, "PENDING")
        bodies = [pending.replace(NONCE.encode(), b"f" * 12), pending + b"secret=CANARY\n",
                  pending + b"state=PENDING\n", pending.replace(b"schema=1\nversion=1", b"version=1\nschema=1"),
                  pending.replace(b"PENDING", b"SUCCEEDED"), b"x" * 513]
        for body in bodies:
            with self.subTest(hash=tool.sha(body)), tempfile.TemporaryDirectory() as directory:
                f, device = self.fixture(Path(directory), "readback"), FakeDevice()
                device.files[tool.paths(NONCE)["diagnostic"]] = body
                with self.assertRaises(tool.Failure): self.perform(f, device)
                self.assertEqual(len(device.requests), 1)
                self.assertNotIn(b"CANARY", (f.session / "日志/backup-preflight-readback.json").read_bytes())

    def test_status_auth_redirect_not_found_incomplete_and_unbounded_bodies_stop(self):
        cases = [(401, "authentication_required"), (403, "authentication_required"),
                 (302, "redirect_refused"), (307, "redirect_refused"), (404, "not_found"), (500, "http_status")]
        for status, kind in cases:
            with self.subTest(status=status), tempfile.TemporaryDirectory() as directory:
                f, device = self.fixture(Path(directory), "readback"), FakeDevice(single_response=FakeResponse(b"CANARY", status))
                with self.assertRaises(tool.Failure) as error: self.perform(f, device)
                self.assertEqual(error.exception.kind, kind)
                self.assertEqual(len(device.requests), 1)
                self.assertNotIn(b"CANARY", (f.session / "日志/backup-preflight-readback.json").read_bytes())
        for response in (FakeResponse(b"short", declared_length=12), FakeResponse(b"x" * 513, content_length=False)):
            with tempfile.TemporaryDirectory() as directory:
                f, device = self.fixture(Path(directory), "readback"), FakeDevice(single_response=response)
                with self.assertRaises(tool.Failure): self.perform(f, device)
                self.assertEqual(len(device.requests), 1)

    def test_forbidden_routes_bodies_and_readback_limit_never_reach_wire(self):
        for operation in ("deploy", "readback"):
            with self.subTest(operation=operation), tempfile.TemporaryDirectory() as directory:
                f, device = self.fixture(Path(directory), operation), FakeDevice()
                budget = tool.Budget(f.session, lambda: None, operation)
                http = tool.HTTP(budget, NONCE, operation, tool.artifacts(NONCE), b"binding", device.factory)
                for method, path, body in (("POST", "/api/restart", b""), ("POST", "/api/lua/run", b""),
                        ("GET", "/files/private/source.lua", None), ("DELETE", "/api/files", None),
                        ("POST", "/api/files/upload?path=%2Finbox%2Fforeign", b"changed")):
                    with self.assertRaises(tool.Failure): http.request(method, path, body=body, stage="test", response_limit=512)
                if operation == "readback":
                    for key in ("binding", "output", "report"):
                        with self.assertRaises(tool.Failure):
                            http.request("GET", "/files" + tool.paths(NONCE)[key][5:], stage="test", response_limit=512)
                    with self.assertRaises(tool.Failure):
                        http.request("GET", "/files" + tool.paths(NONCE)["diagnostic"][5:], stage="test", response_limit=513)
                self.assertEqual(budget.requests, 0)
                self.assertEqual(device.requests, [])

    def test_budget_caps_deadline_and_recording_time(self):
        for operation, cap, seconds in (("deploy", 30, 90), ("readback", 1, 15)):
            with self.subTest(operation=operation), tempfile.TemporaryDirectory() as directory:
                f, device = self.fixture(Path(directory), operation), FakeDevice()
                budget = tool.Budget(f.session, lambda: None, operation)
                http = tool.HTTP(budget, NONCE, operation, tool.artifacts(NONCE), b"binding", device.factory)
                route = "/files" + tool.paths(NONCE)["diagnostic"][5:]
                budget.requests = cap
                with self.assertRaises(tool.Failure): http.request("GET", route, stage="test", response_limit=512)
                budget.requests, budget.started = 0, budget.started - seconds - 1
                with self.assertRaises(tool.Failure): http.request("GET", route, stage="test", response_limit=512)
                self.assertEqual(device.requests, [])
                state = json.loads((f.session / "session.json").read_bytes())
                state["config"]["seconds"] = 1
                (f.session / "session.json").write_text(json.dumps(state))
                with self.assertRaises(tool.Failure): self.perform(f, device)
                self.assertEqual(device.requests, [])

    def test_invalid_nonce_and_wrong_session_operation_rejected(self):
        for nonce in (None, "a" * 11, "A" * 12, "a" * 12 + "\n", "../x"):
            with self.assertRaises(tool.Failure): tool.paths(nonce)
        with tempfile.TemporaryDirectory() as directory:
            f, device = self.fixture(Path(directory)), FakeDevice()
            f.operation = "readback"
            with self.assertRaises(tool.Failure): self.perform(f, device)
            self.assertEqual(device.requests, [])

    def test_socket_failure_counted_once_and_exception_text_not_logged(self):
        with tempfile.TemporaryDirectory() as directory:
            f, device = self.fixture(Path(directory), "readback"), FakeDevice()
            attempts = []
            def broken(*args, **kwargs):
                attempts.append(1)
                raise OSError("PRIVATE_CANARY")
            device.factory = broken
            with self.assertRaises(tool.Failure) as error: self.perform(f, device)
            self.assertEqual(error.exception.kind, "transport_failure")
            log = (f.session / "日志/backup-preflight-readback.json").read_bytes()
            self.assertEqual(json.loads(log)["requests"], 1)
            self.assertEqual(len(attempts), 1)
            self.assertNotIn(b"PRIVATE_CANARY", log)


if __name__ == "__main__":
    unittest.main()
