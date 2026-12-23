# 472: read-only install identity handoff

`install_identity.freeze` takes an independently audited release tuple, the
candidate BIN, the SHA-256 of the actual ELF, and the installer-side device and
writer boot. It checks the exact BIN hash before decoding, then verifies
target, app descriptor, checksum, and canonical appended hash with the pinned
ESP image tools. The accepted format is a raw, unsigned S31 app image with no
bytes following the validation digest.

The 136-byte record has an 8-byte `LIR4` / version / size header, followed by
the 16-byte device ID, 64-bit writer boot, 32-bit BIN size, 32-bit zero, and
three 32-byte digests in order: whole BIN, SDK image validation, full ELF.
Integers are little-endian. The length and BIN digest are provenance fields;
native readback verifies the second and third digests through 471/451, not
the hash of the original distribution file.

The record is not signed and cannot authenticate itself. A separate trusted
install-control context must pin the record SHA-256 and independently
authorize one exact new Iris boot for the read-only diagnostic. The parser
verifies those inputs against local Iris identity and passes only the approved
SDK/ELF digests to 471; it never learns them from STATUS. The ticket must not
be synthesized from the received record or an arbitrary later boot.

The S31 hash adapter fails closed if the SDK PSA service is unavailable.
There is no runtime activation caller, installer verdict producer, new RPC,
metadata persistence, flash write or HEALTHY route in this candidate. The
archived fixture uses the historical 468 BIN/ELF, not a 472 install image.
