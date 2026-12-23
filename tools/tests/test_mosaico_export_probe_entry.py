"""Offline contract tests for the nonce-scoped export-probe app generator."""

from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


REPO = Path(__file__).resolve().parents[2]
MODULE_PATH = REPO / "tools" / "mosaico_export_probe_entry.py"
SPEC = importlib.util.spec_from_file_location("mosaico_export_probe_entry", MODULE_PATH)
assert SPEC and SPEC.loader
generator = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(generator)


class MosaicoExportProbeEntryTests(unittest.TestCase):
    def test_render_is_nonce_scoped_and_uses_the_historical_launcher_contract(self) -> None:
        nonce = "4323d2f2cd46"
        artifacts = generator.render(nonce)
        self.assertEqual(set(artifacts), {"launcher.json", "scripts/diagnose.lua"})
        self.assertTrue(all(type(value) is bytes for value in artifacts.values()))

        launcher = json.loads(artifacts["launcher.json"])
        self.assertEqual(
            launcher,
            {
                "schema_version": 1,
                "id": "loom_diag_" + nonce,
                "entry": "scripts/diagnose.lua",
                "display_name": "Loom Diag " + nonce[:6],
                "args": {},
                "order": 90,
                "visible": True,
            },
        )
        entry = artifacts["scripts/diagnose.lua"].decode("utf-8")
        self.assertIn('local NONCE = "' + nonce + '"', entry)
        self.assertIn('"/nand/inbox/d_" .. NONCE .. "-binding.json"', entry)
        self.assertIn('"/nand/inbox/d_" .. NONCE .. "-result.json"', entry)
        self.assertIn("write_attempted_after_stat_enoent", entry)
        self.assertIn("stdout_only", entry)
        self.assertNotIn("<PRIVATE_SOURCE_PATH", entry)
        self.assertNotIn("PRIVATE_CANARY", entry)

    def test_nonce_must_be_exactly_twelve_lowercase_hex_characters(self) -> None:
        for nonce in (None, 4323, "", "4323d2f2cd4", "4323d2f2cd460", "4323D2F2CD46", "g323d2f2cd46"):
            with self.subTest(nonce=nonce):
                with self.assertRaisesRegex(ValueError, "nonce_must_be_12_lowercase_hex"):
                    generator.render(nonce)

    def test_probe_is_hash_pinned_and_embedded_without_private_binding_data(self) -> None:
        probe = generator.PROBE_PATH.read_bytes()
        self.assertEqual(hashlib.sha256(probe).hexdigest(), generator.PROBE_SHA256)
        entry = generator.render("4323d2f2cd46")["scripts/diagnose.lua"].decode("utf-8")
        self.assertEqual(entry.count(probe.decode("utf-8")), 1)
        self.assertIn('local SOURCE_EXPORT = "/nand/inbox/b_2679edd93d70-source-export.bin"', entry)
        self.assertIn('local SOURCE_REPORT = "/nand/inbox/b_2679edd93d70-source-export.report"', entry)
        self.assertIn("storage.read_file, BINDING_PATH", entry)
        self.assertIn('type(storage.write_file) == "function"', entry)
        self.assertEqual(entry.count("pcall(storage.write_file, RESULT_PATH, encoded)"), 1)
        self.assertNotIn("storage.write_file, SOURCE_EXPORT", entry)
        self.assertNotIn("storage.write_file, SOURCE_REPORT", entry)
        self.assertNotIn("loadfile", entry)
        self.assertNotIn("load(", entry)
        self.assertNotIn("bootstrap", entry.lower())
        self.assertNotIn("validator", entry.lower())
        self.assertNotIn("started.json", entry)
        self.assertNotIn("socket", entry.lower())
        self.assertNotIn("curl", entry.lower())
        self.assertNotIn("http", entry.lower())

    def test_source_integrity_failure_stops_generation(self) -> None:
        original = generator.PROBE_SHA256
        generator.PROBE_SHA256 = "0" * 64
        try:
            with self.assertRaisesRegex(ValueError, "frozen_probe_mismatch"):
                generator.render("4323d2f2cd46")
        finally:
            generator.PROBE_SHA256 = original

    def test_local_artifact_writer_is_exclusive_and_preserves_existing_files(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "app"
            root.mkdir()
            written = generator.write_artifacts(root, "4323d2f2cd46")
            self.assertEqual([item.relative_to(root).as_posix() for item in written], [
                "launcher.json", "scripts/diagnose.lua",
            ])
            before = {item: item.read_bytes() for item in written}
            with self.assertRaisesRegex(FileExistsError, "artifact_already_exists"):
                generator.write_artifacts(root, "4323d2f2cd46")
            self.assertEqual({item: item.read_bytes() for item in written}, before)


if __name__ == "__main__":
    unittest.main()
