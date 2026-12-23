import unittest
from pathlib import Path
import sys

from .require_graph import BOOT_MODULES, NATIVE_MODULES, missing, references


ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "firmware/loom-idea/tools"))
import pack_runtime


class RequireGraphTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        binding = pack_runtime.collect()
        cls.files = set(binding["files"])
        cls.sources = {name: (ROOT / name).read_bytes() for name in cls.files}

    def test_all_static_requires_resolve(self):
        self.assertEqual(missing(self.files, self.sources), {})

    def test_main_requires_known_native_edges(self):
        deps = references(self.sources["main.lua"])
        self.assertTrue({"core.apps", "core.ui_runtime", "core.app_runtime"} <= deps)
        direct = set().union(*(references(self.sources[name.replace(".", "/") + ".lua"])
                               for name in deps if name not in NATIVE_MODULES))
        self.assertTrue(BOOT_MODULES <= direct)
        self.assertEqual(missing([], {"x": b'pcall(require, "unknown.optional")'}),
                         {"x": ["unknown.optional"]})

    def test_path_to_module_mapping_is_bijective_for_assets(self):
        modules = {name[:-4].replace("/", ".") for name in self.files if name.endswith(".lua")}
        self.assertEqual(len(modules), len(self.files))
        self.assertIn("main", modules)
        self.assertIn("core.apps", modules)
        self.assertIn("system.net.request", modules)

    def test_require_parser_ignores_dynamic_names(self):
        self.assertEqual(references(b"require(name); require('core.apps')"), {"core.apps"})


if __name__ == "__main__":
    unittest.main()
