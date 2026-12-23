from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[2]
MODULE_PATH = REPO / "tools" / "mosaico_owned_probe_entry_v2.py"
SPEC = importlib.util.spec_from_file_location("mosaico_owned_probe_entry_v2", MODULE_PATH)
assert SPEC and SPEC.loader
generator = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(generator)
NONCE = "a701c402a092"


class Schema2EntryTests(unittest.TestCase):
    def test_render_pin_and_schema2_isolation(self):
        probe = generator.PROBE_PATH.read_bytes()
        self.assertEqual(hashlib.sha256(probe).hexdigest(), generator.PROBE_SHA256)
        artifacts = generator.render(NONCE)
        self.assertEqual(set(artifacts), {"launcher.json", "scripts/diagnose.lua", "slot.pending.json"})
        self.assertIn(b'"schema":2', artifacts["slot.pending.json"])
        self.assertIn(b"schema=2", artifacts["scripts/diagnose.lua"])
        self.assertIn(b"select(\"#\", ...)", artifacts["scripts/diagnose.lua"])
        self.assertIn(b"Sequential guard only; storage has no atomic compare-and-swap", artifacts["scripts/diagnose.lua"])
        self.assertNotIn(b"4323d2f2cd46", artifacts["scripts/diagnose.lua"])
        self.assertNotIn(b"schema=1", artifacts["scripts/diagnose.lua"])

    def test_write_is_private_exclusive_and_never_overwrites(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "app"; root.mkdir()
            files = generator.write_artifacts(root, NONCE)
            self.assertEqual([p.relative_to(root).as_posix() for p in files], ["launcher.json", "scripts/diagnose.lua"])
            before = [p.read_bytes() for p in files]
            self.assertTrue(all((p.stat().st_mode & 0o777) == 0o600 for p in files))
            with self.assertRaisesRegex(FileExistsError, "artifact_already_exists"):
                generator.write_artifacts(root, NONCE)
            self.assertEqual([p.read_bytes() for p in files], before)

    def test_real_lua_lifecycle_and_classifier_integration_no_skip(self):
        lua = os.environ.get("LOOM_TEST_LUA")
        self.assertTrue(lua and Path(lua).is_file(), "LOOM_TEST_LUA must name the approved local Lua executable")
        import sys
        sys.path.insert(0, str(REPO / "tools"))
        import mosaico_owned_probe_contract_v2 as contract
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            entry = generator.render(NONCE)["scripts/diagnose.lua"]
            entry_path = root / "entry.lua"; entry_path.write_bytes(entry)
            harness = REPO / "tests" / "mosaico_owned_probe_entry_v2_test.lua"
            completed = subprocess.run([lua, str(harness), str(entry_path), "three"], check=True, capture_output=True, text=True)
            result_lines = [line[len("RESULT="):] for line in completed.stdout.splitlines() if line.startswith("RESULT=")]
            self.assertEqual(len(result_lines), 1, completed.stdout)
            classified = contract.classify_result(result_lines[0].encode("ascii"), NONCE)
            self.assertEqual(classified["classification"], "completed")
            report = classified["report"]
            self.assertEqual(report["schema"], 2)
            self.assertEqual(report["missing_probe"]["return_arity"], "3")
            self.assertEqual(report["missing_probe"]["detail_code"], "ENOENT")
            self.assertNotIn("PRIVATE_CANARY", repr(classified))
            sys.path.insert(0, str(REPO / "tools"))
            import mosaico_owned_probe_deploy as v1
            self.assertEqual(v1.classify_result(result_lines[0].encode("ascii"), NONCE)["classification"], "unknown")
            stat_expectations = {
                "zero": ("0", "not_returned", "not_returned", "not_returned", "not_returned", "other", "unknown", False, False, False),
                "one": ("1", "nil", "not_returned", "not_returned", "not_returned", "other", "unknown", False, False, False),
                "two": ("2", "nil", "string", "not_returned", "not_returned", "other", "unknown", False, False, False),
                "three": ("3", "nil", "string", "table", "code_known", "ENOENT", "missing", False, True, False),
                "explicit_nil": ("3", "nil", "string", "nil", "nil", "other", "unknown", False, False, False),
                "non_table": ("3", "nil", "string", "boolean", "non_table", "other", "unknown", False, False, False),
                "unknown": ("3", "nil", "string", "table", "code_other_string", "other", "unknown", False, False, False),
                "eacces": ("3", "nil", "string", "table", "code_known", "EACCES", "denied", False, False, False),
                "eio": ("3", "nil", "string", "table", "code_known", "EIO", "stat_error", False, False, False),
                "enotdir": ("3", "nil", "string", "table", "code_known", "ENOTDIR", "stat_error", False, False, False),
                "code_nil": ("3", "nil", "string", "table", "code_nil", "other", "unknown", False, False, False),
                "code_false": ("3", "nil", "string", "table", "code_non_string", "other", "unknown", False, False, False),
                "code_unreadable": ("3", "nil", "string", "table", "unreadable_code", "other", "unknown", False, False, False),
                "extra": ("4_plus", "nil", "string", "table", "code_known", "ENOENT", "missing", False, True, True),
                "raise": ("unknown", "unknown", "unknown", "unknown", "unknown", "other", "exception", False, False, False),
                "contradiction": ("3", "nil", "string", "table", "code_known", "ENOENT", "inconsistent", True, True, False),
            }
            for mode, expected in stat_expectations.items():
                with self.subTest(stat_mode=mode):
                    completed = subprocess.run([lua, str(harness), str(entry_path), mode], check=True, capture_output=True, text=True)
                    mode_lines = [line[len("RESULT="):] for line in completed.stdout.splitlines() if line.startswith("RESULT=")]
                    self.assertEqual(len(mode_lines), 1, completed.stdout)
                    self.assertNotIn("PRIVATE_CANARY", completed.stdout)
                    result = contract.classify_result(mode_lines[0].encode("ascii"), NONCE)
                    self.assertEqual(result["classification"], "completed")
                    self.assertNotIn("PRIVATE_CANARY", repr(result))
                    missing = result["report"]["missing_probe"]
                    actual = (missing["return_arity"], missing["first_return_type"], missing["second_return_type"],
                              missing["third_return_type"], missing["third_detail_shape"], missing["detail_code"],
                              missing["state"], missing["exists"], missing["exists_known"], missing["return_arity_capped"])
                    self.assertEqual(actual, expected)
                    self.assertEqual(missing["return_arity_known"], mode != "raise")
            for mode in ("pending_missing", "pending_foreign", "started_write_false", "started_write_throw",
                         "started_mismatch", "owner_changed", "final_write_false", "final_read_mismatch",
                         "binding_v1", "encode_throw"):
                with self.subTest(mode=mode):
                    failure = subprocess.run([lua, str(harness), str(entry_path), mode], check=True, capture_output=True, text=True)
                    self.assertNotIn("RESULT=", failure.stdout)


if __name__ == "__main__":
    unittest.main()
