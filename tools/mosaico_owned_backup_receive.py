"""Read-only, one-shot owned backup receipt. Never clicks or runs device code."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import stat
import time

import mosaico_owned_backup as entry
import mosaico_owned_probe_deploy_v2 as shared

REPO = Path(__file__).resolve().parents[1]
EP04 = REPO / "copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录"
PINS = {
    "tools/mosaico_owned_backup.py": "0deebf64886bbcbb6de51a2ac3090f1ab79bd38750fea37e215e0c4bcd62aae8",
    "tools/mosaico_owned_probe_deploy_v2.py": "cfd7c67373fef019f217d9c11193b5f0a88081250964cc47707cbb9b65cece21",
    "tools/mosaico_lua_backup_export_owned.lua": "a174b2e51129413597515b6d144b1708b6d5bea6388a6086e8730dc69620f855",
}
SELF = "tools/mosaico_owned_backup_receive.py"
MAX_BYTES, MAX_REPORT = 128 * 1024, 1024
CLICK_FRESH_SECONDS = 60.0
ACCEPTED_CLICK_SECONDS = 60.0  # includes settling and the entire receive budget
Failure, fail = shared.DeployFailure, shared._fail
sha = lambda body: hashlib.sha256(body).hexdigest()


def classify_report(body: bytes, nonce: str) -> dict:
    """Accept only exporter schema-1 canonical bytes, never stdout/unknown data."""
    entry.nonce_checked(nonce)
    if not isinstance(body, bytes) or len(body) > MAX_REPORT:
        fail("report", "report_invalid")
    prefix = ("schema=1\nversion=1\nnonce=" + nonce + "\nrole=report\nstate=").encode("ascii")
    for state in ("PENDING", "STARTED"):
        if body == prefix + state.encode("ascii") + b"\n":
            return {"state": state.lower(), "nonce": nonce}
    match = re.fullmatch(re.escape(prefix) + rb"COMPLETED\nsource_bytes=(0|[1-9][0-9]{0,5})\n"
                         rb"output_bytes=(0|[1-9][0-9]{0,5})\nsha256=([0-9a-f]{64})\n", body)
    if match is None:
        fail("report", "report_invalid")
    source, output = int(match[1]), int(match[2])
    if source != output or output > MAX_BYTES:
        fail("report", "report_size_invalid")
    return {"state": "completed", "nonce": nonce, "bytes": output, "sha256": match[3].decode("ascii")}


def _json(body: bytes, stage: str) -> dict:
    try:
        value = json.loads(body, object_pairs_hook=shared._json_object)
    except Exception:
        fail(stage, "json_invalid")
    if not isinstance(value, dict):
        fail(stage, "json_invalid")
    return value


def verify_local(session: Path, nonce: str, digest: str) -> dict:
    entry.nonce_checked(nonce)
    if (not isinstance(session, Path) or not session.is_absolute() or session.resolve() != session
            or session.parent != EP04 or
            re.fullmatch(r"2026-\d{2}-\d{2}-ep04-owned-backup-receive-\d+", session.name) is None):
        fail("local", "session_not_allowed")
    for directory in (session, session / "代码证据", session / "代码证据/artifacts",
                      session / "代码证据/artifacts/scripts", session / "日志"):
        shared._check_directory(directory, mode=0o700)
    body = entry.read_regular(session / "代码证据/reviewed-inputs.json", maximum=8192, mode=0o600)
    if not isinstance(digest, str) or shared.SHA_RE.fullmatch(digest) is None or sha(body) != digest:
        fail("local", "manifest_pin_mismatch")
    if entry.read_regular(session / "PARENT.APPROVED", maximum=128, mode=0o600) != (digest + "\n").encode("ascii"):
        fail("local", "approval_mismatch")
    manifest = _json(body, "local")
    if (set(manifest) != {"schema", "nonce", "inputs", "artifacts"} or type(manifest.get("schema")) is not int
            or manifest["schema"] != 1 or manifest.get("nonce") != nonce
            or not isinstance(manifest.get("inputs"), dict) or set(manifest["inputs"]) != set(PINS) | {SELF}):
        fail("local", "manifest_invalid")
    for relative, expected in manifest["inputs"].items():
        if (not isinstance(expected, str) or shared.SHA_RE.fullmatch(expected) is None
                or (relative in PINS and PINS[relative] != expected)
                or sha(entry.read_regular(shared._safe_relative_repo_file(relative), maximum=2 * 1024 * 1024)) != expected):
            fail("local", "input_pin_mismatch")
    for module, relative in ((entry, "tools/mosaico_owned_backup.py"),
                             (shared, "tools/mosaico_owned_probe_deploy_v2.py")):
        if Path(module.__file__).resolve() != REPO / relative:
            fail("local", "module_path_mismatch")
    artifacts = entry.render(nonce)
    public = {key: artifacts[key] for key in ("launcher.json", "scripts/export.lua")}
    if not isinstance(manifest.get("artifacts"), dict) or set(manifest["artifacts"]) != set(public):
        fail("local", "artifact_set_invalid")
    for name, expected in public.items():
        if (manifest["artifacts"][name] != sha(expected) or
                entry.read_regular(session / "代码证据/artifacts" / name, maximum=MAX_BYTES, mode=0o600) != expected):
            fail("local", "artifact_pin_mismatch")
    return artifacts


class BackupReceiver:
    """prepare -> external single click -> confirm_click -> receive_once.

    No CLI, POST, retries, polling, source pointer, private device binding or run API.
    The caller must obtain execution authority and a fresh, real click receipt.
    """

    def __init__(self, session: Path, nonce: str, manifest_sha: str, connection_factory=None):
        self.session, self.nonce, self.digest = Path(session), nonce, manifest_sha
        self.factory = connection_factory or http.client.HTTPConnection
        self.journal = self.fd = None
        self.prepared = self.received = self.closed = False
        self.click_attempted = False
        self.confirmation = None
        self.requests = 0
        self.artifacts = verify_local(self.session, nonce, manifest_sha)
        shared.validate_recording_gate(self.session, minimum_remaining=125.0)
        self.private = REPO / ".secrets/mosaico-backups" / self.session.name
        for parent in (REPO / ".secrets", self.private.parent):
            shared._check_directory(parent, mode=0o700)
        try:
            self.journal = shared.Journal(self.session / "日志/owned-backup-receive.json", "owned_backup_receive", nonce)
            self.private.mkdir(mode=0o700, exist_ok=False)
            shared._check_directory(self.private, mode=0o700)
            self.destination = self.private / "source-backup.bin"
            self.fd = os.open(self.destination, os.O_RDWR | os.O_CREAT | os.O_EXCL |
                              getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0), 0o600)
            os.fchmod(self.fd, 0o600)
            self.identity = os.fstat(self.fd)
            self._check_private()
            self.journal.update(phase="reserved_not_verified", runtime="not_run")
        except BaseException as error:
            try:
                self._failure(error)
            finally:
                self.close()
            if isinstance(error, Exception) and not isinstance(error, Failure):
                raise Failure("local", "safe_internal_failure") from None
            raise

    def _failure(self, error):
        kind = error.kind if isinstance(error, Failure) else "safe_internal_failure"
        if self.journal is not None:
            self.journal.update(phase="failed", kind=kind, requests=self.requests,
                                backup_verified=False, do_not_retry=True)

    def _check_private(self):
        for directory in (REPO / ".secrets", self.private.parent, self.private):
            shared._check_directory(directory, mode=0o700)
        opened, current = os.fstat(self.fd), self.destination.lstat()
        if (not stat.S_ISREG(opened.st_mode) or not stat.S_ISREG(current.st_mode)
                or stat.S_IMODE(opened.st_mode) != 0o600 or stat.S_IMODE(current.st_mode) != 0o600
                or opened.st_nlink != 1 or current.st_nlink != 1
                or (opened.st_dev, opened.st_ino) != (self.identity.st_dev, self.identity.st_ino)
                or (current.st_dev, current.st_ino) != (opened.st_dev, opened.st_ino)):
            fail("local", "private_destination_changed")

    def _guard(self):
        if self.closed:
            fail("lifecycle", "receiver_closed")
        verify_local(self.session, self.nonce, self.digest)
        self._check_private()
        shared.validate_recording_gate(self.session, minimum_remaining=15.0)
        if self.confirmation is not None:
            self._check_confirmed_click()
        self._deadline()

    def _deadline(self):
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            fail("budget", "deadline_exceeded")
        return remaining

    def _get(self, label):
        p = entry.paths(self.nonce)
        routes = {"status": ("/api/status", 16384),
                  "launcher": ("/files" + p["app"][5:] + "/launcher.json", len(self.artifacts["launcher.json"])),
                  "script": ("/files" + p["app"][5:] + "/scripts/export.lua", len(self.artifacts["scripts/export.lua"])),
                  "report": ("/files" + p["report"][5:], MAX_REPORT),
                  "output": ("/files" + p["output"][5:], MAX_BYTES if self.received else len(self.artifacts["output.pending"]))}
        if label not in routes or self.requests >= 7 or self.phase_requests >= self.phase_limit:
            fail("budget", "request_not_allowed")
        self._guard()
        self.requests += 1
        self.phase_requests += 1
        item = {"label": label, "state": "attempted_unknown"}
        self.journal.data.setdefault("attempts", []).append(item)
        self.journal.update(requests=self.requests)
        connection = None
        try:
            route, maximum = routes[label]
            connection = self.factory("10.0.0.129", 80, timeout=min(4.0, self._deadline()))
            connection.request("GET", route, headers={"Accept-Encoding": "identity", "Connection": "close",
                                                       "Cache-Control": "no-cache"})
            response = connection.getresponse()
            item["http"] = response.status
            if response.status in (401, 403):
                fail("http", "authentication_required")
            if 300 <= response.status < 400:
                fail("http", "redirect_refused")
            if response.status != 200:
                fail("http", "response_not_200")
            length, encoding, transfer = (response.getheader(name) for name in
                                          ("Content-Length", "Content-Encoding", "Transfer-Encoding"))
            if (encoding not in (None, "identity") or transfer not in (None, "chunked")
                    or (transfer is not None and length is not None)):
                fail("http", "response_framing_invalid")
            expected = None
            if length is not None:
                if not isinstance(length, str) or re.fullmatch(r"[0-9]{1,9}", length) is None:
                    fail("http", "response_length_invalid")
                expected = int(length)
                if expected > maximum:
                    fail("http", "response_too_large")
            body = bytearray()
            while True:
                remaining = self._deadline()
                if getattr(connection, "sock", None) is not None:
                    connection.sock.settimeout(min(4.0, remaining))
                chunk = response.read1(min(4096, maximum + 1 - len(body)))
                if not isinstance(chunk, bytes):
                    fail("http", "body_invalid")
                if not chunk:
                    break
                body.extend(chunk)
                if len(body) > maximum:
                    fail("http", "response_too_large")
            self._deadline()
            if expected is not None and len(body) != expected:
                fail("http", "incomplete_response")
            item.update(state="complete", bytes=len(body), sha256=sha(body))
            self.journal.update()
            return bytes(body)
        except Failure:
            raise
        except http.client.IncompleteRead:
            fail("http", "incomplete_response")
        except Exception:
            fail("http", "transport_failure")
        finally:
            if connection is not None:
                try:
                    connection.close()
                except Exception:
                    pass

    def prepare(self):
        if self.prepared or self.received or self.closed:
            fail("lifecycle", "prepare_already_attempted")
        self.prepared = True  # consume before requests; failures never authorize another attempt
        self.phase_requests, self.phase_limit, self.deadline = 0, 5, time.monotonic() + 30.0
        try:
            shared.validate_recording_gate(self.session, minimum_remaining=125.0)
            state = _json(self._get("status"), "status")
            if (state.get("wifi_connected") is not True or state.get("ip") != "10.0.0.129"
                    or state.get("storage_base_path") != "/nand"):
                fail("status", "device_identity_mismatch")
            for label, name in (("launcher", "launcher.json"), ("script", "scripts/export.lua")):
                if self._get(label) != self.artifacts[name]:
                    fail("baseline", "entry_mismatch")
            if self._get("report") != self.artifacts["report.pending"]:
                fail("baseline", "report_not_pending")
            if self._get("output") != self.artifacts["output.pending"]:
                fail("baseline", "output_not_pending")
            self.ready_at = datetime.now(timezone.utc)
            self.journal.update(phase="backup_click_ready", ready_at=self.ready_at.isoformat())
            return {"phase": "backup_click_ready", "nonce": self.nonce, "requests": self.requests}
        except BaseException as error:
            self.received = True
            self._failure(error)
            if isinstance(error, Exception) and not isinstance(error, Failure):
                raise Failure("prepare", "safe_internal_failure") from None
            raise

    def _receipt_snapshot(self):
        path = self.session / "CLICKED.json"
        def identity(info):
            return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink,
                    info.st_size, info.st_mtime_ns, info.st_ctime_ns)
        try:
            before = path.lstat()
            body = entry.read_regular(path, maximum=512, mode=0o600)
            after = path.lstat()
        except Failure:
            raise
        except Exception:
            fail("click", "click_receipt_unavailable")
        if before.st_nlink != 1 or identity(before) != identity(after):
            fail("click", "click_receipt_changed")
        return body, (identity(after), sha(body))

    def _click_receipt(self):
        body, snapshot = self._receipt_snapshot()
        value = _json(body, "click")
        if set(value) != {"session_id", "nonce", "clicked_at"} or value.get("session_id") != self.session.name or value.get("nonce") != self.nonce:
            fail("click", "click_receipt_invalid")
        at = shared._aware_time(value.get("clicked_at"), "click", "click_receipt_invalid")
        now = datetime.now(timezone.utc)
        if not self.ready_at <= at <= now or (now - at).total_seconds() > CLICK_FRESH_SECONDS:
            fail("click", "click_receipt_stale")
        return at, snapshot

    def _check_confirmed_click(self):
        elapsed = time.monotonic() - self.confirmed_mono
        if elapsed < 0 or elapsed >= ACCEPTED_CLICK_SECONDS:
            fail("click", "accepted_click_expired")
        if self._receipt_snapshot()[1] != self.confirmation:
            fail("click", "click_receipt_changed")

    def confirm_click(self):
        """Accept a fresh immutable receipt once; no network or device execution.

        Settling must occur AFTER this method. Its monotonic 60-second budget
        cannot be refreshed by reaccepting or editing the original receipt.
        """
        if self.click_attempted or self.received or not hasattr(self, "ready_at") or self.closed:
            fail("lifecycle", "confirm_not_allowed")
        self.click_attempted = True
        self.deadline = time.monotonic() + 5.0
        try:
            self._guard()
            at, snapshot = self._click_receipt()
            self._guard()
            now = datetime.now(timezone.utc)
            if not at <= now or (now - at).total_seconds() > CLICK_FRESH_SECONDS:
                fail("click", "click_receipt_stale")
            self.confirmation = snapshot
            self.confirmed_mono = time.monotonic()
            self.deadline = self.confirmed_mono + ACCEPTED_CLICK_SECONDS
            self._guard()
            result = {"phase": "click_confirmed_settling", "click_confirmed": True,
                      "confirmation_recorded_at": now.isoformat()}
            self.journal.update(**result)
            return result
        except BaseException as error:
            self.received = True  # a failed acceptance is terminal, not retryable
            self._failure(error)
            if isinstance(error, Exception) and not isinstance(error, Failure):
                raise Failure("click", "safe_internal_failure") from None
            raise

    def receive_once(self):
        if self.received or not hasattr(self, "ready_at") or self.closed:
            fail("lifecycle", "receive_not_allowed")
        try:
            if not self.click_attempted:
                self.confirm_click()  # compatible immediate receive; no preceding settle
            self.received = True
            self.phase_requests, self.phase_limit = 0, 2
            self.deadline = min(time.monotonic() + 20.0,
                                self.confirmed_mono + ACCEPTED_CLICK_SECONDS)
            self._guard()
            shared.validate_recording_gate(self.session, minimum_remaining=35.0)
            report = classify_report(self._get("report"), self.nonce)
            self._guard()
            self.journal.update(report=report)
            if report["state"] != "completed":
                result = {"phase": "backup_not_completed", "state": report["state"], "nonce": self.nonce,
                          "requests": self.requests, "do_not_click_again": True, "backup_verified": False}
                self.journal.update(**result)
                return result
            body = self._get("output")
            if len(body) != report["bytes"] or sha(body) != report["sha256"]:
                fail("output", "download_size_or_hash_mismatch")
            self._guard()
            if os.fstat(self.fd).st_size != 0:
                fail("local", "private_destination_not_empty")
            view = memoryview(body)
            while view:
                self._deadline()
                count = os.write(self.fd, view)
                if count <= 0:
                    fail("local", "private_write_failed")
                view = view[count:]
            os.fsync(self.fd)
            self._check_private()
            os.lseek(self.fd, 0, os.SEEK_SET)
            readback = bytearray()
            while len(readback) <= MAX_BYTES:
                self._deadline()
                chunk = os.read(self.fd, min(4096, MAX_BYTES + 1 - len(readback)))
                if not chunk:
                    break
                readback.extend(chunk)
            self._check_private()
            if (len(readback) != report["bytes"] or sha(readback) != report["sha256"]
                    or os.fstat(self.fd).st_size != report["bytes"]):
                fail("local", "private_readback_mismatch")
            self._guard()
            result = {"phase": "backup_download_verified", "nonce": self.nonce,
                      "bytes": len(body), "sha256": report["sha256"], "requests": self.requests,
                      "backup_verified": True, "runtime": "not_run"}
            self.journal.update(**result)
            return result
        except BaseException as error:
            self.received = True
            self._failure(error)
            if isinstance(error, Exception) and not isinstance(error, Failure):
                raise Failure("receive", "safe_internal_failure") from None
            raise

    def close(self):
        self.closed = True
        try:
            if self.fd is not None:
                os.close(self.fd)
                self.fd = None
        finally:
            if self.journal is not None:
                self.journal.close()

    def __enter__(self):
        return self

    def __exit__(self, kind, error, traceback):
        try:
            if error is not None:
                self._failure(error)
        finally:
            self.close()
