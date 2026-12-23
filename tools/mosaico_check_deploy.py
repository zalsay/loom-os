"""Recorded-session-only backup, one-shot Check-loader upload, and readback."""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
from dataclasses import dataclass
import hashlib
import http.client
import importlib.util
import io
import json
import os
from pathlib import Path, PurePosixPath
import stat
from datetime import datetime
from urllib.parse import quote


REPO = Path(__file__).resolve().parents[1]
EP04 = REPO / "copis" / "宣传计划" / "05-Mosaico实机纪录" / "EP04-LoomRuntime上传与验证" / "执行记录"
SESSION_NAME = "2026-10-20-ep04-check-deploy-75"
SESSION_ID = SESSION_NAME
SESSION_PATH = EP04 / SESSION_NAME
LOG_NAME = "check-deploy.json"
PUBLIC_LOADER_NAME = "check-loader.lua"
PUBLIC_EXPORTER_NAME = "mosaico_lua_backup_export.lua"
EXPORTER_SHA256 = "836e7d3df65a87c3fdfa690d9a43cc44d34bb1d15f5dafda91dabc62d8ee3e42"

DEVICE_HOST = "10.0.0.129"
DEVICE_PORT = 80
REQUEST_TIMEOUT_SECONDS = 4
SOURCE_MAX_BYTES = 128 * 1024
RESPONSE_MAX_BYTES = 64 * 1024
CHECK_BYTES = 12474
CHECK_SHA256 = "b504747af0f3336d4532cff264ac957f85639ffe659e33a908f2027cf353c96d"
VALIDATOR_BYTES = 7522
VALIDATOR_SHA256 = "f90840e9aa4595b0df8f166ebe174c3c3e447b9d4a6681dfe6cbf68e3ff4d1a0"
CHECK_DEVICE_PATH = "/nand/apps/loom_check_2b46639ae17e/scripts/check.lua"
VALIDATOR_DEVICE_PATH = "/nand/inbox/r_2679edd93d70/v.lua"
INBOX_DEVICE_PATH = "/nand/inbox"
VALIDATOR_ROOT_DEVICE_PATH = "/nand/inbox/r_2679edd93d70"
BATCH_PREFIX = "/nand/inbox/b_2679edd93d70-"
REMOTE_EXPORTER = BATCH_PREFIX + "exporter.lua"
REMOTE_BINDING = BATCH_PREFIX + "binding.json"
REMOTE_EXPORT = BATCH_PREFIX + "source-export.bin"
REMOTE_EXPORT_REPORT = BATCH_PREFIX + "source-export.report"
REMOTE_RUN_REPORT = BATCH_PREFIX + "loader-report.json"
EXPECTED_NEW_INBOX_PATHS = (
    REMOTE_EXPORTER,
    REMOTE_BINDING,
    REMOTE_EXPORT,
    REMOTE_EXPORT_REPORT,
    REMOTE_RUN_REPORT,
)
EXPECTED_VALIDATOR_ABSENT = (
    VALIDATOR_ROOT_DEVICE_PATH + "/started.json",
    VALIDATOR_ROOT_DEVICE_PATH + "/result.json",
)
UNRESERVED = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")


class DeployFailure(Exception):
    """Stable safe failure without any remote/private path or response text."""

    def __init__(self, stage: str, kind: str):
        super().__init__(kind)
        self.stage = stage
        self.kind = kind


@dataclass(frozen=True)
class SelectedSource:
    api_path: str
    device_path: str
    size: int
    relative_parts: tuple[str, ...]


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _load_module(name: str, source: Path):
    spec = importlib.util.spec_from_file_location(name, source)
    if spec is None or spec.loader is None:
        raise DeployFailure("preflight", "required_tool_unavailable")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def validate_session(session_path: str | Path) -> Path:
    try:
        candidate = Path(session_path)
    except (TypeError, ValueError):
        raise DeployFailure("preflight", "session_path_invalid") from None
    if not candidate.is_absolute() or candidate.resolve(strict=False) != candidate:
        raise DeployFailure("preflight", "session_path_invalid")
    if candidate != SESSION_PATH:
        raise DeployFailure("preflight", "session_path_not_allowed")
    try:
        info = candidate.lstat()
    except OSError:
        raise DeployFailure("preflight", "session_unavailable") from None
    if not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode):
        raise DeployFailure("preflight", "session_unavailable")
    return candidate


def validate_recording_gate(session: Path) -> None:
    evidence = session / "session.json"
    try:
        info = evidence.lstat()
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
            raise DeployFailure("preflight", "recording_gate_unavailable")
        state = json.loads(evidence.read_text(encoding="utf-8"))
    except DeployFailure:
        raise
    except Exception:
        raise DeployFailure("preflight", "recording_gate_unavailable") from None
    recordings = state.get("recordings") if isinstance(state, dict) else None
    formal = recordings.get("formal", {}) if isinstance(recordings, dict) else {}
    if (
        state.get("status") != "recording"
        or not isinstance(formal, dict)
        or not isinstance(formal.get("both_ready_at"), str)
        or not isinstance(formal.get("task_started_at"), str)
    ):
        raise DeployFailure("preflight", "recording_gate_not_ready")
    try:
        ready_at = datetime.fromisoformat(formal["both_ready_at"].replace("Z", "+00:00"))
        started_at = datetime.fromisoformat(formal["task_started_at"].replace("Z", "+00:00"))
    except (TypeError, ValueError):
        raise DeployFailure("preflight", "recording_gate_not_ready") from None
    if ready_at.tzinfo is None or started_at.tzinfo is None or started_at < ready_at:
        raise DeployFailure("preflight", "recording_gate_not_ready")


def _safe_source_path(api_path: object) -> SelectedSource:
    if not isinstance(api_path, str) or not api_path.startswith("/") or api_path == "/":
        raise DeployFailure("backup_review", "excluded_source_path_invalid")
    try:
        api_path.encode("ascii")
    except UnicodeEncodeError:
        raise DeployFailure("backup_review", "excluded_source_name_not_ascii") from None
    if "\\" in api_path or "\x00" in api_path or "//" in api_path:
        raise DeployFailure("backup_review", "excluded_source_path_invalid")
    parts = tuple(api_path[1:].split("/"))
    if not parts or any(not part or part in {".", ".."} or len(part) > 255 for part in parts):
        raise DeployFailure("backup_review", "excluded_source_path_invalid")
    if any(part.startswith(" ") or part.endswith((".", " ")) or ".." in part for part in parts):
        raise DeployFailure("backup_review", "excluded_source_path_invalid")
    if any(ch not in UNRESERVED and ch != " " for part in parts for ch in part):
        raise DeployFailure("backup_review", "excluded_source_name_not_allowed")
    spaces_by_segment = [part.count(" ") for part in parts]
    if sum(spaces_by_segment) != 7 or spaces_by_segment[-1] != 7 or any(spaces_by_segment[:-1]):
        raise DeployFailure("backup_review", "excluded_source_space_contract_mismatch")
    return SelectedSource(
        api_path=api_path,
        device_path="/nand" + api_path,
        size=0,
        relative_parts=parts,
    )


def select_excluded_check(manifest: object) -> SelectedSource:
    if not isinstance(manifest, dict):
        raise DeployFailure("backup_review", "manifest_shape_invalid")
    counts = manifest.get("excluded_entry_counts")
    if counts != {"name_uri_reserved_ascii": 1}:
        raise DeployFailure("backup_review", "excluded_entry_set_not_allowed")
    if (
        manifest.get("result") != "partial_due_to_unsupported_entries"
        or manifest.get("inventory_paths_and_sizes_stable") is not True
        or manifest.get("inventory_scope_complete") is not True
        or manifest.get("storage_base_path") != "/nand"
        or manifest.get("data_directory") != "DATA"
        or not isinstance(manifest.get("entries"), list)
    ):
        raise DeployFailure("backup_review", "backup_manifest_not_complete")
    entries = manifest["entries"]
    if any(
        not isinstance(entry, dict)
        or not isinstance(entry.get("path"), str)
        or type(entry.get("is_dir")) is not bool
        or type(entry.get("size")) is not int
        or entry["size"] < 0
        for entry in entries
    ):
        raise DeployFailure("backup_review", "manifest_entry_invalid")
    entry_paths = [entry.get("path") for entry in entries]
    if any(not isinstance(path, str) for path in entry_paths) or len(set(entry_paths)) != len(entry_paths):
        raise DeployFailure("backup_review", "manifest_entry_invalid")
    excluded = [entry for entry in entries if entry.get("excluded_reason") is not None]
    if len(excluded) != 1:
        raise DeployFailure("backup_review", "excluded_entry_count_mismatch")
    entry = excluded[0]
    if (
        entry.get("excluded_reason") != "name_uri_reserved_ascii"
        or entry.get("is_dir") is not False
        or entry.get("traversable") is not True
        or type(entry.get("size")) is not int
        or entry["size"] < 0
        or entry["size"] > SOURCE_MAX_BYTES
    ):
        raise DeployFailure("backup_review", "excluded_entry_not_supported")
    source = _safe_source_path(entry.get("path"))
    files = manifest.get("files")
    if not isinstance(files, list) or any(
        not isinstance(record, dict)
        or not isinstance(record.get("path"), str)
        or type(record.get("size")) is not int
        or record["size"] < 0
        or type(record.get("downloaded")) is not bool
        for record in files
    ):
        raise DeployFailure("backup_review", "manifest_files_invalid")
    file_paths = [record["path"] for record in files]
    if len(set(file_paths)) != len(file_paths) or set(file_paths) != {
        item["path"] for item in entries if item["is_dir"] is False
    }:
        raise DeployFailure("backup_review", "manifest_files_invalid")
    matching_files = [record for record in files if record.get("path") == source.api_path]
    if len(matching_files) != 1:
        raise DeployFailure("backup_review", "excluded_file_record_mismatch")
    file_record = matching_files[0]
    if (
        file_record.get("downloaded") is not False
        or type(file_record.get("size")) is not int
        or file_record["size"] != entry["size"]
        or file_record.get("excluded_reason") != "name_uri_reserved_ascii"
        or file_record.get("partial_download") is True
        or "partial_sha256" in file_record
        or "sha256" in file_record
    ):
        raise DeployFailure("backup_review", "excluded_file_record_mismatch")
    return SelectedSource(source.api_path, source.device_path, entry["size"], source.relative_parts)


class DeviceHTTP:
    def __init__(self, connection_factory=None):
        self.connection_factory = connection_factory or http.client.HTTPConnection

    def request(
        self,
        method: str,
        path: str,
        *,
        body: bytes | None = None,
        stage: str,
        response_limit: int = RESPONSE_MAX_BYTES,
    ) -> tuple[int, bytes]:
        if method not in {"GET", "POST"} or not path.startswith("/") or "#" in path:
            raise DeployFailure(stage, "request_rejected")
        if type(response_limit) is not int or response_limit < 0:
            raise DeployFailure(stage, "request_rejected")
        connection = None
        try:
            connection = self.connection_factory(DEVICE_HOST, DEVICE_PORT, timeout=REQUEST_TIMEOUT_SECONDS)
            headers = {
                "Accept-Encoding": "identity",
                "Cache-Control": "no-cache",
                "Connection": "close",
            }
            if body is not None:
                headers["Content-Type"] = "application/octet-stream"
                headers["Content-Length"] = str(len(body))
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            if response.status in (301, 302, 303, 307, 308):
                raise DeployFailure(stage, "redirect_refused")
            if response.status in (401, 403):
                raise DeployFailure(stage, "authentication_required")
            data = response.read(response_limit + 1)
            if len(data) > response_limit:
                raise DeployFailure(stage, "response_size_limit")
            return int(response.status), data
        except DeployFailure:
            raise
        except Exception:
            # Never expose exception text or implementation-specific types.
            raise DeployFailure(stage, "transport_failure") from None
        finally:
            if connection is not None:
                try:
                    connection.close()
                except Exception:
                    pass


class Journal:
    def __init__(self, path: Path):
        self.path = path
        self.data = {"schema": 1, "phase": "created", "post_attempts": [], "device_mutated": False}
        self._write(exclusive=True)

    def _write(self, *, exclusive=False):
        flags = os.O_WRONLY | os.O_CREAT | (os.O_EXCL if exclusive else os.O_TRUNC)
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        fd = os.open(self.path, flags, 0o600)
        try:
            os.fchmod(fd, 0o600)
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

    def post_before(self, label: str):
        item = {"label": label, "state": "attempted_unknown"}
        self.data["post_attempts"].append(item)
        self.data["device_mutated"] = True
        self.data["phase"] = "upload_in_progress"
        self._write()
        return item

    def post_accepted(self, item):
        item["state"] = "accepted"
        self._write()


def _json_ok(status: int, body: bytes, stage: str) -> dict:
    if not 200 <= status < 300:
        raise DeployFailure(stage, "unexpected_http_status")
    try:
        value = json.loads(body)
    except Exception:
        raise DeployFailure(stage, "response_not_json") from None
    if not isinstance(value, dict) or value.get("ok") is not True:
        raise DeployFailure(stage, "write_not_confirmed")
    return value


def _api_path(device_path: str) -> str:
    if device_path == "/nand":
        return "/"
    if not device_path.startswith("/nand/"):
        raise DeployFailure("path_validation", "device_path_invalid")
    return device_path[len("/nand"):]


def _listing(http: DeviceHTTP, device_dir: str, stage: str) -> dict[str, dict]:
    api_dir = _api_path(device_dir)
    path = "/api/files?path=" + quote(api_dir, safe="")
    status, body = http.request("GET", path, stage=stage)
    if status != 200:
        raise DeployFailure(stage, "unexpected_http_status")
    try:
        value = json.loads(body)
    except Exception:
        raise DeployFailure(stage, "listing_not_json") from None
    if not isinstance(value, dict) or value.get("path") != api_dir or not isinstance(value.get("entries"), list):
        raise DeployFailure(stage, "listing_shape_invalid")
    result = {}
    for entry in value["entries"]:
        if not isinstance(entry, dict) or not isinstance(entry.get("name"), str) or not entry["name"]:
            raise DeployFailure(stage, "listing_entry_invalid")
        name = entry["name"]
        expected = ("/" if api_dir == "/" else api_dir + "/") + name
        if entry.get("path") != expected or type(entry.get("is_dir")) is not bool:
            raise DeployFailure(stage, "listing_entry_invalid")
        if name in result:
            raise DeployFailure(stage, "listing_duplicate_entry")
        result[name] = entry
    return result


def _read_remote(http: DeviceHTTP, device_path: str, stage: str, *, limit=RESPONSE_MAX_BYTES) -> bytes:
    api_path = _api_path(device_path)
    status, body = http.request(
        "GET",
        "/files" + quote(api_path, safe="/"),
        stage=stage,
        response_limit=limit,
    )
    if status != 200 or len(body) > limit:
        raise DeployFailure(stage, "readback_unavailable")
    return body


def _post_once(http: DeviceHTTP, journal: Journal, label: str, device_path: str, body: bytes) -> None:
    api_path = _api_path(device_path)
    upload_path = "/api/files/upload?path=" + quote(api_path, safe="")
    item = journal.post_before(label)
    status, response_body = http.request("POST", upload_path, body=body, stage="upload")
    _json_ok(status, response_body, "upload")
    journal.post_accepted(item)


def _exclusive_file(path: Path, body: bytes, mode: int):
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(path, flags, mode)
    os.fchmod(fd, mode)
    with os.fdopen(fd, "wb") as output:
        output.write(body)
        output.flush()
        os.fsync(output.fileno())


def _private_file(path: Path, body: bytes):
    _exclusive_file(path, body, 0o600)


def _check_private_directory(path: Path, expected_mode: int = 0o700) -> None:
    try:
        info = path.lstat()
    except OSError:
        raise DeployFailure("private_storage", "private_directory_unavailable") from None
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode) or stat.S_IMODE(info.st_mode) != expected_mode:
        raise DeployFailure("private_storage", "private_directory_unsafe")


def _verify_excluded_source_absent(backup_dir: Path, selected: SelectedSource) -> None:
    _check_private_directory(backup_dir)
    current = backup_dir / "DATA"
    _check_private_directory(current)
    for part in selected.relative_parts[:-1]:
        current = current / part
        try:
            info = current.lstat()
        except FileNotFoundError:
            return
        except OSError:
            raise DeployFailure("backup_review", "excluded_local_state_unavailable") from None
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o700:
            raise DeployFailure("backup_review", "excluded_local_state_unsafe")
    try:
        (current / selected.relative_parts[-1]).lstat()
    except FileNotFoundError:
        return
    except OSError:
        raise DeployFailure("backup_review", "excluded_local_state_unavailable") from None
    raise DeployFailure("backup_review", "excluded_local_file_present")


def _load_and_validate_backup(backup_module, worker, result_code: int, backup_dir: Path):
    manifest_path = backup_dir / backup_module.MANIFEST_NAME
    try:
        _check_private_directory(backup_module.REPO / ".secrets")
        _check_private_directory(backup_module.REPO / ".secrets" / "mosaico-backups")
        _check_private_directory(backup_dir)
        info = manifest_path.lstat()
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o600:
            raise DeployFailure("backup_review", "private_manifest_unsafe")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except DeployFailure:
        raise
    except Exception:
        raise DeployFailure("backup_review", "private_manifest_unavailable") from None
    selected = select_excluded_check(manifest)
    if (
        result_code != 1
        or manifest.get("session_id") != SESSION_ID
        or manifest.get("format") != "mosaico-data-visible-backup-v1"
        or manifest.get("read_only") is not True
    ):
        raise DeployFailure("backup_review", "backup_failed")
    if worker.backup_dir != backup_dir:
        raise DeployFailure("backup_review", "backup_destination_mismatch")
    return selected, manifest


def _validate_artifact(body: bytes, expected_size: int, expected_hash: str, category: str):
    if len(body) != expected_size or sha256(body) != expected_hash:
        raise DeployFailure("frozen_inputs", category)


def _prepare_public_artifacts(session: Path, loader: bytes, exporter: bytes):
    evidence = session / "代码证据"
    logs = session / "日志"
    for directory in (evidence, logs):
        try:
            info = directory.lstat()
        except OSError:
            raise DeployFailure("preflight", "session_directories_unavailable") from None
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
            raise DeployFailure("preflight", "session_directories_unavailable")
    targets = (evidence / PUBLIC_LOADER_NAME, evidence / PUBLIC_EXPORTER_NAME)
    if any(target.exists() or target.is_symlink() for target in targets):
        raise DeployFailure("preflight", "public_artifact_collision")
    _exclusive_file(targets[0], loader, 0o644)
    _exclusive_file(targets[1], exporter, 0o644)


def _preflight_session_artifacts(session: Path) -> None:
    evidence = session / "代码证据"
    logs = session / "日志"
    for directory in (evidence, logs):
        try:
            info = directory.lstat()
        except OSError:
            raise DeployFailure("preflight", "session_directories_unavailable") from None
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
            raise DeployFailure("preflight", "session_directories_unavailable")
    log_path = logs / LOG_NAME
    if log_path.exists() or log_path.is_symlink():
        raise DeployFailure("preflight", "session_or_backup_already_used")
    for name in (PUBLIC_LOADER_NAME, PUBLIC_EXPORTER_NAME):
        target = evidence / name
        if target.exists() or target.is_symlink():
            raise DeployFailure("preflight", "public_artifact_collision")


def _preflight_remote(http: DeviceHTTP):
    inbox = _listing(http, INBOX_DEVICE_PATH, "inbox_preflight")
    for device_path in EXPECTED_NEW_INBOX_PATHS:
        if PurePosixPath(device_path).name in inbox:
            raise DeployFailure("inbox_preflight", "remote_artifact_collision")

    validator_dir = _listing(http, VALIDATOR_ROOT_DEVICE_PATH, "validator_preflight")
    validator_name = PurePosixPath(VALIDATOR_DEVICE_PATH).name
    validator = validator_dir.get(validator_name)
    if validator is None or validator.get("is_dir") is not False:
        raise DeployFailure("validator_preflight", "validator_not_listed")
    for device_path in EXPECTED_VALIDATOR_ABSENT:
        if PurePosixPath(device_path).name in validator_dir:
            raise DeployFailure("validator_preflight", "validator_report_collision")
    validator_bytes = _read_remote(http, VALIDATOR_DEVICE_PATH, "validator_readback", limit=VALIDATOR_BYTES)
    _validate_artifact(validator_bytes, VALIDATOR_BYTES, VALIDATOR_SHA256, "validator_hash_mismatch")

    check_dir_path = "/nand/apps/loom_check_2b46639ae17e/scripts"
    check_dir = _listing(http, check_dir_path, "check_preflight")
    check_name = PurePosixPath(CHECK_DEVICE_PATH).name
    check_entry = check_dir.get(check_name)
    if check_entry is None or check_entry.get("is_dir") is not False:
        raise DeployFailure("check_preflight", "check_not_listed")
    current_check = _read_remote(http, CHECK_DEVICE_PATH, "check_readback", limit=CHECK_BYTES)
    _validate_artifact(current_check, CHECK_BYTES, CHECK_SHA256, "check_hash_mismatch")

    return current_check, validator_bytes


def _verify_parent_lists(http: DeviceHTTP):
    # Existence checks always use actual directory listings, never guessed 404s.
    root = _listing(http, "/nand", "root_preflight")
    if root.get("inbox", {}).get("is_dir") is not True or root.get("apps", {}).get("is_dir") is not True:
        raise DeployFailure("root_preflight", "required_directory_missing")
    app_entries = _listing(http, "/nand/apps", "app_preflight")
    if app_entries.get("loom_check_2b46639ae17e", {}).get("is_dir") is not True:
        raise DeployFailure("app_preflight", "check_app_missing")


def _save_old_check(backup_dir: Path, current_check: bytes) -> None:
    _validate_artifact(current_check, CHECK_BYTES, CHECK_SHA256, "check_hash_mismatch")
    _check_private_directory(backup_dir)
    target = backup_dir / "check-entry-before.lua"
    try:
        _private_file(target, current_check)
        info = target.lstat()
        saved = target.read_bytes()
    except FileExistsError:
        raise DeployFailure("private_storage", "old_check_backup_collision") from None
    except Exception:
        raise DeployFailure("private_storage", "old_check_backup_unavailable") from None
    if (
        stat.S_ISLNK(info.st_mode)
        or not stat.S_ISREG(info.st_mode)
        or stat.S_IMODE(info.st_mode) != 0o600
        or len(saved) != CHECK_BYTES
        or sha256(saved) != CHECK_SHA256
    ):
        raise DeployFailure("private_storage", "old_check_backup_invalid")


def _upload_and_readback(http: DeviceHTTP, journal: Journal, label: str, remote: str, body: bytes):
    _post_once(http, journal, label, remote, body)
    received = _read_remote(http, remote, "upload_readback", limit=max(len(body), 1))
    if received != body:
        raise DeployFailure("upload_readback", "byte_readback_mismatch")
    journal.update(last_readback=label, last_readback_sha256=sha256(body), last_readback_bytes=len(body))


def deploy(session_path: str | Path, *, backup_module=None, connection_factory=None) -> dict:
    session = validate_session(session_path)
    validate_recording_gate(session)
    _preflight_session_artifacts(session)
    evidence = session / "代码证据"
    log_dir = session / "日志"
    log_path = log_dir / LOG_NAME
    backup_root = REPO / ".secrets" / "mosaico-backups"
    backup_dir = backup_root / SESSION_ID
    if log_path.exists() or log_path.is_symlink() or backup_dir.exists() or backup_dir.is_symlink():
        raise DeployFailure("preflight", "session_or_backup_already_used")
    if backup_module is None:
        backup_module = _load_module("mosaico_data_backup", REPO / "tools" / "mosaico_data_backup.py")
    loader_module = _load_module("mosaico_check_loader", REPO / "tools" / "mosaico_check_loader.py")
    try:
        loader_module.verify_frozen_inputs()
    except Exception:
        raise DeployFailure("frozen_inputs", "loader_source_mismatch") from None
    loader_artifacts = loader_module.render_artifacts()
    loader_bytes = loader_artifacts[loader_module.LOADER_NAME].encode("utf-8")
    exporter_path = REPO / "tools" / "mosaico_lua_backup_export.lua"
    if exporter_path.is_symlink() or not exporter_path.is_file():
        raise DeployFailure("frozen_inputs", "exporter_source_unavailable")
    exporter_bytes = exporter_path.read_bytes()
    exporter_digest = sha256(exporter_bytes)
    if exporter_digest != EXPORTER_SHA256:
        raise DeployFailure("frozen_inputs", "exporter_source_mismatch")

    try:
        backup = backup_module.ReadOnlyBackup(SESSION_ID, repo=REPO)
    except Exception:
        raise DeployFailure("backup_start", "backup_unavailable") from None
    stdout_sink, stderr_sink = io.StringIO(), io.StringIO()
    try:
        with redirect_stdout(stdout_sink), redirect_stderr(stderr_sink):
            backup_code = backup.run()
    except Exception:
        raise DeployFailure("backup_run", "backup_failed") from None
    selected, _manifest = _load_and_validate_backup(backup_module, backup, backup_code, backup_dir)
    _verify_excluded_source_absent(backup_dir, selected)

    http = DeviceHTTP(connection_factory)
    _verify_parent_lists(http)
    current_check, _validator_bytes = _preflight_remote(http)
    # Preserve the actual old Check before creating the private loader binding.
    _save_old_check(backup_dir, current_check)
    binding_bytes = (json.dumps({"schema": 1, "source": selected.device_path}, ensure_ascii=True, sort_keys=True) + "\n").encode("utf-8")
    private_binding = backup_dir / "loader-binding.json"
    _private_file(private_binding, binding_bytes)
    binding_info = private_binding.lstat()
    if stat.S_ISLNK(binding_info.st_mode) or not stat.S_ISREG(binding_info.st_mode) or stat.S_IMODE(binding_info.st_mode) != 0o600:
        raise DeployFailure("private_storage", "private_binding_permissions_invalid")

    # Preserve public code only; the path binding stays in .secrets.
    _prepare_public_artifacts(session, loader_bytes, exporter_bytes)

    journal = Journal(log_path)
    journal.update(
        phase="preflight_complete",
        backup_status="partial_due_to_unsupported_entries",
        excluded_reason="name_uri_reserved_ascii",
        source_export="awaiting_physical_loader_run",
        loader_sha256=sha256(loader_bytes),
        exporter_sha256=exporter_digest,
        validator_sha256=VALIDATOR_SHA256,
        check_replacement="not_attempted",
    )

    _upload_and_readback(http, journal, "exporter", REMOTE_EXPORTER, exporter_bytes)
    _upload_and_readback(http, journal, "binding", REMOTE_BINDING, binding_bytes)

    # The Check is the final POST. Re-fetch immediately before it; never retry.
    latest_check = _read_remote(http, CHECK_DEVICE_PATH, "final_check_hash", limit=CHECK_BYTES)
    _validate_artifact(latest_check, CHECK_BYTES, CHECK_SHA256, "check_changed_before_replace")
    journal.update(phase="ready_to_replace_check", check_replacement="not_attempted")
    _post_once(http, journal, "check_loader", CHECK_DEVICE_PATH, loader_bytes)
    journal.update(check_replacement="accepted")
    loader_readback = _read_remote(http, CHECK_DEVICE_PATH, "check_loader_readback", limit=len(loader_bytes))
    if loader_readback != loader_bytes:
        raise DeployFailure("check_loader_readback", "byte_readback_mismatch")
    journal.update(
        phase="loader_uploaded_not_run",
        check_replacement="accepted_and_verified",
        loader_readback_sha256=sha256(loader_readback),
        loader_readback_bytes=len(loader_readback),
        source_export="awaiting_physical_loader_run",
        validator_execution="not_run",
        runtime_install="not_run",
        runtime_boot="not_run",
        restart="not_run",
    )
    return {
        "phase": "loader_uploaded_not_run",
        "loader_sha256": sha256(loader_bytes),
        "exporter_sha256": exporter_digest,
        "check_replacement": "accepted_and_verified",
        "source_export": "awaiting_physical_loader_run",
        "validator_execution": "not_run",
        "runtime_install": "not_run",
        "runtime_boot": "not_run",
        "restart": "not_run",
    }


def main(argv=None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session-dir", required=True)
    args = parser.parse_args(argv)
    try:
        result = deploy(args.session_dir)
    except DeployFailure as error:
        print("CHECK_DEPLOY_FAILED", error.stage, error.kind)
        return 1
    except Exception:
        print("CHECK_DEPLOY_FAILED", "internal", "unexpected_failure")
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
