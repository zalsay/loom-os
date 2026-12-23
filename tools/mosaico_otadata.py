"""Parse an ESP-IDF two-sector otadata readback without touching a device.

The parser accepts exactly the 0x2000 bytes returned by a bounded read at
0x9000.  It only reports facts from the bytes; it never selects, repairs, or
writes an OTA record.
"""

from __future__ import annotations

import struct
from dataclasses import asdict, dataclass


OTADATA_BYTES = 0x2000
SECTOR_BYTES = 0x1000
ENTRY_BYTES = 32
ENTRY_PREFIX_BYTES = 28
ERASED = 0xFF

# esp_ota_img_states_t values used by ESP-IDF.
OTA_STATES = {
    0: "UNDEFINED",
    1: "NEW",
    2: "PENDING_VERIFY",
    3: "VALID",
    4: "INVALID",
    5: "ABORTED",
}


def esp_crc32_le(crc: int, data: bytes) -> int:
    """Match ESP ROM esp_rom_crc32_le, including its unusual init handling."""
    crc = (~crc) & 0xFFFFFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ (0xEDB88320 if crc & 1 else 0)
    return (~crc) & 0xFFFFFFFF


@dataclass(frozen=True)
class Sector:
    index: int
    ota_seq: int
    ota_state: int
    ota_state_name: str
    stored_crc: int
    calculated_crc: int
    crc_valid: bool
    erased: bool
    usable: bool


def _parse_sector(raw: bytes, index: int) -> Sector:
    if len(raw) != SECTOR_BYTES:
        raise ValueError("each otadata sector must be exactly 4096 bytes")
    entry = raw[:ENTRY_BYTES]
    erased = entry == bytes([ERASED]) * ENTRY_BYTES
    ota_seq, ota_state, stored_crc = struct.unpack_from("<I20xII", entry)
    calculated_crc = esp_crc32_le(0xFFFFFFFF, entry[:ENTRY_PREFIX_BYTES])
    crc_valid = not erased and stored_crc == calculated_crc
    usable = crc_valid and ota_seq != 0 and ota_state in OTA_STATES
    return Sector(index, ota_seq, ota_state, OTA_STATES.get(ota_state, "UNKNOWN"),
                  stored_crc, calculated_crc, crc_valid, erased, usable)


def parse_otadata(raw: bytes) -> dict:
    """Return a JSON-serialisable, non-mutating two-sector assessment."""
    if len(raw) != OTADATA_BYTES:
        raise ValueError("otadata readback must be exactly 8192 bytes")
    sectors = [_parse_sector(raw[i * SECTOR_BYTES:(i + 1) * SECTOR_BYTES], i)
               for i in range(2)]
    usable = [row for row in sectors if row.usable]
    selected = max(usable, key=lambda row: row.ota_seq) if usable else None
    identical = raw[:SECTOR_BYTES] == raw[SECTOR_BYTES:]
    return {
        "bytes": len(raw),
        "sector_bytes": SECTOR_BYTES,
        "sectors_identical": identical,
        "sectors": [asdict(row) for row in sectors],
        "usable_sector_count": len(usable),
        "selected_by_highest_ota_seq": asdict(selected) if selected else None,
        "readback_complete": True,
    }


__all__ = ["OTADATA_BYTES", "SECTOR_BYTES", "esp_crc32_le", "parse_otadata"]
