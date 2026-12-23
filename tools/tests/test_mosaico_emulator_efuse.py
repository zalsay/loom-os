import struct
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mosaico_emulator_efuse import (board_fixture, synthetic_baseline,
                                    validate_board_fixture, validate_user_data_layout)


class EfuseFixtureTests(unittest.TestCase):
    def test_exact_size_endian_and_only_board_delta(self):
        base = synthetic_baseline()
        data = board_fixture(base)
        self.assertEqual(len(data), 336)
        self.assertEqual(struct.unpack_from("<H", data, 80)[0], 0x0100)
        self.assertEqual([i for i, (a, b) in enumerate(zip(base, data)) if a != b], [81])
        self.assertTrue(validate_board_fixture(data)["do_not_burn"])

    def test_no_key_security_or_custom_mac_bits(self):
        data = board_fixture(synthetic_baseline())
        self.assertEqual(data[:24], bytes(24))
        self.assertEqual(data[48:80], bytes(32))
        self.assertEqual(data[82:], bytes(254))

    def test_reject_truncated_or_extra_input(self):
        for data in (b"", bytes(335), bytes(337), synthetic_baseline() + b"\0"):
            with self.subTest(size=len(data)), self.assertRaises(ValueError):
                board_fixture(data)

    def test_reject_imported_keys_security_identity_or_board(self):
        for offset in (0, 24, 28, 50, 80, 112, 200, 335):
            data = bytearray(synthetic_baseline())
            data[offset] ^= 1
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                board_fixture(bytes(data))

    def test_reject_mutation_of_every_fixture_byte(self):
        original = board_fixture(synthetic_baseline())
        for offset in range(len(original)):
            data = bytearray(original)
            data[offset] ^= 1
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                validate_board_fixture(bytes(data))

    def test_sdk_field_layout(self):
        validate_user_data_layout("USER_DATA, EFUSE_BLK3, 0, 256, [BLOCK_USR_DATA] User data\n")

    def test_reject_moved_missing_or_duplicate_sdk_field(self):
        row = "USER_DATA, EFUSE_BLK3, 0, 256, User data\n"
        for table in ("", row + row, row.replace("BLK3", "BLK4"),
                      row.replace(", 0,", ", 16,"), row.replace("256", "128")):
            with self.subTest(table=table), self.assertRaises(ValueError):
                validate_user_data_layout(table)


if __name__ == "__main__":
    unittest.main()
