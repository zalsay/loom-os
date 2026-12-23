"""Prepare one fixed, offline-generated Mosaico Check loader and public binding template."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys


REPO = Path(__file__).resolve().parents[1]
EP04 = REPO / "copis" / "宣传计划" / "05-Mosaico实机纪录" / "EP04-LoomRuntime上传与验证" / "执行记录"
CHECK_SOURCE = EP04 / "2026-10-19-ep04-runtime-check-upload-43" / "代码证据" / "loom_check_2b46639ae17e" / "scripts" / "check.lua"
VALIDATOR_SOURCE = EP04 / "2026-10-20-ep04-runtime-stage-59" / "代码证据" / "runtime-validator.lua"
OUTPUT_DIR = EP04 / "2026-10-20-ep04-deploy-checks-65" / "代码证据"

CHECK_SIZE = 12474
CHECK_SHA256 = "b504747af0f3336d4532cff264ac957f85639ffe659e33a908f2027cf353c96d"
VALIDATOR_SIZE = 7522
VALIDATOR_SHA256 = "f90840e9aa4595b0df8f166ebe174c3c3e447b9d4a6681dfe6cbf68e3ff4d1a0"

LOADER_NAME = "check-loader.lua"
BINDING_TEMPLATE_NAME = "check-binding.template.json"


LOADER_TEMPLATE = r'''-- One-shot, bounded Check loader. Source binding is supplied privately at run time.
local SESSION = "/nand/inbox/r_2679edd93d70"
local BATCH_PREFIX = "/nand/inbox/b_2679edd93d70-"
local EXPORTER_PATH = BATCH_PREFIX .. "exporter.lua"
local BINDING_PATH = BATCH_PREFIX .. "binding.json"
local EXPORT_PATH = BATCH_PREFIX .. "source-export.bin"
local EXPORT_REPORT = BATCH_PREFIX .. "source-export.report"
local RUN_REPORT = BATCH_PREFIX .. "loader-report.json"
local VALIDATOR_PATH = SESSION .. "/v.lua"
local STARTED_PATH = SESSION .. "/started.json"
local RESULT_PATH = SESSION .. "/result.json"
local EXPECTED_MARKER = "LOOM 2679edd93d70 COMPILE_REQUIRE_ONLY"
local NAND_PREFIX = "/nand/"

local storage = require("storage")
local json = require("json")
local report = {
    schema = 1,
    state = "started",
    exporter_calls = 0,
    validator_calls = 0,
    source_bytes = nil,
    source_sha256 = nil,
    runtime_install_requested = false,
    runtime_boot_requested = false,
    restart_requested = false,
}

local function emit(status)
    print(status)
end

local function write_report(state)
    report.state = state
    local encoded_ok, encoded = pcall(json.encode, report)
    if not encoded_ok or type(encoded) ~= "string" then return false end
    local write_ok, result = pcall(storage.write_file, RUN_REPORT, encoded)
    return write_ok and result == true
end

local function exists(path)
    local ok, value = pcall(storage.exists, path)
    if not ok or type(value) ~= "boolean" then return nil end
    return value
end

local function valid_source_path(path)
    if type(path) ~= "string" or #path <= #NAND_PREFIX or #path > 512
            or path:sub(1, #NAND_PREFIX) ~= NAND_PREFIX
            or path:sub(-1) == "/" or path:find("//", 1, true) then
        return false
    end
    for i = 1, #path do
        local byte = path:byte(i)
        if byte < 0x20 or byte > 0x7e or byte == 0x5c or byte == 0x3a then
            return false
        end
    end
    for part in path:sub(#NAND_PREFIX + 1):gmatch("[^/]+") do
        if part == "" or part == "." or part == ".."
                or #part > 255 or part:sub(-1) == "." or part:sub(-1) == " " then
            return false
        end
    end
    return true
end

local guarded_paths = {
    RUN_REPORT, EXPORT_PATH, EXPORT_REPORT, STARTED_PATH, RESULT_PATH,
}
for _, path in ipairs(guarded_paths) do
    local present = exists(path)
    if present == nil then
        emit("CHECK_STOP_PREFLIGHT_UNKNOWN")
        return
    end
    if present then
        emit("CHECK_STOP_ALREADY_USED")
        return
    end
end

if not write_report("started") then
    emit("CHECK_STOP_REPORT_UNAVAILABLE")
    return
end

local binding_read_ok, binding_text = pcall(storage.read_file, BINDING_PATH)
if not binding_read_ok or type(binding_text) ~= "string" or #binding_text > 2048 then
    write_report("binding_unavailable")
    emit("CHECK_STOP_BINDING_UNAVAILABLE")
    return
end
local decode_ok, binding = pcall(json.decode, binding_text)
if not decode_ok or type(binding) ~= "table" or binding.schema ~= 1
        or binding.source == nil or not valid_source_path(binding.source) then
    write_report("binding_rejected")
    emit("CHECK_STOP_BINDING_REJECTED")
    return
end
for key in pairs(binding) do
    if key ~= "schema" and key ~= "source" then
        write_report("binding_rejected")
        emit("CHECK_STOP_BINDING_REJECTED")
        return
    end
end

local isolated_env = setmetatable({}, { __index = _G })
local load_ok, exporter_chunk = pcall(loadfile, EXPORTER_PATH, "t", isolated_env)
if not load_ok or type(exporter_chunk) ~= "function" then
    write_report("exporter_load_failed")
    emit("CHECK_STOP_EXPORTER_LOAD")
    return
end
local exporter_ok, exporter = pcall(exporter_chunk)
if not exporter_ok or type(exporter) ~= "table" or type(exporter.export) ~= "function" then
    write_report("exporter_unavailable")
    emit("CHECK_STOP_EXPORTER_UNAVAILABLE")
    return
end

report.exporter_calls = 1
if not write_report("exporting") then
    emit("CHECK_STOP_REPORT_UNAVAILABLE")
    return
end
local export_call_ok, exported = pcall(exporter.export, {
    source = binding.source,
    output = EXPORT_PATH,
    report = EXPORT_REPORT,
})
if not export_call_ok or type(exported) ~= "table"
        or type(exported.source_bytes) ~= "number"
        or exported.source_bytes < 0 or exported.source_bytes > 128 * 1024
        or exported.source_bytes % 1 ~= 0
        or exported.output_bytes ~= exported.source_bytes
        or type(exported.source_sha256) ~= "string"
        or not exported.source_sha256:match("^[a-f0-9]+$")
        or #exported.source_sha256 ~= 64 then
    write_report("export_failed")
    emit("CHECK_STOP_EXPORT_FAILED")
    return
end
local export_exists, export_report_exists = exists(EXPORT_PATH), exists(EXPORT_REPORT)
if export_exists ~= true or export_report_exists ~= true then
    write_report("export_incomplete")
    emit("CHECK_STOP_EXPORT_INCOMPLETE")
    return
end
report.source_bytes = exported.source_bytes
report.source_sha256 = exported.source_sha256
if not write_report("export_complete") then
    emit("CHECK_STOP_REPORT_UNAVAILABLE")
    return
end

if exists(STARTED_PATH) ~= false or exists(RESULT_PATH) ~= false then
    write_report("validator_collision")
    emit("CHECK_STOP_VALIDATOR_COLLISION")
    return
end
local validator_output_marker = false
local validator_env = setmetatable({
    print = function(...)
        if select("#", ...) == 1 and select(1, ...) == EXPECTED_MARKER then
            validator_output_marker = true
        end
    end,
}, { __index = _G })
local validator_load_ok, validator_chunk = pcall(loadfile, VALIDATOR_PATH, "t", validator_env)
if not validator_load_ok or type(validator_chunk) ~= "function" then
    write_report("validator_load_failed")
    emit("CHECK_STOP_VALIDATOR_LOAD")
    return
end
report.validator_calls = 1
if not write_report("validator_started") then
    emit("CHECK_STOP_REPORT_UNAVAILABLE")
    return
end
local validator_call_ok = pcall(validator_chunk)
if not validator_call_ok then
    write_report("validator_failed")
    emit("CHECK_STOP_VALIDATOR_FAILED")
    return
end
if validator_output_marker then
    write_report("validator_returned")
    emit("CHECK_EXPORT_PASS_VALIDATOR_RETURNED")
else
    write_report("validator_returned_without_marker")
    emit("CHECK_EXPORT_PASS_VALIDATOR_UNCONFIRMED")
end
'''


def render_binding_template() -> str:
    return json.dumps(
        {"schema": 1, "source": "<PRIVATE_SOURCE_PATH_FROM_SECRETS>"},
        ensure_ascii=True,
        indent=2,
    ) + "\n"


def render_artifacts() -> dict[str, str]:
    return {
        LOADER_NAME: LOADER_TEMPLATE,
        BINDING_TEMPLATE_NAME: render_binding_template(),
    }


def _fingerprint(path: Path) -> tuple[int, str]:
    relative = path.relative_to(REPO)
    cursor = REPO
    for part in relative.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError("source_symlink_rejected")
    if not path.is_file():
        raise ValueError("source_not_regular_file")
    data = path.read_bytes()
    return len(data), hashlib.sha256(data).hexdigest()


def verify_frozen_inputs() -> None:
    for path, expected in (
        (CHECK_SOURCE, (CHECK_SIZE, CHECK_SHA256)),
        (VALIDATOR_SOURCE, (VALIDATOR_SIZE, VALIDATOR_SHA256)),
    ):
        if _fingerprint(path) != expected:
            raise ValueError("frozen_source_mismatch")


def write_artifacts(output_dir: Path = OUTPUT_DIR) -> list[Path]:
    output_dir = Path(output_dir)
    if output_dir != OUTPUT_DIR:
        raise ValueError("output_directory_not_allowed")
    if output_dir.is_symlink() or not output_dir.is_dir():
        raise ValueError("output_directory_unavailable")
    artifacts = render_artifacts()
    destinations = [output_dir / name for name in artifacts]
    for destination in destinations:
        if destination.exists() or destination.is_symlink():
            raise FileExistsError("artifact_already_exists")
    written: list[Path] = []
    for destination, text in zip(destinations, artifacts.values()):
        descriptor = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
        written.append(destination)
    return written


def main() -> int:
    try:
        verify_frozen_inputs()
        paths = write_artifacts()
    except (OSError, ValueError) as error:
        category = "artifact_exists" if isinstance(error, FileExistsError) else str(error)
        if category not in {
            "artifact_exists", "source_symlink_rejected", "source_not_regular_file",
            "frozen_source_mismatch", "output_directory_not_allowed", "output_directory_unavailable",
        }:
            category = "preparation_failed"
        print("CHECK_LOADER_PREPARE_FAILED", category)
        return 1
    print("CHECK_LOADER_PREPARED", " ".join(path.name for path in paths))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
