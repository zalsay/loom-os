from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mosaico_owned_backup_recover as recover
from tools.tests import test_mosaico_owned_backup_receive as fixtures
from tools.tests.test_mosaico_owned_backup_receive import NONCE, CANARY, ROOT, FakeResponse


class RecoveryTests(unittest.TestCase):
    def fixture(self, root):
        f = fixtures.ReceiveTests().fixture(root)
        old = f.session
        f.session = f.ep04 / "2026-10-24-ep04-owned-backup-recover-124"
        old.rename(f.session)
        f.manifest = f.session / "代码证据/reviewed-inputs.json"
        f.approval = f.session / "PARENT.APPROVED"
        state = json.loads((f.session / "session.json").read_bytes())
        state["session_id"] = f.session.name
        (f.session / "session.json").write_text(json.dumps(state))
        for name in set(recover.PINS) | {recover.SELF}:
            path = f.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes((ROOT / name).read_bytes())
        prior = f.ep04 / recover.PRIOR_SESSION
        prior.mkdir(mode=0o700)
        (prior / "日志").mkdir(mode=0o700)
        now = datetime.now(timezone.utc)
        f.receipt = prior / "CLICKED.json"
        f.receipt.write_bytes(recover.entry.json_bytes({"session_id": recover.PRIOR_SESSION, "nonce": NONCE,
            "clicked_at": (now - timedelta(seconds=40)).isoformat()}))
        f.receipt.chmod(0o600)
        f.prior_journal = prior / "日志/owned-backup-receive.json"
        baseline = {"schema": 2, "nonce": NONCE, "operation": "owned_backup_receive", "phase": "failed",
            "kind": "click_receipt_stale", "runtime": "not_run", "requests": 5, "post_attempts": [],
            "baseline_verified": True, "execution_authorized": True, "click_confirmed": True,
            "do_not_retry": True, "backup_verified": False,
            "ready_at": (now - timedelta(seconds=50)).isoformat(), "confirmation_recorded_at": now.isoformat(),
            "click_deadline": (now + timedelta(seconds=100)).isoformat(), "attempts": []}
        for label, name in (("status", None), ("launcher", "launcher.json"), ("script", "scripts/export.lua"),
                            ("report", "report.pending"), ("output", "output.pending")):
            body = f.artifacts[name] if name else b"status"
            baseline["attempts"].append({"label": label, "state": "complete", "http": 200,
                "bytes": len(body), "sha256": recover.sha(body)})
        f.prior_journal.write_bytes(recover.entry.json_bytes(baseline))
        f.prior_journal.chmod(0o600)
        f.review = {"schema": 1, "mode": "recover_existing_only", "nonce": NONCE,
            "inputs": {name: recover.sha((ROOT / name).read_bytes()) for name in set(recover.PINS) | {recover.SELF}},
            "artifacts": {name: recover.sha(f.artifacts[name]) for name in ("launcher.json", "scripts/export.lua")},
            "prior": {"session_id": recover.PRIOR_SESSION}}
        self.repin(f)
        return f

    def repin(self, f):
        f.review["prior"].update(receipt_sha256=recover.sha(f.receipt.read_bytes()),
                                journal_sha256=recover.sha(f.prior_journal.read_bytes()))
        f.manifest.write_bytes(recover.entry.json_bytes(f.review))
        f.manifest.chmod(0o600)
        f.digest = recover.sha(f.manifest.read_bytes())
        f.approval.write_text(f.digest + "\n")
        f.approval.chmod(0o600)

    @contextmanager
    def environment(self, f):
        with fixtures.ReceiveTests().environment(f), patch.object(recover, "REPO", f.root), patch.object(recover, "EP04", f.ep04), \
                patch.object(recover.receive, "__file__", str(f.root / recover.receive.SELF)):
            yield

    def open(self, f): return recover.BackupRecovery(f.session, NONCE, f.digest, f.device.factory)
    def finish(self, f, body=CANARY): fixtures.ReceiveTests().finish(f, body)

    def test_recover_completed_existing_result_without_new_click_or_pending_baseline(self):
        with tempfile.TemporaryDirectory() as directory:
            f = self.fixture(Path(directory)); self.finish(f)
            original = f.receipt.read_bytes(), f.prior_journal.read_bytes()
            with self.environment(f), self.open(f) as r:
                result = r.recover_once()
                self.assertEqual((result["phase"], result["requests"]), ("recovered_backup_download_verified", 5))
                self.assertEqual(r.destination.read_bytes(), CANARY)
                self.assertEqual((r.destination.stat().st_mode & 0o777, r.private.stat().st_mode & 0o777), (0o600, 0o700))
                with self.assertRaises(recover.Failure): r.recover_once()
            self.assertEqual(original, (f.receipt.read_bytes(), f.prior_journal.read_bytes()))
            self.assertFalse((f.session / "CLICKED.json").exists())
            log = (f.session / "日志/owned-backup-recover.json").read_bytes()
            self.assertNotIn(CANARY, log)
            self.assertTrue(json.loads(log)["backup_verified"])
            self.assertEqual([req[0] for req in f.device.requests], ["GET"] * 5)
            self.assertEqual([item["label"] for item in json.loads(log)["attempts"]], ["status", "launcher", "script", "report", "output"])

    def test_pending_started_stop_at_one_report_without_output_or_retry(self):
        for state in (b"PENDING", b"STARTED"):
            with self.subTest(state=state), tempfile.TemporaryDirectory() as directory:
                f = self.fixture(Path(directory))
                f.device.files[recover.entry.paths(NONCE)["report"]] = f.artifacts["report.pending"].replace(b"PENDING", state)
                with self.environment(f), self.open(f) as r:
                    result = r.recover_once()
                    self.assertFalse(result["backup_verified"])
                    self.assertEqual(result["requests"], 4)
                    with self.assertRaises(recover.Failure): r.recover_once()
                self.assertEqual(len(f.device.requests), 4)

    def test_report_404_stops_without_output_or_second_report(self):
        with tempfile.TemporaryDirectory() as directory:
            f = self.fixture(Path(directory))
            f.device.files.pop(recover.entry.paths(NONCE)["report"])
            with self.environment(f), self.open(f) as r:
                with self.assertRaises(recover.Failure): r.recover_once()
                with self.assertRaises(recover.Failure): r.recover_once()
                self.assertEqual(len(f.device.requests), 4)

    def test_noncanonical_or_foreign_report_never_fetches_output(self):
        for body in (b"unknown", CANARY, f"schema=1\nnonce={'f'*12}\n".encode()):
            with tempfile.TemporaryDirectory() as directory:
                f = self.fixture(Path(directory)); f.device.files[recover.entry.paths(NONCE)["report"]] = body
                with self.environment(f), self.open(f) as r:
                    with self.assertRaises(recover.Failure): r.recover_once()
                    self.assertEqual(len(f.device.requests), 4)

    def test_original_execution_and_fresh_click_methods_are_disabled(self):
        with tempfile.TemporaryDirectory() as directory:
            f = self.fixture(Path(directory))
            with self.environment(f), self.open(f) as r:
                for method in (r.prepare, r.confirm_click, r.receive_once):
                    with self.assertRaises(recover.Failure): method()
                self.assertEqual(f.device.requests, [])

    def test_prior_state_failures_even_if_manifest_repinned(self):
        for key, value in (("requests", 6), ("requests", True), ("phase", "backup_click_ready"),
                           ("kind", "different"), ("click_confirmed", False), ("execution_authorized", False),
                           ("baseline_verified", False), ("backup_verified", True), ("post_attempts", ["POST"]),
                           ("nonce", "f" * 12), ("attempts", [])):
            with self.subTest(key=key, value=value), tempfile.TemporaryDirectory() as directory:
                f = self.fixture(Path(directory))
                data = json.loads(f.prior_journal.read_bytes()); data[key] = value
                f.prior_journal.write_bytes(recover.entry.json_bytes(data)); self.repin(f)
                with self.environment(f), self.assertRaises(recover.Failure): self.open(f)
                self.assertEqual(f.device.requests, [])

    def test_prior_confirmation_must_have_been_timely_and_same_session(self):
        for mutation in ("stale", "future", "session", "nonce", "duplicate", "attempt_hash"):
            with self.subTest(mutation=mutation), tempfile.TemporaryDirectory() as directory:
                f = self.fixture(Path(directory))
                receipt = json.loads(f.receipt.read_bytes()); journal = json.loads(f.prior_journal.read_bytes())
                if mutation == "stale": receipt["clicked_at"] = (datetime.now(timezone.utc) - timedelta(seconds=61)).isoformat()
                elif mutation == "future": journal["confirmation_recorded_at"] = (datetime.now(timezone.utc) + timedelta(seconds=1)).isoformat()
                elif mutation in ("session", "nonce"): receipt["session_id" if mutation == "session" else "nonce"] = "foreign"
                elif mutation == "attempt_hash": journal["attempts"][3]["sha256"] = "0" * 64
                f.receipt.write_bytes(recover.entry.json_bytes(receipt) if mutation != "duplicate" else b'{"nonce":"a","nonce":"b"}')
                f.prior_journal.write_bytes(recover.entry.json_bytes(journal)); self.repin(f)
                with self.environment(f), self.assertRaises(recover.Failure): self.open(f)
                self.assertEqual(f.device.requests, [])

    def test_local_pins_approval_artifact_and_prior_modes_rejected_before_network(self):
        for mutation in ("input", "approval", "artifact", "prior_hash", "mode", "symlink", "hardlink", "prior_session"):
            with self.subTest(mutation=mutation), tempfile.TemporaryDirectory() as directory:
                f = self.fixture(Path(directory))
                if mutation == "input": (f.root / recover.SELF).write_bytes(b"changed")
                elif mutation == "approval": f.approval.write_bytes(b"wrong\n")
                elif mutation == "artifact": (f.session / "代码证据/artifacts/launcher.json").write_bytes(b"wrong")
                elif mutation == "prior_hash": f.receipt.write_bytes(b"changed")
                elif mutation == "mode": f.receipt.chmod(0o644)
                elif mutation == "hardlink": os.link(f.receipt, f.receipt.with_suffix(".alias"))
                elif mutation == "prior_session": f.review["prior"]["session_id"] = "foreign"; self.repin(f)
                else:
                    f.receipt.rename(f.receipt.with_suffix(".old")); f.receipt.symlink_to(f.receipt.with_suffix(".old"))
                with self.environment(f), self.assertRaises(recover.Failure): self.open(f)
                self.assertEqual(f.device.requests, [])

    def test_gate_pin_or_prior_mutation_between_requests_stops(self):
        for mutation in ("gate", "pin", "prior"):
            with self.subTest(mutation=mutation), tempfile.TemporaryDirectory() as directory:
                f = self.fixture(Path(directory)); self.finish(f)
                def revoke(count):
                    if count != 2: return
                    if mutation == "pin": (f.root / recover.SELF).write_bytes(b"changed")
                    elif mutation == "prior": f.receipt.write_bytes(b"changed")
                    else:
                        state = json.loads((f.session / "session.json").read_bytes()); state["status"] = "stopped"
                        (f.session / "session.json").write_text(json.dumps(state))
                f.device.after_request = revoke
                with self.environment(f), self.open(f) as r:
                    with self.assertRaises(recover.Failure): r.recover_once()
                    self.assertEqual(len(f.device.requests), 2)

    def test_remote_identity_and_entry_mismatch_stop_before_report(self):
        for mutation in ("status", "launcher", "script"):
            with tempfile.TemporaryDirectory() as directory:
                f = self.fixture(Path(directory)); self.finish(f)
                if mutation == "status": f.device.single_response = FakeResponse(b'{"wifi_connected":false}')
                else:
                    name = "launcher.json" if mutation == "launcher" else "scripts/export.lua"
                    f.device.files[recover.entry.paths(NONCE)["app"] + "/" + name] = b"foreign"
                with self.environment(f), self.open(f) as r:
                    with self.assertRaises(recover.Failure): r.recover_once()
                    self.assertEqual(len(f.device.requests), {"status": 1, "launcher": 2, "script": 3}[mutation])

    def test_auth_redirect_and_http_failure_sanitized_no_retry(self):
        for status in (401, 403, 302, 500):
            with tempfile.TemporaryDirectory() as directory:
                f = self.fixture(Path(directory)); f.device.single_response = FakeResponse(CANARY, status)
                with self.environment(f), self.open(f) as r:
                    with self.assertRaises(recover.Failure) as caught: r.recover_once()
                    self.assertNotIn(CANARY.decode(), str(caught.exception))
                    self.assertEqual(len(f.device.requests), 1)

    def test_download_size_hash_and_truncation_fail_without_acceptance(self):
        for body in (b"short", b"x" * len(CANARY)):
            with tempfile.TemporaryDirectory() as directory:
                f = self.fixture(Path(directory)); self.finish(f)
                f.device.files[recover.entry.paths(NONCE)["output"]] = body
                with self.environment(f), self.open(f) as r:
                    with self.assertRaises(recover.Failure): r.recover_once()
                    self.assertEqual(len(f.device.requests), 5)
                    self.assertEqual(r.destination.stat().st_size, 0)

    def test_empty_and_maximum_output_are_fully_verified(self):
        for body in (b"", b"x" * recover.receive.MAX_BYTES):
            with tempfile.TemporaryDirectory() as directory:
                f = self.fixture(Path(directory)); self.finish(f, body)
                with self.environment(f), self.open(f) as r:
                    self.assertTrue(r.recover_once()["backup_verified"])
                    self.assertEqual(r.destination.read_bytes(), body)

    def test_private_destination_replacement_and_journal_collision_not_reused(self):
        for mutation in ("replace", "mode", "hardlink", "journal", "private"):
            with tempfile.TemporaryDirectory() as directory:
                f = self.fixture(Path(directory))
                if mutation in ("journal", "private"):
                    if mutation == "journal": (f.session / "日志/owned-backup-recover.json").write_bytes(b"old")
                    else: (f.root / ".secrets/mosaico-backups" / f.session.name).mkdir(mode=0o700)
                    with self.environment(f), self.assertRaises(recover.Failure): self.open(f)
                    self.assertEqual(f.device.requests, [])
                    continue
                with self.environment(f), self.open(f) as r:
                    if mutation == "mode": r.destination.chmod(0o644)
                    elif mutation == "hardlink": os.link(r.destination, r.private / "alias")
                    else:
                        r.destination.rename(r.private / "old"); r.destination.write_bytes(b""); r.destination.chmod(0o600)
                    with self.assertRaises(recover.Failure): r.recover_once()
                    self.assertEqual(f.device.requests, [])

    def test_partial_write_preserved_and_errors_sanitized(self):
        with tempfile.TemporaryDirectory() as directory:
            f = self.fixture(Path(directory)); self.finish(f)
            with self.environment(f), self.open(f) as r:
                original, calls = os.write, []
                def broken(fd, body):
                    if fd != r.fd: return original(fd, body)
                    if calls: raise OSError(CANARY.decode())
                    calls.append(True); return original(fd, body[:3])
                with patch.object(recover.os, "write", side_effect=broken), self.assertRaises(recover.Failure) as caught:
                    r.recover_once()
                self.assertEqual(r.destination.read_bytes(), CANARY[:3])
                self.assertNotIn(CANARY.decode(), str(caught.exception))
                self.assertFalse(r.journal.data["backup_verified"])
                with self.assertRaises(recover.Failure): r.recover_once()

    def test_deadline_and_transport_exception_stop_with_exact_attempt_count(self):
        for mutation in ("deadline", "transport"):
            with tempfile.TemporaryDirectory() as directory:
                f = self.fixture(Path(directory))
                with self.environment(f), self.open(f) as r:
                    if mutation == "deadline":
                        def expire(count):
                            if count == 1: r.deadline = 0
                        f.device.after_request = expire
                    else: r.factory = lambda *a, **kw: (_ for _ in ()).throw(OSError(CANARY.decode()))
                    with self.assertRaises(recover.Failure) as caught: r.recover_once()
                    self.assertEqual(r.requests, 1)
                    self.assertNotIn(CANARY.decode(), str(caught.exception))


if __name__ == "__main__": unittest.main()
