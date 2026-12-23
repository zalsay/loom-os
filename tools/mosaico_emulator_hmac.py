"""Fixed PUBLIC test-key fixture for esp-emu 0.51.0, NEVER burn on hardware.

Separate from the board-only validator: no arbitrary key/identity inputs or CLI.
The upstream compact file format uses 6/6/8/8 words then 8 words per key.
S31 silicon registers instead have nine BLK0 words: do not use register offsets
as file offsets. KEY1 is compact word36, not the peripheral's register address.
"""
import hashlib
import hmac
import re
import struct

from mosaico_emulator_efuse import board_fixture, synthetic_baseline, validate_user_data_layout

PUBLIC_TEST_KEY = bytes(range(1, 33))  # ESP-IDF hmac_test_cases.h, not a secret.
KEY1_OFFSET = (6 + 6 + 8 + 8 + 8) * 4  # 144, compact QEMU-compatible file.
PROBE = b"trial-auth-hmac-efuse-check"


def validate_layout(table, chip_header, official_generator):
    validate_user_data_layout(table)
    expected = {
        "KEY_PURPOSE_1": ("EFUSE_BLK0", "101", "5"),
        "KEY1": ("EFUSE_BLK5", "0", "256"),
        "RD_DIS.BLOCK_KEY1": ("EFUSE_BLK0", "33", "1"),
        "WR_DIS.BLOCK_KEY1": ("EFUSE_BLK0", "24", "1"),
        "WR_DIS.KEY_PURPOSE_1": ("EFUSE_BLK0", "9", "1"),
    }
    for name, layout in expected.items():
        rows = [re.split(r"\s*,\s*", line.strip(), maxsplit=4)
                for line in table.splitlines() if line.strip().startswith(name + ",")]
        if len(rows) != 1 or tuple(rows[0][1:4]) != layout:
            raise ValueError("unexpected S31 field: " + name)
    if not re.search(r"ESP_EFUSE_KEY_PURPOSE_HMAC_UP\s*=\s*8\b", chip_header):
        raise ValueError("unexpected HMAC_UP purpose")
    if "BLK_WORD_BASE = {0: 0, 1: 6, 2: 12, 3: 20}" not in official_generator:
        raise ValueError("unexpected compact file layout")
    if "BLK0 6 words, BLK1 6, BLK2 8, BLK3 8, keys, BLK10" not in official_generator:
        raise ValueError("unexpected compact block ordering")


def fixture(board_only):
    if board_only != board_fixture(synthetic_baseline()):
        raise ValueError("only the fixed synthetic board baseline is accepted")
    data = bytearray(board_only)
    # Protect only this PUBLIC model key and its purpose; no boot/encryption changes.
    struct.pack_into("<I", data, 0, (1 << 24) | (1 << 9))
    struct.pack_into("<I", data, 4, 1 << 1)  # RD_DIS.KEY1, absolute bit33.
    struct.pack_into("<I", data, 12, 8 << (101 % 32))
    data[KEY1_OFFSET:KEY1_OFFSET + 32] = PUBLIC_TEST_KEY
    return bytes(data)


def validate_fixture(data):
    if data != fixture(board_fixture(synthetic_baseline())):
        raise ValueError("unexpected fixture bytes; no arbitrary identity/key/security inputs")
    return dict(simulation_only=True, do_not_burn=True, size=len(data), key_id=1,
                key_block=5, key_offset=KEY1_OFFSET, purpose=8,
                public_test_key=True, production_key_imported=False,
                key_read_protected=True, key_write_protected=True,
                purpose_write_protected=True, hmac_bypassed=False,
                host_reference_digest=hmac.new(PUBLIC_TEST_KEY, PROBE, hashlib.sha256).hexdigest(),
                guest_digest_compared=False)


def runtime_difference(pristine, saved):
    """Compare the ENTIRE file, including added/removed bytes (unlike old raw log)."""
    validate_fixture(pristine)
    common = min(len(pristine), len(saved))
    return dict(pristine_size=len(pristine), saved_size=len(saved),
                identical=pristine == saved,
                changed_prefix_bytes=[i for i in range(common) if pristine[i] != saved[i]],
                appended_hex=saved[len(pristine):].hex(),
                removed_bytes=max(0, len(pristine)-len(saved)),
                reusable_as_strict_fixture=pristine == saved)
