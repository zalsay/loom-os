"""Transport-free strict classifier for schema-2 owned-probe result bodies."""
from __future__ import annotations

import json
import re

MAX_RESULT_BYTES = 8192
NONCE_RE = re.compile(r"^[0-9a-f]{12}$")
ERROR_CODES = {"binding_unavailable", "binding_rejected", "probe_unavailable", "probe_failed", "result_encoding_failed", "result_too_large"}
CAPABILITY_KEYS = {"storage_require", "storage_exists", "storage_stat", "system_require", "system_millis", "io_global", "io_open"}
SOURCE_STATES = {"not_checked", "api_unavailable", "exception", "stat_unavailable", "regular_file", "size_unavailable", "directory", "not_regular_file", "unknown"}
RESIDUAL_STATES = {"not_checked", "exception", "stat_unavailable", "api_unavailable", "inconsistent", "present", "present_size_unavailable", "absent", "denied", "stat_error", "unknown"}
MISSING_STATES = {"not_checked", "exception", "api_unavailable", "present", "missing", "inconsistent", "denied", "stat_error", "unknown"}
LUA_TYPES = {"nil", "string", "table", "number", "boolean", "function", "userdata", "thread", "not_returned", "unknown"}
ARITIES = {"0", "1", "2", "3", "4_plus", "unknown"}
DETAIL_SHAPES = {"not_returned", "nil", "non_table", "unreadable_code", "code_nil", "code_non_string", "code_known", "code_other_string", "unknown"}
DETAIL_CODES = {"other", "ENOENT", "EACCES", "EIO", "ENOTDIR"}


def _json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate_json_key")
        result[key] = value
    return result


def _parse(data: bytes):
    return json.loads(data.decode("utf-8"), object_pairs_hook=_json_object)


def _exact(value: object, keys: set[str]) -> bool:
    return isinstance(value, dict) and set(value) == keys


def _enum(value: object, choices: set[str]) -> bool:
    return type(value) is str and value in choices


def _size(value: object) -> bool:
    return type(value) is int and 0 <= value <= 131072


def _valid_source(value: object) -> bool:
    keys = {"state", "type", "size", "size_known", "size_capped"}
    return (_exact(value, keys) and _enum(value["state"], SOURCE_STATES)
        and _enum(value["type"], {"unknown", "file", "directory", "other"})
        and _size(value["size"]) and type(value["size_known"]) is bool and type(value["size_capped"]) is bool)


def _valid_residual(value: object) -> bool:
    keys = {"state", "exists", "exists_known", "size", "size_known", "size_capped"}
    return (_exact(value, keys) and _enum(value["state"], RESIDUAL_STATES)
        and type(value["exists"]) is bool and type(value["exists_known"]) is bool and _size(value["size"])
        and type(value["size_known"]) is bool and type(value["size_capped"]) is bool)


def _valid_missing(value: object) -> bool:
    keys = {"state", "exists", "exists_known", "return_arity", "return_arity_known", "return_arity_capped",
            "first_return_type", "second_return_type", "third_return_type", "third_detail_shape", "detail_code"}
    if not (_exact(value, keys) and _enum(value["state"], MISSING_STATES)
        and type(value["exists"]) is bool and type(value["exists_known"]) is bool
        and _enum(value["return_arity"], ARITIES) and type(value["return_arity_known"]) is bool
        and type(value["return_arity_capped"]) is bool
        and all(_enum(value[k], LUA_TYPES) for k in ("first_return_type", "second_return_type", "third_return_type"))
        and _enum(value["third_detail_shape"], DETAIL_SHAPES) and _enum(value["detail_code"], DETAIL_CODES)):
        return False
    arity = value["return_arity"]
    if not value["return_arity_known"]:
        return (arity == "unknown" and not value["return_arity_capped"] and value["detail_code"] == "other"
            and value["third_detail_shape"] == "unknown" and all(
                value[k] == "unknown" for k in ("first_return_type", "second_return_type", "third_return_type")))
    if arity == "unknown":
        return False
    expected = {"0": 0, "1": 1, "2": 2, "3": 3, "4_plus": 4}[arity]
    if value["return_arity_capped"] != (arity == "4_plus"):
        return False
    for index, key in enumerate(("first_return_type", "second_return_type", "third_return_type"), 1):
        typ = value[key]
        if (index <= expected and typ == "not_returned") or (index > expected and typ != "not_returned"):
            return False
        if index <= expected and typ in {"not_returned", "unknown"}:
            return False
    if expected < 3 and value["third_detail_shape"] != "not_returned":
        return False
    if expected >= 3 and value["third_detail_shape"] == "not_returned":
        return False
    shape, third_type = value["third_detail_shape"], value["third_return_type"]
    if shape == "unknown":
        return False
    if shape in {"code_nil", "unreadable_code", "code_non_string", "code_known", "code_other_string"} and third_type != "table":
        return False
    if shape == "nil" and third_type != "nil":
        return False
    if shape == "non_table" and third_type in {"nil", "table", "not_returned"}:
        return False
    if shape == "code_known" and value["detail_code"] == "other":
        return False
    if shape != "code_known" and value["detail_code"] != "other":
        return False
    if value["detail_code"] == "ENOENT" and (expected < 3 or shape != "code_known"):
        return False
    if value["state"] == "missing" and not (
        value["first_return_type"] == "nil" and third_type == "table" and shape == "code_known"
        and value["detail_code"] == "ENOENT" and value["exists"] is False and value["exists_known"] is True
    ):
        return False
    if value["state"] == "present" and value["first_return_type"] != "table":
        return False
    return True


def _valid_report(value: object) -> bool:
    keys = {"schema", "state", "capabilities", "source", "residual_output", "residual_report", "missing_probe"}
    if not _exact(value, keys) or type(value["schema"]) is not int or value["schema"] != 2 or not _enum(value["state"], {"inspected", "partial"}):
        return False
    cap = value["capabilities"]
    if not (_exact(cap, CAPABILITY_KEYS) and all(type(v) is bool for v in cap.values())
        and _valid_source(value["source"]) and _valid_residual(value["residual_output"])
        and _valid_residual(value["residual_report"]) and _valid_missing(value["missing_probe"])):
        return False
    missing = value["missing_probe"]
    if missing["state"] == "missing" and not (
        missing["detail_code"] == "ENOENT" and missing["exists"] is False and missing["exists_known"] is True
    ):
        return False
    if missing["detail_code"] == "ENOENT" and missing["exists"] and missing["state"] != "inconsistent":
        return False
    if value["state"] == "inspected" and missing["state"] not in {"missing", "present"}:
        return False
    return True


def _sentinel(nonce: str, state: str) -> bytes:
    return (json.dumps({"schema": 2, "nonce": nonce, "state": state}, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def classify_result(data: bytes, nonce: str) -> dict:
    """Classify one bounded complete result body without echoing invalid input."""
    valid_nonce = isinstance(nonce, str) and NONCE_RE.fullmatch(nonce) is not None
    if not valid_nonce or not isinstance(data, bytes) or len(data) > MAX_RESULT_BYTES:
        return {"classification": "unknown", **({"nonce": nonce} if valid_nonce else {})}
    if data == _sentinel(nonce, "PENDING"):
        return {"classification": "pending", "nonce": nonce}
    if data == _sentinel(nonce, "STARTED"):
        return {"classification": "started", "nonce": nonce}
    try:
        value = _parse(data)
    except (UnicodeError, ValueError, json.JSONDecodeError, RecursionError):
        return {"classification": "unknown", "nonce": nonce}
    if not isinstance(value, dict) or type(value.get("schema")) is not int or value.get("schema") != 2 or value.get("nonce") != nonce:
        return {"classification": "unknown", "nonce": nonce}
    if value.get("state") == "ERROR":
        if _exact(value, {"schema", "nonce", "state", "code"}) and _enum(value["code"], ERROR_CODES):
            return {"classification": "error", "nonce": nonce, "code": value["code"]}
    elif value.get("state") == "COMPLETED":
        if _exact(value, {"schema", "nonce", "state", "result"}) and _valid_report(value["result"]):
            return {"classification": "completed", "nonce": nonce, "report": value["result"]}
    return {"classification": "unknown", "nonce": nonce}
