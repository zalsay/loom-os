"""Correlate saved Iris status and framed Launcher logs. No device I/O."""

import argparse
import json
from pathlib import Path
import re


MARKER = "launcher_startup_selftest_observed; not OTA acceptance"
STARTUP_LINE = re.compile(r"I \([0-9]{1,20}\) lua_lvgl_evt: " + re.escape(MARKER) + r"\r?\n")
MAX_INPUT = 1024 * 1024
UINT64_MAX = (1 << 64) - 1


def hex_identity(value, width):
    return (isinstance(value, str) and re.fullmatch(f"[0-9a-f]{{{width}}}", value)
            is not None and value != "0" * width)


def positive_counter(value):
    return type(value) is int and 0 < value <= UINT64_MAX


def boot_id(row):
    # Keep the wire integer exact, including beyond JavaScript's safe range.
    value = row.get("boot_id")
    if not positive_counter(value) or row.get("boot_id_text", str(value)) != str(value):
        return None
    return value


def status_identity(row):
    if not isinstance(row, dict) or row.get("mode") != "develop" or row.get("stale") is not False:
        raise ValueError("expected saved live Iris status, not a cached snapshot")
    device, boot = row.get("device_id"), boot_id(row)
    if not hex_identity(device, 32) or boot is None:
        raise ValueError("missing exact device or Boot ID")
    return device, boot


def correlate(before, after, events, expected_elf_sha256):
    """Accept one full 463 log record for the same device and a new boot."""
    if not hex_identity(expected_elf_sha256, 64):
        raise ValueError("expected full candidate ELF SHA-256")
    device, previous_boot = status_identity(before)
    current_device, current_boot = status_identity(after)
    if device != current_device:
        raise ValueError("device changed")
    if previous_boot == current_boot:
        raise ValueError("no new Boot ID")
    uptime = after.get("uptime_us")
    if (after.get("firmware_mode") != "normal" or not positive_counter(uptime)
            or after.get("firmware_sha256") != expected_elf_sha256):
        raise ValueError("normal-mode candidate identity or uptime mismatch")
    if not isinstance(events, list) or any(not isinstance(event, dict) for event in events):
        raise ValueError("expected a JSON array of Iris events")

    matches = []
    for event in events:
        if (event.get("kind") != "log" or event.get("source") != "stdout"
                or event.get("device_id") != device or boot_id(event) != current_boot):
            continue
        message = event.get("text")
        tick = event.get("monotonic_us")
        if isinstance(message, str) and STARTUP_LINE.fullmatch(message):
            if not positive_counter(tick) or tick > uptime:
                raise ValueError("self-test timestamp is outside the post-boot snapshot")
            matches.append(tick)
    if len(matches) != 1:
        raise ValueError("expected exactly one complete identity-bound Launcher self-test record")

    # Never echo device IDs, Boot IDs or raw device logs to the recorded terminal.
    return {
        "launcher_startup_observed": True,
        "candidate_elf_sha256": expected_elf_sha256,
        "ota_acceptance_verified": False,
        "deployment_ready": False,
    }


def load_json(path):
    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate JSON key")
            result[key] = value
        return result

    with path.open("rb") as stream:
        raw = stream.read(MAX_INPUT + 1)
    if len(raw) > MAX_INPUT:
        raise ValueError("evidence file exceeds 1 MiB")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--elf-sha256", required=True, help="full ELF digest from the audited local image")
    parser.add_argument("before", type=Path, help="Iris live STATUS saved before the transition")
    parser.add_argument("after", type=Path, help="Iris live STATUS saved after collecting the log")
    parser.add_argument("logs", type=Path, help="saved JSON array of Iris events, not raw console text")
    args = parser.parse_args()
    try:
        result = correlate(load_json(args.before), load_json(args.after), load_json(args.logs), args.elf_sha256)
    except (OSError, ValueError, RecursionError) as exc:
        # Avoid exposing filenames, raw fields or JSON line content.
        detail = str(exc) if type(exc) is ValueError else "unreadable or malformed evidence file"
        parser.exit(1, f"Startup evidence not accepted: {detail}\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
