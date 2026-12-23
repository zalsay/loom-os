from __future__ import annotations

from contextlib import ExitStack, contextmanager
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mosaico_owned_backup_receive as receive
from tools.tests.test_mosaico_owned_probe_deploy_v2 import Fixture, FakeDevice, FakeResponse, NONCE

ROOT = Path(__file__).resolve().parents[2]
CANARY = b"PRIVATE_CONTENT_MUST_NOT_APPEAR_IN_PUBLIC_LOGS"


def completed(body, nonce=NONCE):
    return ("schema=1\nversion=1\nnonce=" + nonce + "\nrole=report\nstate=COMPLETED\nsource_bytes=" +
            str(len(body)) + "\noutput_bytes=" + str(len(body)) + "\nsha256=" + receive.sha(body) + "\n").encode("ascii")


class Device(FakeDevice):
    def handle(self, request):
        if request[1] == "/api/status" and self.single_response is None:
            return FakeResponse(b'{"wifi_connected":true,"ip":"10.0.0.129","storage_base_path":"/nand"}')
        return super().handle(request)


class ReceiveTests(unittest.TestCase):
    def fixture(self, root):
        f = Fixture(root, seconds=600)
        old = f.session
        f.session = f.ep04 / "2026-10-24-ep04-owned-backup-receive-119"
        old.rename(f.session)
        state = json.loads((f.session / "session.json").read_bytes())
        state["session_id"] = f.session.name
        (f.session / "session.json").write_text(json.dumps(state))
        artifacts = receive.entry.render(NONCE)
        for relative in set(receive.PINS) | {receive.SELF}:
            path = f.root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes((ROOT / relative).read_bytes())
        for directory in (f.session, f.session / "代码证据", f.session / "日志",
                          f.session / "代码证据/artifacts", f.session / "代码证据/artifacts/scripts",
                          f.root / ".secrets", f.root / ".secrets/mosaico-backups"):
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            directory.chmod(0o700)
        public = {key: artifacts[key] for key in ("launcher.json", "scripts/export.lua")}
        for name, body in public.items():
            path = f.session / "代码证据/artifacts" / name
            path.write_bytes(body)
            path.chmod(0o600)
        f.manifest = f.session / "代码证据/reviewed-inputs.json"
        f.manifest.write_bytes(receive.entry.json_bytes({"schema": 1, "nonce": NONCE,
            "inputs": {name: receive.sha((ROOT / name).read_bytes()) for name in set(receive.PINS) | {receive.SELF}},
            "artifacts": {name: receive.sha(body) for name, body in public.items()}}))
        f.manifest.chmod(0o600)
        f.digest = receive.sha(f.manifest.read_bytes())
        f.approval = f.session / "PARENT.APPROVED"
        f.approval.write_text(f.digest + "\n")
        f.approval.chmod(0o600)
        f.artifacts = artifacts
        f.device = Device()
        paths = receive.entry.paths(NONCE)
        f.device.files = {paths["app"] + "/launcher.json": artifacts["launcher.json"],
                          paths["app"] + "/scripts/export.lua": artifacts["scripts/export.lua"],
                          paths["report"]: artifacts["report.pending"], paths["output"]: artifacts["output.pending"]}
        return f

    @contextmanager
    def environment(self, f):
        with ExitStack() as stack:
            for module, attr, value in ((receive, "REPO", f.root), (receive, "EP04", f.ep04),
                                        (receive.entry, "REPO", f.root), (receive.shared, "REPO", f.root),
                                        (receive.entry, "__file__", str(f.root / "tools/mosaico_owned_backup.py")),
                                        (receive.shared, "__file__", str(f.root / "tools/mosaico_owned_probe_deploy_v2.py"))):
                stack.enter_context(patch.object(module, attr, value))
            yield

    def open(self, f):
        return receive.BackupReceiver(f.session, NONCE, f.digest, f.device.factory)

    def click(self, f, **changes):
        value = {"session_id": f.session.name, "nonce": NONCE, "clicked_at": datetime.now(timezone.utc).isoformat()}
        value.update(changes)
        path = f.session / "CLICKED.json"
        path.write_bytes(receive.entry.json_bytes(value))
        path.chmod(0o600)

    def finish(self, f, body=CANARY):
        p = receive.entry.paths(NONCE)
        f.device.files[p["report"]] = completed(body)
        f.device.files[p["output"]] = body

    @contextmanager
    def clock(self):
        """Advance both clocks without sleeping or mocking receiver methods."""
        class Clock:
            wall = datetime.now(timezone.utc)
            mono = time.monotonic()
            def advance(self, seconds):
                self.wall += timedelta(seconds=seconds)
                self.mono += seconds
        clock = Clock()
        class DateTime(datetime):
            @classmethod
            def now(cls, tz=None):
                return clock.wall.astimezone(tz) if tz else clock.wall.replace(tzinfo=None)
        with patch.object(receive, "datetime", DateTime), patch.object(receive.time, "monotonic", lambda: clock.mono):
            yield clock

    def test_delayed_confirmation_then_settle_uses_accepted_budget(self):
        with tempfile.TemporaryDirectory() as directory:
            f = self.fixture(Path(directory))
            with self.environment(f), self.clock() as clock, self.open(f) as r:
                r.prepare()
                self.click(f, clicked_at=clock.wall.isoformat())
                path = f.session / "CLICKED.json"
                original = path.read_bytes(), path.stat()
                clock.advance(40.020)
                self.assertTrue(r.confirm_click()["click_confirmed"])
                self.assertEqual(len(f.device.requests), 5)  # acceptance has no network
                clock.advance(35)
                self.finish(f)
                self.assertTrue(r.receive_once()["backup_verified"])
                self.assertEqual(len(f.device.requests), 7)
                self.assertEqual(path.read_bytes(), original[0])
                self.assertEqual(path.stat().st_mtime_ns, original[1].st_mtime_ns)
                with self.assertRaises(receive.Failure): r.receive_once()
                self.assertEqual(len(f.device.requests), 7)

    def test_first_confirmation_older_than_60_is_terminal(self):
        with tempfile.TemporaryDirectory() as directory:
            f = self.fixture(Path(directory))
            with self.environment(f), self.clock() as clock, self.open(f) as r:
                r.prepare(); self.click(f, clicked_at=clock.wall.isoformat())
                clock.advance(60.001)
                with self.assertRaises(receive.Failure) as caught: r.confirm_click()
                self.assertEqual(caught.exception.kind, "click_receipt_stale")
                self.click(f, clicked_at=clock.wall.isoformat())  # cannot repair a failed attempt
                with self.assertRaises(receive.Failure): r.confirm_click()
                with self.assertRaises(receive.Failure): r.receive_once()
                self.assertEqual(len(f.device.requests), 5)

    def test_confirmation_at_60_boundary_still_accepts_once(self):
        with tempfile.TemporaryDirectory() as directory:
            f = self.fixture(Path(directory))
            with self.environment(f), self.clock() as clock, self.open(f) as r:
                r.prepare(); self.click(f, clicked_at=clock.wall.isoformat())
                clock.advance(60)
                r.confirm_click()
                self.finish(f)
                self.assertTrue(r.receive_once()["backup_verified"])

    def test_accepted_confirmation_expires_without_report_get(self):
        for seconds in (60, 60.001, 120):
            with self.subTest(seconds=seconds), tempfile.TemporaryDirectory() as directory:
                f = self.fixture(Path(directory))
                with self.environment(f), self.clock() as clock, self.open(f) as r:
                    r.prepare(); self.click(f, clicked_at=clock.wall.isoformat()); r.confirm_click()
                    clock.advance(seconds); self.finish(f)
                    with self.assertRaises(receive.Failure) as caught: r.receive_once()
                    self.assertEqual(caught.exception.kind, "accepted_click_expired")
                    self.assertEqual(len(f.device.requests), 5)
                    self.assertFalse(r.journal.data["backup_verified"])
                    with self.assertRaises(receive.Failure): r.receive_once()

    def test_second_confirmation_does_not_extend_budget(self):
        with tempfile.TemporaryDirectory() as directory:
            f = self.fixture(Path(directory))
            with self.environment(f), self.clock() as clock, self.open(f) as r:
                r.prepare(); self.click(f, clicked_at=clock.wall.isoformat()); r.confirm_click()
                original = r.confirmed_mono
                clock.advance(35)
                with self.assertRaises(receive.Failure): r.confirm_click()
                self.assertEqual(r.confirmed_mono, original)
                clock.advance(25)
                with self.assertRaises(receive.Failure): r.receive_once()
                self.assertEqual(len(f.device.requests), 5)

    def test_confirm_before_ready_or_after_close_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            f = self.fixture(Path(directory))
            with self.environment(f), self.open(f) as r:
                with self.assertRaises(receive.Failure): r.confirm_click()
                r.prepare(); self.click(f); r.close()
                with self.assertRaises(receive.Failure): r.confirm_click()
                self.assertEqual(len(f.device.requests), 5)

    def test_accepted_receipt_changes_and_identical_replacement_rejected(self):
        for mutation in ("body", "reserialize", "replace", "symlink", "mode", "hardlink", "removed", "mtime"):
            with self.subTest(mutation=mutation), tempfile.TemporaryDirectory() as directory:
                f = self.fixture(Path(directory))
                with self.environment(f), self.open(f) as r:
                    r.prepare(); self.click(f); r.confirm_click(); self.finish(f)
                    path = f.session / "CLICKED.json"
                    if mutation == "body": self.click(f, nonce="f" * 12)
                    elif mutation == "reserialize": path.write_bytes(json.dumps(json.loads(path.read_bytes()), indent=2).encode())
                    elif mutation in ("replace", "symlink"):
                        retained = path.with_suffix(".original")
                        path.rename(retained)
                        if mutation == "replace": path.write_bytes(retained.read_bytes()); path.chmod(0o600)
                        else: path.symlink_to(retained)
                    elif mutation == "mode": path.chmod(0o644)
                    elif mutation == "hardlink": os.link(path, path.with_suffix(".alias"))
                    elif mutation == "removed": path.rename(path.with_suffix(".retained"))
                    else:
                        info = path.stat()
                        os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns + 1000000))
                    with self.assertRaises(receive.Failure): r.receive_once()
                    self.assertEqual(len(f.device.requests), 5)
                    self.assertFalse(r.journal.data["backup_verified"])

    def test_receipt_mutation_during_report_blocks_output_get(self):
        with tempfile.TemporaryDirectory() as directory:
            f = self.fixture(Path(directory))
            with self.environment(f), self.open(f) as r:
                r.prepare(); self.click(f); r.confirm_click(); self.finish(f)
                def change(count):
                    if count == 6: self.click(f, nonce="f" * 12)
                f.device.after_request = change
                with self.assertRaises(receive.Failure): r.receive_once()
                self.assertEqual(len(f.device.requests), 6)
                self.assertEqual(r.destination.stat().st_size, 0)

    def test_gate_and_input_revocation_during_settle_block_report_get(self):
        for mutation in ("gate", "input"):
            with self.subTest(mutation=mutation), tempfile.TemporaryDirectory() as directory:
                f = self.fixture(Path(directory))
                with self.environment(f), self.open(f) as r:
                    r.prepare(); self.click(f); r.confirm_click(); self.finish(f)
                    if mutation == "input": (f.root / receive.SELF).write_bytes(b"changed")
                    else:
                        state = json.loads((f.session / "session.json").read_bytes())
                        state["status"] = "stopped"
                        (f.session / "session.json").write_text(json.dumps(state))
                    with self.assertRaises(receive.Failure): r.receive_once()
                    self.assertEqual(len(f.device.requests), 5)

    def test_gate_revoked_at_confirmation_is_terminal(self):
        with tempfile.TemporaryDirectory() as directory:
            f = self.fixture(Path(directory))
            with self.environment(f), self.open(f) as r:
                r.prepare(); self.click(f)
                state = json.loads((f.session / "session.json").read_bytes())
                state["status"] = "stopped"
                (f.session / "session.json").write_text(json.dumps(state))
                with self.assertRaises(receive.Failure): r.confirm_click()
                with self.assertRaises(receive.Failure): r.receive_once()
                self.assertEqual(len(f.device.requests), 5)

    def test_accepted_budget_includes_report_and_output_transfer(self):
        for advance_at in (6, 7):
            with self.subTest(advance_at=advance_at), tempfile.TemporaryDirectory() as directory:
                f = self.fixture(Path(directory))
                with self.environment(f), self.clock() as clock, self.open(f) as r:
                    r.prepare(); self.click(f, clicked_at=clock.wall.isoformat()); r.confirm_click()
                    clock.advance(55); self.finish(f)
                    def expire(count):
                        if count == advance_at: clock.advance(6)
                    f.device.after_request = expire
                    with self.assertRaises(receive.Failure): r.receive_once()
                    self.assertEqual(len(f.device.requests), advance_at)
                    self.assertFalse(r.journal.data["backup_verified"])
                    self.assertEqual(r.destination.stat().st_size, 0)

    def test_wall_clock_jump_does_not_refresh_accepted_monotonic_budget(self):
        with tempfile.TemporaryDirectory() as directory:
            f = self.fixture(Path(directory))
            with self.environment(f), self.clock() as clock, self.open(f) as r:
                r.prepare(); self.click(f, clicked_at=clock.wall.isoformat()); r.confirm_click()
                clock.advance(60)
                clock.wall -= timedelta(hours=1)
                with self.assertRaises(receive.Failure): r.receive_once()
                self.assertEqual(len(f.device.requests), 5)

    def test_report_accepts_only_exact_markers_and_canonical_completed(self):
        a = receive.entry.render(NONCE)
        self.assertEqual(receive.classify_report(a["report.pending"], NONCE)["state"], "pending")
        self.assertEqual(receive.classify_report(a["report.pending"].replace(b"PENDING", b"STARTED"), NONCE)["state"], "started")
        for body in (b"", CANARY, b"x" * receive.MAX_BYTES):
            result = receive.classify_report(completed(body), NONCE)
            self.assertEqual((result["bytes"], result["sha256"]), (len(body), receive.sha(body)))

    def test_report_rejects_malformed_duplicate_foreign_and_noncanonical(self):
        good = completed(CANARY)
        cases = [b"", b"completed", good[:-1], good + b"extra=1\n", good.replace(b"\n", b"\r\n"),
                 good.replace(b"schema=1", b"schema=true"), good.replace(b"role=report", b"role=output"),
                 good.replace(NONCE.encode(), b"f" * 12), good.replace(b"COMPLETED", b"completed"),
                 good + b"sha256=" + b"0" * 64 + b"\n", b"x" * 1025, good.replace(b"version=1", b"version=2"),
                 good.replace(b"source_bytes=43", b"source_bytes=043"), good.replace(b"sha256=", b"sha256=G")]
        # Derive the leading-zero case from the actual fixture length.
        cases[-2] = good.replace(b"source_bytes=" + str(len(CANARY)).encode(), b"source_bytes=0" + str(len(CANARY)).encode())
        for body in cases:
            with self.subTest(digest=receive.sha(body)), self.assertRaises(receive.Failure):
                receive.classify_report(body, NONCE)

    def test_report_size_bounds_and_counts_must_match(self):
        for body in (completed(b"x" * (receive.MAX_BYTES + 1)), completed(b"abc").replace(b"output_bytes=3", b"output_bytes=2")):
            with self.assertRaises(receive.Failure): receive.classify_report(body, NONCE)
        for nonce in (None, "x" * 12, "A" * 12, NONCE + "\n"):
            with self.assertRaises(receive.Failure): receive.classify_report(completed(b""), nonce)

    def test_happy_path_download_private_readback_and_public_journal(self):
        with tempfile.TemporaryDirectory() as directory:
            f = self.fixture(Path(directory))
            with self.environment(f), self.open(f) as r:
                self.assertEqual(r.prepare()["phase"], "backup_click_ready")
                self.click(f); self.finish(f)
                result = r.receive_once()
                self.assertEqual((result["phase"], result["bytes"], result["requests"]), ("backup_download_verified", len(CANARY), 7))
                self.assertEqual(r.destination.read_bytes(), CANARY)
                self.assertEqual(r.destination.stat().st_mode & 0o777, 0o600)
                self.assertEqual(r.private.stat().st_mode & 0o777, 0o700)
            log = (f.session / "日志/owned-backup-receive.json").read_bytes()
            self.assertNotIn(CANARY, log)
            self.assertTrue(json.loads(log)["backup_verified"])
            self.assertTrue(all(req[0] == "GET" and "binding" not in req[1] and "private" not in req[1] for req in f.device.requests))

    def test_empty_and_maximum_backups(self):
        for body in (b"", b"x" * receive.MAX_BYTES):
            with self.subTest(size=len(body)), tempfile.TemporaryDirectory() as directory:
                f = self.fixture(Path(directory))
                with self.environment(f), self.open(f) as r:
                    r.prepare(); self.click(f); self.finish(f, body)
                    self.assertTrue(r.receive_once()["backup_verified"])
                    self.assertEqual(r.destination.read_bytes(), body)

    def test_pending_started_stop_without_output_or_second_attempt(self):
        for state in (b"PENDING", b"STARTED"):
            with self.subTest(state=state), tempfile.TemporaryDirectory() as directory:
                f = self.fixture(Path(directory))
                with self.environment(f), self.open(f) as r:
                    r.prepare(); self.click(f)
                    f.device.files[receive.entry.paths(NONCE)["report"]] = f.artifacts["report.pending"].replace(b"PENDING", state)
                    result = r.receive_once()
                    self.assertEqual((result["phase"], r.requests), ("backup_not_completed", 6))
                    with self.assertRaises(receive.Failure): r.receive_once()
                    self.assertEqual(len(f.device.requests), 6)

    def test_lifecycle_cannot_receive_before_ready_or_prepare_twice(self):
        with tempfile.TemporaryDirectory() as directory:
            f = self.fixture(Path(directory))
            with self.environment(f), self.open(f) as r:
                with self.assertRaises(receive.Failure): r.receive_once()
                r.prepare()
                with self.assertRaises(receive.Failure): r.prepare()
                self.assertEqual(len(f.device.requests), 5)

    def test_invalid_report_never_downloads_output(self):
        with tempfile.TemporaryDirectory() as directory:
            f = self.fixture(Path(directory))
            with self.environment(f), self.open(f) as r:
                r.prepare(); self.click(f)
                f.device.files[receive.entry.paths(NONCE)["report"]] = CANARY
                with self.assertRaises(receive.Failure): r.receive_once()
                self.assertEqual(len(f.device.requests), 6)
                self.assertEqual(r.destination.stat().st_size, 0)

    def test_output_hash_and_size_mismatch_not_accepted(self):
        for body in (b"short", b"z" * len(CANARY)):
            with self.subTest(size=len(body)), tempfile.TemporaryDirectory() as directory:
                f = self.fixture(Path(directory))
                with self.environment(f), self.open(f) as r:
                    r.prepare(); self.click(f); self.finish(f)
                    f.device.files[receive.entry.paths(NONCE)["output"]] = body
                    with self.assertRaises(receive.Failure): r.receive_once()
                    self.assertEqual(r.destination.stat().st_size, 0)

    def test_baseline_mismatch_stops_and_consumes_prepare(self):
        for label in ("launcher.json", "scripts/export.lua", "report.pending", "output.pending"):
            with self.subTest(label=label), tempfile.TemporaryDirectory() as directory:
                f = self.fixture(Path(directory))
                path = next(path for path, body in f.device.files.items() if body == f.artifacts[label])
                f.device.files[path] = b"foreign"
                with self.environment(f), self.open(f) as r:
                    with self.assertRaises(receive.Failure): r.prepare()
                    count = len(f.device.requests)
                    with self.assertRaises(receive.Failure): r.prepare()
                    with self.assertRaises(receive.Failure): r.receive_once()
                    self.assertEqual(len(f.device.requests), count)

    def test_identity_and_http_errors_stop_no_retry(self):
        for response in (FakeResponse(b'{"wifi_connected":false}'), FakeResponse(b"", 401), FakeResponse(b"", 403),
                         FakeResponse(b"", 302), FakeResponse(b"", 404), FakeResponse(b"", 500)):
            with self.subTest(status=response.status), tempfile.TemporaryDirectory() as directory:
                f = self.fixture(Path(directory)); f.device.single_response = response
                with self.environment(f), self.open(f) as r:
                    with self.assertRaises(receive.Failure): r.prepare()
                    self.assertEqual(len(f.device.requests), 1)

    def test_http_truncation_oversize_unknown_length_and_bad_length(self):
        for response in (FakeResponse(b"abc", declared_length=4), FakeResponse(b"x" * 16385),
                         FakeResponse(b"x" * 16385, content_length=False), FakeResponse(b"abc", declared_length=2)):
            with tempfile.TemporaryDirectory() as directory:
                f = self.fixture(Path(directory)); f.device.single_response = response
                with self.environment(f), self.open(f) as r:
                    with self.assertRaises(receive.Failure): r.prepare()
                    self.assertEqual(len(f.device.requests), 1)

    def test_http_encoding_transfer_and_length_headers_are_strict(self):
        for headers in ({"Content-Encoding": "gzip"}, {"Transfer-Encoding": "chunked"},
                        {"Content-Length": "4,4"}, {"Content-Length": "-1"}, {"Transfer-Encoding": "garbage"}):
            with tempfile.TemporaryDirectory() as directory:
                f = self.fixture(Path(directory)); response = FakeResponse(b"abc")
                original = response.getheader
                response.getheader = lambda name, default=None: headers.get(name, original(name, default))
                f.device.single_response = response
                with self.environment(f), self.open(f) as r:
                    with self.assertRaises(receive.Failure): r.prepare()
                    self.assertEqual(len(f.device.requests), 1)

    def test_gate_revocation_after_request_stops_next_get(self):
        with tempfile.TemporaryDirectory() as directory:
            f = self.fixture(Path(directory))
            def revoke(count):
                if count == 2:
                    value = json.loads((f.session / "session.json").read_bytes())
                    value["status"] = "stopped"
                    (f.session / "session.json").write_text(json.dumps(value))
            f.device.after_request = revoke
            with self.environment(f), self.open(f) as r:
                with self.assertRaises(receive.Failure): r.prepare()
                self.assertEqual(len(f.device.requests), 2)

    def test_input_pin_revocation_stops_next_get(self):
        with tempfile.TemporaryDirectory() as directory:
            f = self.fixture(Path(directory))
            def mutate(count):
                if count == 2: (f.root / receive.SELF).write_bytes(b"changed")
            f.device.after_request = mutate
            with self.environment(f), self.open(f) as r:
                with self.assertRaises(receive.Failure): r.prepare()
                self.assertEqual(len(f.device.requests), 2)

    def test_local_approval_artifact_pin_or_modes_fail_before_network(self):
        for mutation in ("approval", "input", "artifact", "manifest_mode", "symlink", "directory_mode"):
            with self.subTest(mutation=mutation), tempfile.TemporaryDirectory() as directory:
                f = self.fixture(Path(directory))
                if mutation == "approval": f.approval.write_bytes(b"wrong\n")
                elif mutation == "input": (f.root / receive.SELF).write_bytes(b"changed")
                elif mutation == "artifact": (f.session / "代码证据/artifacts/launcher.json").write_bytes(b"wrong")
                elif mutation == "manifest_mode": f.manifest.chmod(0o644)
                elif mutation == "directory_mode": (f.session / "代码证据").chmod(0o755)
                else:
                    f.approval.rename(f.approval.with_suffix(".old"))
                    f.approval.symlink_to(f.approval.with_suffix(".old"))
                with self.environment(f), self.assertRaises(receive.Failure): self.open(f)
                self.assertEqual(f.device.requests, [])

    def test_existing_journal_or_private_directory_never_reused(self):
        for collision in ("journal", "private"):
            with tempfile.TemporaryDirectory() as directory:
                f = self.fixture(Path(directory))
                if collision == "journal": (f.session / "日志/owned-backup-receive.json").write_bytes(b"old")
                else: (f.root / ".secrets/mosaico-backups" / f.session.name).mkdir(mode=0o700)
                with self.environment(f), self.assertRaises(receive.Failure): self.open(f)
                self.assertEqual(f.device.requests, [])

    def test_click_receipt_required_valid_current_same_session_nonce(self):
        for mutation in ("missing", "nonce", "session", "past", "future", "mode", "extra", "duplicate"):
            with self.subTest(mutation=mutation), tempfile.TemporaryDirectory() as directory:
                f = self.fixture(Path(directory))
                with self.environment(f), self.open(f) as r:
                    r.prepare()
                    if mutation != "missing": self.click(f)
                    path = f.session / "CLICKED.json"
                    if mutation == "nonce": self.click(f, nonce="f" * 12)
                    elif mutation == "session": self.click(f, session_id="foreign")
                    elif mutation in ("past", "future"):
                        self.click(f, clicked_at=(datetime.now(timezone.utc) + timedelta(seconds=-121 if mutation == "past" else 60)).isoformat())
                    elif mutation == "mode": path.chmod(0o644)
                    elif mutation == "extra": self.click(f, extra=True)
                    elif mutation == "duplicate": path.write_bytes(b'{"nonce":"x","nonce":"y"}')
                    with self.assertRaises(receive.Failure): r.receive_once()
                    self.assertEqual(len(f.device.requests), 5)

    def test_private_file_replacement_modes_and_hardlinks_rejected(self):
        for mutation in ("replace", "mode", "link", "symlink"):
            with tempfile.TemporaryDirectory() as directory:
                f = self.fixture(Path(directory))
                with self.environment(f), self.open(f) as r:
                    r.prepare(); self.click(f); self.finish(f)
                    if mutation == "mode": r.destination.chmod(0o644)
                    elif mutation == "link": os.link(r.destination, r.private / "alias")
                    else:
                        r.destination.rename(r.private / "retained")
                        if mutation == "replace": r.destination.write_bytes(b""); r.destination.chmod(0o600)
                        else: r.destination.symlink_to(r.private / "retained")
                    with self.assertRaises(receive.Failure): r.receive_once()
                    self.assertEqual(len(f.device.requests), 5)

    def test_partial_local_write_is_preserved_not_accepted_or_retried(self):
        with tempfile.TemporaryDirectory() as directory:
            f = self.fixture(Path(directory))
            with self.environment(f), self.open(f) as r:
                r.prepare(); self.click(f); self.finish(f)
                original, calls = os.write, []
                def write(fd, body):
                    if fd != r.fd: return original(fd, body)
                    if calls: raise OSError(CANARY.decode())
                    calls.append(True)
                    return original(fd, body[:3])
                with patch.object(receive.os, "write", side_effect=write), self.assertRaises(receive.Failure) as caught:
                    r.receive_once()
                self.assertNotIn(CANARY.decode(), str(caught.exception))
                self.assertEqual(r.destination.read_bytes(), CANARY[:3])
                self.assertFalse(r.journal.data["backup_verified"])
                with self.assertRaises(receive.Failure): r.receive_once()

    def test_local_readback_mismatch_and_sync_failure(self):
        for mutation in ("read", "sync"):
            with tempfile.TemporaryDirectory() as directory:
                f = self.fixture(Path(directory))
                with self.environment(f), self.open(f) as r:
                    r.prepare(); self.click(f); self.finish(f)
                    original = os.read if mutation == "read" else os.fsync
                    def broken(fd, *args):
                        if fd == r.fd: raise OSError(CANARY.decode())
                        return original(fd, *args)
                    with patch.object(receive.os, "read" if mutation == "read" else "fsync", side_effect=broken), self.assertRaises(receive.Failure) as caught:
                        r.receive_once()
                    self.assertNotIn(CANARY.decode(), str(caught.exception))
                    self.assertFalse(r.journal.data["backup_verified"])

    def test_transport_error_sanitized_and_counted_once(self):
        with tempfile.TemporaryDirectory() as directory:
            f = self.fixture(Path(directory))
            with self.environment(f), self.open(f) as r:
                r.factory = lambda *args, **kwargs: (_ for _ in ()).throw(OSError(CANARY.decode()))
                with self.assertRaises(receive.Failure) as caught: r.prepare()
                self.assertEqual(r.requests, 1)
                self.assertNotIn(CANARY.decode(), str(caught.exception))
                self.assertNotIn(CANARY, (f.session / "日志/owned-backup-receive.json").read_bytes())

    def test_request_limit_deadline_and_forbidden_label(self):
        for mutation in ("count", "deadline", "label"):
            with tempfile.TemporaryDirectory() as directory:
                f = self.fixture(Path(directory))
                with self.environment(f), self.open(f) as r:
                    r.phase_requests, r.phase_limit, r.deadline = 0, 5, receive.time.monotonic() + 30
                    if mutation == "count": r.requests = 7
                    elif mutation == "deadline": r.deadline -= 31
                    with self.assertRaises(receive.Failure): r._get("private_binding" if mutation == "label" else "status")
                    self.assertEqual(f.device.requests, [])


if __name__ == "__main__":
    unittest.main()
