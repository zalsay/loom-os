"""Offline contract tests for the nonce-owned Mosaico probe renderer."""

from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


REPO = Path(__file__).resolve().parents[2]
MODULE_PATH = REPO / "tools" / "mosaico_owned_probe_entry.py"
SPEC = importlib.util.spec_from_file_location("mosaico_owned_probe_entry", MODULE_PATH)
assert SPEC and SPEC.loader
generator = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(generator)


class MosaicoOwnedProbeEntryTests(unittest.TestCase):
    def test_render_returns_the_fixed_three_artifact_contract(self) -> None:
        nonce = "a701c402a092"
        artifacts = generator.render(nonce)
        self.assertEqual(
            set(artifacts),
            {"launcher.json", "scripts/diagnose.lua", "slot.pending.json"},
        )
        self.assertTrue(all(type(value) is bytes for value in artifacts.values()))

        pending = (json.dumps(
            {"schema": 1, "nonce": nonce, "state": "PENDING"},
            ensure_ascii=True,
            sort_keys=True,
            separators=(",", ":"),
        ) + "\n").encode("ascii")
        started = (json.dumps(
            {"schema": 1, "nonce": nonce, "state": "STARTED"},
            ensure_ascii=True,
            sort_keys=True,
            separators=(",", ":"),
        ) + "\n").encode("ascii")
        self.assertEqual(artifacts["slot.pending.json"], pending)
        self.assertEqual(generator.pending_bytes(nonce), pending)
        self.assertEqual(generator.started_bytes(nonce), started)
        self.assertEqual(generator.app_path(nonce), "/nand/apps/loom_slot_" + nonce)
        self.assertEqual(generator.binding_path(nonce), "/nand/inbox/s_" + nonce + "-binding.json")
        self.assertEqual(generator.result_path(nonce), "/nand/inbox/s_" + nonce + "-result.json")

        launcher = json.loads(artifacts["launcher.json"])
        self.assertEqual(launcher, {
            "schema_version": 1,
            "id": "loom_slot_" + nonce,
            "entry": "scripts/diagnose.lua",
            "display_name": "Loom Slot " + nonce[:6],
            "args": {},
            "order": 90,
            "visible": True,
        })
        entry = artifacts["scripts/diagnose.lua"].decode("utf-8")
        self.assertIn('local NONCE = "' + nonce + '"', entry)
        self.assertIn('"/nand/inbox/s_" .. NONCE .. "-binding.json"', entry)
        self.assertIn('"/nand/inbox/s_" .. NONCE .. "-result.json"', entry)
        self.assertIn("local PENDING_BYTES =", entry)
        self.assertIn("local STARTED_BYTES =", entry)
        self.assertNotIn("4323d2f2cd46", entry)
        self.assertNotIn("/nand/apps/loom_diag_", entry)
        self.assertNotIn("/nand/inbox/d_", entry)

    def test_nonce_must_be_twelve_lowercase_hex_characters(self) -> None:
        for nonce in (None, 123, "", "a701c402a09", "a701c402a0920", "A701C402A092", "g701c402a092"):
            with self.subTest(nonce=nonce), self.assertRaisesRegex(ValueError, "nonce_must_be_12_lowercase_hex"):
                generator.render(nonce)

    def test_probe_hash_and_entry_state_output_boundaries(self) -> None:
        probe = generator.PROBE_PATH.read_bytes()
        self.assertEqual(hashlib.sha256(probe).hexdigest(), generator.PROBE_SHA256)
        entry = generator.render("a701c402a092")["scripts/diagnose.lua"].decode("utf-8")
        self.assertEqual(entry.count(probe.decode("utf-8")), 1)
        self.assertIn("pcall(read_file, RESULT_PATH)", entry)
        self.assertIn("pcall(write_file, RESULT_PATH, STARTED_BYTES)", entry)
        self.assertIn("started_write_result ~= true", entry)
        self.assertIn("not started_readback_ok", entry)
        self.assertIn("if not read_result_exact(STARTED_BYTES) then", entry)
        self.assertIn("final_readback == final_bytes", entry)
        self.assertEqual(generator._MAX_RESULT_BYTES, 8192)
        self.assertIn("MAX_RESULT_BYTES = 8192", entry)
        self.assertIn("if #final_bytes > MAX_RESULT_BYTES then", entry)
        self.assertIn("not an atomic compare-and-swap", entry)
        self.assertNotIn("storage.read_file, SOURCE_EXPORT", entry)
        self.assertNotIn("storage.write_file", entry)
        self.assertNotIn("loadfile", entry)
        self.assertNotIn("bootstrap", entry.lower())
        self.assertNotIn("validator", entry.lower())
        self.assertNotIn("runtime", entry.lower())
        self.assertNotIn("socket", entry.lower())
        self.assertNotIn("curl", entry.lower())
        self.assertNotIn("http://", entry.lower())
        self.assertNotIn("PRIVATE_CANARY", entry)

    def test_source_integrity_failure_stops_rendering(self) -> None:
        original = generator.PROBE_SHA256
        generator.PROBE_SHA256 = "0" * 64
        try:
            with self.assertRaisesRegex(ValueError, "frozen_probe_mismatch"):
                generator.render("a701c402a092")
        finally:
            generator.PROBE_SHA256 = original

    def test_local_writer_is_exclusive_and_keeps_pending_slot_outside_app(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "app"
            root.mkdir()
            written = generator.write_artifacts(root, "a701c402a092")
            self.assertEqual(
                [item.relative_to(root).as_posix() for item in written],
                ["launcher.json", "scripts/diagnose.lua"],
            )
            before = {item: item.read_bytes() for item in written}
            self.assertFalse((root / "slot.pending.json").exists())
            with self.assertRaisesRegex(FileExistsError, "artifact_already_exists"):
                generator.write_artifacts(root, "a701c402a092")
            self.assertEqual({item: item.read_bytes() for item in written}, before)


if __name__ == "__main__":
    unittest.main()
