import hashlib
import hmac
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mosaico_emulator_efuse import board_fixture, synthetic_baseline, validate_board_fixture
from mosaico_emulator_hmac import PUBLIC_TEST_KEY, fixture, validate_fixture, validate_layout, runtime_difference


class HmacFixtureTests(unittest.TestCase):
    def setUp(self):
        self.board = board_fixture(synthetic_baseline())
        self.data = fixture(self.board)

    def test_exact_allowlist(self):
        expected = bytearray(self.board)
        expected[1], expected[3], expected[4], expected[13] = 2, 1, 2, 1
        expected[144:176] = bytes(range(1, 33))
        self.assertEqual(self.data, bytes(expected))
        self.assertEqual(struct.unpack_from('<I', self.data, 12)[0] >> 5, 8)
        self.assertTrue(validate_fixture(self.data)['public_test_key'])

    def test_board_only_validator_stays_strict(self):
        with self.assertRaises(ValueError):
            validate_board_fixture(self.data)

    def test_reject_each_input_byte_mutation(self):
        for i in range(336):
            changed = bytearray(self.board)
            changed[i] ^= 1
            with self.subTest(offset=i), self.assertRaises(ValueError):
                fixture(bytes(changed))

    def test_reject_each_output_byte_mutation(self):
        for i in range(336):
            changed = bytearray(self.data)
            changed[i] ^= 1
            with self.subTest(offset=i), self.assertRaises(ValueError):
                validate_fixture(bytes(changed))

    def test_reject_saved_348_format_as_input(self):
        for data in (self.board + bytes(12), self.data + bytes(12), self.board[:-1]):
            with self.assertRaises(ValueError):
                fixture(data)
        with self.assertRaises(ValueError):
            validate_fixture(self.data + bytes(12))

    def test_entire_file_runtime_difference(self):
        diff = runtime_difference(self.data, self.data + bytes(12))
        self.assertFalse(diff['identical'])
        self.assertEqual(diff['changed_prefix_bytes'], [])
        self.assertEqual(diff['appended_hex'], '00' * 12)
        self.assertFalse(diff['reusable_as_strict_fixture'])
        changed = bytearray(self.data)
        changed[144] ^= 1
        self.assertEqual(runtime_difference(self.data, changed)['changed_prefix_bytes'], [144])
        self.assertEqual(runtime_difference(self.data, self.data[:-1])['removed_bytes'], 1)

    def test_official_public_vector(self):
        self.assertEqual(hmac.new(PUBLIC_TEST_KEY, bytes(32), hashlib.sha256).hexdigest(),
                         'b2a49b1cce1be922bb7e431277413e3e8e6c3e8e6e17625c50ac66a9a857949b')
        self.assertFalse(validate_fixture(self.data)['guest_digest_compared'])

    def test_layout_fail_closed(self):
        fields = [('USER_DATA', 'EFUSE_BLK3', 0, 256), ('KEY_PURPOSE_1', 'EFUSE_BLK0', 101, 5),
                  ('KEY1', 'EFUSE_BLK5', 0, 256), ('RD_DIS.BLOCK_KEY1', 'EFUSE_BLK0', 33, 1),
                  ('WR_DIS.BLOCK_KEY1', 'EFUSE_BLK0', 24, 1), ('WR_DIS.KEY_PURPOSE_1', 'EFUSE_BLK0', 9, 1)]
        table = '\n'.join(','.join(map(str, row)) for row in fields)
        header = 'ESP_EFUSE_KEY_PURPOSE_HMAC_UP = 8'
        generator = 'BLK_WORD_BASE = {0: 0, 1: 6, 2: 12, 3: 20}\nBLK0 6 words, BLK1 6, BLK2 8, BLK3 8, keys, BLK10'
        validate_layout(table, header, generator)
        for changed in (table.replace('101,5', '101,4'), table.replace('EFUSE_BLK5', 'EFUSE_BLK4'),
                        table + '\nKEY1,EFUSE_BLK5,0,256'):
            with self.assertRaises(ValueError):
                validate_layout(changed, header, generator)


if __name__ == '__main__':
    unittest.main()
