"""Offline contract checks for the fixed Mosaico Check loader generator."""

from __future__ import annotations

import ast
import importlib.util
from pathlib import Path
import tempfile
import unittest


REPO = Path(__file__).resolve().parents[2]
MODULE_PATH = REPO / "tools" / "mosaico_check_loader.py"
SPEC = importlib.util.spec_from_file_location("mosaico_check_loader", MODULE_PATH)
assert SPEC and SPEC.loader
loader = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(loader)


class MosaicoCheckLoaderGeneratorTests(unittest.TestCase):
    def test_frozen_inputs_and_output_namespace_are_fixed(self) -> None:
        loader.verify_frozen_inputs()
        self.assertEqual(loader.CHECK_SIZE, 12474)
        self.assertEqual(
            loader.CHECK_SHA256,
            "b504747af0f3336d4532cff264ac957f85639ffe659e33a908f2027cf353c96d",
        )
        self.assertEqual(loader.VALIDATOR_SIZE, 7522)
        self.assertEqual(
            loader.VALIDATOR_SHA256,
            "f90840e9aa4595b0df8f166ebe174c3c3e447b9d4a6681dfe6cbf68e3ff4d1a0",
        )
        self.assertEqual(loader.CHECK_SOURCE.name, "check.lua")
        self.assertEqual(loader.VALIDATOR_SOURCE.name, "runtime-validator.lua")
        self.assertEqual(loader.OUTPUT_DIR.name, "代码证据")
        self.assertTrue(str(loader.CHECK_SOURCE).endswith(
            "/2026-10-19-ep04-runtime-check-upload-43/代码证据/"
            "loom_check_2b46639ae17e/scripts/check.lua"
        ))
        self.assertTrue(str(loader.VALIDATOR_SOURCE).endswith(
            "/2026-10-20-ep04-runtime-stage-59/代码证据/runtime-validator.lua"
        ))
        self.assertTrue(str(loader.OUTPUT_DIR).endswith(
            "/2026-10-20-ep04-deploy-checks-65/代码证据"
        ))

    def test_rendered_artifacts_have_only_the_public_binding_placeholder(self) -> None:
        artifacts = loader.render_artifacts()
        self.assertEqual(
            set(artifacts),
            {"check-loader.lua", "check-binding.template.json"},
        )
        binding = artifacts["check-binding.template.json"]
        self.assertEqual(
            binding,
            '{\n  "schema": 1,\n  "source": "<PRIVATE_SOURCE_PATH_FROM_SECRETS>"\n}\n',
        )
        self.assertNotIn(str(loader.REPO), binding)
        self.assertNotIn(str(loader.CHECK_SOURCE), binding)
        self.assertNotIn(str(loader.VALIDATOR_SOURCE), binding)

        lua = artifacts["check-loader.lua"]
        for required in (
            'local SESSION = "/nand/inbox/r_2679edd93d70"',
            'local BATCH_PREFIX = "/nand/inbox/b_2679edd93d70-"',
            'local NAND_PREFIX = "/nand/"',
            'local EXPORT_PATH = BATCH_PREFIX .. "source-export.bin"',
            'local EXPORT_REPORT = BATCH_PREFIX .. "source-export.report"',
            'local RUN_REPORT = BATCH_PREFIX .. "loader-report.json"',
            'local VALIDATOR_PATH = SESSION .. "/v.lua"',
            'local STARTED_PATH = SESSION .. "/started.json"',
            'local RESULT_PATH = SESSION .. "/result.json"',
            'local EXPECTED_MARKER = "LOOM 2679edd93d70 COMPILE_REQUIRE_ONLY"',
            'emit("CHECK_STOP_ALREADY_USED")',
            'emit("CHECK_STOP_EXPORT_FAILED")',
            'emit("CHECK_STOP_VALIDATOR_FAILED")',
            'runtime_install_requested = false',
            'runtime_boot_requested = false',
            'restart_requested = false',
        ):
            with self.subTest(required=required):
                self.assertIn(required, lua)

    def test_loader_rejects_unsafe_source_paths_and_never_echoes_binding(self) -> None:
        lua = loader.render_artifacts()[loader.LOADER_NAME]
        self.assertIn('local NAND_PREFIX = "/nand/"', lua)
        self.assertIn("path:sub(1, #NAND_PREFIX) ~= NAND_PREFIX", lua)
        self.assertIn('path:find("//", 1, true)', lua)
        self.assertIn("part == \"..\"", lua)
        self.assertIn("byte == 0x5c or byte == 0x3a", lua)
        self.assertNotIn("/nand/apps/", lua)
        self.assertNotIn("print(binding", lua)
        self.assertNotIn("emit(binding", lua)
        self.assertNotIn('emit("CHECK_STOP_BINDING_REJECTED", binding', lua)
        self.assertIn('emit("CHECK_STOP_BINDING_REJECTED")', lua)

    def test_no_network_or_process_execution_dependencies_are_imported(self) -> None:
        source = MODULE_PATH.read_text(encoding="utf-8")
        parsed = ast.parse(source)
        imports = {
            alias.name.split(".", 1)[0]
            for node in ast.walk(parsed)
            if isinstance(node, (ast.Import, ast.ImportFrom))
            for alias in node.names
        }
        self.assertTrue(imports.isdisjoint({"http", "requests", "urllib", "socket", "subprocess"}))
        self.assertNotIn("urlopen", source)
        self.assertNotIn("Popen(", source)
        lua = loader.render_artifacts()[loader.LOADER_NAME]
        self.assertNotIn("socket", lua.lower())
        self.assertNotIn("http", lua.lower())
        self.assertNotIn("curl", lua.lower())
        self.assertEqual(
            {line.split('"', 2)[1] for line in lua.splitlines() if line.startswith("local ") and "require(" in line},
            {"storage", "json"},
        )
        self.assertIn('local EXPORT_PATH = BATCH_PREFIX .. "source-export.bin"', lua)
        self.assertIn('local EXPORT_REPORT = BATCH_PREFIX .. "source-export.report"', lua)
        self.assertIn('local RUN_REPORT = BATCH_PREFIX .. "loader-report.json"', lua)
        self.assertIn("exported.source_bytes > 128 * 1024", lua)
        for declaration in ("EXPORT_PATH", "EXPORT_REPORT", "RUN_REPORT"):
            self.assertIn("local " + declaration + " = BATCH_PREFIX ..", lua)

    def test_write_api_rejects_any_noncanonical_destination_without_writing(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            alternate = Path(temporary)
            with self.assertRaisesRegex(ValueError, "output_directory_not_allowed"):
                loader.write_artifacts(alternate)
            self.assertEqual(list(alternate.iterdir()), [])

        source = MODULE_PATH.read_text(encoding="utf-8")
        self.assertIn("os.O_EXCL", source)
        self.assertIn("destination.exists() or destination.is_symlink()", source)


if __name__ == "__main__":
    unittest.main()
