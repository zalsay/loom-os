import sys
import unittest
from pathlib import Path

from .module_search import module_path, search


ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "firmware/loom-idea/tools"))
import pack_runtime


class ModuleSearchContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.assets = set(pack_runtime.collect()["files"])

    def test_every_runtime_asset_maps_to_a_module(self):
        for relative in self.assets:
            self.assertTrue(relative.endswith(".lua"), relative)
            module = relative[:-4].replace("/", ".")
            self.assertEqual(search(module, self.assets), "/system/" + relative)

    def test_rejects_traversal_and_noncanonical_names(self):
        for name in ("", ".", "../main", "core/../apps", "Core.apps", "core-apps",
                     "core..apps", "core.apps.", "core.apps.lua", "core.apps\\x"):
            self.assertIsNone(module_path(name), name)

    def test_rejects_overlong_module_names(self):
        self.assertIsNone(module_path("a" * 190))

    def test_missing_asset_is_not_a_data_fallback(self):
        self.assertIsNone(search("missing.module", self.assets))


if __name__ == "__main__":
    unittest.main()
