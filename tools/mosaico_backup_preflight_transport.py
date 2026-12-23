"""Fresh metadata-preflight upload and independent, one-GET report reception.

No execution, polling, source download, backup download, or restart API.
"""
from __future__ import annotations

import http.client
import json
from pathlib import Path
import re
from urllib.parse import quote

import mosaico_backup_preflight as probe
import mosaico_owned_backup as base

shared = base.shared
Failure, fail, sha = base.DeployFailure, base.fail, base.sha
REPO = Path(__file__).resolve().parents[1]
EP04 = REPO / "copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录"
SELF = "tools/mosaico_backup_preflight_transport.py"
PINS = {
    "tools/mosaico_backup_preflight.py": "ad069283b8194c9ae2a838f308ae9d8af72da84104d251ccb1d08fa0ef1d039b",
    "tools/mosaico_backup_preflight.lua": "92a0dbc729ce180c3f58a9078bcf505729a034de2908a013f8923bd348284e87",
    "tools/mosaico_owned_backup.py": "0deebf64886bbcbb6de51a2ac3090f1ab79bd38750fea37e215e0c4bcd62aae8",
    "tools/mosaico_owned_probe_deploy_v2.py": "cfd7c67373fef019f217d9c11193b5f0a88081250964cc47707cbb9b65cece21",
    "tools/mosaico_export_probe_deploy.py": "09077c865b813148ee033124580579167c8bc854b986d60708c36146afadff15",
    "tools/mosaico_check_deploy.py": "65e8bbc6c2d90d2bcd9263a653d12db3ad6bbbdd162c18259a97aeae0343275b",
}
REQUIRED_INPUTS = set(PINS) | {SELF}


def paths(nonce):
    base.nonce_checked(nonce)
    return dict(base.paths(nonce), app="/nand/apps/loom_backup_preflight_" + nonce,
                diagnostic="/nand/inbox/backup-preflight-" + nonce + ".report")


def artifacts(nonce):
    """Only use the new renderer; do not embed/load the old backup exporter."""
    base.nonce_checked(nonce)
    result = probe.render(nonce)
    for role in ("output", "report"):
        result["backup-" + role + ".pending"] = (
            f"schema=1\nversion=1\nnonce={nonce}\nrole={role}\nstate=PENDING\n").encode("ascii")
    return result


def checked_file(path, maximum):
    try:
        before = path.lstat()
        body = base.read_regular(path, maximum=maximum, mode=0o600)
        after = path.lstat()
    except Failure:
        raise
    except Exception:
        fail("local", "file_unavailable")
    def identity(info):
        return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink,
                info.st_size, info.st_mtime_ns, info.st_ctime_ns)
    if before.st_nlink != 1 or identity(before) != identity(after):
        fail("local", "file_changed")
    return body


def binding_bytes(source, nonce):
    p = paths(nonce)
    if source in p.values() or (isinstance(source, str) and source.startswith(p["app"] + "/")):
        fail("binding", "source_invalid")
    return base.binding_bytes(source, nonce)


def verify_local(session, nonce, digest, operation):
    base.nonce_checked(nonce)
    if (operation not in {"deploy", "readback"} or not isinstance(session, Path) or
            not session.is_absolute() or session.resolve() != session or session.parent != EP04 or
            re.fullmatch(r"2026-\d{2}-\d{2}-ep04-backup-preflight-" + operation + r"-\d+", session.name) is None):
        fail("local", "session_not_allowed")
    for directory in (session, session / "代码证据", session / "日志"):
        shared._check_directory(directory, mode=0o700)
    body = checked_file(session / "代码证据/reviewed-inputs.json", 8192)
    if not isinstance(digest, str) or shared.SHA_RE.fullmatch(digest) is None or sha(body) != digest:
        fail("local", "manifest_pin_mismatch")
    if checked_file(session / "PARENT.APPROVED", 128) != (digest + "\n").encode("ascii"):
        fail("local", "approval_mismatch")
    try:
        value = json.loads(body, object_pairs_hook=shared._json_object)
    except Exception:
        fail("local", "manifest_invalid")
    keys = {"schema", "nonce", "operation", "inputs"}
    if operation == "deploy":
        keys |= {"artifacts", "private_binding_sha256"}
    if (not isinstance(value, dict) or set(value) != keys or type(value.get("schema")) is not int or
            value["schema"] != 1 or value.get("nonce") != nonce or value.get("operation") != operation or
            not isinstance(value.get("inputs"), dict) or set(value["inputs"]) != REQUIRED_INPUTS):
        fail("local", "manifest_invalid")
    for name, expected in value["inputs"].items():
        file = shared._safe_relative_repo_file(name)
        if (not isinstance(expected, str) or shared.SHA_RE.fullmatch(expected) is None or
                sha(base.read_regular(file, maximum=2 * 1024 * 1024)) != expected or
                (name in PINS and expected != PINS[name])):
            fail("local", "input_pin_mismatch")
    for module, name in ((base, "mosaico_owned_backup.py"), (probe, "mosaico_backup_preflight.py"),
                         (shared, "mosaico_owned_probe_deploy_v2.py")):
        if Path(module.__file__).resolve() != REPO / "tools" / name:
            fail("local", "module_path_mismatch")
    if operation == "readback":
        return None, None  # Does not access artifacts, private binding, or backups.
    rendered = artifacts(nonce)
    if not isinstance(value["artifacts"], dict) or set(value["artifacts"]) != set(rendered):
        fail("local", "artifact_set_invalid")
    for name, expected in rendered.items():
        file = session / "代码证据/artifacts" / name
        for directory in (session / "代码证据/artifacts", file.parent):
            shared._check_directory(directory, mode=0o700)
        if sha(expected) != value["artifacts"][name] or checked_file(file, 65536) != expected:
            fail("local", "artifact_pin_mismatch")
    private = REPO / ".secrets/mosaico-backups" / session.name
    for directory in (REPO / ".secrets", private.parent, private):
        shared._check_directory(directory, mode=0o700)
    binding = checked_file(private / "binding.json", 2048)
    if sha(binding) != value["private_binding_sha256"]:
        fail("binding", "binding_pin_mismatch")
    try:
        decoded = json.loads(binding, object_pairs_hook=shared._json_object)
    except Exception:
        fail("binding", "binding_invalid")
    if (not isinstance(decoded, dict) or set(decoded) != {"schema", "nonce", "source"} or
            type(decoded.get("schema")) is not int or decoded["schema"] != 1 or decoded.get("nonce") != nonce or
            binding_bytes(decoded.get("source"), nonce) != binding):
        fail("binding", "binding_invalid")
    return rendered, binding


class Budget(shared.RequestBudget):
    def __init__(self, session, guard, operation):
        super().__init__(session, operation=operation)
        self.max_requests = 30 if operation == "deploy" else 1
        self.max_seconds = 90.0 if operation == "deploy" else 15.0
        self.guard = guard

    def before_request(self):
        self.guard()
        super().before_request()


def uploads(nonce, rendered, binding):
    p = paths(nonce)
    return [(p["app"] + "/scripts/preflight.lua", rendered["scripts/preflight.lua"], "preflight_script"),
            (p["binding"], binding, "private_binding"),
            (p["output"], rendered["backup-output.pending"], "backup_output_slot"),
            (p["report"], rendered["backup-report.pending"], "backup_report_slot"),
            (p["diagnostic"], rendered["report.pending"], "diagnostic_slot"),
            (p["app"] + "/launcher.json", rendered["launcher.json"], "launcher")]


class HTTP(base.CompleteHTTP):
    """Reuse pinned bounded wire reader, not the old deployer/route initializer."""
    def __init__(self, budget, nonce, operation, rendered=None, binding=None, connection_factory=None):
        self.budget = budget
        self.connection_factory = connection_factory or http.client.HTTPConnection
        p = paths(nonce)
        self.posts = set()
        self.gets = {"/files" + p["diagnostic"][5:]}
        if operation == "readback":
            return
        if operation != "deploy":
            fail("http", "operation_invalid")
        app = p["app"][5:]
        files = uploads(nonce, rendered, binding)
        self.posts = {("/api/files/upload?path=" + quote(path[5:], safe=""), body) for path, body, _ in files}
        self.posts |= {("/api/files/mkdir", base.json_bytes({"path": path, "recursive": False}))
                       for path in (app, app + "/scripts")}
        self.gets |= {"/api/status"} | {"/files" + path[5:] for path, _, _ in files}
        self.gets |= {"/api/files?path=" + quote(path, safe="") for path in ("/", "/apps", "/inbox", app, app + "/scripts")}

    def request(self, method, path, *, body=None, stage, response_limit=64 * 1024, headers=None):
        if self.budget.operation == "readback" and (type(response_limit) is not int or response_limit > 512):
            fail(stage, "response_size_limit")
        return super().request(method, path, body=body, stage=stage, response_limit=response_limit, headers=headers)


def perform(session, nonce, digest, operation, connection_factory=None):
    """Separate sessions/journals; no readback operation can upload or run code."""
    session = Path(session)
    rendered, binding = verify_local(session, nonce, digest, operation)
    shared.validate_recording_gate(session, minimum_remaining=105.0 if operation == "deploy" else 30.0)
    journal = shared.Journal(session / ("日志/backup-preflight-" + operation + ".json"),
                             "backup_preflight_" + operation, nonce)
    budget = Budget(session, lambda: verify_local(session, nonce, digest, operation), operation)
    http = HTTP(budget, nonce, operation, rendered, binding, connection_factory)
    try:
        if operation == "readback":
            status, body = http.request("GET", "/files" + paths(nonce)["diagnostic"][5:],
                                        stage="diagnostic_report", response_limit=512)
            if status != 200:
                fail("diagnostic_report", "not_found" if status == 404 else "http_status")
            try:
                result = probe.classify(body, nonce)
            except ValueError:
                fail("diagnostic_report", "report_invalid")
            result = dict(result, phase="preflight_report_received", nonce=nonce,
                          report_bytes=len(body), report_sha256=sha(body), requests=budget.requests,
                          runtime="not_run")
        else:
            helpers = shared._load_helpers()
            status, body = http.request("GET", "/api/status", stage="device_status")
            try:
                state = json.loads(body, object_pairs_hook=shared._json_object)
            except Exception:
                fail("device_status", "invalid_status")
            if (status != 200 or not isinstance(state, dict) or state.get("wifi_connected") is not True or
                    state.get("storage_base_path") != "/nand"):
                fail("device_status", "device_not_allowed")
            root = helpers.check._listing(http, "/nand", "root_preflight")
            apps = helpers.check._listing(http, "/nand/apps", "apps_preflight")
            inbox = helpers.check._listing(http, "/nand/inbox", "inbox_preflight")
            for name in ("apps", "inbox"):
                helpers.export._assert_dir_entry(root, name, "root_preflight")
            p = paths(nonce)
            if (p["app"].rsplit("/", 1)[1] in apps or
                    any(name.startswith(("owned-backup-" + nonce, "backup-preflight-" + nonce)) for name in inbox)):
                fail("remote_preflight", "remote_collision")
            for path, parent, label in ((p["app"], "/nand/apps", "app_directory"),
                                        (p["app"] + "/scripts", p["app"], "scripts_directory")):
                helpers.export._mkdir(http, journal, device_path=path, parent_path=parent,
                                      parent_name=path.rsplit("/", 1)[1], label=label)
            for path, body, label in uploads(nonce, rendered, binding):
                parent, name = path.rsplit("/", 1)
                helpers.export._upload_and_readback(http, journal, label=label, device_path=path,
                                                    parent_path=parent, name=name, body=body)
            result = {"phase": "preflight_uploaded_not_run", "nonce": nonce, "requests": budget.requests,
                      "writes_verified": 8, "backup_verified": False, "runtime": "not_run", "restart": "not_run"}
        journal.update(**result)
        return result
    except Exception as error:
        safe = error if isinstance(error, Failure) else Failure(
            getattr(error, "stage", "internal"), getattr(error, "kind", "unexpected_failure"))
        shared._record_failure(journal, safe, budget.requests)
        raise safe from None
    finally:
        journal.close()
