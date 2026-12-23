"""Offline-only renderer/classifier. No deployment, HTTP, or execution API."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
MODULE_SHA256 = "92a0dbc729ce180c3f58a9078bcf505729a034de2908a013f8923bd348284e87"
NONCE = re.compile(r"[0-9a-f]{12}")
STAGES = {
    "clock": {"clock_unavailable", "clock_failed", "time_budget_exceeded"},
    "binding": {"binding_stat_failed", "binding_size_invalid", "binding_open_failed",
                "binding_close_failed", "binding_read_failed", "json_unavailable",
                "binding_decode_failed", "binding_schema_invalid", "source_path_invalid"},
    "slots": {"backup_slot_not_owned"},
    "source": {"source_stat_failed", "source_over_limit"},
    "internal": {"preflight_exception"},
    "ready": {"prerequisites_ready"},
}


def check_nonce(nonce):
    if not isinstance(nonce, str) or NONCE.fullmatch(nonce) is None:
        raise ValueError("nonce_invalid")


def marker(nonce, state):
    check_nonce(nonce)
    if state not in {"PENDING", "STARTED", "COMPLETED"}:
        raise ValueError("state_invalid")
    return f"schema=1\nversion=1\nnonce={nonce}\nrole=preflight\nstate={state}\n".encode("ascii")


def render(nonce):
    check_nonce(nonce)
    module = (ROOT / "tools/mosaico_backup_preflight.lua").read_bytes()
    if hashlib.sha256(module).hexdigest() != MODULE_SHA256:
        raise ValueError("module_pin_mismatch")
    entry = ("-- Metadata-only preflight; never execute the backup or Runtime.\n"
             "local function embedded()\n" + module.decode("utf-8") + "\nend\n"
             "local loaded, probe = pcall(embedded)\n"
             "local code = 'module_unavailable'\n"
             "if loaded and type(probe) == 'table' and type(probe.run) == 'function' then\n"
             "  local ok, result, failure = pcall(probe.run, " + json.dumps(nonce) + ")\n"
             "  if ok and type(result) == 'table' then code = result.code\n"
             "  elseif ok then code = failure else code = 'preflight_exception' end\n"
             "end\n"
             "if type(code) ~= 'string' or #code > 64 or not code:match('^[a-z_]+$') then code = 'preflight_exception' end\n"
             "print('LOOM_PREFLIGHT_" + nonce + "_' .. code)\n").encode("utf-8")
    launcher = {"schema_version": 1, "id": "loom_backup_preflight_" + nonce,
                "entry": "scripts/preflight.lua", "display_name": "Loom Preflight " + nonce[:6],
                "args": {}, "order": 90, "visible": True}
    return {"scripts/preflight.lua": entry, "report.pending": marker(nonce, "PENDING"),
            "launcher.json": (json.dumps(launcher, separators=(",", ":"), sort_keys=True) + "\n").encode()}


def classify(body, nonce):
    """Accept exact canonical reports only, never turn preflight into backup success."""
    check_nonce(nonce)
    if not isinstance(body, bytes) or len(body) > 512:
        raise ValueError("report_invalid")
    for state in ("PENDING", "STARTED"):
        if body == marker(nonce, state):
            return {"state": state.lower(), "backup_verified": False, "do_not_click_again": True}
    prefix = marker(nonce, "COMPLETED")
    if body.startswith(prefix):
        for stage, codes in STAGES.items():
            outcome = "ready" if stage == "ready" else "rejected"
            for code in codes:
                expected = prefix + f"outcome={outcome}\nstage={stage}\ncode={code}\n".encode("ascii")
                if body == expected:
                    return {"state": "completed", "outcome": outcome, "stage": stage, "code": code,
                            "classification": "preflight_" + outcome + "_not_backup",
                            "backup_verified": False, "do_not_click_again": True}
    raise ValueError("report_invalid")
