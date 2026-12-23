"""Reuse the 511 owner and pages, embedding the current shared UI Kit."""
from importlib.util import module_from_spec, spec_from_file_location
from hashlib import sha256
import json
from pathlib import Path

CAND = Path(__file__).resolve().parent
KIT_511 = CAND.with_name("ui_kit_511")
spec = spec_from_file_location("kit_511", KIT_511 / "overlay.py")
kit = module_from_spec(spec)
spec.loader.exec_module(kit)
ROOT, PREV, FONT, ENTRY, load = kit.ROOT, kit.PREV, kit.FONT, kit.ENTRY, kit.load


def previous_entry():
    archive = kit.RECEIPT.parent.parent
    receipt = (archive / "2026-12-12-ep04-idea-511-ui-kit" / "RESULT.json").read_bytes()
    if sha256(receipt).hexdigest() != "cbacb8f2831351dfa460c17572f4c6c7b2840217c86b1b33cad47254a9fb4dc0":
        raise ValueError("511 receipt changed")
    previous = load("sealed_511", KIT_511 / "overlay.py")
    previous.KIT = archive / "2026-12-12-ep04-idea-512-stable-pages" / "ui-511.lua"
    entry = previous.patches()[3]
    if sha256(entry).hexdigest() != json.loads(receipt)["entry_sha256"]:
        raise ValueError("511 comparison entry changed")
    return entry


def patches():
    base, stock, files, entry, workload = kit.patches()
    seed = load("loom_array_tools", CAND.with_name("runtime_workload_508") / "overlay.py")
    entry = seed.replace(entry, b"IDEA 511  /  UI Kit", b"IDEA 512  /  UI Kit")
    files[ENTRY] = seed.array("loom_launcher_entry_506", entry) + seed.array("loom_runtime_workload_508", workload)
    return base, stock, files, entry, workload
