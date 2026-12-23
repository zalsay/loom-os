"""Render a schema-2, nonce-owned metadata-only diagnostic entry (offline)."""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PROBE_PATH = REPO / "tools" / "mosaico_export_probe_v2.lua"
PROBE_SHA256 = "d96ec556b7e3f33eb71d8f32901e48bb48cbfab328ce86faf258a686e118ecbb"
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
    return _json_bytes({"schema": 2, "nonce": _validate_nonce(nonce), "state": "PENDING"})


def started_bytes(nonce: str) -> bytes:
    return _json_bytes({"schema": 2, "nonce": _validate_nonce(nonce), "state": "STARTED"})


def result_path(nonce: str) -> str:
    return "/nand/inbox/v2_" + _validate_nonce(nonce) + "-result.json"


def binding_path(nonce: str) -> str:
    return "/nand/inbox/v2_" + _validate_nonce(nonce) + "-binding.json"


def app_path(nonce: str) -> str:
    return "/nand/apps/loom_slot_v2_" + _validate_nonce(nonce)


def _entry_source(nonce: str, probe_source: str, pending: bytes, started: bytes) -> bytes:
    source = r'''-- Schema-2 one-shot metadata probe; writes only its nonce-owned result slot.
local NONCE = @@NONCE@@
local BINDING_PATH = "/nand/inbox/v2_" .. NONCE .. "-binding.json"
local RESULT_PATH = "/nand/inbox/v2_" .. NONCE .. "-result.json"
local SOURCE_EXPORT = "/nand/inbox/b_2679edd93d70-source-export.bin"
local SOURCE_REPORT = "/nand/inbox/b_2679edd93d70-source-export.report"
local MISSING_PROBE = "/nand/inbox/v2_" .. NONCE .. "-missing"
local PENDING_BYTES = @@PENDING@@
local STARTED_BYTES = @@STARTED@@
local MAX_RESULT_BYTES = @@LIMIT@@
local function marker(code) print("LOOM_SLOT_V2_" .. NONCE .. "_" .. code) end
local function member(target, key)
    if type(target) ~= "table" then return nil end
    local ok, value = pcall(function() return target[key] end)
    if not ok then return nil end
    return value
end
local require_ok, storage = pcall(require, "storage")
local json_ok, json = pcall(require, "json")
if not require_ok or type(storage) ~= "table" or not json_ok or type(json) ~= "table" then marker("API_UNAVAILABLE"); return end
local read_file, write_file = member(storage, "read_file"), member(storage, "write_file")
local decode, encode = member(json, "decode"), member(json, "encode")
if type(read_file) ~= "function" or type(write_file) ~= "function" or type(decode) ~= "function" or type(encode) ~= "function" then marker("API_UNAVAILABLE"); return end
local function read_exact(expected)
    local ok, value = pcall(read_file, RESULT_PATH)
    return ok and type(value) == "string" and value == expected
end
if not read_exact(PENDING_BYTES) then marker("PENDING_NOT_OWNED"); return end
local start_ok, start_write = pcall(write_file, RESULT_PATH, STARTED_BYTES)
local started_readback_ok = read_exact(STARTED_BYTES)
if not start_ok or start_write ~= true or not started_readback_ok then marker("STARTED_GATE_FAILED"); return end
local function error_envelope(code) return {schema=2, nonce=NONCE, state="ERROR", code=code} end
local function safe_enum(v, allowed, fallback) if type(v)=="string" and allowed[v] then return v end; return fallback end
local function safe_bool(v) return v == true end
local function safe_size(v, limit)
    if type(v)~="number" or not (v>=0) or v%1~=0 then return 0,false,false end
    if v>limit then return limit,true,true end
    return v,true,false
end
local function safe_source(r)
    r = r or {}; local n,k,c=safe_size(member(r,"size"),131072)
    return {state=safe_enum(member(r,"state"),{not_checked=true,api_unavailable=true,exception=true,stat_unavailable=true,regular_file=true,size_unavailable=true,directory=true,not_regular_file=true},"unknown"),
        type=safe_enum(member(r,"type"),{unknown=true,file=true,directory=true,other=true},"unknown"),size=n,size_known=safe_bool(member(r,"size_known")) and k,size_capped=safe_bool(member(r,"size_capped")) or c}
end
local function safe_residual(r)
    r = r or {}; local n,k,c=safe_size(member(r,"size"),131072)
    return {state=safe_enum(member(r,"state"),{not_checked=true,exception=true,stat_unavailable=true,api_unavailable=true,inconsistent=true,present=true,present_size_unavailable=true,absent=true,denied=true,stat_error=true,unknown=true},"unknown"),
        exists=safe_bool(member(r,"exists")),exists_known=safe_bool(member(r,"exists_known")),size=n,size_known=safe_bool(member(r,"size_known")) and k,size_capped=safe_bool(member(r,"size_capped")) or c}
end
local TYPE_ENUM={["nil"]=true,string=true,table=true,number=true,boolean=true, ["function"]=true,userdata=true,thread=true,not_returned=true,unknown=true}
local function safe_lua_type(v) return safe_enum(v,TYPE_ENUM,"unknown") end
local function safe_missing(r)
    r = r or {}
    return {state=safe_enum(member(r,"state"),{not_checked=true,exception=true,api_unavailable=true,present=true,missing=true,inconsistent=true,denied=true,stat_error=true,unknown=true},"unknown"),
        exists=safe_bool(member(r,"exists")),exists_known=safe_bool(member(r,"exists_known")),
        return_arity=safe_enum(member(r,"return_arity"),{["0"]=true,["1"]=true,["2"]=true,["3"]=true,["4_plus"]=true},"unknown"),
        first_return_type=safe_lua_type(member(r,"first_return_type")),second_return_type=safe_lua_type(member(r,"second_return_type")),third_return_type=safe_lua_type(member(r,"third_return_type")),
        third_detail_shape=safe_enum(member(r,"third_detail_shape"),{not_returned=true,["nil"]=true,non_table=true,unreadable_code=true,code_nil=true,code_non_string=true,code_known=true,code_other_string=true},"unknown"),
        return_arity_known=safe_bool(member(r,"return_arity_known")),return_arity_capped=safe_bool(member(r,"return_arity_capped")),
        detail_code=safe_enum(member(r,"detail_code"),{other=true,ENOENT=true,EACCES=true,EIO=true,ENOTDIR=true},"other")}
end
local function safe_result(r)
    local c=member(r,"capabilities") or {}
    return {schema=2,state=safe_enum(member(r,"state"),{inspected=true,partial=true},"partial"),
        capabilities={storage_require=safe_bool(member(c,"storage_require")),storage_exists=safe_bool(member(c,"storage_exists")),storage_stat=safe_bool(member(c,"storage_stat")),
            system_require=safe_bool(member(c,"system_require")),system_millis=safe_bool(member(c,"system_millis")),io_global=safe_bool(member(c,"io_global")),io_open=safe_bool(member(c,"io_open"))},
        source=safe_source(member(r,"source")),residual_output=safe_residual(member(r,"residual_output")),residual_report=safe_residual(member(r,"residual_report")),missing_probe=safe_missing(member(r,"missing_probe"))}
end
local binding_ok,binding_text=pcall(read_file,BINDING_PATH)
local envelope
if not binding_ok or type(binding_text)~="string" or #binding_text>2048 then envelope=error_envelope("binding_unavailable") else
    local diag_ok,diag=pcall(function()
        local decode_ok,binding=pcall(decode,binding_text)
        if not decode_ok or type(binding)~="table" or binding.schema~=2 or type(binding.source)~="string" then return error_envelope("binding_rejected") end
        for key in next,binding do if key~="schema" and key~="source" then return error_envelope("binding_rejected") end end
        local function embedded_probe() @@PROBE@@ end
        local module_ok,probe=pcall(embedded_probe)
        if not module_ok or type(probe)~="table" or type(member(probe,"inspect"))~="function" then return error_envelope("probe_unavailable") end
        local inspect=member(probe,"inspect")
        local inspect_ok,result=pcall(inspect,{source=binding.source,output=SOURCE_EXPORT,report=SOURCE_REPORT,missing_probe=MISSING_PROBE})
        if not inspect_ok or type(result)~="table" then return error_envelope("probe_failed") end
        if member(result,"state")=="invalid_options" then return error_envelope("binding_rejected") end
        return {schema=2,nonce=NONCE,state="COMPLETED",result=safe_result(result)}
    end)
    envelope=(diag_ok and type(diag)=="table") and diag or error_envelope("probe_failed")
end
local encode_ok,final=pcall(encode,envelope)
if not encode_ok or type(final)~="string" then envelope=error_envelope("result_encoding_failed"); encode_ok,final=pcall(encode,envelope) end
if not encode_ok or type(final)~="string" then marker("FINAL_ENCODE_FAILED"); return end
if #final>MAX_RESULT_BYTES then envelope=error_envelope("result_too_large"); encode_ok,final=pcall(encode,envelope); if not encode_ok or type(final)~="string" or #final>MAX_RESULT_BYTES then marker("FINAL_ENCODE_FAILED"); return end end
-- Sequential guard only; storage has no atomic compare-and-swap here.
if not read_exact(STARTED_BYTES) then marker("OWNER_CHANGED"); return end
local final_ok,wrote=pcall(write_file,RESULT_PATH,final)
local read_ok,back=pcall(read_file,RESULT_PATH)
if final_ok and wrote==true and read_ok and type(back)=="string" and back==final then marker("FINAL_VERIFIED") else marker("FINAL_UNKNOWN") end
'''
    replacements = {
        "@@NONCE@@": json.dumps(nonce),
        "@@PENDING@@": json.dumps(pending.decode("ascii")),
        "@@STARTED@@": json.dumps(started.decode("ascii")),
        "@@LIMIT@@": str(_MAX_RESULT_BYTES),
        "@@PROBE@@": probe_source,
    }
    for key, value in replacements.items():
        source = source.replace(key, value)
    return source.encode("utf-8")


def render(nonce: str) -> dict[str, bytes]:
    nonce = _validate_nonce(nonce)
    try:
        probe = PROBE_PATH.read_bytes()
    except OSError:
        raise ValueError("frozen_probe_unavailable") from None
    if hashlib.sha256(probe).hexdigest() != PROBE_SHA256:
        raise ValueError("frozen_probe_mismatch")
    try:
        source = probe.decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError("frozen_probe_encoding_invalid") from None
    pending, started = pending_bytes(nonce), started_bytes(nonce)
    app_id = "loom_slot_v2_" + nonce
    manifest = {"schema_version": 1, "id": app_id, "entry": "scripts/diagnose.lua",
        "display_name": "Loom Slot V2 " + nonce[:6], "args": {}, "order": 90, "visible": True}
    launcher = (json.dumps(manifest, ensure_ascii=True, indent=2) + "\n").encode("utf-8")
    return {ARTIFACT_NAMES[0]: launcher,
        ARTIFACT_NAMES[1]: _entry_source(nonce, source, pending, started),
        "slot.pending.json": pending}


def write_artifacts(output_dir: str | Path, nonce: str) -> list[Path]:
    """Write only launcher and entry using exclusive creation into an existing directory."""
    root = Path(output_dir)
    if root.is_symlink() or not root.is_dir(): raise ValueError("output_directory_unavailable")
    rendered = render(nonce)
    scripts = root / "scripts"
    if scripts.is_symlink(): raise ValueError("scripts_directory_unavailable")
    if not scripts.exists():
        try: scripts.mkdir()
        except OSError: raise ValueError("scripts_directory_unavailable") from None
    elif not scripts.is_dir(): raise ValueError("scripts_directory_unavailable")
    destinations = [root / ARTIFACT_NAMES[0], scripts / "diagnose.lua"]
    if any(p.is_symlink() or p.exists() for p in destinations): raise FileExistsError("artifact_already_exists")
    written = []
    for path, body in zip(destinations, (rendered[ARTIFACT_NAMES[0]], rendered[ARTIFACT_NAMES[1]])):
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        try:
            fd = os.open(path, flags, 0o600)
        except OSError:
            raise ValueError("artifact_write_failed") from None
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(body)
        except OSError:
            raise ValueError("artifact_write_failed") from None
        written.append(path)
    return written
