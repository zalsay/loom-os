"""Verify saved Launcher startup RPC and live Iris STATUS snapshots; no I/O to devices."""

import argparse
import base64
import binascii
import hashlib
import json
from pathlib import Path
import struct

from loom_idea_startup_evidence import hex_identity, load_json, positive_counter, status_identity


SERVICE = 0x4C53
METHOD = 1
WIRE = struct.Struct("<BBHQQ")


def decode_rpc(rpc, device):
    operation = rpc.get("operation") if isinstance(rpc, dict) else None
    if (not isinstance(operation, dict) or operation.get("status") != "succeeded"
            or operation.get("action") != "rpc.raw" or operation.get("device_id") != device
            or "idempotent_reuse" in rpc):
        raise ValueError("expected new successful startup RPC on the selected device")
    params = operation.get("params")
    if not isinstance(params, dict) or any(
        type(params.get(field)) is not int or params[field] != value
        for field, value in (("service_id", SERVICE), ("method_id", METHOD), ("request_bytes", 0))
    ) or params.get("request_sha256") != hashlib.sha256(b"").hexdigest():
        raise ValueError("wrong startup RPC method or nonempty request")
    text = rpc.get("payload_base64")
    if (type(rpc.get("response_bytes")) is not int or rpc["response_bytes"] != WIRE.size
            or not isinstance(text, str) or len(text) != 28):
        raise ValueError("invalid startup response size")
    try:
        body = base64.b64decode(text, validate=True)
    except (ValueError, binascii.Error):
        raise ValueError("invalid startup response encoding") from None
    if (len(body) != WIRE.size or base64.b64encode(body).decode() != text
            or operation.get("result") != {"bytes": WIRE.size, "sha256": hashlib.sha256(body).hexdigest()}):
        raise ValueError("startup response does not match its operation receipt")
    return WIRE.unpack(body)


def correlate(before, rpc, after, expected_elf_sha256):
    if not hex_identity(expected_elf_sha256, 64):
        raise ValueError("expected full candidate ELF SHA-256")
    device, previous_boot = status_identity(before)
    current_device, current_boot = status_identity(after)
    if device != current_device or current_boot == previous_boot:
        raise ValueError("expected same device and a new Boot ID")
    uptime = after.get("uptime_us")
    if (after.get("firmware_mode") != "normal" or not positive_counter(uptime)
            or after.get("firmware_sha256") != expected_elf_sha256):
        raise ValueError("normal-mode candidate identity or uptime mismatch")
    version, state, reserved, witness_boot, observed_ms = decode_rpc(rpc, device)
    if version != 1 or reserved or state not in (0, 1, 2) or witness_boot != current_boot:
        raise ValueError("startup snapshot schema or Boot ID mismatch")
    if state != 1 or not observed_ms or observed_ms > uptime // 1000:
        raise ValueError("no valid startup observation for this boot")
    return {
        "launcher_startup_observed": True,
        "candidate_elf_sha256": expected_elf_sha256,
        "ota_acceptance_verified": False,
        "deployment_ready": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--elf-sha256", required=True)
    parser.add_argument("before", type=Path)
    parser.add_argument("rpc", type=Path)
    parser.add_argument("after", type=Path)
    args = parser.parse_args()
    try:
        result = correlate(*(load_json(path) for path in (args.before, args.rpc, args.after)), args.elf_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        detail = str(exc) if type(exc) is ValueError else "unreadable or malformed evidence file"
        parser.exit(1, f"Startup status not accepted: {detail}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
