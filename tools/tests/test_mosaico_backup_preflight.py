from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import mosaico_backup_preflight as probe

N = "0123456789ab"


class PreflightTests(unittest.TestCase):
    def test_render_no_private_pointer_no_exporter_and_distinct_role(self):
        artifacts = probe.render(N)
        self.assertEqual(set(artifacts), {"scripts/preflight.lua", "report.pending", "launcher.json"})
        entry = artifacts["scripts/preflight.lua"]
        self.assertLess(len(entry), 64 * 1024)
        self.assertNotIn(b"/nand/private", entry)
        self.assertNotIn(b"exporter.export", entry)
        self.assertNotIn(b"loadfile(", entry)
        self.assertEqual(artifacts["report.pending"], probe.marker(N, "PENDING"))
        launcher = json.loads(artifacts["launcher.json"])
        self.assertEqual(launcher["id"], "loom_backup_preflight_" + N)
        self.assertEqual(launcher["entry"], "scripts/preflight.lua")

    def test_module_pin_refuses_changed_source(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(probe, "ROOT", Path(directory)):
            path = Path(directory) / "tools/mosaico_backup_preflight.lua"
            path.parent.mkdir()
            path.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "^module_pin_mismatch$"):
                probe.render(N)

    def test_nonce_and_marker_state_validation(self):
        for nonce in (None, True, 123, "A" * 12, "a" * 11, "a" * 13, N + "\n", "../" + N):
            with self.subTest(nonce=nonce), self.assertRaisesRegex(ValueError, "^nonce_invalid$"):
                probe.render(nonce)
        with self.assertRaisesRegex(ValueError, "^state_invalid$"):
            probe.marker(N, "ERROR")

    def test_pending_started_never_authorize_retry(self):
        for state in ("PENDING", "STARTED"):
            result = probe.classify(probe.marker(N, state), N)
            self.assertEqual(result["state"], state.lower())
            self.assertFalse(result["backup_verified"])
            self.assertTrue(result["do_not_click_again"])

    def completed(self, stage, code):
        outcome = "ready" if stage == "ready" else "rejected"
        return probe.marker(N, "COMPLETED") + f"outcome={outcome}\nstage={stage}\ncode={code}\n".encode()

    def test_all_allowlisted_stage_codes_not_backup(self):
        for stage, codes in probe.STAGES.items():
            for code in codes:
                with self.subTest(stage=stage, code=code):
                    result = probe.classify(self.completed(stage, code), N)
                    self.assertFalse(result["backup_verified"])
                    self.assertTrue(result["do_not_click_again"])
                    self.assertEqual(result["code"], code)
                    self.assertEqual(result["outcome"], "ready" if stage == "ready" else "rejected")

    def test_noncanonical_reports_fail_without_leaking_body(self):
        body = self.completed("binding", "binding_read_failed")
        bad = [None, "PRIVATE_ERROR", b"x" * 513, body + b"extra=PRIVATE_ERROR\n", body[:-1],
               body.replace(b"role=preflight", b"role=report"), body.replace(N.encode(), b"f" * 12),
               body.replace(b"outcome=rejected", b"outcome=ready"), body.replace(b"stage=binding", b"stage=source"),
               body.replace(b"binding_read_failed", b"PRIVATE_ERROR"), body + b"state=COMPLETED\n",
               body.replace(b"\n", b"\r\n"), body.replace(b"schema=1\nversion=1", b"version=1\nschema=1")]
        for value in bad:
            with self.subTest(sha=hashlib.sha256(repr(type(value)).encode()).hexdigest()), \
                 self.assertRaisesRegex(ValueError, "^report_invalid$"):
                probe.classify(value, N)

    def test_actual_lua_module_and_rendered_entry(self):
        with tempfile.TemporaryDirectory() as directory:
            entry = Path(directory) / "preflight.lua"
            entry.write_bytes(probe.render(N)["scripts/preflight.lua"])
            run = subprocess.run([os.environ["LOOM_TEST_LUA"], "tests/mosaico_backup_preflight_test.lua",
                                  "tools/mosaico_backup_preflight.lua", str(entry), N],
                                 cwd=ROOT, capture_output=True, timeout=20)
            self.assertEqual(run.returncode, 0, (run.stdout + run.stderr).decode())
            self.assertIn(b"BACKUP_PREFLIGHT_PASS", run.stdout)
            print(run.stdout.decode(), end="")
