"""Deploy only the reviewed, non-executed export diagnostic Works entry."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import http.client
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import sys
import time
from datetime import datetime, timezone
from urllib.parse import quote

import mosaico_check_deploy as shared


REPO = Path(__file__).resolve().parents[1]
EP04 = REPO / "copis" / "宣传计划" / "05-Mosaico实机纪录" / "EP04-LoomRuntime上传与验证" / "执行记录"
SESSION_NAME = "2026-10-21-ep04-export-probe-deploy-82"
SESSION_PATH = EP04 / SESSION_NAME
LOG_NAME = "export-probe-deploy.json"
DEVICE_HOST = "10.0.0.129"
DEVICE_PORT = 80
REQUEST_TIMEOUT_SECONDS = 4
TOTAL_REQUESTS = 24
TOTAL_SECONDS = 90
RECORDING_MARGIN_SECONDS = 15
RESPONSE_MAX_BYTES = 64 * 1024
UPLOAD_MAX_BYTES = 256 * 1024
NONCE_RE = re.compile(r"^[0-9a-f]{12}$")
SHA_RE = re.compile(r"^[0-9a-f]{64}$")

DeployFailure = shared.DeployFailure
sha256 = shared.sha256
_listing = shared._listing
_read_remote = shared._read_remote
_json_ok = shared._json_ok
_safe_source_path = shared._safe_source_path


def _fail(stage: str, kind: str):
    raise DeployFailure(stage, kind)


def _safe_session_path(session_path: str | Path) -> Path:
    try:
        candidate = Path(session_path)
    except (TypeError, ValueError):
        _fail("preflight", "session_path_invalid")
    if not candidate.is_absolute() or candidate.resolve(strict=False) != candidate:
        _fail("preflight", "session_path_invalid")
    if candidate != SESSION_PATH:
        _fail("preflight", "session_path_not_allowed")
    try:
        info = candidate.lstat()
    except OSError:
        _fail("preflight", "session_unavailable")
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
        _fail("preflight", "session_unavailable")
    return candidate


def _read_json_file(path: Path, stage: str, kind: str, *, require_regular=True) -> dict:
    try:
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode) or (require_regular and not stat.S_ISREG(info.st_mode)):
            _fail(stage, kind)
        if info.st_size > 1024 * 1024:
            _fail(stage, kind)
        value = json.loads(path.read_bytes())
    except DeployFailure:
        raise
    except Exception:
        _fail(stage, kind)
    if not isinstance(value, dict):
        _fail(stage, kind)
    return value


def _aware_datetime(value: object, stage: str, kind: str) -> datetime:
    if not isinstance(value, str):
        _fail(stage, kind)
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        _fail(stage, kind)
    if parsed.tzinfo is None:
        _fail(stage, kind)
    return parsed


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except (OSError, ValueError, OverflowError):
        return False


def validate_recording_gate(session: Path) -> None:
    state = _read_json_file(session / "session.json", "preflight", "recording_gate_unavailable")
    recordings = state.get("recordings")
    formal = recordings.get("formal") if isinstance(recordings, dict) else None
    if state.get("status") != "recording" or not isinstance(formal, dict):
        _fail("preflight", "recording_gate_not_ready")
    if formal.get("camera_source") != "quicktime_window" or state.get("camera_source") != "quicktime_window":
        _fail("preflight", "recording_source_not_allowed")
    ready_at = _aware_datetime(formal.get("both_ready_at"), "preflight", "recording_gate_not_ready")
    started_at = _aware_datetime(formal.get("task_started_at"), "preflight", "recording_gate_not_ready")
    if started_at < ready_at:
        _fail("preflight", "recording_gate_not_ready")
    seconds = formal.get("requested_seconds")
    if type(seconds) is not int or seconds < RECORDING_MARGIN_SECONDS:
        _fail("preflight", "recording_budget_invalid")
    elapsed = (datetime.now(timezone.utc) - started_at.astimezone(timezone.utc)).total_seconds()
    if seconds - elapsed < RECORDING_MARGIN_SECONDS:
        _fail("preflight", "recording_budget_exhausted")
    for key in ("screen_pid", "camera_pid"):
        pid = formal.get(key)
        if type(pid) is not int or pid <= 0 or not _pid_alive(pid):
            _fail("preflight", "recording_process_unavailable")


def _check_directory(path: Path, *, expected_mode: int | None = None, stage="preflight", kind="session_directories_unavailable") -> None:
    try:
        info = path.lstat()
    except OSError:
        _fail(stage, kind)
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
        _fail(stage, kind)
    if expected_mode is not None and stat.S_IMODE(info.st_mode) != expected_mode:
        _fail(stage, kind)


def _safe_relative_repo_file(value: object) -> Path:
    if not isinstance(value, str) or not value or "\\" in value or "\x00" in value:
        _fail("frozen_inputs", "input_path_invalid")
    relative = PurePosixPath(value)
    if relative.is_absolute() or any(part in {"", ".", ".."} for part in relative.parts) or relative.as_posix() != value:
        _fail("frozen_inputs", "input_path_invalid")
    if relative.parts[0] == ".secrets":
        _fail("frozen_inputs", "input_path_not_allowed")
    candidate = REPO.joinpath(*relative.parts)
    current = REPO
    for part in relative.parts:
        current = current / part
        try:
            info = current.lstat()
        except OSError:
            _fail("frozen_inputs", "input_unavailable")
        if stat.S_ISLNK(info.st_mode):
            _fail("frozen_inputs", "input_unsafe")
        if current == candidate and info.st_size > UPLOAD_MAX_BYTES * 8:
            _fail("frozen_inputs", "input_size_limit")
    if not candidate.is_file() or candidate.resolve(strict=True) != candidate:
        _fail("frozen_inputs", "input_unsafe")
    return candidate


def _load_entry_module():
    import importlib.util

    source = _safe_relative_repo_file("tools/mosaico_export_probe_entry.py")
    spec = importlib.util.spec_from_file_location("mosaico_export_probe_entry", source)
    if spec is None or spec.loader is None:
        _fail("frozen_inputs", "entry_generator_unavailable")
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception:
        _fail("frozen_inputs", "entry_generator_unavailable")
    if not callable(getattr(module, "render", None)):
        _fail("frozen_inputs", "entry_generator_unavailable")
    return module


def _validate_reviewed_inputs(session: Path, nonce: str, rendered: object) -> tuple[dict[str, bytes], bytes]:
    manifest_path = session / "代码证据" / "reviewed-inputs.json"
    _check_directory(manifest_path.parent)
    manifest = _read_json_file(manifest_path, "frozen_inputs", "reviewed_manifest_unavailable")
    if set(manifest) != {"schema", "nonce", "inputs", "artifacts", "private_binding_sha256"} or manifest.get("schema") != 1:
        _fail("frozen_inputs", "reviewed_manifest_shape_invalid")
    if manifest.get("nonce") != nonce:
        _fail("frozen_inputs", "reviewed_nonce_mismatch")
    inputs = manifest.get("inputs")
    if not isinstance(inputs, dict) or not inputs or len(inputs) > 128:
        _fail("frozen_inputs", "reviewed_inputs_invalid")
    required_inputs = {
        "tools/mosaico_export_probe.lua",
        "tools/mosaico_export_probe_entry.py",
        "tools/mosaico_export_probe_deploy.py",
        "tools/mosaico_check_deploy.py",
    }
    if not required_inputs.issubset(inputs):
        _fail("frozen_inputs", "reviewed_inputs_incomplete")
    for relative, expected in inputs.items():
        if not isinstance(expected, str) or not SHA_RE.fullmatch(expected):
            _fail("frozen_inputs", "reviewed_input_hash_invalid")
        source = _safe_relative_repo_file(relative)
        try:
            actual = sha256(source.read_bytes())
        except OSError:
            _fail("frozen_inputs", "input_unavailable")
        if actual != expected:
            _fail("frozen_inputs", "reviewed_input_hash_mismatch")

    if not isinstance(rendered, dict) or set(rendered) != {"launcher.json", "scripts/diagnose.lua"}:
        _fail("frozen_inputs", "rendered_artifact_set_invalid")
    artifacts: dict[str, bytes] = {}
    for relative, body in rendered.items():
        if not isinstance(relative, str) or not isinstance(body, bytes) or len(body) > UPLOAD_MAX_BYTES:
            _fail("frozen_inputs", "rendered_artifact_invalid")
        artifacts[relative] = body
    expected_artifacts = manifest.get("artifacts")
    if not isinstance(expected_artifacts, dict) or set(expected_artifacts) != set(artifacts):
        _fail("frozen_inputs", "reviewed_artifact_set_invalid")
    for relative, body in artifacts.items():
        expected = expected_artifacts.get(relative)
        if not isinstance(expected, str) or not SHA_RE.fullmatch(expected) or sha256(body) != expected:
            _fail("frozen_inputs", "reviewed_artifact_hash_mismatch")
    binding_hash = manifest.get("private_binding_sha256")
    if not isinstance(binding_hash, str) or not SHA_RE.fullmatch(binding_hash):
        _fail("frozen_inputs", "private_binding_hash_invalid")
    return artifacts, binding_hash


PRIVATE_BACKUP_RELATIVE = Path(".secrets/mosaico-backups/2026-10-20-ep04-check-deploy-75")


def _load_private_binding(session: Path, expected_digest: str) -> bytes:
    backup_dir = REPO / PRIVATE_BACKUP_RELATIVE
    for directory in (REPO / ".secrets", REPO / ".secrets" / "mosaico-backups", backup_dir):
        _check_directory(directory, expected_mode=0o700, stage="private_binding", kind="private_directory_unsafe")
    path = backup_dir / "loader-binding.json"
    try:
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o600:
            _fail("private_binding", "private_file_unsafe")
        if info.st_size > 2048:
            _fail("private_binding", "private_file_size_limit")
        body = path.read_bytes()
    except DeployFailure:
        raise
    except Exception:
        _fail("private_binding", "private_file_unavailable")
    if sha256(body) != expected_digest:
        _fail("private_binding", "private_binding_hash_mismatch")
    try:
        value = json.loads(body)
    except Exception:
        _fail("private_binding", "private_binding_invalid")
    if not isinstance(value, dict) or set(value) != {"schema", "source"} or value.get("schema") != 1:
        _fail("private_binding", "private_binding_invalid")
    source = value.get("source")
    if not isinstance(source, str) or not source.startswith("/nand/"):
        _fail("private_binding", "private_binding_invalid")
    try:
        _safe_source_path(source[len("/nand"):])
    except DeployFailure:
        _fail("private_binding", "private_binding_invalid")
    return body


class Journal:
    """Exclusive 0600 public journal containing no device paths or private data."""

    def __init__(self, path: Path):
        self.path = path
        self.data = {"schema": 1, "phase": "created", "post_attempts": [], "device_mutated": False}
        self._write(exclusive=True)

    def _write(self, *, exclusive=False):
        flags = os.O_WRONLY | os.O_CREAT | (os.O_EXCL if exclusive else os.O_TRUNC)
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        try:
            fd = os.open(self.path, flags, 0o600)
        except FileExistsError:
            _fail("journal", "journal_already_exists")
        except Exception:
            _fail("journal", "journal_unavailable")
        try:
            os.fchmod(fd, 0o600)
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode):
                _fail("journal", "journal_unsafe")
            with os.fdopen(fd, "w", encoding="utf-8") as output:
                fd = -1
                json.dump(self.data, output, ensure_ascii=True, sort_keys=True)
                output.write("\n")
                output.flush()
                os.fsync(output.fileno())
        finally:
            if fd >= 0:
                os.close(fd)

    def update(self, **values):
        self.data.update(values)
        self._write()

    def post_before(self, label: str, body: bytes):
        item = {"label": label, "state": "attempted_unknown", "bytes": len(body), "sha256": sha256(body)}
        self.data["post_attempts"].append(item)
        self.data["device_mutated"] = True
        self.data["phase"] = "write_in_progress"
        self._write()
        return item

    def post_accepted(self, item):
        item["state"] = "accepted"
        self._write()

    def post_verified(self, item):
        item["state"] = "verified"
        self._write()


@dataclass
class RequestBudget:
    session: Path
    started: float
    requests: int = 0

    def before_request(self):
        elapsed = time.monotonic() - self.started
        if elapsed >= TOTAL_SECONDS:
            _fail("budget", "total_deadline_exceeded")
        if self.requests >= TOTAL_REQUESTS:
            _fail("budget", "request_limit_exceeded")
        validate_recording_gate(self.session)
        self.requests += 1

    def timeout(self) -> float:
        remaining = TOTAL_SECONDS - (time.monotonic() - self.started)
        if remaining <= 0:
            _fail("budget", "total_deadline_exceeded")
        return min(REQUEST_TIMEOUT_SECONDS, remaining)


class DeviceHTTP:
    """Direct fixed-host HTTP transport with a per-request gate and hard budgets."""

    def __init__(self, budget: RequestBudget, connection_factory=None):
        self.budget = budget
        self.connection_factory = connection_factory or http.client.HTTPConnection

    def request(self, method: str, path: str, *, body: bytes | None = None, stage: str,
                response_limit: int = RESPONSE_MAX_BYTES, headers: dict[str, str] | None = None):
        if method not in {"GET", "POST"} or not isinstance(path, str) or not path.startswith("/") or "#" in path:
            _fail(stage, "request_rejected")
        if type(response_limit) is not int or response_limit < 0:
            _fail(stage, "request_rejected")
        if method == "POST" and (body is None or len(body) > UPLOAD_MAX_BYTES):
            _fail(stage, "request_rejected")
        self.budget.before_request()
        connection = None
        try:
            connection = self.connection_factory(DEVICE_HOST, DEVICE_PORT, timeout=self.budget.timeout())
            request_headers = {
                "Accept-Encoding": "identity",
                "Cache-Control": "no-cache",
                "Connection": "close",
            }
            if body is not None:
                request_headers["Content-Type"] = "application/octet-stream"
                request_headers["Content-Length"] = str(len(body))
            if headers:
                request_headers.update(headers)
            connection.request(method, path, body=body, headers=request_headers)
            response = connection.getresponse()
            if response.status in (301, 302, 303, 307, 308):
                _fail(stage, "redirect_refused")
            if response.status in (401, 403):
                _fail(stage, "authentication_required")
            data = response.read(response_limit + 1)
            if len(data) > response_limit:
                _fail(stage, "response_size_limit")
            return int(response.status), data
        except DeployFailure:
            raise
        except Exception:
            _fail(stage, "transport_failure")
        finally:
            if connection is not None:
                try:
                    connection.close()
                except Exception:
                    pass


def _assert_dir_entry(entries: dict[str, dict], name: str, stage: str) -> None:
    item = entries.get(name)
    if item is None or item.get("is_dir") is not True:
        _fail(stage, "required_directory_missing")


def _verify_device_status(http: DeviceHTTP) -> None:
    status, body = http.request("GET", "/api/status", stage="device_status")
    if status != 200:
        _fail("device_status", "unexpected_http_status")
    try:
        value = json.loads(body)
    except Exception:
        _fail("device_status", "response_not_json")
    if not isinstance(value, dict) or value.get("wifi_connected") is not True or value.get("storage_base_path") != "/nand":
        _fail("device_status", "device_state_not_allowed")


def _remote_preflight(http: DeviceHTTP, nonce: str) -> None:
    _verify_device_status(http)
    root = _listing(http, "/nand", "root_preflight")
    _assert_dir_entry(root, "apps", "root_preflight")
    _assert_dir_entry(root, "inbox", "root_preflight")
    apps = _listing(http, "/nand/apps", "apps_preflight")
    inbox = _listing(http, "/nand/inbox", "inbox_preflight")
    app_name = f"loom_diag_{nonce}"
    if app_name in apps:
        _fail("apps_preflight", "remote_artifact_collision")
    inbox_prefix = f"d_{nonce}-"
    if any(name.startswith(inbox_prefix) for name in inbox):
        _fail("inbox_preflight", "remote_artifact_collision")


def _mkdir(http: DeviceHTTP, journal: Journal, *, device_path: str, parent_path: str,
           parent_name: str, label: str) -> None:
    parent = _listing(http, parent_path, label + "_parent")
    if parent_name in parent:
        _fail(label, "remote_artifact_collision")
    body = (json.dumps({"path": device_path.removeprefix("/nand"), "recursive": False},
                       sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")
    item = journal.post_before(label, body)
    status, response = http.request("POST", "/api/files/mkdir", body=body, stage=label,
                                    headers={"Content-Type": "application/json"})
    _json_ok(status, response, label)
    journal.post_accepted(item)
    verified_parent = _listing(http, parent_path, label + "_verify_parent")
    _assert_dir_entry(verified_parent, parent_name, label + "_verify")
    created = _listing(http, device_path, label + "_verify_empty")
    if created:
        _fail(label + "_verify", "new_directory_not_empty")
    journal.post_verified(item)


def _upload_and_readback(http: DeviceHTTP, journal: Journal, *, label: str, device_path: str,
                         parent_path: str, name: str, body: bytes) -> None:
    parent = _listing(http, parent_path, label + "_parent")
    if name in parent:
        _fail(label, "remote_artifact_collision")
    api_path = device_path.removeprefix("/nand")
    upload_path = "/api/files/upload?path=" + quote(api_path, safe="")
    item = journal.post_before(label, body)
    status, response = http.request("POST", upload_path, body=body, stage=label)
    _json_ok(status, response, label)
    journal.post_accepted(item)
    received = _read_remote(http, device_path, label + "_readback", limit=max(1, len(body)))
    if received != body:
        _fail(label + "_readback", "byte_readback_mismatch")
    journal.post_verified(item)
    journal.update(last_readback=label, last_readback_bytes=len(body), last_readback_sha256=sha256(body))


def deploy(session_path: str | Path, nonce: str, connection_factory=None) -> dict:
    if not isinstance(nonce, str) or NONCE_RE.fullmatch(nonce) is None:
        _fail("preflight", "nonce_invalid")
    session = _safe_session_path(session_path)
    validate_recording_gate(session)
    evidence = session / "代码证据"
    logs = session / "日志"
    _check_directory(evidence)
    _check_directory(logs)
    log_path = logs / LOG_NAME
    if log_path.exists() or log_path.is_symlink():
        _fail("preflight", "journal_already_exists")

    entry = _load_entry_module()
    try:
        rendered = entry.render(nonce)
    except Exception:
        _fail("frozen_inputs", "entry_render_failed")
    artifacts, expected_binding_digest = _validate_reviewed_inputs(session, nonce, rendered)
    binding_body = _load_private_binding(session, expected_binding_digest)

    # The journal is exclusive and created before any network request; an earlier
    # run can never be mistaken for an unstarted invocation.
    journal = Journal(log_path)
    budget = RequestBudget(session=session, started=time.monotonic())
    http = DeviceHTTP(budget, connection_factory)
    journal.update(phase="preflight_in_progress", nonce=nonce)
    _remote_preflight(http, nonce)
    journal.update(phase="remote_preflight_complete")

    app_name = f"loom_diag_{nonce}"
    app_path = "/nand/apps/" + app_name
    scripts_path = app_path + "/scripts"
    binding_name = f"d_{nonce}-binding.json"
    binding_path = "/nand/inbox/" + binding_name

    _mkdir(http, journal, device_path=app_path, parent_path="/nand/apps",
           parent_name=app_name, label="app_directory")
    _mkdir(http, journal, device_path=scripts_path, parent_path=app_path,
           parent_name="scripts", label="scripts_directory")

    diagnose = artifacts["scripts/diagnose.lua"]
    _upload_and_readback(http, journal, label="diagnostic_script", device_path=scripts_path + "/diagnose.lua",
                         parent_path=scripts_path, name="diagnose.lua", body=diagnose)
    _upload_and_readback(http, journal, label="private_binding", device_path=binding_path,
                         parent_path="/nand/inbox", name=binding_name, body=binding_body)
    # Launcher is intentionally the final write. Uploading it does not execute it.
    _upload_and_readback(http, journal, label="launcher", device_path=app_path + "/launcher.json",
                         parent_path=app_path, name="launcher.json", body=artifacts["launcher.json"])

    journal.update(
        phase="diagnostic_entry_uploaded_not_run",
        app_title=f"Loom Diag {nonce[:6]}",
        diagnostic="not_run",
        old_check="unchanged",
        validator="not_run",
        runtime="not_run",
        restart="not_run",
        total_requests=budget.requests,
    )
    return {
        "phase": "diagnostic_entry_uploaded_not_run",
        "nonce": nonce,
        "writes_verified": 5,
        "diagnostic": "not_run",
        "old_check": "unchanged",
        "validator": "not_run",
        "runtime": "not_run",
        "restart": "not_run",
    }


def main(argv=None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session-dir", required=True)
    parser.add_argument("--nonce", required=True)
    args = parser.parse_args(argv)
    try:
        result = deploy(args.session_dir, args.nonce)
    except DeployFailure as error:
        print("EXPORT_PROBE_DEPLOY_FAILED", error.stage, error.kind)
        return 1
    except Exception:
        print("EXPORT_PROBE_DEPLOY_FAILED", "internal", "unexpected_failure")
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
