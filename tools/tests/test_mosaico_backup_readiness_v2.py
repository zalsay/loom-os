import unittest
from tools.mosaico_backup_readiness_v2 import usb_devices


class SingleRootTests(unittest.TestCase):
    def test_single_root_device(self):
        raw = {"IORegistryEntryName": "Root", "IORegistryEntryChildren": [
            {"idVendor": 0x303a, "idProduct": 0x20, "USB Serial Number": "PRIVATE"}]}
        self.assertEqual(usb_devices(raw), [{"vid": 0x303a, "pid": 0x20}])

    def test_single_root_empty(self):
        self.assertEqual(usb_devices({"IORegistryEntryName": "Root", "IORegistryEntryChildren": []}), [])

    def test_array_preserved(self):
        self.assertEqual(usb_devices([{"idVendor": 0x303a, "idProduct": 0x20}]), [{"vid": 0x303a, "pid": 0x20}])

    def test_empty_mapping_unknown_not_absent(self):
        with self.assertRaises(ValueError):
            usb_devices({})

    def test_missing_root_name(self):
        with self.assertRaises(ValueError):
            usb_devices({"IORegistryEntryChildren": []})

    def test_invalid_children(self):
        with self.assertRaises(ValueError):
            usb_devices({"IORegistryEntryName": "Root", "IORegistryEntryChildren": {}})

    def test_identifiers_never_returned(self):
        r = usb_devices({"IORegistryEntryName": "Root", "IORegistryEntryChildren": [
            {"idVendor": 0x303a, "idProduct": 0x20, "serial": "PRIVATE", "person": "PRIVATE"}]})
        self.assertNotIn("PRIVATE", repr(r))
