"""Display a saved IDEA diagnostic payload. Never connects to a board."""
import json
import struct
import sys

PHASES = (
    None, "bsp_bridge", "board_manager", "nand_owner", "system_vfs", "cap_init",
    "json_module", "storage_module", "lua_register", "cap_start", "lua_path",
    "presenter_baseline", "baseline_touch", "owner_init", "baseline_check",
    "display_open", "display_info", "touch_registered", "owner_status",
    "render_entry", "render_lock", "screen_create", "frame_arm", "screen_load",
    "frame_poll", "frame_owner", "frame_prepare", "frame_flush", "frame_raster",
    "frame_commit",
)
REASONS = (None, "esp_error", "invalid_state", "missing", "deadline", "clock",
           "allocation", "raster", "receipt")
STATES = (None, "initializing", "complete", "failed", "timeout")


def decode(payload):
    if len(payload) not in (16, 24):
        raise ValueError("invalid diagnostic length")
    read_code, version, state, result, generation, ticket = struct.unpack_from("<BBBBIQ", payload)
    if read_code != 0 or version != (1 if len(payload) == 16 else 2) or not 1 <= state <= 4:
        raise ValueError("invalid diagnostic header")
    if (state == 2 and (result or not generation or not ticket)
            or state != 2 and (generation or ticket)):
        raise ValueError("invalid frame receipt")
    failure = None
    if version == 2:
        phase, reason, reserved, error = struct.unpack_from("<BBHi", payload, 16)
        if (reserved or phase >= len(PHASES) or reason >= len(REASONS)
                or (state <= 2 and (phase or reason or error))
                or (state >= 3 and (not phase or not reason or (reason == 1) != bool(error)))):
            raise ValueError("invalid failure detail")
        if phase:
            failure = dict(phase=PHASES[phase], reason=REASONS[reason],
                           esp_error=error if reason == 1 else None)
    return dict(version=version, state=STATES[state], result=result, generation=generation or None,
                ticket=str(ticket) if ticket else None, failure=failure)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: decode.py SAVED_HEX_PAYLOAD")
    try:
        print(json.dumps(decode(bytes.fromhex(sys.argv[1])), sort_keys=True))
    except ValueError as exc:
        sys.exit(str(exc))
