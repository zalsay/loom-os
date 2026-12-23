"""Synthetic board fixture for esp-emu 0.51.0 ONLY, never for real eFuses.

Layout: upstream tools/make-efuse.py at 61d71cef2b1f13a936173c6d282a52c093137d6a.
BLK3 starts at word20; the fixed S31 SDK maps USER_DATA to BLK3 bit0.
Accept only the exact upstream-generated S31 rev0.0 synthetic-MAC baseline.
No CLI, serial access, identity imports, keys, purpose bits or security changes.
"""
import re
import struct

SIZE = 336
USER_DATA_OFFSET = 80
SYNTHETIC_MAC = "02:00:00:00:00:01"
BOARD_VERSION = 0x0100  # Model V1.0, NOT an observation of the physical board.


def synthetic_baseline():
    data = bytearray(SIZE)
    # Same little-endian words as upstream make-efuse.py --chip esp32s31
    # --chip-rev 0.0 --mac 02:00:00:00:00:01; S31 has no calib defaults.
    struct.pack_into("<II", data, 24, 1, 0x0200)
    return bytes(data)


def validate_user_data_layout(table):
    rows = [re.split(r"\s*,\s*", line.strip(), maxsplit=4)
            for line in table.splitlines() if line.strip().startswith("USER_DATA,")]
    if len(rows) != 1 or rows[0][:4] != ["USER_DATA", "EFUSE_BLK3", "0", "256"]:
        raise ValueError("unexpected S31 USER_DATA layout; do not guess offsets")


def board_fixture(baseline):
    if baseline != synthetic_baseline():
        raise ValueError("only the exact synthetic baseline is accepted; no device imports")
    data = bytearray(baseline)
    struct.pack_into("<H", data, USER_DATA_OFFSET, BOARD_VERSION)
    return bytes(data)


def validate_board_fixture(data):
    if data != board_fixture(synthetic_baseline()):
        raise ValueError("unexpected fixture bytes, identity, keys or security bits")
    return dict(size=SIZE, board_version="v1.0", user_data_offset=USER_DATA_OFFSET,
                synthetic_mac=SYNTHETIC_MAC, key_blocks_zero=True,
                simulation_only=True, do_not_burn=True)
