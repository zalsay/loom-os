"""Verify one saved IDEA 492 diagnostic-status RPC receipt; never touches a device."""

import argparse
import base64
import binascii
import hashlib
import json
import struct
from pathlib import Path

from loom_idea_startup_evidence import hex_identity, load_json, positive_counter, status_identity


SERVICE = 0x4C4F  # LOOM_IRIS_SERVICE in the IDEA 492 candidate.
METHOD = 5        # LOOM_RPC_RESULT + 1.
WIRE = struct.Struct("<BBBBIQ")
ELF_492 = "01ed826b5ee6888a854fe90e5ce23955c16071ddb859186a9ebfba66068f66fb"
STATES = {
    1: "initializing",
    2: "complete",
    3: "failed",
    4: "timeout",
}


def _exact_int(value, expected):
    return type(value) is int and value == expected


def decode_rpc(receipt, expected_device):
    """Validate a new empty-payload diagnostic RPC and decode its 16-byte body.

    The returned record intentionally does not echo a device id or raw payload.
    A valid read is not treated as a successful diagnostic or OTA acceptance.
    """
    operation = receipt.get("operation") if isinstance(receipt, dict) else None
    if (not isinstance(operation, dict)
            or operation.get("status") != "succeeded"
            or operation.get("action") != "rpc.raw"
            or "idempotent_reuse" in receipt):
        raise ValueError("expected one new successful diagnostic RPC")

    if not hex_identity(expected_device, 32) or operation.get("device_id") != expected_device:
        raise ValueError("diagnostic RPC belongs to a different device")
    params = operation.get("params")
    if not isinstance(params, dict):
        raise ValueError("missing RPC parameters")
    for field, value in (("service_id", SERVICE), ("method_id", METHOD),
                         ("request_bytes", 0)):
        if not _exact_int(params.get(field), value):
            raise ValueError("wrong diagnostic RPC method or nonempty request")
    if params.get("request_sha256") != hashlib.sha256(b"").hexdigest():
        raise ValueError("diagnostic request is not the empty payload")

    if not _exact_int(receipt.get("response_bytes"), WIRE.size):
        raise ValueError("invalid diagnostic response size")
    encoded = receipt.get("payload_base64")
    if not isinstance(encoded, str) or len(encoded) != 24:
        raise ValueError("invalid diagnostic response encoding")
    try:
        body = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error):
        raise ValueError("invalid diagnostic response encoding") from None
    if len(body) != WIRE.size or base64.b64encode(body).decode() != encoded:
        raise ValueError("diagnostic response is not canonical base64")
    summary = operation.get("result")
    if (not isinstance(summary, dict) or not _exact_int(summary.get("bytes"), WIRE.size)
            or summary.get("sha256") != hashlib.sha256(body).hexdigest()):
        raise ValueError("diagnostic response does not match its operation receipt")

    read_code, version, state, result, generation, ticket = WIRE.unpack(body)
    if read_code != 0 or version != 1 or state not in STATES:
        raise ValueError("unsupported diagnostic status schema")
    if state == 2:
        if result != 0 or generation == 0 or ticket == 0:
            raise ValueError("invalid complete diagnostic receipt")
    elif generation != 0 or ticket != 0:
        raise ValueError("incomplete diagnostic status carries a receipt")

    return {
        "read_result": "ok",
        "diagnostic_state": STATES[state],
        "diagnostic_result_code": result,
        "diagnostic_success": state == 2,
        "generation": generation or None,
        "ticket": str(ticket) if ticket else None,
    }


def correlate(recovery, pre_rpc, receipt, post_rpc):
    """Check samples saved in capture order by one trusted USB readback.

    The firmware's 16-byte body does not carry a Boot ID: surrounding live
    STATUS snapshots are required, and files cannot prove their own ordering.
    """
    device, old_boot = status_identity(recovery)
    if recovery.get("firmware_mode") != "recovery" or recovery.get("app_version") != "0.4.1":
        raise ValueError("expected the Vibe 0.4.1 baseline")

    current_device, boot = status_identity(pre_rpc)
    if current_device != device or boot == old_boot or status_identity(post_rpc) != (device, boot):
        raise ValueError("expected the same board and one unchanged new Boot ID around the RPC")
    uptimes = []
    for snapshot in (pre_rpc, post_rpc):
        if snapshot.get("firmware_mode") != "normal" or snapshot.get("firmware_sha256") != ELF_492:
            raise ValueError("expected normal mode and the full IDEA 492 ELF SHA-256")
        uptime = snapshot.get("uptime_us")
        if not positive_counter(uptime):
            raise ValueError("missing exact normal-mode uptime")
        uptimes.append(uptime)
    if uptimes[1] < uptimes[0]:
        raise ValueError("normal-mode uptime regressed around the RPC")

    return {
        **decode_rpc(receipt, device),
        "candidate_elf_sha256": ELF_492,
        "identity_matched_in_status_samples": True,
        "physical_panel_verified": False,
        "ota_acceptance_verified": False,
        "deployment_ready": False,
        "runtime_ready": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recovery", type=Path, help="Vibe STATUS saved before transition")
    parser.add_argument("pre_rpc", type=Path, help="live normal-mode STATUS saved just before the RPC")
    parser.add_argument("receipt", type=Path, help="saved Gateway rpc.raw JSON response")
    parser.add_argument("post_rpc", type=Path, help="live normal-mode STATUS saved just after the RPC")
    args = parser.parse_args()
    try:
        result = correlate(*(load_json(path) for path in
                             (args.recovery, args.pre_rpc, args.receipt, args.post_rpc)))
    except (OSError, ValueError, RecursionError) as exc:
        detail = str(exc) if type(exc) is ValueError else "unreadable or malformed evidence file"
        parser.exit(1, f"IDEA diagnostic status not accepted: {detail}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
