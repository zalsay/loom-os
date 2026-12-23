"""Render a nonce-owned, offline Mosaico metadata-probe entry."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re


REPO = Path(__file__).resolve().parents[1]
PROBE_PATH = REPO / "tools" / "mosaico_export_probe.lua"
# Reuse the reviewed pin from the prior offline wrapper; the probe itself is
# intentionally unchanged and remains metadata-only.
PROBE_SHA256 = "e98a01a426b8bd05640877c1f4e12cc953dd102c0935fc09b3214f3c33934ad9"
ARTIFACT_NAMES = ("launcher.json", "scripts/diagnose.lua")
_NONCE = re.compile(r"^[a-f0-9]{12}$")
_MAX_RESULT_BYTES = 8192


def _json_bytes(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def _validate_nonce(nonce: str) -> str:
    if not isinstance(nonce, str) or _NONCE.fullmatch(nonce) is None:
        raise ValueError("nonce_must_be_12_lowercase_hex")
    return nonce


def pending_bytes(nonce: str) -> bytes:
    nonce = _validate_nonce(nonce)
    return _json_bytes({"schema": 1, "nonce": nonce, "state": "PENDING"})


def started_bytes(nonce: str) -> bytes:
    nonce = _validate_nonce(nonce)
    return _json_bytes({"schema": 1, "nonce": nonce, "state": "STARTED"})


def result_path(nonce: str) -> str:
    return "/nand/inbox/s_" + _validate_nonce(nonce) + "-result.json"


def binding_path(nonce: str) -> str:
    return "/nand/inbox/s_" + _validate_nonce(nonce) + "-binding.json"


def app_path(nonce: str) -> str:
    return "/nand/apps/loom_slot_" + _validate_nonce(nonce)


def _entry_source(nonce: str, probe_source: str, pending: bytes, started: bytes) -> bytes:
    nonce_literal = json.dumps(nonce)
    pending_literal = json.dumps(pending.decode("ascii"))
    started_literal = json.dumps(started.decode("ascii"))
    source = '''-- One-shot metadata-only probe for a host-owned result slot.
local NONCE = @@NONCE_LITERAL@@
local BINDING_PATH = "/nand/inbox/s_" .. NONCE .. "-binding.json"
local RESULT_PATH = "/nand/inbox/s_" .. NONCE .. "-result.json"
local SOURCE_EXPORT = "/nand/inbox/b_2679edd93d70-source-export.bin"
local SOURCE_REPORT = "/nand/inbox/b_2679edd93d70-source-export.report"
local MISSING_PROBE = "/nand/inbox/s_" .. NONCE .. "-missing"
local PENDING_BYTES = @@PENDING_LITERAL@@
local STARTED_BYTES = @@STARTED_LITERAL@@
local MAX_RESULT_BYTES = @@MAX_RESULT_BYTES@@

local function marker(code)
    print("LOOM_SLOT_" .. NONCE .. "_" .. code)
end

local function member(target, key)
    if type(target) ~= "table" then return nil end
    local ok, value = pcall(function() return target[key] end)
    if not ok then return nil end
    return value
end

local require_ok, storage = pcall(require, "storage")
local json_ok, json = pcall(require, "json")
if not require_ok or type(storage) ~= "table" or
        not json_ok or type(json) ~= "table" then
    marker("API_UNAVAILABLE")
    return
end

local read_file = member(storage, "read_file")
local write_file = member(storage, "write_file")
local decode = member(json, "decode")
local encode = member(json, "encode")
if type(read_file) ~= "function" or type(write_file) ~= "function" or
        type(decode) ~= "function" or type(encode) ~= "function" then
    marker("API_UNAVAILABLE")
    return
end

local function read_result_exact(expected)
    local ok, value = pcall(read_file, RESULT_PATH)
    return ok and type(value) == "string" and value == expected
end

-- The result slot is host-owned. Never overwrite an unexpected or missing
-- value, and do not inspect the binding until STARTED is strictly confirmed.
if not read_result_exact(PENDING_BYTES) then
    marker("PENDING_NOT_OWNED")
    return
end

local started_write_ok, started_write_result = pcall(write_file, RESULT_PATH, STARTED_BYTES)
local started_readback_ok = read_result_exact(STARTED_BYTES)
if not started_write_ok or started_write_result ~= true or not started_readback_ok then
    marker("STARTED_GATE_FAILED")
    return
end

local function error_envelope(code)
    return { schema = 1, nonce = NONCE, state = "ERROR", code = code }
end

local function safe_enum(value, allowed, fallback)
    if type(value) ~= "string" then return fallback end
    if allowed[value] then return value end
    return fallback
end

local function safe_boolean(value)
    return value == true
end

local function safe_size(value, limit)
    if type(value) ~= "number" or not (value >= 0) or value % 1 ~= 0 then
        return 0, false, false
    end
    if value > limit then return limit, true, true end
    return value, true, false
end

local function safe_field(object, key)
    return member(object, key)
end

local function safe_source_record(record)
    local size, known, capped = safe_size(safe_field(record, "size"), 131072)
    return {
        state = safe_enum(safe_field(record, "state"), {
            not_checked = true, api_unavailable = true, exception = true,
            stat_unavailable = true, regular_file = true, size_unavailable = true,
            directory = true, not_regular_file = true,
        }, "unknown"),
        type = safe_enum(safe_field(record, "type"), {
            unknown = true, file = true, directory = true, other = true,
        }, "unknown"),
        size = size,
        size_known = safe_boolean(safe_field(record, "size_known")) and known,
        size_capped = safe_boolean(safe_field(record, "size_capped")) or capped,
    }
end

local function safe_residual_record(record)
    local size, known, capped = safe_size(safe_field(record, "size"), 131072)
    return {
        state = safe_enum(safe_field(record, "state"), {
            not_checked = true, exception = true, stat_unavailable = true,
            api_unavailable = true, inconsistent = true, present = true,
            present_size_unavailable = true, absent = true, denied = true,
            stat_error = true, unknown = true,
        }, "unknown"),
        exists = safe_boolean(safe_field(record, "exists")),
        exists_known = safe_boolean(safe_field(record, "exists_known")),
        size = size,
        size_known = safe_boolean(safe_field(record, "size_known")) and known,
        size_capped = safe_boolean(safe_field(record, "size_capped")) or capped,
    }
end

local function safe_missing_record(record)
    return {
        state = safe_enum(safe_field(record, "state"), {
            not_checked = true, exception = true, api_unavailable = true,
            present = true, missing = true, inconsistent = true, denied = true,
            stat_error = true, unknown = true,
        }, "unknown"),
        exists = safe_boolean(safe_field(record, "exists")),
        exists_known = safe_boolean(safe_field(record, "exists_known")),
        second_return_type = safe_enum(safe_field(record, "second_return_type"), {
            ["nil"] = true, string = true, table = true, number = true, boolean = true,
            ["function"] = true, userdata = true, thread = true,
        }, "unknown"),
        detail_code = safe_enum(safe_field(record, "detail_code"), {
            other = true, ENOENT = true, EACCES = true, EIO = true, ENOTDIR = true,
        }, "other"),
    }
end

local function safe_probe_result(result)
    local capabilities = safe_field(result, "capabilities")
    return {
        state = safe_enum(safe_field(result, "state"), {
            inspected = true, partial = true,
        }, "partial"),
        capabilities = {
            storage_require = safe_boolean(safe_field(capabilities, "storage_require")),
            storage_exists = safe_boolean(safe_field(capabilities, "storage_exists")),
            storage_stat = safe_boolean(safe_field(capabilities, "storage_stat")),
            system_require = safe_boolean(safe_field(capabilities, "system_require")),
            system_millis = safe_boolean(safe_field(capabilities, "system_millis")),
            io_global = safe_boolean(safe_field(capabilities, "io_global")),
            io_open = safe_boolean(safe_field(capabilities, "io_open")),
        },
        source = safe_source_record(safe_field(result, "source")),
        residual_output = safe_residual_record(safe_field(result, "residual_output")),
        residual_report = safe_residual_record(safe_field(result, "residual_report")),
        missing_probe = safe_missing_record(safe_field(result, "missing_probe")),
    }
end

local binding_ok, binding_text = pcall(read_file, BINDING_PATH)
local envelope
if not binding_ok or type(binding_text) ~= "string" or #binding_text > 2048 then
    envelope = error_envelope("binding_unavailable")
else
    local diagnostic_ok, diagnostic = pcall(function()
        local decode_ok, binding = pcall(decode, binding_text)
        if not decode_ok or type(binding) ~= "table" or binding.schema ~= 1 or
                type(binding.source) ~= "string" then
            return error_envelope("binding_rejected")
        end
        for key in next, binding do
            if key ~= "schema" and key ~= "source" then
                return error_envelope("binding_rejected")
            end
        end

        local function embedded_probe()
@@PROBE_SOURCE@@
        end
        local module_ok, probe = pcall(embedded_probe)
        if not module_ok or type(probe) ~= "table" or type(member(probe, "inspect")) ~= "function" then
            return error_envelope("probe_unavailable")
        end
        local inspect = member(probe, "inspect")
        local inspect_ok, result = pcall(inspect, {
            source = binding.source,
            output = SOURCE_EXPORT,
            report = SOURCE_REPORT,
            missing_probe = MISSING_PROBE,
        })
        if not inspect_ok or type(result) ~= "table" then
            return error_envelope("probe_failed")
        end
        if safe_field(result, "state") == "invalid_options" then
            return error_envelope("binding_rejected")
        end
        return { schema = 1, nonce = NONCE, state = "COMPLETED", result = safe_probe_result(result) }
    end)
    if diagnostic_ok and type(diagnostic) == "table" then
        envelope = diagnostic
    else
        envelope = error_envelope("probe_failed")
    end
end

local encode_ok, final_bytes = pcall(encode, envelope)
if not encode_ok or type(final_bytes) ~= "string" then
    envelope = error_envelope("result_encoding_failed")
    encode_ok, final_bytes = pcall(encode, envelope)
end
if not encode_ok or type(final_bytes) ~= "string" then
    marker("FINAL_ENCODE_FAILED")
    return
end
if #final_bytes > MAX_RESULT_BYTES then
    envelope = error_envelope("result_too_large")
    encode_ok, final_bytes = pcall(encode, envelope)
    if not encode_ok or type(final_bytes) ~= "string" or #final_bytes > MAX_RESULT_BYTES then
        marker("FINAL_ENCODE_FAILED")
        return
    end
end

-- This is a sequential ownership guard, not an atomic compare-and-swap.
if not read_result_exact(STARTED_BYTES) then
    marker("OWNER_CHANGED")
    return
end
local final_write_ok, final_write_result = pcall(write_file, RESULT_PATH, final_bytes)
local final_read_ok, final_readback = pcall(read_file, RESULT_PATH)
if final_write_ok and final_write_result == true and final_read_ok and
        type(final_readback) == "string" and final_readback == final_bytes then
    marker("FINAL_VERIFIED")
else
    marker("FINAL_UNKNOWN")
end
'''
    source = source.replace("@@NONCE_LITERAL@@", nonce_literal)
    source = source.replace("@@PENDING_LITERAL@@", pending_literal)
    source = source.replace("@@STARTED_LITERAL@@", started_literal)
    source = source.replace("@@MAX_RESULT_BYTES@@", str(_MAX_RESULT_BYTES))
    source = source.replace("@@PROBE_SOURCE@@", probe_source)
    return source.encode("utf-8")


def render(nonce: str) -> dict[str, bytes]:
    """Render launcher, Lua entry, and a separate (non-app) PENDING slot file."""
    nonce = _validate_nonce(nonce)
    try:
        probe_bytes = PROBE_PATH.read_bytes()
    except OSError:
        raise ValueError("frozen_probe_unavailable") from None
    if hashlib.sha256(probe_bytes).hexdigest() != PROBE_SHA256:
        raise ValueError("frozen_probe_mismatch")
    try:
        probe_source = probe_bytes.decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError("frozen_probe_encoding_invalid") from None

    pending = pending_bytes(nonce)
    started = started_bytes(nonce)
    app_id = "loom_slot_" + nonce
    manifest = {
        "schema_version": 1,
        "id": app_id,
        "entry": "scripts/diagnose.lua",
        "display_name": "Loom Slot " + nonce[:6],
        "args": {},
        "order": 90,
        "visible": True,
    }
    launcher = (json.dumps(manifest, ensure_ascii=True, indent=2) + "\n").encode("utf-8")
    return {
        ARTIFACT_NAMES[0]: launcher,
        ARTIFACT_NAMES[1]: _entry_source(nonce, probe_source, pending, started),
        "slot.pending.json": pending,
    }


def write_artifacts(output_dir: str | Path, nonce: str) -> list[Path]:
    """Write only launcher/Lua app files into an existing directory with O_EXCL."""
    root = Path(output_dir)
    if root.is_symlink() or not root.is_dir():
        raise ValueError("output_directory_unavailable")
    rendered = render(nonce)
    scripts = root / "scripts"
    if scripts.is_symlink():
        raise ValueError("scripts_directory_unavailable")
    if not scripts.exists():
        try:
            scripts.mkdir()
        except OSError:
            raise ValueError("scripts_directory_unavailable") from None
    elif not scripts.is_dir():
        raise ValueError("scripts_directory_unavailable")

    destinations = [root / ARTIFACT_NAMES[0], scripts / "diagnose.lua"]
    for destination in destinations:
        if destination.is_symlink() or destination.exists():
            raise FileExistsError("artifact_already_exists")
    written: list[Path] = []
    for destination, artifact_name in zip(destinations, ARTIFACT_NAMES):
        try:
            descriptor = os.open(
                destination,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
                0o600,
            )
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(rendered[artifact_name])
        except FileExistsError:
            raise FileExistsError("artifact_already_exists") from None
        except OSError:
            raise ValueError("artifact_write_failed") from None
        written.append(destination)
    return written
