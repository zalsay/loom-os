import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import mosaico_loom_ui_sim as sim


class MinimalUiBundleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()

    def fixture(self):
        for relative in [*sim.MODULES.values(), sim.ENTRY]:
            p = self.root / relative
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"return {}\n")

    def test_exact_allowlist_and_original_hashes(self):
        data, manifest = sim.build()
        self.assertEqual(set(manifest["inputs"]), {*sim.MODULES.values(), sim.ENTRY})
        for relative, item in manifest["inputs"].items():
            self.assertEqual(item["sha256"], hashlib.sha256((sim.ROOT / relative).read_bytes()).hexdigest())
        self.assertEqual(manifest["bundle"]["sha256"], hashlib.sha256(data).hexdigest())
        self.assertFalse(manifest["production_entry_included"])
        self.assertFalse(manifest["production_touch_policy_changed"])
        self.assertFalse(manifest["hardware_touch_emulated"])
        self.assertNotIn(b'package.preload["loom_touch"]', data)
        self.assertNotIn(b'require("core.http_control")', data)

    def test_deterministic(self):
        self.assertEqual(sim.build(), sim.build())

    def test_bom_removed_only_for_embedding(self):
        self.fixture()
        p = self.root / "core/navigation.lua"
        p.write_bytes(b"\xef\xbb\xbfreturn {}\r\n")
        data, manifest = sim.build(self.root)
        self.assertNotIn(b"\xef\xbb\xbf", data)
        self.assertTrue(manifest["inputs"]["core/navigation.lua"]["leading_utf8_bom_removed"])
        self.assertTrue(p.read_bytes().startswith(b"\xef\xbb\xbf"))

    def test_missing_input_rejected(self):
        with self.assertRaises(ValueError):
            sim.build(self.root)

    def test_empty_input_rejected(self):
        self.fixture()
        (self.root / sim.ENTRY).write_bytes(b"")
        with self.assertRaises(ValueError):
            sim.build(self.root)

    def test_oversize_rejected(self):
        self.fixture()
        (self.root / sim.ENTRY).write_bytes(b"x" * (sim.LIMIT + 1))
        with self.assertRaises(ValueError):
            sim.build(self.root)

    def test_nul_rejected(self):
        self.fixture()
        (self.root / sim.ENTRY).write_bytes(b"return {}\0")
        with self.assertRaises(ValueError):
            sim.build(self.root)

    def test_invalid_utf8_rejected(self):
        self.fixture()
        (self.root / sim.ENTRY).write_bytes(b"\xff")
        with self.assertRaises(UnicodeError):
            sim.build(self.root)

    def test_symlink_source_rejected(self):
        self.fixture()
        (self.root / sim.ENTRY).unlink()
        (self.root / sim.ENTRY).symlink_to(self.root / "core/errors.lua")
        with self.assertRaises(ValueError):
            sim.build(self.root)

    def test_symlink_parent_rejected(self):
        link = self.root / "alias"
        link.symlink_to(sim.ROOT, target_is_directory=True)
        with self.assertRaises(ValueError):
            sim.build(link)

    def test_exclusive_output_no_overwrite(self):
        dest = self.root / "output"
        manifest = sim.prepare(dest)
        old = (dest / "loom_ui_sim.lua").read_bytes()
        self.assertEqual(manifest, json.loads((dest / "manifest.json").read_text()))
        with self.assertRaises(FileExistsError):
            sim.prepare(dest)
        self.assertEqual(old, (dest / "loom_ui_sim.lua").read_bytes())

    def test_symlink_output_rejected(self):
        dest = self.root / "output"
        dest.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(ValueError):
            sim.prepare(dest / "nested")

    def test_preparation_does_not_execute_or_serve(self):
        with patch("subprocess.run", side_effect=AssertionError("must not execute")), \
                patch("socket.socket", side_effect=AssertionError("must not listen")):
            sim.prepare(self.root / "prepared")


if __name__ == "__main__":
    unittest.main()
