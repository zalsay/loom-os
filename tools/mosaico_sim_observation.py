"""Bounded primary-agent GUI observation handoff, NOT a guest/device receipt.

No browser automation, network, or status rewriting. Validate an observation
only while the same live task and its monotonic window are still active.
"""
import json
import os
from pathlib import Path
import stat
import time

SOURCE = "primary_agent_actual_CUA_Safari_AX_and_screenshot_not_guest_receipt"
LINES = [
    "LOOM_UI_SIM REQUIRED_TOUCH_BLOCKED E_UNSUPPORTED; production policy unchanged",
    "LOOM_UI_SIM FONT FusionPixel size=24; guest-memory-only",
    "LOOM_UI_SIM READY 480x480; touch_available=nil touch_registered=false",
    "LOOM_UI_SIM NAV open stage=demo",
    "LOOM_UI_SIM NAV back stage=launcher_after_back",
    "LOOM_UI_SIM NAV settings stage=settings",
    "LOOM_UI_SIM NAV home stage=complete",
    "LOOM_UI_SIM COMPLETE open=1 back=1 settings=1 home=1; application-only",
    "LOOM_UI_SIM FONT_COPY_REMOVED; guest-memory-only",
    "LOOM_UI_SIM CLEANUP initialized=false",
]


def validate(note, expected):
    if type(note) is not dict:
        raise ValueError("observation must be an object")
    for key in ("session_id", "challenge", "bundle_sha256"):
        if not isinstance(expected[key], str) or note.get(key) != expected[key]:
            raise ValueError("wrong observation " + key)
    if note.get("source") != SOURCE or note.get("observed_lines") != LINES:
        raise ValueError("missing ordered actual GUI observations")
    actions = note.get("actions")
    if (type(actions) is not dict or set(actions) != {"open", "back", "settings", "home"}
            or any(type(value) is not int or value != 1 for value in actions.values())):
        raise ValueError("four actions must be observed exactly once")
    # bool is a subclass of int; don't accept True as an exit code.
    if type(note.get("exit_code")) is not int or note["exit_code"] != 0:
        raise ValueError("guest did not exit successfully")
    for key in ("chinese_settings_readable", "Run_reenabled", "Stop_disabled", "automatic_return"):
        if note.get(key) is not True:
            raise ValueError("actual GUI state missing: " + key)
    if (note.get("Stop_clicked") is not False or type(note.get("physical_device_requests")) is not int
            or note["physical_device_requests"] != 0):
        raise ValueError("unexpected operation")
    if note.get("cleanup_warning") != "active_screen_deleted_upstream_unfixed":
        raise ValueError("do not suppress the known upstream cleanup warning")
    return dict(status="loom_font_ui_verified_with_upstream_warning", source=SOURCE,
                production_runtime_verified=False, physical_touch_verified=False,
                cleanup_warning_fixed=False)


def read_note(path):
    fd = os.open(Path(path), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= 16384 or info.st_nlink != 1:
            raise ValueError("observation must be a small independent regular file")
        data = os.read(fd, 16385)
        if len(data) != info.st_size:
            raise ValueError("observation changed during read")
        def unique(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError("duplicate observation key")
                result[key] = value
            return result
        return json.loads(data, object_pairs_hook=unique)
    finally:
        os.close(fd)


def wait_for_observation(path, expected, deadline, guard, clock=time.monotonic,
                         pause=time.sleep):
    path = Path(path)
    while clock() < deadline:
        guard()
        if path.exists() or path.is_symlink():
            note = read_note(path)
            evidence = validate(note, expected)
            guard()
            # Reading/validation/guard can take time. Never accept after expiry.
            if clock() >= deadline:
                return dict(status="ui_deadline_not_verified", evidence={})
            return dict(status=evidence["status"], evidence=evidence, observation=note,
                        consumed_before_deadline=True)
        pause(min(.1, max(0, deadline-clock())))
    return dict(status="ui_deadline_not_verified", evidence={})
