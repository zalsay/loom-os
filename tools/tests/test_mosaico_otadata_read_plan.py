from pathlib import Path

import pytest

from mosaico_otadata_read_plan import OTADATA_BYTES, OTADATA_OFFSET, command


def test_command_is_bounded_and_non_resetting(tmp_path: Path):
    out = tmp_path / "otadata.bin"
    row = command("/dev/cu.usbmodem1c2904d0aeac3", out)
    assert row[-4:] == ["read-flash", hex(OTADATA_OFFSET), hex(OTADATA_BYTES), str(out)]
    assert row[row.index("--before") + 1] == "no-reset"
    assert row[row.index("--after") + 1] == "no-reset"
    assert "--no-stub" in row
    assert row[row.index("--connect-attempts") + 1] == "1"


def test_rejects_wrong_port_and_existing_output(tmp_path: Path):
    with pytest.raises(ValueError):
        command("/dev/tty.usbserial", tmp_path / "out.bin")
    out = tmp_path / "out.bin"
    out.write_bytes(b"keep")
    with pytest.raises(FileExistsError):
        command("/dev/cu.usbmodem1c2904d0aeac3", out)
