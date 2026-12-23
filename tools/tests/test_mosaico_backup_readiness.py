import unittest
from types import SimpleNamespace
from tools.mosaico_backup_readiness import usb_devices, serial_candidates, nor_read_plan


def port(path="/dev/cu.usbmodem101", vid=0x303a, pid=0x0020):
    return SimpleNamespace(device=path, vid=vid, pid=pid, serial_number="PRIVATE")


class ReadinessTests(unittest.TestCase):
    def test_empty_usb(self):
        self.assertEqual(usb_devices([]), [])

    def test_nested_usb(self):
        raw = [{"IORegistryEntryChildren": [{"idVendor": 0x303a,
                "idProduct": 0x20, "USB Serial Number": "PRIVATE"}]}]
        self.assertEqual(usb_devices(raw), [{"vid": 0x303a, "pid": 0x20}])

    def test_unrelated_usb_not_disclosed(self):
        self.assertEqual(usb_devices([{"idVendor": 0x5ac, "idProduct": 1}]), [])

    def test_wrong_pid_not_matched(self):
        self.assertEqual(usb_devices([{"idVendor": 0x303a, "idProduct": 0x1001}]), [])

    def test_invalid_tree(self):
        with self.assertRaises(ValueError):
            usb_devices({})

    def test_invalid_children(self):
        with self.assertRaises(ValueError):
            usb_devices([{"IORegistryEntryChildren": {}}])

    def test_invalid_node(self):
        with self.assertRaises(ValueError):
            usb_devices([None])

    def test_excessive_tree(self):
        with self.assertRaises(ValueError):
            usb_devices([{}] * 10001)

    def test_port_sanitized_and_not_rom_proof(self):
        r = serial_candidates([port()])
        self.assertNotIn("PRIVATE", repr(r))
        self.assertEqual(r[0]["rom_mode"], "not_proven")

    def test_other_ports_ignored(self):
        self.assertEqual(serial_candidates([port("/dev/cu.Bluetooth", None, None)]), [])

    def test_port_path_escape_rejected(self):
        with self.assertRaises(ValueError):
            serial_candidates([port("/dev/cu.usbmodem101/../other")])

    def test_duplicate_port_rejected(self):
        with self.assertRaises(ValueError):
            serial_candidates([port(), port()])

    def test_multiple_candidates_retained_not_auto_selected(self):
        r = serial_candidates([port("/dev/cu.usbmodem102"), port()])
        self.assertEqual(len(r), 2)
        self.assertEqual(r[0]["path"], "/dev/cu.usbmodem101")

    def test_chunks_exact_coverage(self):
        p = nor_read_plan()
        self.assertEqual(len(p["chunks"]), 256)
        self.assertEqual(sum(x["bytes"] for x in p["chunks"]), 0x1000000)
        self.assertEqual(p["chunks"][-1], {"offset": 0xff0000, "bytes": 0x10000})
        self.assertEqual(p["ROM_commands_per_pass_minimum"], 262144)

    def test_plan_is_not_execution_or_NAND(self):
        p = nor_read_plan()
        self.assertEqual(p["execution_commands"], [])
        self.assertFalse(p["full_backup_execution_authorized"])
        self.assertFalse(p["includes_external_NAND"])
        self.assertFalse(p["deployment_ready"])
        self.assertEqual(p["passes"], 2)

    def test_wrong_capacity_rejected(self):
        for n in (True, 0x800000, -1):
            with self.subTest(n=n), self.assertRaises(ValueError):
                nor_read_plan(n)

    def test_bad_chunk_rejected(self):
        for n in (True, 0, 1, 8193, 0x20000):
            with self.subTest(n=n), self.assertRaises(ValueError):
                nor_read_plan(chunk_bytes=n)

    def test_small_chunk(self):
        self.assertEqual(len(nor_read_plan(chunk_bytes=4096)["chunks"]), 4096)
