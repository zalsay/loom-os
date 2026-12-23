import struct

import pytest

from mosaico_otadata import OTADATA_BYTES, SECTOR_BYTES, esp_crc32_le, parse_otadata


def entry(seq: int, state: int) -> bytes:
    prefix = struct.pack("<I20xI", seq, state)
    return prefix + struct.pack("<I", esp_crc32_le(0xFFFFFFFF, prefix))


def image(first: bytes, second: bytes) -> bytes:
    return first.ljust(SECTOR_BYTES, b"\xff") + second.ljust(SECTOR_BYTES, b"\xff")


def test_selects_highest_valid_sequence_and_reports_crc():
    result = parse_otadata(image(entry(7, 3), entry(8, 2)))
    assert result["bytes"] == OTADATA_BYTES
    assert result["usable_sector_count"] == 2
    assert result["selected_by_highest_ota_seq"]["ota_seq"] == 8
    assert result["selected_by_highest_ota_seq"]["ota_state_name"] == "PENDING_VERIFY"
    assert all(row["crc_valid"] for row in result["sectors"])
    assert result["sectors_identical"] is False


def test_erased_and_bad_crc_are_not_usable():
    bad = bytearray(entry(9, 3))
    bad[28] ^= 0x01
    result = parse_otadata(image(bytes(bad), b""))
    assert result["usable_sector_count"] == 0
    assert result["sectors"][0]["crc_valid"] is False
    assert result["sectors"][1]["erased"] is True


@pytest.mark.parametrize("payload", [b"", b"x" * (OTADATA_BYTES - 1), b"x" * (OTADATA_BYTES + 1)])
def test_requires_exact_readback_size(payload):
    with pytest.raises(ValueError, match="exactly 8192"):
        parse_otadata(payload)
