"""Offline transport and fail-closed tests for the diagnostic-entry deployer."""

import hashlib
import json
from datetime import timedelta
from pathlib import Path
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mosaico_export_probe_deploy as deploy


NONCE = "4323d2f2cd46"
SOURCE = "/nand/music/HAPPY MUSIC - Simon More - Happy Vibes.mp3"
PRIVATE_BINDING = (json.dumps({"schema": 1, "source": SOURCE}, sort_keys=True) + "\n").encode()
ARTIFACTS = {
    "launcher.json": b'{"id":"loom_diag_4323d2f2cd46"}\n',
    "scripts/diagnose.lua": b"-- metadata only\n",
}


class FakeResponse:
    def __init__(self, body=b"", status=200):
        self.body = body
        self.status = status

    def read(self, size=-1):
        return self.body if size < 0 else self.body[:size]


class FakeConnection:
    def __init__(self, owner):
        self.owner = owner
        self.request_data = None

    def request(self, method, path, *, body=None, headers=None):
        self.request_data = (method, path, body, headers)
        self.owner.requests.append(self.request_data)

    def getresponse(self):
        if self.owner.fail_after_post and self.request_data[0] == "POST":
            raise TimeoutError("private binding and source must not be printed")
        return self.owner.handle(self.request_data)

    def close(self):
        pass


class FakeDevice:
    def __init__(self, *, collision=False, fail_after_post=False):
        self.requests = []
        self.fail_after_post = fail_after_post
        self.handle = self._handle
        self.directories = {"/nand", "/nand/apps", "/nand/inbox"}
        self.files = {}
        self.post_paths = []
        self.redirect = None
        self.oversize = False
        self.after_first_get = None
        if collision:
            self.directories.add(f"/nand/apps/loom_diag_{NONCE}")

    def factory(self, host, port, *, timeout):
        if (host, port) != (deploy.DEVICE_HOST, deploy.DEVICE_PORT):
            raise AssertionError("transport escaped the fixed device endpoint")
        if timeout > deploy.REQUEST_TIMEOUT_SECONDS:
            raise AssertionError("request timeout exceeded cap")
        return FakeConnection(self)

    @staticmethod
    def _listing(api_path, directory_set, file_set):
        prefix = "/" if api_path == "/" else api_path + "/"
        entries = []
        children = set()
        api_items = {
            "/" if item == "/nand" else item[len("/nand"):]
            for item in directory_set | set(file_set)
            if item == "/nand" or item.startswith("/nand/")
        }
        for item in api_items:
            if item.startswith(prefix) and item != api_path:
                child = item[len(prefix):].split("/", 1)[0]
                if child:
                    children.add(child)
        for child in sorted(children):
            full = prefix + child
            entries.append({
                "name": child,
                "path": ("/" if api_path == "/" else api_path + "/") + child,
                "is_dir": "/nand" + full in directory_set,
            })
        return json.dumps({"path": api_path, "entries": entries}).encode()

    def _handle(self, request):
        method, path, body, headers = request
        if method == "GET" and self.redirect is not None:
            status, payload = self.redirect
            self.redirect = None
            return FakeResponse(payload, status)
        if self.oversize:
            self.oversize = False
            return FakeResponse(b"x" * (deploy.RESPONSE_MAX_BYTES + 1))
        if method == "GET" and path == "/api/status":
            if self.after_first_get is not None:
                callback, self.after_first_get = self.after_first_get, None
                callback()
            return FakeResponse(b'{"wifi_connected":true,"storage_base_path":"/nand"}')
        if method == "GET" and path.startswith("/api/files?path="):
            api_path = parse_qs(urlsplit(path).query)["path"][0]
            if api_path != "/" and not api_path.startswith("/"):
                raise AssertionError("unexpected API path")
            return FakeResponse(self._listing(api_path, self.directories, self.files))
        if method == "GET" and path.startswith("/files/"):
            api_path = path[len("/files"):]
            target = "/nand" + api_path
            if target not in self.files:
                return FakeResponse(b"missing", 404)
            return FakeResponse(self.files[target])
        if method == "POST" and path == "/api/files/mkdir":
            self.post_paths.append((method, path, body))
            if headers.get("Content-Type") != "application/json":
                raise AssertionError("mkdir body must be tagged as JSON")
            value = json.loads(body)
            if value.get("recursive") is not False:
                raise AssertionError("mkdir must be non-recursive")
            target = "/nand" + value["path"]
            if target in self.directories or target in self.files:
                return FakeResponse(b'{"ok":false}', 409)
            parent = target.rsplit("/", 1)[0]
            if parent not in self.directories:
                return FakeResponse(b'{"ok":false}', 404)
            self.directories.add(target)
            return FakeResponse(b'{"ok":true}')
        if method == "POST" and path.startswith("/api/files/upload?path="):
            self.post_paths.append((method, path, body))
            api_path = parse_qs(urlsplit(path).query)["path"][0]
            target = "/nand" + api_path
            parent = target.rsplit("/", 1)[0]
            if parent not in self.directories or target in self.files or target in self.directories:
                return FakeResponse(b'{"ok":false}', 409)
            self.files[target] = body
            return FakeResponse(b'{"ok":true}')
        raise AssertionError("unexpected mocked HTTP route")


class DeployFixture:
    def __init__(self, root: Path):
        self.root = root.resolve()
        root = self.root
        self.session = root / "copis" / "EP04" / "执行记录" / deploy.SESSION_NAME
        evidence = self.session / "代码证据"
        logs = self.session / "日志"
        for directory in (self.session, evidence, logs):
            directory.mkdir(parents=True, mode=0o700)
            directory.chmod(0o700)

        self.repo = root
        (root / "tools").mkdir()
        source_hashes = {}
        for relative, value in (
            ("tools/mosaico_export_probe.lua", b"reviewed probe source"),
            ("tools/mosaico_export_probe_entry.py", b"reviewed offline renderer"),
            ("tools/mosaico_export_probe_deploy.py", b"reviewed transport"),
            ("tools/mosaico_check_deploy.py", b"reviewed shared transport helpers"),
        ):
            path = root / relative
            path.write_bytes(value)
            source_hashes[relative] = hashlib.sha256(value).hexdigest()

        secrets = root / ".secrets"
        backups = secrets / "mosaico-backups"
        backup = backups / "2026-10-20-ep04-check-deploy-75"
        for directory in (secrets, backups, backup):
            directory.mkdir(mode=0o700)
            directory.chmod(0o700)
        private_path = backup / "loader-binding.json"
        private_path.write_bytes(PRIVATE_BINDING)
        private_path.chmod(0o600)

        now = deploy.datetime.now(deploy.timezone.utc)
        started = now.isoformat()
        ready = (now.replace(microsecond=0)).isoformat()
        if ready > started:
            ready = started
        state = {
            "status": "recording",
            "camera_source": "quicktime_window",
            "recordings": {"formal": {
                "camera_source": "quicktime_window",
                "both_ready_at": ready,
                "task_started_at": started,
                "requested_seconds": 120,
                "screen_pid": __import__("os").getpid(),
                "camera_pid": __import__("os").getpid(),
            }},
        }
        (self.session / "session.json").write_text(json.dumps(state), encoding="utf-8")
        manifest = {
            "schema": 1,
            "nonce": NONCE,
            "inputs": source_hashes,
            "artifacts": {name: hashlib.sha256(data).hexdigest() for name, data in ARTIFACTS.items()},
            "private_binding_sha256": hashlib.sha256(PRIVATE_BINDING).hexdigest(),
        }
        (evidence / "reviewed-inputs.json").write_text(json.dumps(manifest), encoding="utf-8")


class MosaicoExportProbeDeployTests(unittest.TestCase):
    def _run(self, fixture, device):
        fake_entry = SimpleNamespace(render=lambda nonce: ARTIFACTS)
        with patch.object(deploy, "REPO", fixture.repo), patch.object(deploy, "SESSION_PATH", fixture.session), \
             patch.object(deploy, "_load_entry_module", return_value=fake_entry):
            return deploy.deploy(fixture.session, NONCE, connection_factory=device.factory)

    def test_happy_path_writes_only_five_expected_objects_and_launcher_is_last(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = DeployFixture(Path(directory))
            device = FakeDevice()
            result = self._run(fixture, device)
            self.assertEqual(result["phase"], "diagnostic_entry_uploaded_not_run")
            self.assertEqual(result["writes_verified"], 5)
            post_paths = [request[1] for request in device.post_paths]
            self.assertEqual(post_paths, [
                "/api/files/mkdir",
                "/api/files/mkdir",
                "/api/files/upload?path=%2Fapps%2Floom_diag_4323d2f2cd46%2Fscripts%2Fdiagnose.lua",
                "/api/files/upload?path=%2Finbox%2Fd_4323d2f2cd46-binding.json",
                "/api/files/upload?path=%2Fapps%2Floom_diag_4323d2f2cd46%2Flauncher.json",
            ])
            self.assertIn("launcher.json", post_paths[-1])
            self.assertEqual(device.files["/nand/apps/loom_diag_" + NONCE + "/scripts/diagnose.lua"], ARTIFACTS["scripts/diagnose.lua"])
            self.assertEqual(device.files["/nand/apps/loom_diag_" + NONCE + "/launcher.json"], ARTIFACTS["launcher.json"])
            self.assertEqual(device.files["/nand/inbox/d_" + NONCE + "-binding.json"], PRIVATE_BINDING)
            self.assertNotIn("/nand/inbox/d_" + NONCE + "-result.json", device.files)
            self.assertNotIn("/nand/inbox/d_" + NONCE + "-missing", device.files)
            self.assertFalse(any("check.lua" in request[1] or "restart" in request[1] or "execute" in request[1]
                                 for request in device.requests))
            journal_path = fixture.session / "日志" / deploy.LOG_NAME
            journal_text = journal_path.read_text(encoding="utf-8")
            journal = json.loads(journal_text)
            self.assertEqual(journal["phase"], "diagnostic_entry_uploaded_not_run")
            self.assertEqual([item["state"] for item in journal["post_attempts"]], ["verified"] * 5)
            self.assertNotIn(SOURCE, journal_text)
            self.assertNotIn(PRIVATE_BINDING.decode(), journal_text)
            self.assertEqual(journal_path.stat().st_mode & 0o777, 0o600)

    def test_remote_collision_stops_before_first_post(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = DeployFixture(Path(directory))
            device = FakeDevice(collision=True)
            with self.assertRaises(deploy.DeployFailure) as caught:
                self._run(fixture, device)
            self.assertEqual(caught.exception.kind, "remote_artifact_collision")
            self.assertEqual(device.post_paths, [])

    def test_gate_is_checked_before_each_request_and_midrun_failure_stops(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = DeployFixture(Path(directory))
            device = FakeDevice()

            def stop_recording():
                state_path = fixture.session / "session.json"
                state = json.loads(state_path.read_text())
                state["status"] = "task-finished"
                state_path.write_text(json.dumps(state))

            device.after_first_get = stop_recording
            with self.assertRaises(deploy.DeployFailure) as caught:
                self._run(fixture, device)
            self.assertEqual(caught.exception.kind, "recording_gate_not_ready")
            self.assertEqual(len(device.requests), 1)
            self.assertEqual(device.post_paths, [])

    def test_recording_gate_rejects_dead_capture_pids_and_short_remaining_time(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = DeployFixture(Path(directory))
            state_path = fixture.session / "session.json"
            state = json.loads(state_path.read_text())
            state["recordings"]["formal"]["camera_pid"] = 99999999
            state_path.write_text(json.dumps(state))
            with self.assertRaises(deploy.DeployFailure) as caught:
                deploy.validate_recording_gate(fixture.session)
            self.assertEqual(caught.exception.kind, "recording_process_unavailable")

            state["recordings"]["formal"]["camera_pid"] = __import__("os").getpid()
            started = deploy.datetime.now(deploy.timezone.utc) - timedelta(seconds=120)
            state["recordings"]["formal"]["both_ready_at"] = (started - timedelta(seconds=1)).isoformat()
            state["recordings"]["formal"]["task_started_at"] = started.isoformat()
            state_path.write_text(json.dumps(state))
            with self.assertRaises(deploy.DeployFailure) as caught:
                deploy.validate_recording_gate(fixture.session)
            self.assertEqual(caught.exception.kind, "recording_budget_exhausted")

    def test_redirect_auth_oversize_and_server_failure_do_not_retry(self):
        for status, kind in ((302, "redirect_refused"), (401, "authentication_required"),
                             (403, "authentication_required"), (500, "unexpected_http_status")):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as directory:
                fixture = DeployFixture(Path(directory))
                device = FakeDevice()
                device.redirect = (status, b"private path must not escape")
                with self.assertRaises(deploy.DeployFailure) as caught:
                    self._run(fixture, device)
                self.assertEqual(caught.exception.kind, kind)
                self.assertEqual(len(device.requests), 1)
                self.assertEqual(device.post_paths, [])
                self.assertNotIn(SOURCE, str(caught.exception))

        with tempfile.TemporaryDirectory() as directory:
            fixture = DeployFixture(Path(directory))
            device = FakeDevice()
            device.oversize = True
            with self.assertRaises(deploy.DeployFailure) as caught:
                self._run(fixture, device)
            self.assertEqual(caught.exception.kind, "response_size_limit")
            self.assertEqual(len(device.requests), 1)
            self.assertEqual(device.post_paths, [])

    def test_ambiguous_post_is_not_retried_and_journal_keeps_unknown_attempt(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = DeployFixture(Path(directory))
            device = FakeDevice(fail_after_post=True)
            with self.assertRaises(deploy.DeployFailure) as caught:
                self._run(fixture, device)
            self.assertEqual(caught.exception.kind, "transport_failure")
            self.assertEqual(len([item for item in device.requests if item[0] == "POST"]), 1)
            journal = json.loads((fixture.session / "日志" / deploy.LOG_NAME).read_text())
            self.assertEqual(journal["post_attempts"][0]["state"], "attempted_unknown")
            self.assertNotIn(SOURCE, json.dumps(journal))

    def test_journal_exclusivity_blocks_rerun_before_network(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = DeployFixture(Path(directory))
            journal_path = fixture.session / "日志" / deploy.LOG_NAME
            journal_path.write_text("prior run", encoding="utf-8")
            device = FakeDevice()
            with self.assertRaises(deploy.DeployFailure) as caught:
                self._run(fixture, device)
            self.assertEqual(caught.exception.kind, "journal_already_exists")
            self.assertEqual(device.requests, [])

    def test_private_binding_mismatch_fails_without_exposing_path_or_body(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = DeployFixture(Path(directory))
            evidence = fixture.session / "代码证据" / "reviewed-inputs.json"
            manifest = json.loads(evidence.read_text())
            manifest["private_binding_sha256"] = "0" * 64
            evidence.write_text(json.dumps(manifest))
            device = FakeDevice()
            with self.assertRaises(deploy.DeployFailure) as caught:
                self._run(fixture, device)
            self.assertEqual(caught.exception.kind, "private_binding_hash_mismatch")
            self.assertNotIn(SOURCE, str(caught.exception))
            self.assertNotIn(PRIVATE_BINDING.decode(), str(caught.exception))
            self.assertEqual(device.requests, [])


if __name__ == "__main__":
    unittest.main()
