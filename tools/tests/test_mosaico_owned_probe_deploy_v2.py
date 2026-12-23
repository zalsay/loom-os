from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mosaico_owned_probe_deploy_v2 as deploy
import mosaico_check_deploy as transport
import mosaico_export_probe_deploy as export_transport
import mosaico_owned_probe_contract_v2 as contract

HELPERS = SimpleNamespace(check=transport, export=export_transport, DeployFailure=transport.DeployFailure)


NONCE = "a701c402a092"
SOURCE = "/nand/apps/private source.lua"
CANARY = "PRIVATE_SOURCE_PATH_CANARY"


def _json(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


class FakeResponse:
    def __init__(self, body=b"", status=200, *, content_length=True, declared_length=None):
        self.body = body
        self.status = status
        self.declared_length = str(len(body) if declared_length is None else declared_length) if content_length else None
        self.length = int(self.declared_length) if self.declared_length is not None else None

    def getheader(self, name, default=None):
        return self.declared_length if name.lower() == "content-length" else default

    def read(self, size=-1):
        if size < 0:
            size = len(self.body)
        value, self.body = self.body[:size], self.body[size:]
        if self.length is not None:
            self.length -= len(value)
        return value

    read1 = read


class FakeConnection:
    def __init__(self, device):
        self.device = device
        self.request_data = None

    def request(self, method, path, *, body=None, headers=None):
        self.request_data = (method, path, body, headers or {})
        self.device.requests.append(self.request_data)

    def getresponse(self):
        response = self.device.handle(self.request_data)
        if self.device.after_request is not None:
            self.device.after_request(len(self.device.requests))
        return response

    def close(self):
        pass


class FakeDevice:
    def __init__(self, *, fail_write_at=None, single_response=None, after_request=None):
        self.requests = []
        self.writes = []
        self.fail_write_at = fail_write_at
        self.single_response = single_response
        self.after_request = after_request
        self.directories = {"/nand", "/nand/apps", "/nand/inbox"}
        self.files = {}

    def factory(self, host, port, *, timeout):
        if (host, port) != (deploy.DEVICE_HOST, deploy.DEVICE_PORT):
            raise AssertionError("escaped fixed endpoint")
        if timeout > deploy.REQUEST_TIMEOUT_SECONDS:
            raise AssertionError("request timeout too large")
        return FakeConnection(self)

    def _listing(self, api_path):
        prefix = "/" if api_path == "/" else api_path + "/"
        items = {"/" if item == "/nand" else item[len("/nand"):] for item in self.directories | set(self.files)}
        children = set()
        for item in items:
            if item.startswith(prefix) and item != api_path:
                name = item[len(prefix):].split("/", 1)[0]
                if name:
                    children.add(name)
        entries = []
        for name in sorted(children):
            path = ("/" if api_path == "/" else api_path + "/") + name
            entries.append({"name": name, "path": path, "is_dir": "/nand" + path in self.directories})
        return _json({"path": api_path, "entries": entries})

    def handle(self, request):
        method, path, body, headers = request
        if self.single_response is not None:
            result, self.single_response = self.single_response, None
            return result
        if method == "GET" and path == "/api/status":
            return FakeResponse(_json({"wifi_connected": True, "storage_base_path": "/nand"}))
        if method == "GET" and path.startswith("/api/files?path="):
            return FakeResponse(self._listing(parse_qs(urlsplit(path).query)["path"][0]))
        if method == "GET" and path.startswith("/files/"):
            remote = "/nand" + path[len("/files"):]
            if remote not in self.files:
                return FakeResponse(b"not found", 404)
            return FakeResponse(self.files[remote])
        if method == "POST" and path == "/api/files/mkdir":
            value = json.loads(body)
            remote = "/nand" + value["path"]
            if value.get("recursive") is not False or remote in self.directories or remote in self.files:
                return FakeResponse(b'{"ok":false}', 409)
            self.writes.append(("mkdir", remote))
            if self.fail_write_at == len(self.writes):
                return FakeResponse(b'{"ok":false}', 409)
            self.directories.add(remote)
            return FakeResponse(b'{"ok":true}')
        if method == "POST" and path.startswith("/api/files/upload?path="):
            api = parse_qs(urlsplit(path).query)["path"][0]
            remote = "/nand" + api
            self.writes.append(("upload", remote))
            if self.fail_write_at == len(self.writes):
                return FakeResponse(b'{"ok":false}', 409)
            if remote in self.files or remote in self.directories:
                return FakeResponse(b'{"ok":false}', 409)
            self.files[remote] = body
            return FakeResponse(b'{"ok":true}')
        raise AssertionError("unexpected mock route")


class Fixture:
    def __init__(self, root: Path, operation="deploy", seconds=600):
        self.root = root.resolve()
        self.ep04 = self.root / "EP04"
        suffix = "deploy" if operation == "deploy" else "readback"
        self.session = self.ep04 / f"2026-10-23-ep04-owned-probe-v2-{suffix}-109"
        (self.session / "代码证据").mkdir(parents=True)
        (self.session / "日志").mkdir()
        now = datetime.now(timezone.utc)
        config = {"camera_source": "quicktime_window", "preserve_screen_source": True,
                  "device_requests_allowed": True, "seconds": seconds,
                  "window_id": 101, "window_title": "Otty — test session",
                  "camera_window_id": 202, "camera_window_owner": "QuickTime Player",
                  "camera_window_title": "Movie Recording", "audio": False}
        formal = {"requested_seconds": seconds,
                  "screen_launch_at": (now - timedelta(seconds=2)).isoformat(),
                  "camera_launch_at": (now - timedelta(seconds=1)).isoformat(),
                  "both_ready_at": now.isoformat(), "task_started_at": now.isoformat(),
                  "screen_pid": os.getpid(), "camera_pid": os.getpid(),
                  "camera_source": "quicktime_window", "camera_device": {
                      "window_id": 202, "window_owner": "QuickTime Player",
                      "window_title": "Movie Recording", "audio": False},
                  "files": {"screen": "screen.mov", "camera": "camera.mov"}}
        self.config = config
        (self.session / "setup.json").write_text(json.dumps(config), encoding="utf-8")
        (self.session / "session.json").write_text(json.dumps({"status": "recording", "session_id": self.session.name,
            "config": config, "camera_source": "quicktime_window",
            "verified_window": {"kCGWindowNumber": 101, "kCGWindowName": "Otty — test session",
                                "kCGWindowOwnerName": "Otty", "kCGWindowIsOnscreen": True},
            "verified_camera_window": {"kCGWindowNumber": 202, "kCGWindowName": "Movie Recording",
                                        "kCGWindowOwnerName": "QuickTime Player"},
            "recordings": {"formal": formal}}), encoding="utf-8")

    def manifest(self, *, readback=False):
        inputs = {name: deploy.PINNED_INPUTS.get(name, "1" * 64) for name in deploy.REQUIRED_INPUTS}
        value = {"schema": 2, "nonce": NONCE, "inputs": inputs}
        if not readback:
            value.update(artifacts={"launcher.json": "2" * 64, "scripts/diagnose.lua": "3" * 64,
                                    "slot.pending.json": "4" * 64}, private_binding_sha256="5" * 64)
        return value


class Renderer:
    @staticmethod
    def render(nonce):
        return {"launcher.json": b'{"id":"loom_slot_v2_' + nonce.encode() + b'"}\n',
                "scripts/diagnose.lua": b"-- schema 2 diagnostic\n",
                "slot.pending.json": _json({"schema": 2, "nonce": nonce, "state": "PENDING"})}

    @staticmethod
    def pending_bytes(nonce):
        return _json({"schema": 2, "nonce": nonce, "state": "PENDING"})

    @staticmethod
    def app_path(nonce):
        return "/nand/apps/loom_slot_v2_" + nonce

    @staticmethod
    def binding_path(nonce):
        return "/nand/inbox/v2_" + nonce + "-binding.json"

    @staticmethod
    def result_path(nonce):
        return "/nand/inbox/v2_" + nonce + "-result.json"


class V2DeployTests(unittest.TestCase):
    def test_real_frozen_transport_helpers_match_current_pins(self):
        with patch.object(deploy, "REPO", Path(__file__).resolve().parents[2]):
            helpers = deploy._load_helpers()
        self.assertIs(helpers.check, transport)
        self.assertIs(helpers.export, export_transport)

    def _patched_deploy(self, fixture, device):
        artifacts = Renderer.render(NONCE)
        manifest = fixture.manifest()
        patches = (
            patch.object(deploy, "EP04", fixture.ep04),
            patch.object(deploy, "REPO", fixture.root),
            patch.object(deploy, "_verify_inputs", return_value=manifest),
            patch.object(deploy, "_artifact_set", return_value=(Renderer, artifacts)),
            patch.object(deploy, "_load_private_binding", return_value=b'{"schema":2,"source":"/nand/private.lua"}\n'),
            patch.object(deploy, "_load_helpers", return_value=HELPERS),
        )
        with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5]:
            return deploy.deploy(fixture.session, NONCE, connection_factory=device.factory)

    def test_end_to_end_uses_exact_nonce_paths_24_requests_and_launcher_last(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture, device = Fixture(Path(directory)), FakeDevice()
            result = self._patched_deploy(fixture, device)
            self.assertEqual(result["phase"], "slot_uploaded_not_run")
            self.assertEqual((result["requests"], result["writes_verified"]), (24, 6))
            self.assertEqual([name for _kind, name in device.writes], [
                "/nand/apps/loom_slot_v2_" + NONCE,
                "/nand/apps/loom_slot_v2_" + NONCE + "/scripts",
                "/nand/apps/loom_slot_v2_" + NONCE + "/scripts/diagnose.lua",
                "/nand/inbox/v2_" + NONCE + "-binding.json",
                "/nand/inbox/v2_" + NONCE + "-result.json",
                "/nand/apps/loom_slot_v2_" + NONCE + "/launcher.json",
            ])
            self.assertEqual(device.writes[-1][1], "/nand/apps/loom_slot_v2_" + NONCE + "/launcher.json")
            journal = fixture.session / "日志" / deploy.DEPLOY_LOG
            contents = journal.read_text(encoding="utf-8")
            self.assertEqual(journal.stat().st_mode & 0o777, 0o600)
            self.assertNotIn(CANARY, contents)
            self.assertNotIn("/nand/private.lua", contents)
            self.assertEqual(json.loads(contents)["phase"], "slot_uploaded_not_run")

    def test_each_write_failure_stops_without_retry_or_following_write(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = Fixture(Path(directory))
            for index in range(1, 7):
                with self.subTest(write=index):
                    # A fresh exclusive journal/session is required for every attempt.
                    if index > 1:
                        fixture = Fixture(Path(directory) / str(index))
                    device = FakeDevice(fail_write_at=index)
                    with self.assertRaises(deploy.DeployFailure):
                        self._patched_deploy(fixture, device)
                    self.assertEqual(len(device.writes), index)
                    self.assertEqual(sum(request[0] == "POST" for request in device.requests), index)
                    journal = json.loads((fixture.session / "日志" / deploy.DEPLOY_LOG).read_text())
                    self.assertEqual(journal["requests"], len(device.requests))
                    self.assertEqual(len(journal["post_attempts"]), index)
                    self.assertTrue(all(item["state"] == "verified" for item in journal["post_attempts"][:-1]))
                    self.assertEqual(journal["post_attempts"][-1]["state"], "attempted_unknown")

    def test_bad_nonce_wrong_operation_and_host_session_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = Fixture(Path(directory))
            for value in ("bad", "A701C402A092", "a701c402a092/../x"):
                with self.subTest(nonce=value), self.assertRaises(deploy.DeployFailure):
                    deploy.deploy(fixture.session, value)
            readback = Fixture(Path(directory) / "readback", operation="readback")
            with self.assertRaises(deploy.DeployFailure):
                deploy.deploy(readback.session, NONCE)
            host = Path(directory) / "host-session"
            host.mkdir()
            with self.assertRaises(deploy.DeployFailure):
                deploy._safe_session_path(host, "deploy")

    def test_request_gate_rechecks_authorization_pid_and_time_budget(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = Fixture(Path(directory))
            budget = deploy.RequestBudget(fixture.session, operation="deploy")
            with patch.object(deploy, "validate_recording_gate", side_effect=deploy.DeployFailure("gate", "no")):
                with self.assertRaises(deploy.DeployFailure):
                    budget.before_request()
            self.assertEqual(budget.requests, 0)
            state_path = fixture.session / "session.json"
            state = json.loads(state_path.read_text())
            state["config"]["device_requests_allowed"] = False
            setup_path = fixture.session / "setup.json"
            setup = json.loads(setup_path.read_text())
            setup["device_requests_allowed"] = False
            state_path.write_text(json.dumps(state))
            setup_path.write_text(json.dumps(setup))
            with self.assertRaises(deploy.DeployFailure):
                deploy.validate_recording_gate(fixture.session, minimum_remaining=1)
            state["config"]["device_requests_allowed"] = True
            setup["device_requests_allowed"] = True
            state["recordings"]["formal"]["camera_pid"] = 999999999
            state_path.write_text(json.dumps(state))
            setup_path.write_text(json.dumps(setup))
            with self.assertRaises(deploy.DeployFailure) as caught:
                deploy.validate_recording_gate(fixture.session, minimum_remaining=1)
            self.assertEqual(caught.exception.kind, "recording_process_unavailable")

    def test_schema2_binding_loader_is_exclusive_to_private_fixture_and_rejects_v1(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = Fixture(Path(directory))
            secrets = fixture.root / ".secrets"
            backup = secrets / "mosaico-backups" / fixture.session.name
            backup.mkdir(parents=True, mode=0o700)
            for path in (secrets, secrets / "mosaico-backups", backup):
                path.chmod(0o700)
            path = backup / "binding-v2.json"
            body = _json({"schema": 2, "source": SOURCE})
            path.write_bytes(body); path.chmod(0o600)
            with patch.object(deploy, "REPO", fixture.root):
                loaded = deploy._load_private_binding(fixture.session, NONCE, hashlib.sha256(body).hexdigest())
                self.assertEqual(loaded, body)
                old = _json({"schema": 1, "source": SOURCE})
                path.write_bytes(old); path.chmod(0o600)
                with self.assertRaises(deploy.DeployFailure) as caught:
                    deploy._load_private_binding(fixture.session, NONCE, hashlib.sha256(old).hexdigest())
                self.assertEqual(caught.exception.kind, "private_binding_invalid")
                self.assertNotIn(SOURCE, str(caught.exception))

    def test_binding_rejects_symlink_mode_digest_schema_and_source_path(self):
        cases = (
            ("mode", "mode"), ("digest", "digest"), ("schema", "schema"),
            ("extra", "extra"), ("path", "path"), ("nonce_owned", "nonce_owned"),
            ("symlink", "symlink"),
        )
        for case, _ in cases:
            with self.subTest(case=case), tempfile.TemporaryDirectory() as directory:
                fixture = Fixture(Path(directory))
                secrets = fixture.root / ".secrets"
                backup = secrets / "mosaico-backups" / fixture.session.name
                backup.mkdir(parents=True, mode=0o700)
                for folder in (secrets, secrets / "mosaico-backups", backup):
                    folder.chmod(0o700)
                path = backup / "binding-v2.json"
                value = {"schema": 2, "source": SOURCE}
                if case == "schema": value["schema"] = 1
                if case == "extra": value["extra"] = True
                if case == "path": value["source"] = "/nand/../escape"
                if case == "nonce_owned": value["source"] = "/nand/inbox/v2_" + NONCE + "-missing"
                body = _json(value)
                with patch.object(deploy, "REPO", fixture.root):
                    if case == "symlink":
                        target = backup / "target.json"
                        target.write_bytes(body); target.chmod(0o600)
                        path.symlink_to(target)
                        expected_kind = "private_file_unsafe"
                    else:
                        path.write_bytes(body)
                        path.chmod(0o644 if case == "mode" else 0o600)
                        expected_kind = ("private_binding_hash_mismatch" if case == "digest"
                                         else "private_file_unsafe" if case == "mode"
                                         else "private_binding_invalid")
                    expected = "0" * 64 if case == "digest" else hashlib.sha256(body).hexdigest()
                    with self.assertRaises(deploy.DeployFailure) as caught:
                        deploy._load_private_binding(fixture.session, NONCE, expected)
                    self.assertEqual(caught.exception.kind, expected_kind)

    def test_reviewed_manifest_exact_keys_hashes_artifacts_and_pins(self):
        def validate(mutator=None, *, changed_pin=False):
            with tempfile.TemporaryDirectory() as directory:
                fixture = Fixture(Path(directory))
                tools = fixture.root / "tools"
                tools.mkdir()
                first, pinned = tools / "probe.py", tools / "pinned.py"
                first.write_bytes(b"probe-v2")
                pinned.write_bytes(b"pin-current" if changed_pin else b"pin-locked")
                pins = {"tools/pinned.py": hashlib.sha256(b"pin-locked").hexdigest()}
                manifest = {"schema": 2, "nonce": NONCE, "inputs": {
                    "tools/probe.py": hashlib.sha256(first.read_bytes()).hexdigest(),
                    "tools/pinned.py": hashlib.sha256(pinned.read_bytes()).hexdigest()}}
                if mutator:
                    mutator(manifest)
                (fixture.session / "代码证据" / "reviewed-inputs.json").write_text(
                    json.dumps(manifest), encoding="utf-8")
                with patch.object(deploy, "REPO", fixture.root), \
                        patch.object(deploy, "REQUIRED_INPUTS", {"tools/probe.py", "tools/pinned.py"}), \
                        patch.object(deploy, "PINNED_INPUTS", pins):
                    return deploy._verify_inputs(fixture.session, NONCE, readback=True)

        self.assertEqual(validate()["schema"], 2)
        failures = (
            (lambda value: value.update(extra=True), "reviewed_manifest_invalid"),
            (lambda value: value.update(nonce="b701c402a092"), "reviewed_manifest_invalid"),
            (lambda value: value.pop("inputs"), "reviewed_manifest_invalid"),
            (lambda value: value["inputs"].update({"tools/extra.py": "0" * 64}), "reviewed_inputs_invalid"),
            (lambda value: value["inputs"].update({"tools/probe.py": "xyz"}), "reviewed_input_hash_invalid"),
        )
        for mutate, kind in failures:
            with self.subTest(kind=kind), self.assertRaises(deploy.DeployFailure) as caught:
                validate(mutate)
            self.assertEqual(caught.exception.kind, kind)
        with self.assertRaises(deploy.DeployFailure) as caught:
            validate(changed_pin=True)
        self.assertEqual(caught.exception.kind, "reviewed_input_hash_mismatch")

    def test_artifact_set_rejects_wrong_exact_set_hash_and_pending_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = Fixture(Path(directory))
            artifacts = Renderer.render(NONCE)
            manifest = fixture.manifest()
            manifest["artifacts"] = {name: hashlib.sha256(body).hexdigest() for name, body in artifacts.items()}
            with patch.object(deploy, "_load_frozen_module", return_value=Renderer):
                self.assertEqual(deploy._artifact_set(fixture.session, NONCE, manifest)[1], artifacts)
                extra = dict(manifest, artifacts=dict(manifest["artifacts"], extra="0" * 64))
                with self.assertRaises(deploy.DeployFailure) as caught:
                    deploy._artifact_set(fixture.session, NONCE, extra)
                self.assertEqual(caught.exception.kind, "reviewed_artifact_set_invalid")
                wrong_hash = dict(manifest, artifacts={**manifest["artifacts"], "launcher.json": "0" * 64})
                with self.assertRaises(deploy.DeployFailure) as caught:
                    deploy._artifact_set(fixture.session, NONCE, wrong_hash)
                self.assertEqual(caught.exception.kind, "reviewed_artifact_hash_mismatch")
                wrong_pending = dict(manifest, artifacts={**manifest["artifacts"],
                    "slot.pending.json": hashlib.sha256(b'{"nonce":"wrong"}').hexdigest()})
                with patch.object(Renderer, "render", return_value={**artifacts,
                        "slot.pending.json": b'{"nonce":"wrong"}'}):
                    with self.assertRaises(deploy.DeployFailure) as caught:
                        deploy._artifact_set(fixture.session, NONCE, wrong_pending)
                self.assertEqual(caught.exception.kind, "pending_slot_mismatch")

    def test_remote_collision_and_existing_journal_never_replay(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture, device = Fixture(Path(directory)), FakeDevice()
            device.directories.add("/nand/apps/loom_slot_v2_" + NONCE)
            with self.assertRaises(deploy.DeployFailure) as caught:
                self._patched_deploy(fixture, device)
            self.assertEqual(caught.exception.kind, "remote_artifact_collision")
            self.assertEqual(len(device.writes), 0)
            self.assertFalse(any(request[0] == "POST" for request in device.requests))
        with tempfile.TemporaryDirectory() as directory:
            fixture, device = Fixture(Path(directory)), FakeDevice()
            journal = fixture.session / "日志" / deploy.DEPLOY_LOG
            journal.write_text("preserve-this-existing-journal\n", encoding="utf-8")
            with self.assertRaises(deploy.DeployFailure) as caught:
                self._patched_deploy(fixture, device)
            self.assertEqual(caught.exception.kind, "journal_already_exists")
            self.assertEqual(journal.read_text(encoding="utf-8"), "preserve-this-existing-journal\n")
            self.assertEqual(device.requests, [])

    def test_request_and_time_caps_and_gate_revocation_after_first_request(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = Fixture(Path(directory))
            budget = deploy.RequestBudget(fixture.session, operation="deploy")
            budget.requests = budget.max_requests
            with patch.object(deploy, "validate_recording_gate"):
                with self.assertRaises(deploy.DeployFailure) as caught:
                    budget.before_request()
            self.assertEqual(caught.exception.kind, "request_limit_exceeded")
            budget = deploy.RequestBudget(fixture.session, operation="deploy")
            budget.started -= budget.max_seconds + 1
            with self.assertRaises(deploy.DeployFailure) as caught:
                budget.timeout()
            self.assertEqual(caught.exception.kind, "total_deadline_exceeded")

            def revoke_after_first(count):
                if count == 1:
                    state_path = fixture.session / "session.json"
                    state = json.loads(state_path.read_text())
                    state["config"]["device_requests_allowed"] = False
                    state_path.write_text(json.dumps(state))
                    setup_path = fixture.session / "setup.json"
                    setup = json.loads(setup_path.read_text())
                    setup["device_requests_allowed"] = False
                    setup_path.write_text(json.dumps(setup))

            device = FakeDevice(after_request=revoke_after_first)
            with self.assertRaises(deploy.DeployFailure) as caught:
                self._patched_deploy(fixture, device)
            self.assertEqual(caught.exception.kind, "recording_config_not_allowed")
            self.assertEqual(len(device.requests), 1)
            journal = json.loads((fixture.session / "日志" / deploy.DEPLOY_LOG).read_text())
            self.assertEqual(journal["requests"], 1)

    def test_gate_rejects_session_and_window_identity_mismatch(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = Fixture(Path(directory))
            state_path = fixture.session / "session.json"
            original = json.loads(state_path.read_text())
            for mutate in (
                lambda state: state.update(session_id="another-session"),
                lambda state: state["verified_window"].update(kCGWindowNumber=999),
                lambda state: state["verified_camera_window"].update(kCGWindowOwnerName="Other App"),
            ):
                state = json.loads(json.dumps(original)); mutate(state)
                state_path.write_text(json.dumps(state))
                with self.assertRaises(deploy.DeployFailure):
                    deploy.validate_recording_gate(fixture.session, minimum_remaining=1)


class V2ReadbackTests(unittest.TestCase):
    def _read(self, fixture, device):
        manifest = fixture.manifest(readback=True)
        with patch.object(deploy, "EP04", fixture.ep04), patch.object(deploy, "REPO", fixture.root), \
                patch.object(deploy, "_verify_inputs", return_value=manifest), \
                patch.object(deploy, "_load_helpers", return_value=HELPERS), \
                patch.object(deploy, "_load_frozen_module", return_value=contract):
            return deploy.read_result(fixture.session, NONCE, connection_factory=device.factory)

    def test_single_nonce_read_accepts_only_v2_and_never_uses_v1_classifier(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = Fixture(Path(directory), operation="readback")
            body = _json({"schema": 2, "nonce": NONCE, "state": "PENDING"})
            device = FakeDevice(single_response=FakeResponse(body))
            result = self._read(fixture, device)
            self.assertEqual(result, {"classification": "pending", "nonce": NONCE})
            self.assertEqual(len(device.requests), 1)
            self.assertEqual(device.requests[0][:2], ("GET", "/files/inbox/v2_" + NONCE + "-result.json"))
            self.assertNotIn("binding", device.requests[0][1])
            self.assertEqual(json.loads((fixture.session / "日志" / deploy.READBACK_LOG).read_text())["requests"], 1)

    def test_v1_schema_is_unknown_and_exact_8192_limit_is_enforced(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = Fixture(Path(directory), operation="readback")
            v1 = _json({"schema": 1, "nonce": NONCE, "state": "COMPLETED", "result": {}})
            device = FakeDevice(single_response=FakeResponse(v1))
            self.assertEqual(self._read(fixture, device)["classification"], "unknown")
            for size, expected_error in ((deploy.MAX_RESULT_BYTES, None), (deploy.MAX_RESULT_BYTES + 1, "response_size_limit")):
                next_fixture = Fixture(Path(directory) / str(size), operation="readback")
                device = FakeDevice(single_response=FakeResponse(b"x" * size))
                if expected_error is None:
                    self.assertEqual(self._read(next_fixture, device)["classification"], "unknown")
                else:
                    with self.assertRaises(deploy.DeployFailure) as caught:
                        self._read(next_fixture, device)
                    self.assertEqual(caught.exception.kind, expected_error)
                self.assertEqual(len(device.requests), 1)

    def test_truncation_404_auth_redirect_and_transport_failure_stop_after_one_request(self):
        cases = (
            (FakeResponse(b"short", declared_length=99), "incomplete_response"),
            (FakeResponse(b"not found", 404), "readback_unavailable"),
            (FakeResponse(b"unauthorized", 401), "authentication_required"),
            (FakeResponse(b"forbidden", 403), "authentication_required"),
            (FakeResponse(b"redirect", 302), "redirect_refused"),
        )
        for index, (response, kind) in enumerate(cases):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as directory:
                fixture = Fixture(Path(directory), operation="readback")
                device = FakeDevice(single_response=response)
                with self.assertRaises(deploy.DeployFailure) as caught:
                    self._read(fixture, device)
                self.assertEqual(caught.exception.kind, kind)
                self.assertEqual(len(device.requests), 1)
        with tempfile.TemporaryDirectory() as directory:
            fixture = Fixture(Path(directory), operation="readback")
            class BrokenConnection:
                def request(self, *args, **kwargs): pass
                def getresponse(self): raise TimeoutError(CANARY)
                def close(self): pass
            with patch.object(deploy, "EP04", fixture.ep04), patch.object(deploy, "REPO", fixture.root), \
                    patch.object(deploy, "_verify_inputs", return_value=fixture.manifest(readback=True)), \
                    patch.object(deploy, "_load_helpers", return_value=HELPERS), \
                    patch.object(deploy, "_load_frozen_module", return_value=contract):
                with self.assertRaises(deploy.DeployFailure) as caught:
                    deploy.read_result(fixture.session, NONCE, connection_factory=lambda *_a, **_k: BrokenConnection())
            self.assertEqual(caught.exception.kind, "transport_failure")
            self.assertNotIn(CANARY, str(caught.exception))


class V2HTTPPolicyTests(unittest.TestCase):
    class Budget:
        def __init__(self): self.calls = 0
        def before_request(self): self.calls += 1
        def timeout(self): return 1.0
        def check_deadline(self): return None

    def test_only_nonce_scoped_routes_and_exact_write_bodies_are_accepted(self):
        budget = self.Budget()
        http = deploy.CompleteDeviceHTTP(budget, NONCE, connection_factory=lambda *_a, **_k: self.fail("network reached"))
        invalid = (
            ("GET", "/api/restart", None),
            ("GET", "/api/files?path=%2F", b"body"),
            ("GET", "/files/apps/loom_slot_v2_deadbeef0000/launcher.json", None),
            ("POST", "/api/files/mkdir", b'{"path":"/apps/unowned","recursive":false}'),
            ("POST", "/api/files/mkdir", b"{}"),
            ("POST", "/api/files/upload?path=%2Finbox%2Fv2_" + NONCE + "-binding.json", "not-bytes"),
            ("POST", "/api/files/upload?path=%2Finbox%2Fv2_" + NONCE + "-binding.json", b"x" * (deploy.UPLOAD_MAX_BYTES + 1)),
            ("GET", "http://10.0.0.129/api/status", None),
            ("GET", "/api/status#fragment", None),
        )
        for method, path, body in invalid:
            with self.subTest(method=method, path=path[:48]), self.assertRaises(deploy.DeployFailure) as caught:
                http.request(method, path, body=body, stage="policy")
            self.assertEqual(caught.exception.kind, "request_rejected")
        self.assertEqual(budget.calls, 0)

    def test_nonce_mismatch_never_constructs_connection(self):
        budget = self.Budget()
        http = deploy.CompleteDeviceHTTP(budget, NONCE, connection_factory=lambda *_a, **_k: self.fail("network reached"))
        for path in ("/api/files?path=%2Fapps%2Floom_slot_v2_deadbeef0000",
                     "/api/files/upload?path=%2Fapps%2Floom_slot_v2_deadbeef0000%2Flauncher.json"):
            with self.subTest(path=path), self.assertRaises(deploy.DeployFailure):
                http.request("GET" if "upload" not in path else "POST", path,
                             body=None if "upload" not in path else b"x", stage="policy")
        self.assertEqual(budget.calls, 0)


if __name__ == "__main__":
    unittest.main()
