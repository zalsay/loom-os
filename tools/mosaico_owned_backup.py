"""Fresh, preallocated backup Works entry: upload/readback only, never execute."""
from __future__ import annotations

import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import stat
import time
from urllib.parse import quote

import mosaico_owned_probe_deploy_v2 as shared

REPO = Path(__file__).resolve().parents[1]
EP04 = REPO / "copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录"
PINS = {
    "tools/mosaico_lua_backup_export_owned.lua": "a174b2e51129413597515b6d144b1708b6d5bea6388a6086e8730dc69620f855",
    "tools/mosaico_owned_probe_deploy_v2.py": "cfd7c67373fef019f217d9c11193b5f0a88081250964cc47707cbb9b65cece21",
    "tools/mosaico_export_probe_deploy.py": "09077c865b813148ee033124580579167c8bc854b986d60708c36146afadff15",
    "tools/mosaico_check_deploy.py": "65e8bbc6c2d90d2bcd9263a653d12db3ad6bbbdd162c18259a97aeae0343275b",
}
REQUIRED_INPUTS = set(PINS) | {"tools/mosaico_owned_backup.py"}
MAX_REQUESTS, MAX_SECONDS = 27, 90.0
DeployFailure = shared.DeployFailure
fail = shared._fail
sha = shared._sha256
json_bytes = shared._json_bytes


def nonce_checked(nonce):
    if not shared._valid_nonce(nonce):
        fail("preflight", "nonce_invalid")
    return nonce


def paths(nonce):
    nonce_checked(nonce)
    prefix = "/nand/inbox/owned-backup-" + nonce
    return {"app": "/nand/apps/loom_backup_" + nonce,
            "binding": prefix + ".binding.json", "output": prefix + ".bin",
            "report": prefix + ".report"}


def render(nonce):
    """Public artifacts contain no source pointer or source contents."""
    nonce_checked(nonce)
    exporter = (REPO / "tools/mosaico_lua_backup_export_owned.lua").read_bytes()
    if sha(exporter) != PINS["tools/mosaico_lua_backup_export_owned.lua"]:
        fail("render", "exporter_pin_mismatch")
    entry = r'''-- One-shot owned-slot backup; no Runtime or arbitrary Lua execution.
local NONCE = @@NONCE@@
local BINDING = "/nand/inbox/owned-backup-" .. NONCE .. ".binding.json"
local function marker(code) print("LOOM_BACKUP_" .. NONCE .. "_" .. code) end
local function read_binding()
    local ok, storage = pcall(require, "storage")
    if not ok or type(storage) ~= "table" or type(storage.stat) ~= "function" then return nil end
    local good, info = pcall(storage.stat, BINDING)
    if not good or type(info) ~= "table" or info.type ~= "file" or
       type(info.size) ~= "number" or not (info.size >= 1 and info.size <= 2048) or info.size % 1 ~= 0 then return nil end
    if type(io) ~= "table" or type(io.open) ~= "function" then return nil end
    local opened, handle = pcall(io.open, BINDING, "rb")
    if not opened or not handle then return nil end
    local read, body, err = pcall(function() return handle:read(2049) end)
    local closed, result = pcall(function() return handle:close() end)
    if not read or type(body) ~= "string" or err ~= nil or #body ~= info.size or
       not closed or result == nil or result == false then return nil end
    local json_ok, json = pcall(require, "json")
    if not json_ok or type(json) ~= "table" or type(json.decode) ~= "function" then return nil end
    local decoded, value = pcall(json.decode, body)
    if not decoded or type(value) ~= "table" or value.schema ~= 1 or value.nonce ~= NONCE or type(value.source) ~= "string" then return nil end
    for key in next, value do if key ~= "schema" and key ~= "nonce" and key ~= "source" then return nil end end
    return value.source
end
local binding_ok, source = pcall(read_binding)
if not binding_ok or not source then marker("binding_rejected"); return end
local function embedded_exporter()
@@EXPORTER@@
end
local loaded, exporter = pcall(embedded_exporter)
if not loaded or type(exporter) ~= "table" or type(exporter.export) ~= "function" then marker("exporter_unavailable"); return end
local ok, result, code = pcall(exporter.export, {source=source, nonce=NONCE})
if ok and type(result) == "table" and result.nonce == NONCE then
    marker("completed")
elseif ok and type(code) == "string" and #code <= 64 and code:match("^[a-z_]+$") then
    marker(code)
else marker("export_failed") end
'''.replace("@@NONCE@@", json.dumps(nonce)).replace("@@EXPORTER@@", exporter.decode("utf-8")).encode("utf-8")
    launcher = json_bytes({"schema_version": 1, "id": "loom_backup_" + nonce,
                           "entry": "scripts/export.lua", "display_name": "Loom Backup " + nonce[:6],
                           "args": {}, "order": 90, "visible": True})
    def pending(role):
        return ("schema=1\nversion=1\nnonce=" + nonce + "\nrole=" + role + "\nstate=PENDING\n").encode("ascii")
    return {"scripts/export.lua": entry, "output.pending": pending("output"),
            "report.pending": pending("report"), "launcher.json": launcher}


def read_regular(path, *, maximum, mode=None):
    """Bounded no-follow read; reject a changed inode, size, type, or mode."""
    try:
        info = path.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_size > maximum or
                (mode is not None and stat.S_IMODE(info.st_mode) != mode)):
            fail("local_file", "file_unsafe")
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
        try:
            opened = os.fstat(fd)
            if (not stat.S_ISREG(opened.st_mode) or (info.st_dev, info.st_ino, info.st_size, info.st_mode) !=
                    (opened.st_dev, opened.st_ino, opened.st_size, opened.st_mode)):
                fail("local_file", "file_changed")
            chunks, size = [], 0
            while size <= maximum:
                chunk = os.read(fd, min(4096, maximum + 1 - size))
                if not chunk:
                    break
                chunks.append(chunk)
                size += len(chunk)
            body = b"".join(chunks)
            if len(body) != opened.st_size or len(body) > maximum:
                fail("local_file", "file_size_invalid")
            return body
        finally:
            os.close(fd)
    except DeployFailure:
        raise
    except Exception:
        fail("local_file", "file_unavailable")


def binding_bytes(source, nonce):
    p = paths(nonce)
    if not shared._validate_source_path(source) or source in p.values() or source.startswith(p["app"] + "/"):
        fail("binding", "source_invalid")
    return json_bytes({"schema": 1, "nonce": nonce, "source": source})


def check_inputs(inputs):
    if not isinstance(inputs, dict) or set(inputs) != REQUIRED_INPUTS:
        fail("frozen_inputs", "input_set_invalid")
    for relative, expected in inputs.items():
        path = shared._safe_relative_repo_file(relative)
        if (not isinstance(expected, str) or shared.SHA_RE.fullmatch(expected) is None or
                sha(read_regular(path, maximum=2 * 1024 * 1024)) != expected or
                (relative in PINS and expected != PINS[relative])):
            fail("frozen_inputs", "input_pin_mismatch")
    if Path(shared.__file__).resolve() != REPO / "tools/mosaico_owned_probe_deploy_v2.py":
        fail("frozen_inputs", "shared_module_mismatch")


def verify_local(session, nonce, manifest_sha):
    if (not session.is_absolute() or session.resolve() != session or session.parent != EP04 or
            re.fullmatch(r"2026-\d{2}-\d{2}-ep04-owned-backup-deploy-\d+", session.name) is None):
        fail("preflight", "session_not_allowed")
    for directory in (session, session / "代码证据", session / "代码证据/artifacts", session / "日志"):
        shared._check_directory(directory)
    body = read_regular(session / "代码证据/reviewed-inputs.json", maximum=8192, mode=0o600)
    if not isinstance(manifest_sha, str) or sha(body) != manifest_sha:
        fail("frozen_inputs", "manifest_pin_mismatch")
    if read_regular(session / "PARENT.APPROVED", maximum=128, mode=0o600) != (manifest_sha + "\n").encode("ascii"):
        fail("approval", "approval_mismatch")
    try:
        manifest = json.loads(body, object_pairs_hook=shared._json_object)
    except Exception:
        fail("frozen_inputs", "manifest_invalid")
    if (not isinstance(manifest, dict) or set(manifest) != {"schema", "nonce", "inputs", "artifacts", "private_binding_sha256"}
            or type(manifest.get("schema")) is not int or manifest["schema"] != 1 or manifest.get("nonce") != nonce):
        fail("frozen_inputs", "manifest_invalid")
    check_inputs(manifest["inputs"])
    artifacts = render(nonce)
    if not isinstance(manifest["artifacts"], dict) or set(manifest["artifacts"]) != set(artifacts):
        fail("frozen_inputs", "artifact_set_invalid")
    for name, value in artifacts.items():
        artifact_path = session / "代码证据/artifacts" / name
        shared._check_directory(artifact_path.parent)
        if sha(value) != manifest["artifacts"][name] or read_regular(artifact_path, maximum=256 * 1024, mode=0o600) != value:
            fail("frozen_inputs", "artifact_pin_mismatch")
    private = REPO / ".secrets/mosaico-backups" / session.name
    for directory in (REPO / ".secrets", private.parent, private):
        shared._check_directory(directory, mode=0o700)
    binding = read_regular(private / "binding.json", maximum=2048, mode=0o600)
    if sha(binding) != manifest["private_binding_sha256"]:
        fail("binding", "binding_pin_mismatch")
    try:
        value = json.loads(binding, object_pairs_hook=shared._json_object)
    except Exception:
        fail("binding", "binding_invalid")
    if (not isinstance(value, dict) or set(value) != {"schema", "nonce", "source"} or
            type(value.get("schema")) is not int or value["schema"] != 1 or value.get("nonce") != nonce or
            binding_bytes(value.get("source"), nonce) != binding):
        fail("binding", "binding_invalid")
    return artifacts, binding


class Budget(shared.RequestBudget):
    def __init__(self, session, guard):
        super().__init__(session, operation="deploy")
        self.max_requests, self.max_seconds, self.guard = MAX_REQUESTS, MAX_SECONDS, guard

    def before_request(self):
        self.guard()
        super().before_request()


class CompleteHTTP:
    """Exact routes AND POST bytes; fixed host, complete bounded bodies, no retry."""
    def __init__(self, budget, nonce, artifacts, binding, connection_factory=None):
        self.budget = budget
        self.connection_factory = connection_factory or http.client.HTTPConnection
        p = paths(nonce)
        app = p["app"][5:]
        files = {app + "/scripts/export.lua": artifacts["scripts/export.lua"],
                 p["binding"][5:]: binding, p["output"][5:]: artifacts["output.pending"],
                 p["report"][5:]: artifacts["report.pending"], app + "/launcher.json": artifacts["launcher.json"]}
        self.posts = {("/api/files/upload?path=" + quote(path, safe=""), body) for path, body in files.items()}
        self.posts |= {("/api/files/mkdir", json_bytes({"path": path, "recursive": False}))
                       for path in (app, app + "/scripts")}
        self.gets = {"/api/status"} | {"/files" + path for path in files}
        self.gets |= {"/api/files?path=" + quote(path, safe="") for path in ("/", "/apps", "/inbox", app, app + "/scripts")}

    def request(self, method, path, *, body=None, stage, response_limit=64 * 1024, headers=None):
        if (type(response_limit) is not int or not 0 <= response_limit <= 256 * 1024 or
                not isinstance(path, str) or not isinstance(method, str) or
                not ((method == "GET" and body is None and path in self.gets) or
                     (method == "POST" and isinstance(body, bytes) and (path, body) in self.posts)) or
                (headers is not None and headers != {"Content-Type": "application/json"})):
            fail(stage, "request_rejected")
        self.budget.before_request()
        connection = None
        try:
            connection = self.connection_factory("10.0.0.129", 80, timeout=self.budget.timeout())
            request_headers = {"Accept-Encoding": "identity", "Cache-Control": "no-cache", "Connection": "close"}
            if body is not None:
                request_headers.update({"Content-Type": "application/octet-stream", "Content-Length": str(len(body))})
            if headers:
                request_headers.update(headers)
            connection.request(method, path, body=body, headers=request_headers)
            response = connection.getresponse()
            if response.status in (301, 302, 303, 307, 308):
                fail(stage, "redirect_refused")
            if response.status in (401, 403):
                fail(stage, "authentication_required")
            raw_length = response.getheader("Content-Length")
            expected = None
            if raw_length is not None:
                if not re.fullmatch(r"[0-9]+", raw_length):
                    fail(stage, "response_length_invalid")
                expected = int(raw_length)
                if expected > response_limit:
                    fail(stage, "response_size_limit")
            received = bytearray()
            while expected is None or len(received) < expected:
                self.budget.check_deadline()
                chunk = response.read1(min(4096, response_limit + 1 - len(received)))
                if not isinstance(chunk, bytes):
                    fail(stage, "response_body_invalid")
                if not chunk:
                    break
                received.extend(chunk)
                if len(received) > response_limit:
                    fail(stage, "response_size_limit")
            self.budget.check_deadline()
            if expected is not None and (len(received) != expected or getattr(response, "length", None) not in (None, 0)):
                fail(stage, "incomplete_response")
            return int(response.status), bytes(received)
        except DeployFailure:
            raise
        except http.client.IncompleteRead:
            fail(stage, "incomplete_response")
        except Exception:
            fail(stage, "transport_failure")
        finally:
            if connection is not None:
                try:
                    connection.close()
                except Exception:
                    pass


def deploy(session, nonce, manifest_sha, connection_factory=None):
    """Seven new writes, launcher last. Never executes Lua or requests source."""
    session = Path(session)
    artifacts, binding = verify_local(session, nonce, manifest_sha)
    shared.validate_recording_gate(session, minimum_remaining=105.0)
    helpers = shared._load_helpers()
    journal = shared.Journal(session / "日志/owned-backup-deploy.json", "owned_backup_deploy", nonce)
    budget = Budget(session, lambda: verify_local(session, nonce, manifest_sha))
    http = CompleteHTTP(budget, nonce, artifacts, binding, connection_factory)
    p = paths(nonce)
    try:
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
        if p["app"].rsplit("/", 1)[1] in apps or any(name.startswith("owned-backup-" + nonce) for name in inbox):
            fail("remote_preflight", "remote_collision")
        for device_path, parent, label in ((p["app"], "/nand/apps", "app_directory"),
                                            (p["app"] + "/scripts", p["app"], "scripts_directory")):
            helpers.export._mkdir(http, journal, device_path=device_path, parent_path=parent,
                                  parent_name=device_path.rsplit("/", 1)[1], label=label)
        uploads = [(p["app"] + "/scripts/export.lua", artifacts["scripts/export.lua"], "export_script"),
                   (p["binding"], binding, "private_binding"), (p["output"], artifacts["output.pending"], "output_slot"),
                   (p["report"], artifacts["report.pending"], "report_slot"),
                   (p["app"] + "/launcher.json", artifacts["launcher.json"], "launcher")]
        for device_path, body, label in uploads:
            parent, name = device_path.rsplit("/", 1)
            helpers.export._upload_and_readback(http, journal, label=label, device_path=device_path,
                                                parent_path=parent, name=name, body=body)
        result = {"phase": "backup_uploaded_not_run", "nonce": nonce, "requests": budget.requests,
                  "writes_verified": 7, "exporter": "not_run", "runtime": "not_run", "restart": "not_run"}
        journal.update(**result)
        return result
    except Exception as error:
        safe = error if isinstance(error, DeployFailure) else DeployFailure(
            getattr(error, "stage", "internal"), getattr(error, "kind", "unexpected_failure"))
        shared._record_failure(journal, safe, budget.requests)
        raise safe from None
    finally:
        journal.close()
