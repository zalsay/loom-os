"""Check the static preview bundle independently of an S31 build or a device."""
import unittest
import resources


class PreviewResources(unittest.TestCase):
    def setUp(self):
        self.files = resources.read_static()
        self.packed = resources.encode(self.files)

    def test_roundtrip_in_image(self):
        self.assertEqual(resources.decode_image(b"header" + self.packed + b"footer"), self.files)
        self.assertLessEqual(len(self.packed), resources.LIMIT)

    def test_refuses_duplicate_pack_or_trailing_truncation(self):
        with self.assertRaises(ValueError):
            resources.decode_image(self.packed * 2)
        with self.assertRaises(ValueError):
            resources.decode_image(self.packed[:-20])

    def test_refuses_changed_file(self):
        with self.assertRaises(ValueError):
            resources.decode_image(self.packed[:-1] + b"?")
        changed = dict(self.files)
        changed["config.js"] += b"?\n"
        with self.assertRaises(ValueError):
            resources.encode(changed)


if __name__ == "__main__":
    unittest.main()
