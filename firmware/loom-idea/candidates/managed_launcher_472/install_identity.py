"""Freeze an independently audited, unsigned S31 app image for read-only observation."""

from dataclasses import dataclass
from hashlib import sha256
from hmac import compare_digest
import struct

from esptool.bin_image import LoadFirmwareImage
from iris_gateway.firmware import inspect_firmware_image

SLOT_CAP = 0x1F0000
MIN_IMAGE = 320
S31_CHIP_ID = 0x20
RECORD = struct.Struct("<4sHH16sQII32s32s32s")


@dataclass(frozen=True)
class ApprovedImage:
    """Inputs must come from a separately audited release, never runtime STATUS."""

    bin_sha256: bytes
    sdk_image_sha256: bytes
    elf_sha256: bytes
    project: str
    version: str


def freeze(image, elf_sha256, approved, device_id, previous_boot):
    """Return a canonical record, not an activation, signature or install receipt."""
    digests = (approved.bin_sha256, approved.sdk_image_sha256, approved.elf_sha256)
    if (any(type(d) is not bytes or len(d) != 32 or not any(d) for d in digests)
            or len(set(digests)) != 3
            or type(elf_sha256) is not bytes or elf_sha256 != approved.elf_sha256
            or type(device_id) is not bytes or len(device_id) != 16 or not any(device_id)
            or type(previous_boot) is not int or not 0 < previous_boot < 2**64):
        raise ValueError("missing or conflicting approved identity")
    if (type(image) is not bytes or not MIN_IMAGE <= len(image) <= SLOT_CAP or
            not compare_digest(sha256(image).digest(), approved.bin_sha256)):
        raise ValueError("image is not the approved BIN")
    info = inspect_firmware_image(image)
    decoded = LoadFirmwareImage("esp32s31", image)
    if (info.chip_id != S31_CHIP_ID or decoded.chip_id != S31_CHIP_ID or
            (info.project_name, info.version, info.elf_sha256) !=
            (approved.project, approved.version, approved.elf_sha256.hex())):
        raise ValueError("app descriptor and audited ELF do not match")
    if (not decoded.append_digest or decoded.data_length + 32 != len(image) or
            decoded.checksum != decoded.calculate_checksum() or
            decoded.stored_digest != decoded.calc_digest or
            not compare_digest(decoded.stored_digest, approved.sdk_image_sha256)):
        raise ValueError("SDK image validation footer does not match the approved digest")
    return RECORD.pack(b"LIR4", 1, RECORD.size, device_id, previous_boot, len(image), 0, *digests)
