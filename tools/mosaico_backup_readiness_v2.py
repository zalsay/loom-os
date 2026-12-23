"""Explicit single-root IOKit plist adapter; preserves frozen session293 helpers."""
from tools import mosaico_backup_readiness as original
from tools.mosaico_backup_readiness import serial_candidates, nor_read_plan


def usb_devices(tree):
    if isinstance(tree, dict):
        # ioreg -a may serialize the plane's single root as a dictionary.
        # Do not interpret arbitrary dictionaries or unknown data as no device.
        if (not isinstance(tree.get("IORegistryEntryChildren"), list) or
                not isinstance(tree.get("IORegistryEntryName"), str)):
            raise ValueError("unrecognized_single_ioreg_root")
        tree = [tree]
    return original.usb_devices(tree)
