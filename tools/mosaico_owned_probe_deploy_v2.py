"""Bounded schema-2 owned-probe upload and single-result readback driver.

This tool never runs a Works entry. Deployment writes only a fresh nonce-owned
directory and inbox files; result readback is a separate, single-GET operation.
"""
from __future__ import annotations

import hashlib
import http.client
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys
import time
from datetime import datetime, timezone
from urllib.parse import quote


REPO = Path(__file__).resolve().parents[1]
EP04 = REPO / "copis" / "宣传计划" / "05-Mosaico实机纪录" / "EP04-LoomRuntime上传与验证" / "执行记录"
DEVICE_HOST = "10.0.0.129"
DEVICE_PORT = 80
REQUEST_TIMEOUT_SECONDS = 4.0
DEPLOY_TOTAL_REQUESTS = 24
DEPLOY_TOTAL_SECONDS = 90.0
READBACK_TOTAL_REQUESTS = 1
READBACK_TOTAL_SECONDS = 15.0
RECORDING_MARGIN_SECONDS = 15.0
UPLOAD_MAX_BYTES = 256 * 1024
MAX_RESULT_BYTES = 8192
NONCE_RE = re.compile(r"^[0-9a-f]{12}$")
SESSION_RE = re.compile(r"^2026-\d{2}-\d{2}-ep04-owned-probe-v2-(deploy|readback)-\d+$")
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
DEPLOY_LOG = "owned-probe-v2-deploy.json"
READBACK_LOG = "owned-probe-v2-readback.json"

# These are the reviewed, schema-2 runtime inputs. The per-session manifest also
# pins this deployer itself, preventing an unreviewed driver from making requests.
REQUIRED_INPUTS = {
    "tools/mosaico_owned_probe_deploy_v2.py",
    "tools/mosaico_owned_probe_entry_v2.py",
    "tools/mosaico_owned_probe_contract_v2.py",
    "tools/mosaico_export_probe_v2.lua",
    "tools/mosaico_export_probe_deploy.py",
    "tools/mosaico_check_deploy.py",
}
PINNED_INPUTS = {
    "tools/mosaico_owned_probe_entry_v2.py": "edcedd3b22106e140c08aaa49750d891d6a0b83693d42be7b35c473e2daf00e0",
    "tools/mosaico_owned_probe_contract_v2.py": "d3f5a38dadd8233ae6ea63ab9a293388c402231b78182aef3bc2d54cedd887d4",
    "tools/mosaico_export_probe_v2.lua": "d96ec556b7e3f33eb71d8f32901e48bb48cbfab328ce86faf258a686e118ecbb",
    "tools/mosaico_export_probe_deploy.py": "09077c865b813148ee033124580579167c8bc854b986d60708c36146afadff15",
    "tools/mosaico_check_deploy.py": "65e8bbc6c2d90d2bcd9263a653d12db3ad6bbbdd162c18259a97aeae0343275b",
}


class DeployFailure(Exception):
    """A stable error that never contains device paths, response text, or secrets."""

    def __init__(self, stage: str, kind: str):
        super().__init__(kind)
        self.stage, self.kind = stage, kind


def _fail(stage: str, kind: str):
    raise DeployFailure(stage, kind)


def _sha256(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def _json_bytes(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def _valid_nonce(nonce: object) -> bool:
    return isinstance(nonce, str) and NONCE_RE.fullmatch(nonce) is not None


def _json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate_json_key")
        result[key] = value
    return result


def _read_json(path: Path, stage: str, kind: str, *, maximum=1024 * 1024) -> dict:
    try:
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode) or info.st_size > maximum:
            _fail(stage, kind)
        value = json.loads(path.read_bytes(), object_pairs_hook=_json_object)
    except DeployFailure:
        raise
    except Exception:
        _fail(stage, kind)
    if not isinstance(value, dict):
        _fail(stage, kind)
    return value


def _safe_session_path(value: str | Path, operation: str) -> Path:
    try:
        candidate = Path(value)
    except (TypeError, ValueError):
        _fail("preflight", "session_path_invalid")
    if (not candidate.is_absolute() or candidate.resolve(strict=False) != candidate
            or candidate.parent != EP04 or not SESSION_RE.fullmatch(candidate.name)):
        _fail("preflight", "session_path_not_allowed")
    expected_mode = "deploy" if operation == "deploy" else "readback"
    if candidate.name.split("-v2-", 1)[1].split("-", 1)[0] != expected_mode:
        _fail("preflight", "session_operation_mismatch")
    try:
        info = candidate.lstat()
    except OSError:
        _fail("preflight", "session_unavailable")
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
        _fail("preflight", "session_unavailable")
    return candidate


def _check_directory(path: Path, *, mode: int | None = None, stage="preflight", kind="directory_unavailable") -> None:
    try:
        info = path.lstat()
    except OSError:
        _fail(stage, kind)
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
        _fail(stage, kind)
    if mode is not None and stat.S_IMODE(info.st_mode) != mode:
        _fail(stage, kind)


def _aware_time(value: object, stage: str, kind: str) -> datetime:
    if not isinstance(value, str):
        _fail(stage, kind)
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        _fail(stage, kind)
    if parsed.tzinfo is None:
        _fail(stage, kind)
    return parsed.astimezone(timezone.utc)


def _pid_alive(pid: object) -> bool:
    if type(pid) is not int or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except (OSError, ValueError, OverflowError):
        return False


def validate_recording_gate(session: Path, *, minimum_remaining: float) -> None:
    """Require this exact formal two-track session before every HTTP request."""
    state = _read_json(session / "session.json", "recording_gate", "recording_gate_unavailable")
    setup = _read_json(session / "setup.json", "recording_gate", "recording_setup_unavailable")
    config = state.get("config")
    recordings = state.get("recordings")
    formal = recordings.get("formal") if isinstance(recordings, dict) else None
    if (state.get("status") != "recording" or not isinstance(config, dict) or config != setup
            or state.get("session_id") != session.name
            or config.get("camera_source") != "quicktime_window"
            or config.get("preserve_screen_source") is not True
            or config.get("device_requests_allowed") is not True
            or type(config.get("seconds")) is not int or config["seconds"] <= 0
            or state.get("camera_source") != "quicktime_window"
            or not isinstance(formal, dict)
            or formal.get("camera_source") != "quicktime_window"
            or type(formal.get("requested_seconds")) is not int
            or formal["requested_seconds"] != config["seconds"]):
        _fail("recording_gate", "recording_config_not_allowed")
    if not isinstance(formal.get("files"), dict) or not all(
            isinstance(formal["files"].get(k), str) and formal["files"][k]
            for k in ("screen", "camera")):
        _fail("recording_gate", "recording_files_invalid")
    screen = state.get("verified_window")
    camera = state.get("verified_camera_window")
    camera_device = formal.get("camera_device")
    if (not isinstance(screen, dict) or not isinstance(camera, dict) or not isinstance(camera_device, dict)
            or type(config.get("window_id")) is not int
            or config["window_id"] != screen.get("kCGWindowNumber")
            or config.get("window_title") != screen.get("kCGWindowName")
            or screen.get("kCGWindowOwnerName") != "Otty"
            or screen.get("kCGWindowIsOnscreen") is not True
            or type(config.get("camera_window_id")) is not int
            or config["camera_window_id"] != camera.get("kCGWindowNumber")
            or config["camera_window_id"] != camera_device.get("window_id")
            or config.get("camera_window_owner") != "QuickTime Player"
            or config["camera_window_owner"] != camera.get("kCGWindowOwnerName")
            or config["camera_window_owner"] != camera_device.get("window_owner")
            or config.get("camera_window_title") != camera.get("kCGWindowName")
            or config["camera_window_title"] != camera_device.get("window_title")
            or camera_device.get("audio") is not False):
        _fail("recording_gate", "recording_window_mismatch")
    launched = []
    for launch_key, pid_key in (("screen_launch_at", "screen_pid"), ("camera_launch_at", "camera_pid")):
        launched.append(_aware_time(formal.get(launch_key), "recording_gate", "recording_timing_invalid"))
        if not _pid_alive(formal.get(pid_key)):
            _fail("recording_gate", "recording_process_unavailable")
    ready = _aware_time(formal.get("both_ready_at"), "recording_gate", "recording_gate_not_ready")
    started = _aware_time(formal.get("task_started_at"), "recording_gate", "recording_gate_not_ready")
    now = datetime.now(timezone.utc)
    if max(launched) > ready or ready > started or started > now:
        _fail("recording_gate", "recording_gate_not_ready")
    remaining = config["seconds"] - (now - min(launched)).total_seconds()
    if remaining < minimum_remaining:
        _fail("recording_gate", "recording_budget_exhausted")


def _safe_relative_repo_file(value: object) -> Path:
    if not isinstance(value, str) or not value or "\\" in value or "\x00" in value:
        _fail("frozen_inputs", "input_path_invalid")
    relative = PurePosixPath(value)
    if (relative.is_absolute() or relative.as_posix() != value
            or any(part in {"", ".", ".."} for part in relative.parts)
            or relative.parts[0] not in {"tools", "tests"}):
        _fail("frozen_inputs", "input_path_not_allowed")
    current = REPO
    for part in relative.parts:
        current = current / part
        try:
            info = current.lstat()
        except OSError:
            _fail("frozen_inputs", "input_unavailable")
        if stat.S_ISLNK(info.st_mode) or (current == REPO.joinpath(*relative.parts) and info.st_size > 2 * 1024 * 1024):
            _fail("frozen_inputs", "input_unsafe")
    if not current.is_file() or current.resolve(strict=True) != current:
        _fail("frozen_inputs", "input_unsafe")
    return current


def _verify_inputs(session: Path, nonce: str, *, readback: bool) -> dict:
    evidence = session / "代码证据"
    _check_directory(evidence)
    manifest = _read_json(evidence / "reviewed-inputs.json", "frozen_inputs", "reviewed_manifest_unavailable")
    expected_keys = {"schema", "nonce", "inputs"} if readback else {
        "schema", "nonce", "inputs", "artifacts", "private_binding_sha256"}
    if (set(manifest) != expected_keys or type(manifest.get("schema")) is not int
            or manifest["schema"] != 2 or manifest.get("nonce") != nonce):
        _fail("frozen_inputs", "reviewed_manifest_invalid")
    inputs = manifest.get("inputs")
    if not isinstance(inputs, dict) or set(inputs) != REQUIRED_INPUTS:
        _fail("frozen_inputs", "reviewed_inputs_invalid")
    for relative, digest in inputs.items():
        if not isinstance(digest, str) or SHA_RE.fullmatch(digest) is None:
            _fail("frozen_inputs", "reviewed_input_hash_invalid")
        path = _safe_relative_repo_file(relative)
        try:
            actual = _sha256(path.read_bytes())
        except OSError:
            _fail("frozen_inputs", "input_unavailable")
        if actual != digest or (relative in PINNED_INPUTS and actual != PINNED_INPUTS[relative]):
            _fail("frozen_inputs", "reviewed_input_hash_mismatch")
    for relative, expected in PINNED_INPUTS.items():
        if inputs.get(relative) != expected:
            _fail("frozen_inputs", "pinned_input_mismatch")
    return manifest


def _load_frozen_module(name: str, relative: str):
    path = _safe_relative_repo_file(relative)
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        _fail("frozen_inputs", "module_unavailable")
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception:
        _fail("frozen_inputs", "module_unavailable")
    return module


def _load_helpers():
    tools_dir = str(REPO / "tools")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    try:
        import mosaico_check_deploy as check_helpers
        import mosaico_export_probe_deploy as export_helpers
    except Exception:
        _fail("frozen_inputs", "transport_helpers_unavailable")
    required = ("_listing", "_read_remote", "_json_ok", "_api_path", "DeployFailure")
    if any(not hasattr(check_helpers, name) for name in required) or any(
            not callable(getattr(export_helpers, name, None))
            for name in ("_mkdir", "_upload_and_readback", "_assert_dir_entry")):
        _fail("frozen_inputs", "transport_helpers_invalid")
    for module, relative in ((check_helpers, "tools/mosaico_check_deploy.py"),
                             (export_helpers, "tools/mosaico_export_probe_deploy.py")):
        expected = _safe_relative_repo_file(relative)
        try:
            loaded_path = Path(module.__file__).resolve(strict=True)
            actual = _sha256(loaded_path.read_bytes())
        except Exception:
            _fail("frozen_inputs", "transport_helpers_unavailable")
        if loaded_path != expected or actual != PINNED_INPUTS[relative]:
            _fail("frozen_inputs", "transport_helpers_mismatch")
    if getattr(export_helpers, "shared", None) is not check_helpers:
        _fail("frozen_inputs", "transport_helpers_mismatch")
    return type("FrozenHelpers", (), {"check": check_helpers, "export": export_helpers,
                                      "DeployFailure": check_helpers.DeployFailure})


def _validate_source_path(value: object) -> bool:
    if not isinstance(value, str) or not value.startswith("/nand/") or len(value) > 512 or value.endswith("/") or "//" in value:
        return False
    try:
        value.encode("ascii")
    except UnicodeEncodeError:
        return False
    if any(ord(ch) < 0x20 or ord(ch) > 0x7e or ch in "\\:" for ch in value):
        return False
    for part in value.split("/")[1:]:
        if not part or part in {".", ".."} or len(part) > 255 or part.endswith((".", " ")):
            return False
    return True


def _load_private_binding(session: Path, nonce: str, expected_digest: object) -> bytes:
    backup = REPO / ".secrets" / "mosaico-backups" / session.name
    for directory in (REPO / ".secrets", REPO / ".secrets" / "mosaico-backups", backup):
        _check_directory(directory, mode=0o700, stage="private_binding", kind="private_directory_unsafe")
    path = backup / "binding-v2.json"
    try:
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o600 or info.st_size > 2048:
            _fail("private_binding", "private_file_unsafe")
        body = path.read_bytes()
    except DeployFailure:
        raise
    except Exception:
        _fail("private_binding", "private_file_unavailable")
    if not isinstance(expected_digest, str) or SHA_RE.fullmatch(expected_digest) is None or _sha256(body) != expected_digest:
        _fail("private_binding", "private_binding_hash_mismatch")
    try:
        value = json.loads(body, object_pairs_hook=_json_object)
    except Exception:
        _fail("private_binding", "private_binding_invalid")
    if (not isinstance(value, dict) or set(value) != {"schema", "source"}
            or type(value.get("schema")) is not int or value["schema"] != 2
            or not _validate_source_path(value.get("source"))
            or value["source"] in {"/nand/inbox/b_2679edd93d70-source-export.bin",
                                   "/nand/inbox/b_2679edd93d70-source-export.report",
                                   "/nand/inbox/v2_" + nonce + "-missing"}):
        _fail("private_binding", "private_binding_invalid")
    return body


class Journal:
    """Exclusive private-mode journal; never records paths, bodies, or exceptions."""
    def __init__(self, path: Path, operation: str, nonce: str):
        self.path = path
        self.data = {"schema": 2, "operation": operation, "nonce": nonce,
                     "phase": "created", "requests": 0, "post_attempts": []}
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        try:
            self.fd = os.open(path, flags, 0o600)
            os.fchmod(self.fd, 0o600)
            if not stat.S_ISREG(os.fstat(self.fd).st_mode):
                _fail("journal", "journal_unsafe")
        except FileExistsError:
            _fail("journal", "journal_already_exists")
        except DeployFailure:
            raise
        except Exception:
            _fail("journal", "journal_unavailable")
        self.update()

    def update(self, **values):
        self.data.update(values)
        body = (json.dumps(self.data, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")
        try:
            os.lseek(self.fd, 0, os.SEEK_SET)
            os.ftruncate(self.fd, 0)
            view = memoryview(body)
            while view:
                written = os.write(self.fd, view)
                view = view[written:]
            os.fsync(self.fd)
        except Exception:
            _fail("journal", "journal_write_failed")

    def post_before(self, label: str, body: bytes):
        item = {"label": label, "state": "attempted_unknown", "bytes": len(body), "sha256": _sha256(body)}
        self.data["post_attempts"].append(item)
        self.update(phase="write_in_progress")
        return item

    def post_accepted(self, item):
        item["state"] = "accepted"
        self.update()

    def post_verified(self, item):
        item["state"] = "verified"
        self.update()

    def close(self):
        if getattr(self, "fd", None) is not None:
            os.close(self.fd)
            self.fd = None


class RequestBudget:
    def __init__(self, session: Path, *, operation: str):
        self.session = session
        self.operation = operation
        self.started = time.monotonic()
        self.requests = 0
        self.max_requests = DEPLOY_TOTAL_REQUESTS if operation == "deploy" else READBACK_TOTAL_REQUESTS
        self.max_seconds = DEPLOY_TOTAL_SECONDS if operation == "deploy" else READBACK_TOTAL_SECONDS

    def before_request(self):
        elapsed = time.monotonic() - self.started
        if elapsed >= self.max_seconds:
            _fail("budget", "total_deadline_exceeded")
        if self.requests >= self.max_requests:
            _fail("budget", "request_limit_exceeded")
        validate_recording_gate(self.session, minimum_remaining=RECORDING_MARGIN_SECONDS)
        self.requests += 1

    def timeout(self) -> float:
        remaining = self.max_seconds - (time.monotonic() - self.started)
        if remaining <= 0:
            _fail("budget", "total_deadline_exceeded")
        return min(REQUEST_TIMEOUT_SECONDS, remaining)

    def check_deadline(self):
        if time.monotonic() - self.started >= self.max_seconds:
            _fail("budget", "total_deadline_exceeded")


class CompleteDeviceHTTP:
    """Fixed endpoint, one-shot requests, complete bounded bodies, no redirects."""
    def __init__(self, budget: RequestBudget, nonce: str, connection_factory=None):
        if not _valid_nonce(nonce):
            _fail("preflight", "nonce_invalid")
        self.budget = budget
        self.nonce = nonce
        self.connection_factory = connection_factory or http.client.HTTPConnection

    def request(self, method: str, path: str, *, body: bytes | None = None, stage: str,
                response_limit: int = 64 * 1024, headers: dict[str, str] | None = None):
        if not isinstance(path, str):
            _fail(stage, "request_rejected")
        app_api = "/apps/loom_slot_v2_" + self.nonce
        inbox_names = {"/inbox/v2_" + self.nonce + suffix for suffix in ("-binding.json", "-result.json")}
        listing_paths = {"%2F", "%2Fapps", "%2Finbox", quote(app_api, safe=""),
                         quote(app_api + "/scripts", safe="")}
        readable_api_paths = {app_api + "/scripts/diagnose.lua", app_api + "/launcher.json"} | inbox_names
        upload_api_paths = readable_api_paths
        mkdir_bodies = {(_json_bytes({"path": app_api, "recursive": False})),
                        (_json_bytes({"path": app_api + "/scripts", "recursive": False}))}
        is_listing = method == "GET" and path.startswith("/api/files?path=") and path[len("/api/files?path="):] in listing_paths
        is_upload = method == "POST" and path.startswith("/api/files/upload?path=") and path[len("/api/files/upload?path="):] in {
            quote(api, safe="") for api in upload_api_paths}
        is_read = method == "GET" and path.startswith("/files/") and path[len("/files"):] in readable_api_paths
        is_mkdir = path == "/api/files/mkdir" and method == "POST" and body in mkdir_bodies
        allowed = (method == "GET" and path == "/api/status") or is_listing or is_upload or is_read or is_mkdir
        if (method not in {"GET", "POST"} or not path.startswith("/")
                or not allowed or "#" in path or "\\" in path or "\x00" in path
                or (method == "GET" and body is not None)
                or (method == "POST" and (not isinstance(body, bytes) or len(body) > UPLOAD_MAX_BYTES))
                or type(response_limit) is not int or response_limit < 0):
            _fail(stage, "request_rejected")
        self.budget.before_request()
        connection = None
        try:
            connection = self.connection_factory(DEVICE_HOST, DEVICE_PORT, timeout=self.budget.timeout())
            request_headers = {"Accept-Encoding": "identity", "Cache-Control": "no-cache", "Connection": "close"}
            if body is not None:
                request_headers.update({"Content-Type": "application/octet-stream", "Content-Length": str(len(body))})
            if headers:
                request_headers.update(headers)
            connection.request(method, path, body=body, headers=request_headers)
            response = connection.getresponse()
            if response.status in (301, 302, 303, 307, 308):
                _fail(stage, "redirect_refused")
            if response.status in (401, 403):
                _fail(stage, "authentication_required")
            raw_length = response.getheader("Content-Length")
            expected = None
            if raw_length is not None:
                try:
                    expected = int(raw_length)
                except (ValueError, TypeError, OverflowError):
                    _fail(stage, "response_length_invalid")
                if expected < 0:
                    _fail(stage, "response_length_invalid")
                if expected > response_limit:
                    _fail(stage, "response_size_limit")
            received = bytearray()
            while expected is None or len(received) < expected:
                self.budget.check_deadline()
                size = min(4096, response_limit + 1 - len(received))
                if size <= 0:
                    _fail(stage, "response_size_limit")
                read_once = getattr(response, "read1", None)
                chunk = read_once(size) if callable(read_once) else response.read(size)
                if not isinstance(chunk, (bytes, bytearray)):
                    _fail(stage, "response_body_invalid")
                if not chunk:
                    break
                received.extend(chunk)
                if len(received) > response_limit:
                    _fail(stage, "response_size_limit")
            self.budget.check_deadline()
            if expected is not None and len(received) != expected:
                _fail(stage, "incomplete_response")
            if expected is not None and getattr(response, "length", None) not in (None, 0):
                _fail(stage, "incomplete_response")
            return int(response.status), bytes(received)
        except DeployFailure:
            raise
        except http.client.IncompleteRead:
            _fail(stage, "incomplete_response")
        except Exception:
            _fail(stage, "transport_failure")
        finally:
            if connection is not None:
                try:
                    connection.close()
                except Exception:
                    pass


def _remote_preflight(http: CompleteDeviceHTTP, helpers, nonce: str):
    status, body = http.request("GET", "/api/status", stage="device_status")
    if status != 200:
        _fail("device_status", "unexpected_http_status")
    try:
        value = json.loads(body)
    except Exception:
        _fail("device_status", "response_not_json")
    if not isinstance(value, dict) or value.get("wifi_connected") is not True or value.get("storage_base_path") != "/nand":
        _fail("device_status", "device_state_not_allowed")
    root = helpers.check._listing(http, "/nand", "root_preflight")
    apps = helpers.check._listing(http, "/nand/apps", "apps_preflight")
    inbox = helpers.check._listing(http, "/nand/inbox", "inbox_preflight")
    for required in ("apps", "inbox"):
        helpers.export._assert_dir_entry(root, required, "root_preflight")
    app_name = "loom_slot_v2_" + nonce
    prefix = "v2_" + nonce + "-"
    if app_name in apps or any(name.startswith(prefix) for name in inbox):
        _fail("remote_preflight", "remote_artifact_collision")


def _artifact_set(session: Path, nonce: str, manifest: dict):
    renderer = _load_frozen_module("mosaico_owned_probe_entry_v2_frozen", "tools/mosaico_owned_probe_entry_v2.py")
    try:
        artifacts = renderer.render(nonce)
    except Exception:
        _fail("frozen_inputs", "renderer_failed")
    if not isinstance(artifacts, dict) or set(artifacts) != {"launcher.json", "scripts/diagnose.lua", "slot.pending.json"}:
        _fail("frozen_inputs", "artifact_set_invalid")
    expected = manifest.get("artifacts")
    if not isinstance(expected, dict) or set(expected) != set(artifacts):
        _fail("frozen_inputs", "reviewed_artifact_set_invalid")
    for name, body in artifacts.items():
        digest = expected.get(name)
        if not isinstance(body, bytes) or not 0 < len(body) <= UPLOAD_MAX_BYTES or not isinstance(digest, str) or SHA_RE.fullmatch(digest) is None or _sha256(body) != digest:
            _fail("frozen_inputs", "reviewed_artifact_hash_mismatch")
    if artifacts["slot.pending.json"] != renderer.pending_bytes(nonce):
        _fail("frozen_inputs", "pending_slot_mismatch")
    return renderer, artifacts


def _log_path(session: Path, operation: str) -> Path:
    logs = session / "日志"
    _check_directory(logs)
    path = logs / (DEPLOY_LOG if operation == "deploy" else READBACK_LOG)
    if path.exists() or path.is_symlink():
        _fail("journal", "journal_already_exists")
    return path


def _record_failure(journal: Journal | None, error: DeployFailure, requests: int = 0):
    if journal is not None:
        try:
            journal.update(phase="failed", failure_stage=error.stage, failure_kind=error.kind,
                           requests=requests)
        except Exception:
            pass


def deploy(session_path: str | Path, nonce: str, connection_factory=None) -> dict:
    """Create one fresh nonce-owned schema-2 Works slot; never execute it."""
    if not _valid_nonce(nonce):
        _fail("preflight", "nonce_invalid")
    session = _safe_session_path(session_path, "deploy")
    validate_recording_gate(session, minimum_remaining=DEPLOY_TOTAL_SECONDS + RECORDING_MARGIN_SECONDS)
    journal_path = _log_path(session, "deploy")
    manifest = _verify_inputs(session, nonce, readback=False)
    renderer, artifacts = _artifact_set(session, nonce, manifest)
    binding = _load_private_binding(session, nonce, manifest.get("private_binding_sha256"))
    helpers = _load_helpers()
    journal = Journal(journal_path, "deploy", nonce)
    budget = None
    try:
        budget = RequestBudget(session, operation="deploy")
        http = CompleteDeviceHTTP(budget, nonce, connection_factory)
        journal.update(phase="remote_preflight_in_progress")
        _remote_preflight(http, helpers, nonce)
        journal.update(phase="remote_preflight_complete", requests=budget.requests)
        app = renderer.app_path(nonce)
        scripts = app + "/scripts"
        binding_path = renderer.binding_path(nonce)
        result_path = renderer.result_path(nonce)
        helpers.export._mkdir(http, journal, device_path=app, parent_path="/nand/apps",
                              parent_name=app.rsplit("/", 1)[-1], label="app_directory")
        helpers.export._mkdir(http, journal, device_path=scripts, parent_path=app,
                              parent_name="scripts", label="scripts_directory")
        helpers.export._upload_and_readback(http, journal, label="diagnostic_script", device_path=scripts + "/diagnose.lua",
                                            parent_path=scripts, name="diagnose.lua", body=artifacts["scripts/diagnose.lua"])
        helpers.export._upload_and_readback(http, journal, label="private_binding", device_path=binding_path,
                                            parent_path="/nand/inbox", name=binding_path.rsplit("/", 1)[-1], body=binding)
        helpers.export._upload_and_readback(http, journal, label="pending_result_slot", device_path=result_path,
                                            parent_path="/nand/inbox", name=result_path.rsplit("/", 1)[-1], body=artifacts["slot.pending.json"])
        helpers.export._upload_and_readback(http, journal, label="launcher", device_path=app + "/launcher.json",
                                            parent_path=app, name="launcher.json", body=artifacts["launcher.json"])
        journal.update(phase="slot_uploaded_not_run", requests=budget.requests,
                       writes_verified=6, diagnostic="not_run", runtime="not_run", restart="not_run")
        return {"phase": "slot_uploaded_not_run", "nonce": nonce, "writes_verified": 6,
                "requests": budget.requests, "diagnostic": "not_run", "runtime": "not_run", "restart": "not_run"}
    except DeployFailure as error:
        _record_failure(journal, error, budget.requests if budget else 0)
        raise
    except helpers.DeployFailure as error:
        safe = DeployFailure(getattr(error, "stage", "transport"), getattr(error, "kind", "transport_failure"))
        _record_failure(journal, safe, budget.requests if budget else 0)
        raise safe from None
    except Exception:
        safe = DeployFailure("internal", "unexpected_failure")
        _record_failure(journal, safe, budget.requests if budget else 0)
        raise safe from None
    finally:
        journal.close()


def read_result(session_path: str | Path, nonce: str, connection_factory=None) -> dict:
    """Read exactly one complete <=8192-byte nonce result under its own session gate."""
    if not _valid_nonce(nonce):
        _fail("preflight", "nonce_invalid")
    session = _safe_session_path(session_path, "readback")
    validate_recording_gate(session, minimum_remaining=READBACK_TOTAL_SECONDS + RECORDING_MARGIN_SECONDS)
    _verify_inputs(session, nonce, readback=True)
    classifier = _load_frozen_module("mosaico_owned_probe_contract_v2_frozen", "tools/mosaico_owned_probe_contract_v2.py")
    if not callable(getattr(classifier, "classify_result", None)):
        _fail("frozen_inputs", "classifier_unavailable")
    helpers = _load_helpers()
    journal = Journal(_log_path(session, "readback"), "readback", nonce)
    budget = None
    try:
        budget = RequestBudget(session, operation="readback")
        http = CompleteDeviceHTTP(budget, nonce, connection_factory)
        result_path = "/nand/inbox/v2_" + nonce + "-result.json"
        body = helpers.check._read_remote(http, result_path, "result_readback", limit=MAX_RESULT_BYTES)
        classified = classifier.classify_result(body, nonce)
        journal.update(phase="result_read", requests=budget.requests,
                       result_bytes=len(body), classification=classified.get("classification", "unknown"))
        return classified
    except DeployFailure as error:
        _record_failure(journal, error, budget.requests if budget else 0)
        raise
    except helpers.DeployFailure as error:
        safe = DeployFailure(getattr(error, "stage", "result_readback"), getattr(error, "kind", "readback_unavailable"))
        _record_failure(journal, safe, budget.requests if budget else 0)
        raise safe from None
    except Exception:
        safe = DeployFailure("internal", "unexpected_failure")
        _record_failure(journal, safe, budget.requests if budget else 0)
        raise safe from None
    finally:
        journal.close()


def main(argv=None) -> int:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="operation", required=True)
    for operation in ("deploy", "readback"):
        command = sub.add_parser(operation)
        command.add_argument("--session-dir", required=True)
        command.add_argument("--nonce", required=True)
    args = parser.parse_args(argv)
    try:
        result = deploy(args.session_dir, args.nonce) if args.operation == "deploy" else read_result(args.session_dir, args.nonce)
    except DeployFailure as error:
        print("OWNED_PROBE_V2_FAILED", error.stage, error.kind)
        return 1
    except Exception:
        print("OWNED_PROBE_V2_FAILED internal unexpected_failure")
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
