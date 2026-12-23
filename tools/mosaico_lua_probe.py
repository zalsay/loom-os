#!/usr/bin/env python3
"""Prepare and upload/read back a bounded Mosaico Lua capability probe."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path


DEVICE_HOST = "10.0.0.129"
BASE_URL = f"http://{DEVICE_HOST}"
HTTP_TIMEOUT_SECONDS = 3
LOG_DIRNAME = "日志"
MANIFEST_GLOB = "mosaico_lua_probe_*.manifest.json"


class NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        return None


OPENER = urllib.request.build_opener(
    urllib.request.ProxyHandler({}),
    NoRedirectHandler(),
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def probe_source(nonce: str) -> bytes:
    lua = f'''-- Mosaico read-only module surface probe; generated nonce: {nonce}
local nonce = "{nonce}"
local required = {{
    {{ "storage", {{ "get_root_dir", "join_path", "exists", "mkdir", "read_file", "write_file", "rename" }} }},
    {{ "json", {{ "encode", "decode" }} }},
    {{ "lvgl", {{ "init", "deinit", "create_screen", "container", "label", "indev_register", "process_events" }} }},
    {{ "board_manager", {{ "init_device", "get_display_lcd_params", "get_lcd_touch_handle" }} }},
}}
local missing = {{}}

for i = 1, #required do
    local module_name = required[i][1]
    local ok, module = pcall(require, module_name)
    if not ok or type(module) ~= "table" then
        missing[#missing + 1] = module_name
    else
        local functions = required[i][2]
        for j = 1, #functions do
            local function_name = functions[j]
            if type(module[function_name]) ~= "function" then
                missing[#missing + 1] = module_name .. "." .. function_name
            end
        end
    end
end

if #missing == 0 then
    print("MOSAICO_LUA_PROBE " .. nonce .. " PASS")
else
    print("MOSAICO_LUA_PROBE " .. nonce .. " MISSING " .. table.concat(missing, ","))
end
'''
    return lua.encode("utf-8")


def require_session_dir(raw: str) -> Path:
    path = Path(raw).expanduser()
    if not path.is_absolute():
        raise ValueError("--session-dir must be an absolute path")
    return path.resolve()


def reserve_exclusive(path: Path, data: bytes | str) -> None:
    mode = "xb" if isinstance(data, bytes) else "x"
    with path.open(mode) as stream:
        stream.write(data)


def write_json(path: Path, data: dict[str, object]) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def prepare(session_dir: Path) -> Path:
    log_dir = session_dir / LOG_DIRNAME
    log_dir.mkdir(parents=True, exist_ok=True)
    nonce = uuid.uuid4().hex
    stem = f"mosaico_lua_probe_{nonce}"
    lua_path = log_dir / f"{stem}.lua"
    manifest_path = log_dir / f"{stem}.manifest.json"
    source = probe_source(nonce)
    manifest: dict[str, object] = {
        "schema": 1,
        "nonce": nonce,
        "prepared_at_utc": utc_now(),
        "device_host": DEVICE_HOST,
        "remote_relative_path": f"/inbox/{stem}.lua",
        "local_lua_filename": lua_path.name,
        "sha256": sha256(source),
        "bytes": len(source),
    }
    reserve_exclusive(lua_path, source)
    try:
        reserve_exclusive(manifest_path, json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    except Exception:
        # Preserve the unique Lua artifact for forensic review; never overwrite or delete.
        raise
    print(f"PREPARED nonce={nonce} lua={lua_path} bytes={len(source)} sha256={manifest['sha256']}")
    print(f"MANIFEST {manifest_path}")
    return manifest_path


def http_request(path: str, method: str = "GET", body: bytes | None = None) -> tuple[int, bytes]:
    url = BASE_URL + path
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "http" or parsed.hostname != DEVICE_HOST or parsed.port not in (None, 80):
        raise ValueError("refusing a non-fixed device URL")
    headers = {"Accept": "application/json, application/octet-stream"}
    if body is not None:
        headers["Content-Type"] = "application/octet-stream"
    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with OPENER.open(request, timeout=HTTP_TIMEOUT_SECONDS) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


def expect_200(path: str, method: str = "GET", body: bytes | None = None) -> bytes:
    status, response = http_request(path, method, body)
    if status != 200:
        detail = response[:240].decode("utf-8", errors="replace").replace("\n", " ")
        raise RuntimeError(f"HTTP {status} for {method} {path}: {detail}")
    return response


def load_manifest(session_dir: Path) -> tuple[Path, dict[str, object]]:
    log_dir = session_dir / LOG_DIRNAME
    manifests = sorted(log_dir.glob(MANIFEST_GLOB))
    if len(manifests) != 1:
        raise ValueError(
            f"expected exactly one prepared probe manifest in {log_dir}, found {len(manifests)}; "
            "run --prepare once in a fresh session directory"
        )
    manifest_path = manifests[0]
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("schema") != 1 or manifest.get("device_host") != DEVICE_HOST:
        raise ValueError("probe manifest does not match this script/device")
    nonce = str(manifest.get("nonce", ""))
    expected_stem = f"mosaico_lua_probe_{nonce}"
    if len(nonce) != 32 or any(char not in "0123456789abcdef" for char in nonce):
        raise ValueError("probe manifest has an invalid nonce")
    if manifest_path.name != f"{expected_stem}.manifest.json":
        raise ValueError("probe manifest filename does not match its nonce")
    if manifest.get("remote_relative_path") != f"/inbox/{expected_stem}.lua":
        raise ValueError("probe manifest has an unexpected remote path")
    if manifest.get("local_lua_filename") != f"{expected_stem}.lua":
        raise ValueError("probe manifest has an unexpected local filename")
    return manifest_path, manifest


def upload_readback(session_dir: Path) -> Path:
    manifest_path, manifest = load_manifest(session_dir)
    log_dir = session_dir / LOG_DIRNAME
    nonce = str(manifest["nonce"])
    stem = manifest_path.name.removesuffix(".manifest.json")
    result_path = log_dir / f"{stem}.upload-readback.json"
    result: dict[str, object] = {
        "schema": 1,
        "nonce": nonce,
        "started_at_utc": utc_now(),
        "device_host": DEVICE_HOST,
        "remote_relative_path": manifest.get("remote_relative_path"),
        "state": "started",
    }
    reserve_exclusive(result_path, json.dumps(result, ensure_ascii=False, indent=2) + "\n")

    try:
        lua_path = log_dir / str(manifest["local_lua_filename"])
        if lua_path.is_symlink() or not lua_path.is_file() or lua_path.resolve().parent != log_dir.resolve():
            raise ValueError("prepared Lua file is missing or not a regular session-local file")
        source = lua_path.read_bytes()
        expected_hash = str(manifest["sha256"])
        if len(source) != manifest.get("bytes") or sha256(source) != expected_hash:
            raise ValueError("prepared Lua file no longer matches its manifest")

        status_body = expect_200("/api/status")
        status = json.loads(status_body)
        if status.get("ip") != DEVICE_HOST:
            raise RuntimeError("device status IP does not match the fixed target")
        storage_base = status.get("storage_base_path")
        if not isinstance(storage_base, str) or not storage_base.startswith("/") or ".." in storage_base:
            raise RuntimeError("device returned an invalid storage_base_path")
        remote_path = str(manifest["remote_relative_path"])
        runtime_path = (storage_base.rstrip("/") + remote_path) if storage_base != "/" else remote_path
        if not runtime_path.startswith("/") or ".." in runtime_path or len(runtime_path) >= 192:
            raise RuntimeError("derived Lua runtime path is invalid for lua_run_script")

        listing_query = urllib.parse.urlencode({"path": "/inbox"})
        listing = json.loads(expect_200(f"/api/files?{listing_query}"))
        entries = listing.get("entries")
        if not isinstance(entries, list):
            raise RuntimeError("file listing response has no entries array")
        existing = any(
            isinstance(entry, dict)
            and (entry.get("path") == remote_path or entry.get("name") == Path(remote_path).name)
            for entry in entries
        )
        result["storage_base_path"] = storage_base
        result["runtime_path"] = runtime_path
        result["collision_before_upload"] = existing
        result["listing_status"] = 200
        if existing:
            result["state"] = "refused_collision"
            raise RuntimeError("remote filename already exists; refusing overwrite")

        upload_query = urllib.parse.urlencode({"path": remote_path})
        upload_response = expect_200(f"/api/files/upload?{upload_query}", "POST", source)
        result["upload_status"] = 200
        try:
            upload_json = json.loads(upload_response)
            result["upload_ok"] = upload_json.get("ok") is True
        except (UnicodeDecodeError, json.JSONDecodeError):
            result["upload_ok"] = None

        readback_path = "/files" + remote_path
        readback = expect_200(readback_path)
        readback_hash = sha256(readback)
        result["readback_status"] = 200
        result["readback_bytes"] = len(readback)
        result["readback_sha256"] = readback_hash
        result["state"] = "pass" if readback == source else "readback_mismatch"
        if readback != source:
            raise RuntimeError("readback bytes do not match the uploaded Lua source")
        result["finished_at_utc"] = utc_now()
        write_json(result_path, result)
        print(
            f"UPLOAD_READBACK PASS nonce={nonce} path={remote_path} runtime_path={runtime_path} "
            f"bytes={len(source)} sha256={expected_hash}"
        )
        print(f"EVIDENCE {result_path}")
        return result_path
    except Exception as error:
        result.setdefault("finished_at_utc", utc_now())
        result["error"] = f"{type(error).__name__}: {error}"
        if result.get("state") == "started":
            result["state"] = "failed"
        write_json(result_path, result)
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--prepare", action="store_true", help="create one unique local Lua probe and manifest")
    mode.add_argument("--upload-readback", action="store_true", help="check for collision, upload once, and verify readback")
    parser.add_argument("--session-dir", required=True, help="absolute per-execution evidence directory")
    args = parser.parse_args(argv)

    try:
        session_dir = require_session_dir(args.session_dir)
        if args.prepare:
            prepare(session_dir)
        else:
            upload_readback(session_dir)
    except Exception as error:
        print(f"ERROR {type(error).__name__}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
