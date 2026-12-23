import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import mosaico_loom_ui_sim as base
import mosaico_loom_cjk_sim as cjk


class CjkBundleTests(unittest.TestCase):
    def test_fixed_public_font_and_original_sources(self):
        old,before=base.build()
        data,after=cjk.build()
        self.assertEqual(before['inputs'],after['inputs'])
        self.assertEqual(before['modules'],after['modules'])
        self.assertFalse(after['production_touch_policy_changed'])
        self.assertFalse(after['cleanup_policy_changed'])
        self.assertFalse(after['production_storage_access'])
        self.assertIn(b'io.open("/fonts/fusion-pixel-12px.ttf", "rb")',data)
        self.assertEqual(after['bundle']['sha256'],hashlib.sha256(data).hexdigest())
        self.assertLess(data.index(b'local ok, err = pcall(function()'),data.index(cjk.FONT_SETUP.encode()))
        self.assertGreater(data.index(cjk.FONT_CLEANUP.encode()),data.index(b'ui_runtime.shutdown()'))
        self.assertEqual(data.count(b'ui_runtime.shutdown()'),old.count(b'ui_runtime.shutdown()'))

    def test_exclusive_prepare(self):
        with tempfile.TemporaryDirectory() as temp:
            dest=Path(temp).resolve()/'new'
            manifest=cjk.prepare(dest)
            self.assertEqual(set(p.name for p in dest.iterdir()),{'loom_cjk_sim.lua','manifest.json'})
            self.assertEqual(json.loads((dest/'manifest.json').read_text()),manifest)
            with self.assertRaises(FileExistsError): cjk.prepare(dest)

    def test_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp).resolve(); link=root/'link'; link.symlink_to(root)
            with self.assertRaises(ValueError): cjk.prepare(link/'new')


if __name__=='__main__': unittest.main()
