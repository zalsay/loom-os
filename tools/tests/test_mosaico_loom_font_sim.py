import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import mosaico_loom_ui_sim as base
import mosaico_loom_font_sim as font


class FontBundleTests(unittest.TestCase):
    def test_only_protected_font_insertion(self):
        original, _ = base.build()
        data, manifest = font.build()
        self.assertEqual(data.replace(font.FONT_SETUP.encode(), b""), original)
        self.assertEqual(data.count(font.FONT_SETUP.encode()), 1)
        self.assertLess(data.index(b"local ok, err = pcall(function()"), data.index(font.FONT_SETUP.encode()))
        self.assertEqual(manifest["bundle"]["sha256"], hashlib.sha256(data).hexdigest())

    def test_original_source_hashes_and_policy(self):
        _, before = base.build()
        _, after = font.build()
        self.assertEqual(before["inputs"], after["inputs"])
        self.assertEqual(after["modules"], base.MODULES)
        self.assertFalse(after["production_touch_policy_changed"])
        self.assertFalse(after["cleanup_policy_changed"])
        self.assertFalse(after["runtime_executed"])

    def test_exclusive_preparation(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp).resolve() / "new"
            manifest = font.prepare(target)
            self.assertEqual(set(p.name for p in target.iterdir()), {"loom_font_sim.lua", "manifest.json"})
            self.assertEqual(json.loads((target/"manifest.json").read_text()), manifest)
            with self.assertRaises(FileExistsError): font.prepare(target)

    def test_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            link = Path(temp).resolve()/"link"
            link.symlink_to(temp)
            with self.assertRaises(ValueError): font.prepare(link/"new")


if __name__ == "__main__": unittest.main()
