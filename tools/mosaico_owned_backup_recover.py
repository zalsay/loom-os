"""GET-only recovery of session122's existing result; never re-arms or runs Lua."""
from __future__ import annotations

from datetime import datetime, timezone
import http.client
import os
from pathlib import Path
import re
import time

import mosaico_owned_backup_receive as receive

entry, shared = receive.entry, receive.shared
Failure, fail, sha = receive.Failure, receive.fail, receive.sha
REPO = Path(__file__).resolve().parents[1]
EP04 = REPO / "copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录"
SELF = "tools/mosaico_owned_backup_recover.py"
PRIOR_SESSION = "2026-10-24-ep04-owned-backup-receive-122"
PINS = dict(receive.PINS, **{
    receive.SELF: "deb37e1ab48d50c047e4ea293d334d59b5f8f5e1380317ca6e992aeee80f2b60"})


def checked_file(path, maximum):
    """No-follow, single-link, 0600 bounded public evidence read."""
    before = path.lstat()
    body = entry.read_regular(path, maximum=maximum, mode=0o600)
    after = path.lstat()
    def identity(info):
        return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink,
                info.st_size, info.st_mtime_ns, info.st_ctime_ns)
    if before.st_nlink != 1 or identity(before) != identity(after):
        fail("recovery_local", "evidence_changed")
    return body


def verify_local(session, nonce, digest):
    entry.nonce_checked(nonce)
    if (not isinstance(session, Path) or not session.is_absolute() or session.resolve() != session
            or session.parent != EP04 or re.fullmatch(
                r"2026-\d{2}-\d{2}-ep04-owned-backup-recover-\d+", session.name) is None):
        fail("recovery_local", "session_not_allowed")
    for directory in (session, session / "代码证据", session / "代码证据/artifacts",
                      session / "代码证据/artifacts/scripts", session / "日志"):
        shared._check_directory(directory, mode=0o700)
    body = checked_file(session / "代码证据/reviewed-inputs.json", 8192)
    if not isinstance(digest, str) or shared.SHA_RE.fullmatch(digest) is None or sha(body) != digest:
        fail("recovery_local", "manifest_pin_mismatch")
    if checked_file(session / "PARENT.APPROVED", 128) != (digest + "\n").encode("ascii"):
        fail("recovery_local", "approval_mismatch")
    manifest = receive._json(body, "recovery_local")
    if (set(manifest) != {"schema", "mode", "nonce", "inputs", "artifacts", "prior"}
            or type(manifest.get("schema")) is not int or manifest["schema"] != 1
            or manifest.get("mode") != "recover_existing_only" or manifest.get("nonce") != nonce
            or not isinstance(manifest.get("inputs"), dict)
            or set(manifest["inputs"]) != set(PINS) | {SELF}):
        fail("recovery_local", "manifest_invalid")
    for name, expected in manifest["inputs"].items():
        if (not isinstance(expected, str) or shared.SHA_RE.fullmatch(expected) is None
                or (name in PINS and PINS[name] != expected)
                or sha(entry.read_regular(shared._safe_relative_repo_file(name), maximum=2 * 1024 * 1024)) != expected):
            fail("recovery_local", "input_pin_mismatch")
    for module, name in ((receive, receive.SELF), (entry, "tools/mosaico_owned_backup.py"),
                          (shared, "tools/mosaico_owned_probe_deploy_v2.py")):
        if Path(module.__file__).resolve() != REPO / name:
            fail("recovery_local", "module_path_mismatch")
    artifacts = entry.render(nonce)
    public = {key: artifacts[key] for key in ("launcher.json", "scripts/export.lua")}
    if not isinstance(manifest.get("artifacts"), dict) or set(manifest["artifacts"]) != set(public):
        fail("recovery_local", "artifact_set_invalid")
    for name, expected in public.items():
        if (manifest["artifacts"][name] != sha(expected) or
                checked_file(session / "代码证据/artifacts" / name, receive.MAX_BYTES) != expected):
            fail("recovery_local", "artifact_pin_mismatch")
    prior = manifest.get("prior")
    if (not isinstance(prior, dict) or set(prior) != {"session_id", "receipt_sha256", "journal_sha256"}
            or prior.get("session_id") != PRIOR_SESSION):
        fail("recovery_prior", "prior_not_allowed")
    source = EP04 / PRIOR_SESSION
    for directory in (source, source / "日志"):
        shared._check_directory(directory, mode=0o700)
    values = {}
    for label, path, limit in (("receipt", source / "CLICKED.json", 512),
                                ("journal", source / "日志/owned-backup-receive.json", 8192)):
        data = checked_file(path, limit)
        expected = prior[label + "_sha256"]
        if not isinstance(expected, str) or shared.SHA_RE.fullmatch(expected) is None or sha(data) != expected:
            fail("recovery_prior", "prior_pin_mismatch")
        values[label] = receive._json(data, "recovery_prior")
    receipt, journal = values["receipt"], values["journal"]
    if (set(receipt) != {"session_id", "nonce", "clicked_at"}
            or receipt.get("session_id") != PRIOR_SESSION or receipt.get("nonce") != nonce):
        fail("recovery_prior", "prior_receipt_invalid")
    expected = {"schema": 2, "nonce": nonce, "operation": "owned_backup_receive", "phase": "failed",
                "kind": "click_receipt_stale", "runtime": "not_run", "requests": 5, "post_attempts": []}
    if (any(journal.get(key) != value or type(journal.get(key)) is not type(value) for key, value in expected.items())
            or any(journal.get(key) is not True for key in
                   ("baseline_verified", "execution_authorized", "click_confirmed", "do_not_retry"))
            or journal.get("backup_verified") is not False):
        fail("recovery_prior", "prior_state_not_allowed")
    attempts = journal.get("attempts")
    labels = ("status", "launcher", "script", "report", "output")
    if not isinstance(attempts, list) or len(attempts) != 5:
        fail("recovery_prior", "prior_attempts_invalid")
    for item, label, name in zip(attempts, labels, (None, "launcher.json", "scripts/export.lua", "report.pending", "output.pending")):
        if (not isinstance(item, dict) or set(item) != {"label", "state", "http", "bytes", "sha256"}
                or item.get("label") != label or item.get("state") != "complete" or item.get("http") != 200
                or type(item.get("bytes")) is not int or not 0 <= item["bytes"] <= receive.MAX_BYTES
                or not isinstance(item.get("sha256"), str) or shared.SHA_RE.fullmatch(item["sha256"]) is None
                or (name is not None and (item["bytes"] != len(artifacts[name]) or item["sha256"] != sha(artifacts[name])))):
            fail("recovery_prior", "prior_attempts_invalid")
    ready, clicked, accepted, until = (shared._aware_time(value, "recovery_prior", "prior_time_invalid") for value in
        (journal.get("ready_at"), receipt.get("clicked_at"), journal.get("confirmation_recorded_at"), journal.get("click_deadline")))
    if not ready <= clicked <= accepted <= until or not accepted <= datetime.now(timezone.utc) or (accepted - clicked).total_seconds() > 60:
        fail("recovery_prior", "prior_time_invalid")
    return artifacts


class BackupRecovery(receive.BackupReceiver):
    """Independent recovery lifecycle. Reuses reviewed GET/private-fd primitives,
    NOT prepare(), fresh-click acceptance, failed instances, or old destinations.
    """
    def __init__(self, session, nonce, manifest_sha, connection_factory=None):
        self.session, self.nonce, self.digest = Path(session), nonce, manifest_sha
        self.factory = connection_factory or http.client.HTTPConnection
        self.journal = self.fd = None
        self.prepared = self.received = self.closed = False
        self.requests = 0
        self.private = REPO / ".secrets/mosaico-backups" / self.session.name
        try:
            self.artifacts = verify_local(self.session, nonce, manifest_sha)
            shared.validate_recording_gate(self.session, minimum_remaining=60)
            for parent in (REPO / ".secrets", self.private.parent):
                shared._check_directory(parent, mode=0o700)
            self.journal = shared.Journal(self.session / "日志/owned-backup-recover.json", "owned_backup_recover", nonce)
            self.private.mkdir(mode=0o700, exist_ok=False)
            shared._check_directory(self.private, mode=0o700)
            self.destination = self.private / "source-backup.bin"
            self.fd = os.open(self.destination, os.O_RDWR | os.O_CREAT | os.O_EXCL |
                              getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0), 0o600)
            os.fchmod(self.fd, 0o600)
            self.identity = os.fstat(self.fd)
            self._check_private()
            self.journal.update(phase="recovery_reserved_not_verified", source_session=PRIOR_SESSION,
                                mode="recover_existing_only", runtime="not_run")
        except BaseException as error:
            try: self._failure(error)
            finally: self.close()
            if isinstance(error, Exception) and not isinstance(error, Failure):
                raise Failure("recovery_local", "safe_internal_failure") from None
            raise

    def prepare(self): fail("recovery_lifecycle", "execution_not_allowed")
    def confirm_click(self): fail("recovery_lifecycle", "execution_not_allowed")
    def receive_once(self): fail("recovery_lifecycle", "use_recover_once")

    def _guard(self):
        if self.closed: fail("recovery_lifecycle", "receiver_closed")
        verify_local(self.session, self.nonce, self.digest)
        self._check_private()
        shared.validate_recording_gate(self.session, minimum_remaining=15)
        self._deadline()

    def recover_once(self):
        if self.received or self.closed: fail("recovery_lifecycle", "recovery_already_attempted")
        self.received = True
        self.phase_requests, self.phase_limit, self.deadline = 0, 5, time.monotonic() + 30
        try:
            shared.validate_recording_gate(self.session, minimum_remaining=45)
            state = receive._json(self._get("status"), "status")
            if state.get("wifi_connected") is not True or state.get("ip") != "10.0.0.129" or state.get("storage_base_path") != "/nand":
                fail("status", "device_identity_mismatch")
            for label, name in (("launcher", "launcher.json"), ("script", "scripts/export.lua")):
                if self._get(label) != self.artifacts[name]: fail("recovery_entry", "entry_mismatch")
            report = receive.classify_report(self._get("report"), self.nonce)
            self._guard()
            self.journal.update(report=report)
            if report["state"] != "completed":
                result = {"phase": "recovery_not_completed", "state": report["state"], "nonce": self.nonce,
                          "requests": self.requests, "backup_verified": False, "do_not_click_again": True}
                self.journal.update(**result)
                return result
            body = self._get("output")
            if len(body) != report["bytes"] or sha(body) != report["sha256"]:
                fail("output", "download_size_or_hash_mismatch")
            self._guard()
            if os.fstat(self.fd).st_size != 0: fail("local", "private_destination_not_empty")
            view = memoryview(body)
            while view:
                self._deadline()
                count = os.write(self.fd, view)
                if count <= 0: fail("local", "private_write_failed")
                view = view[count:]
            os.fsync(self.fd)
            self._check_private()
            os.lseek(self.fd, 0, os.SEEK_SET)
            readback = bytearray()
            while len(readback) <= receive.MAX_BYTES:
                self._deadline()
                chunk = os.read(self.fd, min(4096, receive.MAX_BYTES + 1 - len(readback)))
                if not chunk: break
                readback.extend(chunk)
            self._check_private()
            if len(readback) != report["bytes"] or sha(readback) != report["sha256"] or os.fstat(self.fd).st_size != report["bytes"]:
                fail("local", "private_readback_mismatch")
            self._guard()
            result = {"phase": "recovered_backup_download_verified", "nonce": self.nonce,
                      "bytes": len(body), "sha256": report["sha256"], "requests": self.requests,
                      "backup_verified": True, "runtime": "not_run", "do_not_click_again": True}
            self.journal.update(**result)
            return result
        except BaseException as error:
            self._failure(error)
            if isinstance(error, Exception) and not isinstance(error, Failure):
                raise Failure("recovery", "safe_internal_failure") from None
            raise
