from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mosaico_owned_backup as backup
from tools.tests.test_mosaico_owned_probe_deploy_v2 import FakeDevice, FakeResponse, Fixture, NONCE

REAL_ROOT = Path(__file__).resolve().parents[2]


class BackupTests(unittest.TestCase):
    def fixture(self, root):
        f = Fixture(root)
        old = f.session
        f.session = old.parent / "2026-10-24-ep04-owned-backup-deploy-115"
        old.rename(f.session)
        state = json.loads((f.session / "session.json").read_bytes())
        state["session_id"] = f.session.name
        (f.session / "session.json").write_text(json.dumps(state))
        for relative in backup.REQUIRED_INPUTS:
            target = f.root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((REAL_ROOT / relative).read_bytes())
        for directory in (f.root / ".secrets", f.root / ".secrets/mosaico-backups", f.root / ".secrets/mosaico-backups" / f.session.name):
            directory.mkdir(mode=0o700)
            directory.chmod(0o700)
        artifacts = backup.render(NONCE)
        artifact_dir = f.session / "代码证据/artifacts"
        (artifact_dir / "scripts").mkdir(parents=True)
        for name, body in artifacts.items():
            target = artifact_dir / name
            target.write_bytes(body)
            target.chmod(0o600)
        binding = backup.binding_bytes("/nand/private/source.lua", NONCE)
        f.binding = f.root / ".secrets/mosaico-backups" / f.session.name / "binding.json"
        f.binding.write_bytes(binding)
        f.binding.chmod(0o600)
        manifest = {"schema": 1, "nonce": NONCE,
                    "inputs": {name: backup.sha((REAL_ROOT / name).read_bytes()) for name in backup.REQUIRED_INPUTS},
                    "artifacts": {name: backup.sha(body) for name, body in artifacts.items()},
                    "private_binding_sha256": backup.sha(binding)}
        f.manifest = f.session / "代码证据/reviewed-inputs.json"
        f.manifest.write_bytes(backup.json_bytes(manifest))
        f.manifest.chmod(0o600)
        f.digest = backup.sha(f.manifest.read_bytes())
        f.approval = f.session / "PARENT.APPROVED"
        f.approval.write_text(f.digest + "\n")
        f.approval.chmod(0o600)
        return f

    def deploy(self, f, device):
        # Only the loaded module's real path differs from this disposable fixture.
        with patch.object(backup, "REPO", f.root), patch.object(backup, "EP04", f.ep04), \
             patch.object(backup.shared, "REPO", f.root), \
             patch.object(backup.shared, "__file__", str(f.root / "tools/mosaico_owned_probe_deploy_v2.py")), \
             patch.object(backup.shared, "_load_helpers", wraps=None) as load_helpers:
            # Load real, pinned helpers before applying temporary fixture paths.
            load_helpers.return_value = self.helpers
            return backup.deploy(f.session, NONCE, f.digest, device.factory)

    def setUp(self):
        self.helpers = backup.shared._load_helpers()

    def test_upload_exact_five_files_seven_writes_27_requests_launcher_last(self):
        with tempfile.TemporaryDirectory() as directory:
            f, device = self.fixture(Path(directory)), FakeDevice()
            result = self.deploy(f, device)
            self.assertEqual((result["requests"], result["writes_verified"]), (27, 7))
            self.assertEqual(result["phase"], "backup_uploaded_not_run")
            self.assertEqual(len(device.files), 5)
            self.assertTrue(device.writes[-1][1].endswith("/launcher.json"))
            self.assertEqual(sum(req[0] == "POST" for req in device.requests), 7)
            self.assertEqual(len(json.loads((f.session / "日志/owned-backup-deploy.json").read_bytes())["post_attempts"]), 7)
            self.assertTrue(all("private/source" not in req[1] for req in device.requests))

    def test_each_write_failure_stops_without_retry(self):
        for index in range(1, 8):
            with self.subTest(write=index), tempfile.TemporaryDirectory() as directory:
                f, device = self.fixture(Path(directory)), FakeDevice(fail_write_at=index)
                with self.assertRaises(backup.DeployFailure):
                    self.deploy(f, device)
                self.assertEqual(len(device.writes), index)
                log = json.loads((f.session / "日志/owned-backup-deploy.json").read_bytes())
                self.assertEqual(log["phase"], "failed")
                self.assertEqual(log["post_attempts"][-1]["state"], "attempted_unknown")

    def test_collision_stops_before_any_post(self):
        for kind in ("app", "output", "report", "binding"):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as directory:
                f, device = self.fixture(Path(directory)), FakeDevice()
                device.files[backup.paths(NONCE)[kind]] = b"foreign"
                with self.assertRaises(backup.DeployFailure):
                    self.deploy(f, device)
                self.assertEqual(device.writes, [])

    def test_changed_gate_stops_next_request(self):
        with tempfile.TemporaryDirectory() as directory:
            f = self.fixture(Path(directory))
            def revoke(count):
                if count == 4:
                    state = json.loads((f.session / "session.json").read_bytes())
                    state["status"] = "stopped"
                    (f.session / "session.json").write_text(json.dumps(state))
            device = FakeDevice(after_request=revoke)
            with self.assertRaises(backup.DeployFailure):
                self.deploy(f, device)
            self.assertEqual(len(device.requests), 4)
            self.assertEqual(device.writes, [])

    def test_changed_pin_stops_next_request(self):
        with tempfile.TemporaryDirectory() as directory:
            f = self.fixture(Path(directory))
            def change(count):
                if count == 4:
                    (f.root / "tools/mosaico_owned_backup.py").write_bytes(b"changed")
            device = FakeDevice(after_request=change)
            with self.assertRaises(backup.DeployFailure):
                self.deploy(f, device)
            self.assertEqual(len(device.requests), 4)

    def test_private_binding_modes_symlink_hash_and_approval_fail_closed(self):
        for mutation in ("mode", "symlink", "hash", "approval", "extra"):
            with self.subTest(mutation=mutation), tempfile.TemporaryDirectory() as directory:
                f, device = self.fixture(Path(directory)), FakeDevice()
                if mutation == "mode": f.binding.chmod(0o644)
                elif mutation == "symlink":
                    moved = f.binding.with_suffix(".old")
                    f.binding.rename(moved)
                    f.binding.symlink_to(moved)
                elif mutation == "hash": f.binding.write_bytes(b"changed")
                elif mutation == "approval": f.approval.write_text("wrong\n")
                else:
                    value = json.loads(f.manifest.read_bytes())
                    value["artifacts"]["extra"] = "0" * 64
                    f.manifest.write_bytes(backup.json_bytes(value))
                with self.assertRaises(backup.DeployFailure): self.deploy(f, device)
                self.assertEqual(device.requests, [])

    def test_no_second_deploy_with_same_journal(self):
        with tempfile.TemporaryDirectory() as directory:
            f, device = self.fixture(Path(directory)), FakeDevice()
            self.deploy(f, device)
            before = len(device.requests)
            with self.assertRaises(backup.DeployFailure): self.deploy(f, device)
            self.assertEqual(len(device.requests), before)

    def http(self, f, device):
        budget = backup.Budget(f.session, lambda: None)
        http = backup.CompleteHTTP(budget, NONCE, backup.render(NONCE), f.binding.read_bytes(), device.factory)
        return http, budget

    def test_http_status_length_and_body_failures_no_retry(self):
        for response, kind in ((FakeResponse(b"", 401), "authentication_required"),
                               (FakeResponse(b"", 403), "authentication_required"),
                               (FakeResponse(b"", 302), "redirect_refused"),
                               (FakeResponse(b"abc", declared_length=4), "incomplete_response"),
                               (FakeResponse(b"abcdef", content_length=False), "response_size_limit"),
                               (FakeResponse(b"abcdef"), "response_size_limit")):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as directory:
                f, device = self.fixture(Path(directory)), FakeDevice(single_response=response)
                http, budget = self.http(f, device)
                with self.assertRaises(backup.DeployFailure) as error:
                    http.request("GET", "/api/status", stage="test", response_limit=4)
                self.assertEqual(error.exception.kind, kind)
                self.assertEqual(budget.requests, 1)

    def test_forbidden_routes_and_replaced_post_body_make_zero_requests(self):
        with tempfile.TemporaryDirectory() as directory:
            f, device = self.fixture(Path(directory)), FakeDevice()
            http, budget = self.http(f, device)
            allowed_path = next(path for path, body in http.posts if "upload" in path)
            for method, path, body in (("POST", "/api/restart", b""), ("GET", "/files/private/source.lua", None),
                                       ("POST", allowed_path, b"foreign"), ("DELETE", "/api/files", None)):
                with self.assertRaises(backup.DeployFailure):
                    http.request(method, path, body=body, stage="test")
            self.assertEqual(budget.requests, 0)

    def test_budget_limits_and_insufficient_time(self):
        with tempfile.TemporaryDirectory() as directory:
            f, device = self.fixture(Path(directory)), FakeDevice()
            http, budget = self.http(f, device)
            budget.requests = backup.MAX_REQUESTS
            with self.assertRaises(backup.DeployFailure): http.request("GET", "/api/status", stage="test")
            budget.requests, budget.started = 0, budget.started - 91
            with self.assertRaises(backup.DeployFailure): http.request("GET", "/api/status", stage="test")
            self.assertEqual(device.requests, [])

    def test_render_nonce_slots_source_privacy_and_pin(self):
        artifacts = backup.render(NONCE)
        self.assertEqual(set(artifacts), {"scripts/export.lua", "launcher.json", "output.pending", "report.pending"})
        self.assertIn(b"role=output\nstate=PENDING\n", artifacts["output.pending"])
        self.assertIn(b"role=report\nstate=PENDING\n", artifacts["report.pending"])
        self.assertNotIn(b"/nand/private/source.lua", artifacts["scripts/export.lua"])
        self.assertEqual(json.loads(artifacts["launcher.json"])["entry"], "scripts/export.lua")
        for nonce in (None, "A" * 12, "a" * 11, "a" * 13, "a" * 12 + "\n", "../bad"):
            with self.assertRaises(backup.DeployFailure): backup.render(nonce)
        with tempfile.TemporaryDirectory() as directory, patch.object(backup, "REPO", Path(directory)):
            p = Path(directory) / "tools/mosaico_lua_backup_export_owned.lua"
            p.parent.mkdir()
            p.write_bytes(b"foreign")
            with self.assertRaises(backup.DeployFailure): backup.render(NONCE)

    def test_binding_rejects_slot_collisions_and_traversal(self):
        for source in ("/nand/../x", "/nand/x//y", "/etc/x", "/nand/x\\y", "/nand/x:", "/nand/a\n", backup.paths(NONCE)["output"]):
            with self.assertRaises(backup.DeployFailure): backup.binding_bytes(source, NONCE)

    def test_private_json_duplicate_nonce_extra_field_and_bool_schema_rejected(self):
        values = [b'{"schema":1,"nonce":"' + NONCE.encode() + b'","source":"/nand/private/source.lua","source":"/nand/x"}\n',
                  backup.json_bytes({"schema": 1, "nonce": "f" * 12, "source": "/nand/private/source.lua"}),
                  backup.json_bytes({"schema": True, "nonce": NONCE, "source": "/nand/private/source.lua"}),
                  backup.json_bytes({"schema": 1, "nonce": NONCE, "source": "/nand/private/source.lua", "extra": 0})]
        for body in values:
            with self.subTest(body_hash=hashlib.sha256(body).hexdigest()), tempfile.TemporaryDirectory() as directory:
                f, device = self.fixture(Path(directory)), FakeDevice()
                f.binding.write_bytes(body)
                manifest = json.loads(f.manifest.read_bytes())
                manifest["private_binding_sha256"] = backup.sha(body)
                f.manifest.write_bytes(backup.json_bytes(manifest))
                f.digest = backup.sha(f.manifest.read_bytes())
                f.approval.write_text(f.digest + "\n")
                with self.assertRaises(backup.DeployFailure): self.deploy(f, device)
                self.assertEqual(device.requests, [])

    def test_actual_embedded_lua_entry(self):
        lua = os.environ["LOOM_TEST_LUA"]
        with tempfile.TemporaryDirectory() as directory:
            entry = Path(directory) / "export.lua"
            entry.write_bytes(backup.render(NONCE)["scripts/export.lua"])
            completed = subprocess.run([lua, "tests/mosaico_owned_backup_entry_test.lua", str(entry), NONCE],
                                       cwd=REAL_ROOT, capture_output=True, timeout=20)
            self.assertEqual(completed.returncode, 0, completed.stdout.decode() + completed.stderr.decode())
            self.assertIn(b"OWNED_BACKUP_ENTRY_PASS", completed.stdout)


if __name__ == "__main__":
    unittest.main()
