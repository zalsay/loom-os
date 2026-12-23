"""Explicit, bounded uploader and result classifier for a nonce-owned probe slot."""

from __future__ import annotations

import hashlib
import http.client
import importlib.util
import json
import re
import stat
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


REPO = Path(__file__).resolve().parents[1]
EP04 = REPO / "copis" / "宣传计划" / "05-Mosaico实机纪录" / "EP04-LoomRuntime上传与验证" / "执行记录"
DEVICE_HOST = "10.0.0.129"
DEVICE_PORT = 80
TOTAL_REQUESTS = 24
TOTAL_SECONDS = 90
MAX_RESULT_BYTES = 8192
LOG_NAME = "owned-probe-deploy.json"
NONCE_RE = re.compile(r"^[0-9a-f]{12}$")
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
SESSION_RE = re.compile(r"^2026-10-22-ep04-owned-probe-(?!accept-92(?:$|-)).+$")

# The reviewed low-level transport module has no network side effect on import.
TOOLS_DIR = str(REPO / "tools")
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)
import mosaico_export_probe_deploy as transport


DeployFailure = transport.DeployFailure
_fail = transport._fail
_read_json_file = transport._read_json_file
_safe_relative_repo_file = transport._safe_relative_repo_file
_check_directory = transport._check_directory
_load_private_binding = transport._load_private_binding
_listing = transport._listing
_read_remote = transport._read_remote
_assert_dir_entry = transport._assert_dir_entry
_mkdir = transport._mkdir
_upload_and_readback = transport._upload_and_readback
Journal = transport.Journal

REQUIRED_INPUTS = {
    "tools/mosaico_export_probe.lua",
    "tools/mosaico_owned_probe_entry.py",
    "tools/mosaico_owned_probe_deploy.py",
    "tools/mosaico_export_probe_deploy.py",
    "tools/mosaico_check_deploy.py",
    "tools/tests/test_mosaico_owned_probe_deploy.py",
    "tools/tests/test_mosaico_owned_probe_entry.py",
    "tests/mosaico_owned_probe_entry_test.lua",
}
ERROR_CODES = {
    "binding_unavailable", "binding_rejected", "probe_unavailable",
    "probe_failed", "result_encoding_failed", "result_too_large",
}
CAPABILITY_KEYS = {
    "storage_require", "storage_exists", "storage_stat", "system_require",
    "system_millis", "io_global", "io_open",
}
SOURCE_STATES = {
    "not_checked", "api_unavailable", "exception", "stat_unavailable",
    "regular_file", "size_unavailable", "directory", "not_regular_file", "unknown",
}
RESIDUAL_STATES = {
    "not_checked", "exception", "stat_unavailable", "api_unavailable", "inconsistent",
    "present", "present_size_unavailable", "absent", "denied", "stat_error", "unknown",
}
MISSING_STATES = {
    "not_checked", "exception", "api_unavailable", "present", "missing",
    "inconsistent", "denied", "stat_error", "unknown",
}
SECOND_RETURN_TYPES = {
    "nil", "string", "table", "number", "boolean", "function", "userdata", "thread", "unknown",
}
DETAIL_CODES = {"other", "ENOENT", "EACCES", "EIO", "ENOTDIR"}
RECORDING_MARGIN_SECONDS = 15


def _valid_nonce(nonce: object) -> bool:
    return isinstance(nonce, str) and NONCE_RE.fullmatch(nonce) is not None


def _canonical_sentinel(nonce: str, state: str) -> bytes:
    value = {"schema": 1, "nonce": nonce, "state": state}
    return (json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def _json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate_json_key")
        result[key] = value
    return result


def _parse_json(data: bytes):
    return json.loads(data.decode("utf-8"), object_pairs_hook=_json_object)


def _fixed_unknown(nonce: str | None = None) -> dict:
    result = {"classification": "unknown"}
    if nonce is not None:
        result["nonce"] = nonce
    return result


def _exact_keys(value: object, keys: set[str]) -> bool:
    return isinstance(value, dict) and set(value) == keys


def _valid_size(value: object) -> bool:
    return type(value) is int and 0 <= value <= 128 * 1024


def _valid_enum(value: object, allowed: set[str]) -> bool:
    return type(value) is str and value in allowed


def _valid_record(value: object, *, source=False, missing=False) -> bool:
    if source:
        keys = {"state", "type", "size", "size_known", "size_capped"}
        if not _exact_keys(value, keys):
            return False
        return (
            _valid_enum(value["state"], SOURCE_STATES)
            and _valid_enum(value["type"], {"unknown", "file", "directory", "other"})
            and _valid_size(value["size"]) and type(value["size_known"]) is bool
            and type(value["size_capped"]) is bool
        )
    if missing:
        keys = {"state", "exists", "exists_known", "second_return_type", "detail_code"}
        if not _exact_keys(value, keys):
            return False
        return (
            _valid_enum(value["state"], MISSING_STATES) and type(value["exists"]) is bool
            and type(value["exists_known"]) is bool
            and _valid_enum(value["second_return_type"], SECOND_RETURN_TYPES)
            and _valid_enum(value["detail_code"], DETAIL_CODES)
        )
    keys = {"state", "exists", "exists_known", "size", "size_known", "size_capped"}
    if not _exact_keys(value, keys):
        return False
    return (
        _valid_enum(value["state"], RESIDUAL_STATES) and type(value["exists"]) is bool
        and type(value["exists_known"]) is bool and _valid_size(value["size"])
        and type(value["size_known"]) is bool and type(value["size_capped"]) is bool
    )


def _valid_report(value: object) -> bool:
    keys = {"state", "capabilities", "source", "residual_output", "residual_report", "missing_probe"}
    if not _exact_keys(value, keys) or not _valid_enum(value["state"], {"inspected", "partial"}):
        return False
    capabilities = value["capabilities"]
    if not _exact_keys(capabilities, CAPABILITY_KEYS) or any(type(flag) is not bool for flag in capabilities.values()):
        return False
    return (
        _valid_record(value["source"], source=True)
        and _valid_record(value["residual_output"])
        and _valid_record(value["residual_report"])
        and _valid_record(value["missing_probe"], missing=True)
    )


def classify_result(data: bytes, nonce: str) -> dict:
    """Classify a complete result body; STARTED means only the sentinel is present."""
    if not _valid_nonce(nonce) or not isinstance(data, bytes) or len(data) > MAX_RESULT_BYTES:
        return _fixed_unknown(nonce if _valid_nonce(nonce) else None)
    if data == _canonical_sentinel(nonce, "PENDING"):
        return {"classification": "pending", "nonce": nonce}
    if data == _canonical_sentinel(nonce, "STARTED"):
        return {"classification": "started", "nonce": nonce}
    try:
        value = _parse_json(data)
    except (UnicodeError, ValueError, json.JSONDecodeError, RecursionError):
        return _fixed_unknown(nonce)
    if not isinstance(value, dict) or type(value.get("schema")) is not int or value.get("schema") != 1:
        return _fixed_unknown(nonce)
    if value.get("nonce") != nonce:
        return _fixed_unknown(nonce)
    if value.get("state") == "ERROR":
        if not _exact_keys(value, {"schema", "nonce", "state", "code"}) or not _valid_enum(value.get("code"), ERROR_CODES):
            return _fixed_unknown(nonce)
        return {"classification": "error", "nonce": nonce, "code": value["code"]}
    if value.get("state") == "COMPLETED":
        if not _exact_keys(value, {"schema", "nonce", "state", "result"}) or not _valid_report(value.get("result")):
            return _fixed_unknown(nonce)
        return {"classification": "completed", "nonce": nonce, "report": value["result"]}
    return _fixed_unknown(nonce)


def _safe_session_path(session_path: str | Path) -> Path:
    try:
        candidate = Path(session_path)
    except (TypeError, ValueError):
        _fail("preflight", "session_path_invalid")
    if not candidate.is_absolute() or candidate.resolve(strict=False) != candidate:
        _fail("preflight", "session_path_invalid")
    if candidate.parent != EP04 or not SESSION_RE.fullmatch(candidate.name):
        _fail("preflight", "session_path_not_allowed")
    try:
        info = candidate.lstat()
    except OSError:
        _fail("preflight", "session_unavailable")
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
        _fail("preflight", "session_unavailable")
    return candidate


def _validate_recording(
    session: Path, *, minimum_remaining: int = TOTAL_SECONDS + RECORDING_MARGIN_SECONDS
) -> None:
    transport.validate_recording_gate(session)
    state = _read_json_file(session / "session.json", "preflight", "recording_gate_unavailable")
    setup = _read_json_file(session / "setup.json", "preflight", "recording_setup_unavailable")
    config = state.get("config")
    recordings = state.get("recordings")
    formal = recordings.get("formal") if isinstance(recordings, dict) else None
    if (
        not isinstance(config, dict) or not isinstance(setup, dict) or config != setup
        or config.get("device_requests_allowed") is not True
        or config.get("camera_source") != "quicktime_window"
        or config.get("preserve_screen_source") is not True
        or type(config.get("seconds")) is not int or config["seconds"] < TOTAL_SECONDS
        or not isinstance(formal, dict) or formal.get("requested_seconds") != config.get("seconds")
    ):
        _fail("preflight", "recording_config_not_allowed")
    started = formal.get("task_started_at")
    if not isinstance(started, str):
        _fail("preflight", "recording_budget_invalid")
    try:
        parsed = datetime.fromisoformat(started.replace("Z", "+00:00"))
    except ValueError:
        _fail("preflight", "recording_budget_invalid")
    if parsed.tzinfo is None:
        _fail("preflight", "recording_budget_invalid")
    screen_launch = transport._aware_datetime(
        formal.get("screen_launch_at"), "preflight", "recording_gate_not_ready"
    )
    camera_launch = transport._aware_datetime(
        formal.get("camera_launch_at"), "preflight", "recording_gate_not_ready"
    )
    ready_at = transport._aware_datetime(
        formal.get("both_ready_at"), "preflight", "recording_gate_not_ready"
    )
    task_started = parsed.astimezone(timezone.utc)
    screen_launch = screen_launch.astimezone(timezone.utc)
    camera_launch = camera_launch.astimezone(timezone.utc)
    ready_at = ready_at.astimezone(timezone.utc)
    now = datetime.now(timezone.utc)
    if (
        screen_launch > ready_at or camera_launch > ready_at
        or ready_at > task_started or task_started > now
    ):
        _fail("preflight", "recording_gate_not_ready")
    earliest_launch = min(screen_launch, camera_launch)
    remaining = config["seconds"] - (now - earliest_launch).total_seconds()
    if remaining < minimum_remaining:
        _fail("preflight", "recording_budget_exhausted")


class OwnedRequestBudget:
    """Independent request/deadline gate for this nonce-owned transport."""

    def __init__(self, session: Path, *, started: float | None = None):
        self.session = session
        self.started = time.monotonic() if started is None else started
        self.requests = 0

    def before_request(self) -> None:
        self.check_deadline()
        if self.requests >= TOTAL_REQUESTS:
            _fail("budget", "request_limit_exceeded")
        _validate_recording(self.session, minimum_remaining=RECORDING_MARGIN_SECONDS)
        self.requests += 1

    def check_deadline(self) -> None:
        elapsed = time.monotonic() - self.started
        if elapsed >= TOTAL_SECONDS:
            _fail("budget", "total_deadline_exceeded")

    def timeout(self) -> float:
        remaining = TOTAL_SECONDS - (time.monotonic() - self.started)
        if remaining <= 0:
            _fail("budget", "total_deadline_exceeded")
        return min(transport.REQUEST_TIMEOUT_SECONDS, remaining)


class CompleteDeviceHTTP:
    """Fixed-host HTTP transport that rejects truncated or oversized bodies."""

    def __init__(self, budget: OwnedRequestBudget, connection_factory=None):
        self.budget = budget
        self.connection_factory = connection_factory or http.client.HTTPConnection

    def request(
        self, method: str, path: str, *, body: bytes | None = None, stage: str,
        response_limit: int = 64 * 1024, headers: dict[str, str] | None = None,
    ) -> tuple[int, bytes]:
        if method not in {"GET", "POST"} or not isinstance(path, str) or not path.startswith("/") or "#" in path:
            _fail(stage, "request_rejected")
        if type(response_limit) is not int or response_limit < 0:
            _fail(stage, "request_rejected")
        if method == "POST" and (body is None or len(body) > transport.UPLOAD_MAX_BYTES):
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

            raw_length = response.getheader("Content-Length")
            expected_length = None
            if raw_length is not None:
                try:
                    expected_length = int(raw_length)
                except (TypeError, ValueError, OverflowError):
                    _fail(stage, "response_length_invalid")
                if expected_length < 0:
                    _fail(stage, "response_length_invalid")
                if expected_length > response_limit:
                    _fail(stage, "response_size_limit")

            received = bytearray()
            while expected_length is None or len(received) < expected_length:
                self.budget.check_deadline()
                remaining = response_limit + 1 - len(received)
                if remaining <= 0:
                    _fail(stage, "response_size_limit")
                read_once = getattr(response, "read1", None)
                if not callable(read_once):
                    read_once = response.read
                chunk = read_once(min(4096, remaining))
                if not isinstance(chunk, (bytes, bytearray)):
                    _fail(stage, "response_body_invalid")
                if not chunk:
                    break
                received.extend(chunk)
                if len(received) > response_limit:
                    _fail(stage, "response_size_limit")

            self.budget.check_deadline()
            if expected_length is not None and len(received) != expected_length:
                _fail(stage, "incomplete_response")
            remaining_length = getattr(response, "length", None)
            if expected_length is not None and remaining_length not in (None, 0):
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


def _load_renderer():
    source = _safe_relative_repo_file("tools/mosaico_owned_probe_entry.py")
    spec = importlib.util.spec_from_file_location("mosaico_owned_probe_entry", source)
    if spec is None or spec.loader is None:
        _fail("frozen_inputs", "renderer_unavailable")
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception:
        _fail("frozen_inputs", "renderer_unavailable")
    required = ("render", "pending_bytes", "started_bytes", "app_path", "binding_path", "result_path")
    if any(not callable(getattr(module, name, None)) for name in required):
        _fail("frozen_inputs", "renderer_unavailable")
    return module


def _validate_reviewed_inputs(session: Path, nonce: str, rendered: object) -> tuple[dict[str, bytes], bytes]:
    manifest_path = session / "代码证据" / "reviewed-inputs.json"
    _check_directory(manifest_path.parent)
    manifest = _read_json_file(manifest_path, "frozen_inputs", "reviewed_manifest_unavailable")
    if (
        set(manifest) != {"schema", "nonce", "inputs", "artifacts", "private_binding_sha256"}
        or type(manifest.get("schema")) is not int or manifest.get("schema") != 1
    ):
        _fail("frozen_inputs", "reviewed_manifest_shape_invalid")
    if manifest.get("nonce") != nonce:
        _fail("frozen_inputs", "reviewed_nonce_mismatch")
    inputs = manifest.get("inputs")
    if not isinstance(inputs, dict) or not REQUIRED_INPUTS.issubset(inputs) or len(inputs) > 128:
        _fail("frozen_inputs", "reviewed_inputs_invalid")
    for relative, expected in inputs.items():
        if not isinstance(expected, str) or SHA_RE.fullmatch(expected) is None:
            _fail("frozen_inputs", "reviewed_input_hash_invalid")
        source = _safe_relative_repo_file(relative)
        try:
            actual = hashlib.sha256(source.read_bytes()).hexdigest()
        except OSError:
            _fail("frozen_inputs", "input_unavailable")
        if actual != expected:
            _fail("frozen_inputs", "reviewed_input_hash_mismatch")
    expected_artifacts = manifest.get("artifacts")
    if not isinstance(rendered, dict) or set(rendered) != {"launcher.json", "scripts/diagnose.lua", "slot.pending.json"}:
        _fail("frozen_inputs", "rendered_artifact_set_invalid")
    if not isinstance(expected_artifacts, dict) or set(expected_artifacts) != set(rendered):
        _fail("frozen_inputs", "reviewed_artifact_set_invalid")
    artifacts: dict[str, bytes] = {}
    for name, body in rendered.items():
        if not isinstance(body, bytes) or not 0 < len(body) <= transport.UPLOAD_MAX_BYTES:
            _fail("frozen_inputs", "rendered_artifact_invalid")
        expected = expected_artifacts.get(name)
        if not isinstance(expected, str) or SHA_RE.fullmatch(expected) is None:
            _fail("frozen_inputs", "reviewed_artifact_hash_invalid")
        if hashlib.sha256(body).hexdigest() != expected:
            _fail("frozen_inputs", "reviewed_artifact_hash_mismatch")
        artifacts[name] = body
    binding_hash = manifest.get("private_binding_sha256")
    if not isinstance(binding_hash, str) or SHA_RE.fullmatch(binding_hash) is None:
        _fail("frozen_inputs", "private_binding_hash_invalid")
    return artifacts, binding_hash


def read_result(http: CompleteDeviceHTTP, nonce: str) -> dict:
    """Read and classify one complete nonce-owned result body without retrying."""
    if not _valid_nonce(nonce):
        _fail("result_readback", "nonce_invalid")
    if not isinstance(http, CompleteDeviceHTTP):
        _fail("result_readback", "transport_not_allowed")
    path = "/nand/inbox/s_" + nonce + "-result.json"
    body = _read_remote(http, path, "result_readback", limit=MAX_RESULT_BYTES)
    return classify_result(body, nonce)


def _remote_preflight(http: CompleteDeviceHTTP, nonce: str) -> None:
    transport._verify_device_status(http)
    root = _listing(http, "/nand", "root_preflight")
    _assert_dir_entry(root, "apps", "root_preflight")
    _assert_dir_entry(root, "inbox", "root_preflight")
    apps = _listing(http, "/nand/apps", "apps_preflight")
    inbox = _listing(http, "/nand/inbox", "inbox_preflight")
    if "loom_slot_" + nonce in apps:
        _fail("apps_preflight", "remote_artifact_collision")
    prefix = "s_" + nonce + "-"
    if any(name.startswith(prefix) for name in inbox):
        _fail("inbox_preflight", "remote_artifact_collision")


def deploy(session_path: str | Path, nonce: str, connection_factory=None) -> dict:
    """Perform one explicit upload-and-readback operation; never starts the app."""
    if not _valid_nonce(nonce):
        _fail("preflight", "nonce_invalid")
    if transport.TOTAL_REQUESTS != TOTAL_REQUESTS or transport.TOTAL_SECONDS != TOTAL_SECONDS:
        _fail("preflight", "transport_budget_contract_changed")
    session = _safe_session_path(session_path)
    _validate_recording(session)
    evidence, logs = session / "代码证据", session / "日志"
    _check_directory(evidence)
    _check_directory(logs)
    journal_path = logs / LOG_NAME
    if journal_path.exists() or journal_path.is_symlink():
        _fail("preflight", "journal_already_exists")

    renderer = _load_renderer()
    try:
        rendered = renderer.render(nonce)
    except Exception:
        _fail("frozen_inputs", "renderer_failed")
    artifacts, binding_hash = _validate_reviewed_inputs(session, nonce, rendered)
    binding = _load_private_binding(session, binding_hash)
    if artifacts["slot.pending.json"] != renderer.pending_bytes(nonce):
        _fail("frozen_inputs", "pending_slot_mismatch")

    journal = Journal(journal_path)
    # Recheck the full 90-second request budget plus recorder margin immediately
    # before the first request; each later request uses its own deadline/count gate.
    _validate_recording(session)
    budget = OwnedRequestBudget(session=session)
    http = CompleteDeviceHTTP(budget, connection_factory)
    journal.update(phase="remote_preflight_in_progress", nonce=nonce)
    _remote_preflight(http, nonce)
    journal.update(phase="remote_preflight_complete")

    app = renderer.app_path(nonce)
    scripts = app + "/scripts"
    binding_path = renderer.binding_path(nonce)
    result_path = renderer.result_path(nonce)
    _mkdir(http, journal, device_path=app, parent_path="/nand/apps", parent_name=app.rsplit("/", 1)[-1], label="app_directory")
    _mkdir(http, journal, device_path=scripts, parent_path=app, parent_name="scripts", label="scripts_directory")
    _upload_and_readback(http, journal, label="diagnostic_script", device_path=scripts + "/diagnose.lua",
                         parent_path=scripts, name="diagnose.lua", body=artifacts["scripts/diagnose.lua"])
    _upload_and_readback(http, journal, label="private_binding", device_path=binding_path,
                         parent_path="/nand/inbox", name=binding_path.rsplit("/", 1)[-1], body=binding)
    _upload_and_readback(http, journal, label="pending_result_slot", device_path=result_path,
                         parent_path="/nand/inbox", name=result_path.rsplit("/", 1)[-1], body=artifacts["slot.pending.json"])
    _upload_and_readback(http, journal, label="launcher", device_path=app + "/launcher.json",
                         parent_path=app, name="launcher.json", body=artifacts["launcher.json"])
    journal.update(phase="slot_uploaded_not_run", app_title="Loom Slot " + nonce[:6],
                   diagnostic="not_run", old_check="unchanged", validator="not_run",
                   runtime="not_run", restart="not_run", total_requests=budget.requests)
    return {"phase": "slot_uploaded_not_run", "nonce": nonce, "writes_verified": 6,
            "diagnostic": "not_run", "old_check": "unchanged", "validator": "not_run",
            "runtime": "not_run", "restart": "not_run", "total_requests": budget.requests}
