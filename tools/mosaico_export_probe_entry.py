"""Render an offline, nonce-scoped Mosaico metadata-probe app."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re


REPO = Path(__file__).resolve().parents[1]
PROBE_PATH = REPO / "tools" / "mosaico_export_probe.lua"
PROBE_SHA256 = "e98a01a426b8bd05640877c1f4e12cc953dd102c0935fc09b3214f3c33934ad9"
ARTIFACT_NAMES = ("launcher.json", "scripts/diagnose.lua")
_NONCE = re.compile(r"^[a-f0-9]{12}$")


def _entry_source(nonce: str, probe_source: str) -> bytes:
    nonce_json = json.dumps(nonce)
    source = f'''-- One-shot metadata-only export diagnostic; generated for a unique nonce.
local NONCE = {nonce_json}
local BINDING_PATH = "/nand/inbox/d_" .. NONCE .. "-binding.json"
local RESULT_PATH = "/nand/inbox/d_" .. NONCE .. "-result.json"
local SOURCE_EXPORT = "/nand/inbox/b_2679edd93d70-source-export.bin"
local SOURCE_REPORT = "/nand/inbox/b_2679edd93d70-source-export.report"
local MISSING_PROBE = "/nand/inbox/d_" .. NONCE .. "-missing"

local function marker(kind, payload)
    local prefix = "LOOM_EXPORT_PROBE_" .. NONCE .. "_" .. kind
    if payload ~= nil then print(prefix .. " " .. payload) else print(prefix) end
end

local require_ok, storage = pcall(require, "storage")
local json_ok, json = pcall(require, "json")
if not require_ok or type(storage) ~= "table" or
        not json_ok or type(json) ~= "table" then
    marker("ERROR", "API_UNAVAILABLE")
    return
end

local function result_state()
    local exists_available = type(storage.exists) == "function"
    local exists_known = false
    local exists_value
    if exists_available then
        local exists_ok, value = pcall(storage.exists, RESULT_PATH)
        if exists_ok and type(value) == "boolean" then
            exists_known = true
            exists_value = value
            if value then return false, "present" end
        end
    end
    if type(storage.stat) ~= "function" then return false, "unknown" end
    local ok, info, _, detail = pcall(storage.stat, RESULT_PATH)
    if not ok then return false, "unknown" end
    if type(info) == "table" then
        -- A stat record is explicit positive evidence; do not downgrade it
        -- because exists() disagrees. The caller must stop before reading the
        -- binding or running the embedded probe whenever either API says present.
        return false, "present"
    end
    if info == nil and type(detail) == "table" then
        local detail_ok, code = pcall(function() return detail.code end)
        if detail_ok and code == "ENOENT" then
            if exists_available and (not exists_known or exists_value) then
                return false, "unknown"
            end
            return true, "absent"
        end
    end
    return false, "unknown"
end

local may_persist, existing_state = result_state()
if existing_state == "present" then
    marker("ALREADY_USED")
    return
end

if type(storage.read_file) ~= "function" then
    marker("ERROR", "BINDING_UNAVAILABLE")
    return
end
local read_ok, binding_text = pcall(storage.read_file, BINDING_PATH)
if not read_ok or type(binding_text) ~= "string" or #binding_text > 2048 then
    marker("ERROR", "BINDING_UNAVAILABLE")
    return
end
local decode_ok, binding = pcall(json.decode, binding_text)
if not decode_ok or type(binding) ~= "table" or binding.schema ~= 1 or
        type(binding.source) ~= "string" then
    marker("ERROR", "BINDING_REJECTED")
    return
end
for key in next, binding do
    if key ~= "schema" and key ~= "source" then
        marker("ERROR", "BINDING_REJECTED")
        return
    end
end

-- The reviewed, hash-pinned probe source is inlined below. It reads no source
-- bytes, opens no file, and inspects only the fixed metadata paths above.
local function embedded_probe()
{probe_source}
end
local probe_ok, probe = pcall(embedded_probe)
if not probe_ok or type(probe) ~= "table" or type(probe.inspect) ~= "function" then
    marker("ERROR", "PROBE_UNAVAILABLE")
    return
end
local inspect_ok, result = pcall(probe.inspect, {{
    source = binding.source,
    output = SOURCE_EXPORT,
    report = SOURCE_REPORT,
    missing_probe = MISSING_PROBE,
}})
if not inspect_ok or type(result) ~= "table" or result.state == "invalid_options" then
    marker("ERROR", "BINDING_REJECTED")
    return
end

local persisted = false
local disk_envelope = {{
    schema = 1,
    nonce = NONCE,
    persistence = "write_attempted_after_stat_enoent",
    result = result,
}}
local encode_ok, encoded = pcall(json.encode, disk_envelope)
if not encode_ok or type(encoded) ~= "string" or #encoded > 16384 then
    marker("ERROR", "RESULT_ENCODE_FAILED")
    return
end
-- Recheck immediately before the only result write. This is a guarded
-- check-then-write, not an atomic create; an unexpected/racing target stops
-- persistence rather than falling back to any overwrite path.
local persist_now = false
if may_persist then persist_now = result_state() end
if persist_now then
    if type(storage.write_file) == "function" then
        local write_ok, write_result = pcall(storage.write_file, RESULT_PATH, encoded)
        persisted = write_ok and write_result == true
    end
end
local stdout_envelope = {{
    schema = 1,
    nonce = NONCE,
    persistence = persisted and "persisted" or "stdout_only",
    result = result,
}}
local final_ok, final_encoded = pcall(json.encode, stdout_envelope)
if not final_ok or type(final_encoded) ~= "string" or #final_encoded > 16384 then
    marker("ERROR", "RESULT_ENCODE_FAILED")
    return
end
marker("RESULT", final_encoded)
'''
    return source.encode("utf-8")


def render(nonce: str) -> dict[str, bytes]:
    """Return fixed relative app files as UTF-8 bytes; perform no writes."""
    if not isinstance(nonce, str) or _NONCE.fullmatch(nonce) is None:
        raise ValueError("nonce_must_be_12_lowercase_hex")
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

    app_id = "loom_diag_" + nonce
    manifest = {
        "schema_version": 1,
        "id": app_id,
        "entry": "scripts/diagnose.lua",
        "display_name": "Loom Diag " + nonce[:6],
        "args": {},
        "order": 90,
        "visible": True,
    }
    launcher = (json.dumps(manifest, ensure_ascii=True, indent=2) + "\n").encode("utf-8")
    return {
        ARTIFACT_NAMES[0]: launcher,
        ARTIFACT_NAMES[1]: _entry_source(nonce, probe_source),
    }


def write_artifacts(output_dir: str | Path, nonce: str) -> list[Path]:
    """Write rendered files once into an existing directory using O_EXCL."""
    root = Path(output_dir)
    if root.is_symlink() or not root.is_dir():
        raise ValueError("output_directory_unavailable")
    artifacts = render(nonce)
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
                stream.write(artifacts[artifact_name])
        except FileExistsError:
            raise FileExistsError("artifact_already_exists") from None
        except OSError:
            raise ValueError("artifact_write_failed") from None
        written.append(destination)
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nonce", required=True)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        write_artifacts(args.output_dir, args.nonce)
    except (ValueError, FileExistsError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
