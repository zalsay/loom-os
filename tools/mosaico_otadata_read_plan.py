"""Build (but never execute) the bounded Mosaico otadata read command."""

from __future__ import annotations

from pathlib import Path

from mosaico_otadata import OTADATA_BYTES

OTADATA_OFFSET = 0x9000
CHIP = "esp32s31"


def validate_port(port: str) -> str:
    if not port.startswith("/dev/cu.usbmodem"):
        raise ValueError("refuse non-Mosaico cu.usbmodem port")
    return port


def validate_output(path: str | Path) -> Path:
    target = Path(path)
    if target.exists() or target.is_symlink():
        raise FileExistsError(f"refuse to overwrite existing output: {target}")
    if not target.is_absolute():
        raise ValueError("readback output must be an absolute path")
    return target


def command(port: str, output: str | Path) -> list[str]:
    """Return the exact no-reset/no-stub read command; do not invoke it."""
    target_port = validate_port(port)
    target_output = validate_output(output)
    return [
        "python", "-m", "esptool", "--chip", CHIP, "--port", target_port,
        "--before", "no-reset", "--after", "no-reset", "--no-stub",
        "--connect-attempts", "1",
        "read-flash", hex(OTADATA_OFFSET), hex(OTADATA_BYTES), str(target_output),
    ]


__all__ = ["CHIP", "OTADATA_OFFSET", "OTADATA_BYTES", "command", "validate_output", "validate_port"]
