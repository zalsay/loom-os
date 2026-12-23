"""Offline fail-closed tests for the nonce-owned probe deployer."""

from __future__ import annotations

import http.client as http_client
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mosaico_owned_probe_deploy as deploy


NONCE = "c380504c30c0"
PRIVATE_CANARY = "PRIVATE_BINDING_CANARY_DO_NOT_LOG"


def _json_bytes(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def _valid_report() -> dict:
    return {
        "state": "inspected",
        "capabilities": {key: True for key in deploy.CAPABILITY_KEYS},
        "source": {
            "state": "not_checked", "type": "unknown", "size": 0,
            "size_known": False, "size_capped": False,
        },
        "residual_output": {
            "state": "not_checked", "exists": False, "exists_known": False,
            "size": 0, "size_known": False, "size_capped": False,
        },
        "residual_report": {
            "state": "not_checked", "exists": False, "exists_known": False,
            "size": 0, "size_known": False, "size_capped": False,
        },
        "missing_probe": {
            "state": "not_checked", "exists": False, "exists_known": False,
            "second_return_type": "nil", "detail_code": "other",
        },
    }


class FakeBudget:
    def __init__(self):
        self.requests = 0

    def before_request(self):
        self.requests += 1

    def timeout(self):
        return 3.0

    def check_deadline(self):
        pass


class FakeResponse:
    def __init__(self, body: bytes, *, status=200, content_length=None, error=None):
        self.body = body
        self.status = status
        self.content_length = content_length
        self.length = int(content_length) if content_length is not None else None
        self.error = error

    def getheader(self, name: str, default=None):
        if name.lower() == "content-length":
            return self.content_length
        return default

    def read(self, size=-1):
        if self.error is not None:
            raise self.error
        if size < 0:
            size = len(self.body)
        data, self.body = self.body[:size], self.body[size:]
        if self.length is not None:
            self.length -= len(data)
        return data

    def read1(self, size=-1):
        return self.read(size)


class FakeConnection:
    def __init__(self, response: FakeResponse, requests: list | None = None):
        self.response = response
        self.requests = requests if requests is not None else []

    def request(self, method, path, *, body=None, headers=None):
        self.requests.append((method, path, body, headers))

    def getresponse(self):
        return self.response

    def close(self):
        pass


def _http_for(response: FakeResponse):
    budget = FakeBudget()
    requests = []

    def factory(host, port, *, timeout):
        if (host, port) != (deploy.DEVICE_HOST, deploy.DEVICE_PORT):
            raise AssertionError("transport escaped fixed endpoint")
        if timeout > deploy.transport.REQUEST_TIMEOUT_SECONDS:
            raise AssertionError("request timeout exceeded cap")
        return FakeConnection(response, requests)

    http = deploy.CompleteDeviceHTTP(budget, factory)
    return http, budget, requests


class OwnedProbeClassifierTests(unittest.TestCase):
    def test_classifies_only_exact_nonce_sentinels_and_valid_envelopes(self):
        self.assertEqual(
            deploy.classify_result(deploy._canonical_sentinel(NONCE, "PENDING"), NONCE),
            {"classification": "pending", "nonce": NONCE},
        )
        self.assertEqual(
            deploy.classify_result(deploy._canonical_sentinel(NONCE, "STARTED"), NONCE),
            {"classification": "started", "nonce": NONCE},
        )
        error = {"schema": 1, "nonce": NONCE, "state": "ERROR", "code": "probe_failed"}
        self.assertEqual(
            deploy.classify_result(_json_bytes(error), NONCE),
            {"classification": "error", "nonce": NONCE, "code": "probe_failed"},
        )
        completed = {"schema": 1, "nonce": NONCE, "state": "COMPLETED", "result": _valid_report()}
        self.assertEqual(
            deploy.classify_result(_json_bytes(completed), NONCE)["classification"],
            "completed",
        )

    def test_malformed_nested_types_always_classify_unknown(self):
        variants = []
        for field, value in (("state", []), ("type", {})):
            envelope = {"schema": 1, "nonce": NONCE, "state": "COMPLETED", "result": _valid_report()}
            envelope["result"]["source"][field] = value
            variants.append(envelope)
        bad_capabilities = {"schema": 1, "nonce": NONCE, "state": "COMPLETED", "result": _valid_report()}
        bad_capabilities["result"]["capabilities"] = []
        variants.append(bad_capabilities)
        bad_code = {"schema": 1, "nonce": NONCE, "state": "ERROR", "code": []}
        variants.append(bad_code)

        for envelope in variants:
            with self.subTest(envelope=envelope):
                self.assertEqual(
                    deploy.classify_result(_json_bytes(envelope), NONCE)["classification"],
                    "unknown",
                )

    def test_duplicate_keys_wrong_nonce_oversize_and_deep_json_are_unknown(self):
        samples = (
            b'{"schema":1,"schema":1,"nonce":"' + NONCE.encode() + b'","state":"PENDING"}',
            _json_bytes({"schema": 1, "nonce": "0" * 12, "state": "ERROR", "code": "probe_failed"}),
            b"x" * (deploy.MAX_RESULT_BYTES + 1),
            b"[" * 1800 + b"]" * 1800,
        )
        for sample in samples:
            with self.subTest(size=len(sample)):
                self.assertEqual(deploy.classify_result(sample, NONCE), {"classification": "unknown", "nonce": NONCE})

    def test_unknown_classification_never_echoes_private_or_remote_body(self):
        private_body = (PRIVATE_CANARY + "\n" + "x" * 8000).encode()
        result = deploy.classify_result(private_body, NONCE)
        self.assertEqual(result, {"classification": "unknown", "nonce": NONCE})
        self.assertNotIn(PRIVATE_CANARY, repr(result))


class OwnedProbeHTTPTests(unittest.TestCase):
    def test_read_result_is_single_bounded_nonce_scoped_read(self):
        started = deploy._canonical_sentinel(NONCE, "STARTED")
        http, budget, requests = _http_for(FakeResponse(started, content_length=str(len(started))))

        result = deploy.read_result(http, NONCE)

        self.assertEqual(result["classification"], "started")
        self.assertEqual(budget.requests, 1)
        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0][0:2], ("GET", "/files/inbox/s_" + NONCE + "-result.json"))

    def test_read_result_rejects_truncated_content_length_without_retry(self):
        http, budget, requests = _http_for(FakeResponse(b"short", content_length="11"))
        with self.assertRaises(deploy.DeployFailure) as caught:
            deploy.read_result(http, NONCE)
        self.assertEqual((caught.exception.stage, caught.exception.kind), ("result_readback", "incomplete_response"))
        self.assertEqual((budget.requests, len(requests)), (1, 1))

    def test_read_result_404_is_a_bounded_failure_not_a_missing_report_claim(self):
        body = b"not found"
        http, budget, requests = _http_for(FakeResponse(body, status=404, content_length=str(len(body))))
        with self.assertRaises(deploy.DeployFailure) as caught:
            deploy.read_result(http, NONCE)
        self.assertEqual(caught.exception.kind, "readback_unavailable")
        self.assertNotIn("missing", str(caught.exception))
        self.assertEqual((budget.requests, len(requests)), (1, 1))

    def test_http_sanitizes_incomplete_read_exception(self):
        http, budget, _ = _http_for(FakeResponse(b"", error=http_client.IncompleteRead(PRIVATE_CANARY.encode())))
        with self.assertRaises(deploy.DeployFailure) as caught:
            deploy.read_result(http, NONCE)
        self.assertEqual(caught.exception.kind, "incomplete_response")
        self.assertNotIn(PRIVATE_CANARY, str(caught.exception))
        self.assertEqual(budget.requests, 1)

    def test_result_limit_is_enforced_before_reading_oversize_response(self):
        body = b"x" * (deploy.MAX_RESULT_BYTES + 1)
        response = FakeResponse(body, content_length=str(len(body)))
        http, budget, _ = _http_for(response)
        with self.assertRaises(deploy.DeployFailure) as caught:
            deploy.read_result(http, NONCE)
        self.assertEqual(caught.exception.kind, "response_size_limit")
        self.assertEqual(budget.requests, 1)
        self.assertEqual(len(response.body), len(body))

    def test_upload_and_readback_uses_exact_bytes(self):
        body = b"exact\x00artifact\n"
        device_files = {}
        requests = []
        class RoutedConnection:
            def __init__(self):
                self.request_data = None

            def request(self, method, path, *, body=None, headers=None):
                self.request_data = (method, path, body, headers)
                requests.append(self.request_data)

            def getresponse(self):
                method, path, posted, _headers = self.request_data
                if method == "GET" and path == "/api/files?path=%2Finbox":
                    payload = b'{"path":"/inbox","entries":[]}'
                    return FakeResponse(payload, content_length=str(len(payload)))
                if method == "POST" and path.startswith("/api/files/upload?path="):
                    device_files["/nand/inbox/probe.bin"] = posted
                    payload = b'{"ok":true}'
                    return FakeResponse(payload, content_length=str(len(payload)))
                if method == "GET" and path == "/files/inbox/probe.bin":
                    payload = device_files["/nand/inbox/probe.bin"]
                    return FakeResponse(payload, content_length=str(len(payload)))
                raise AssertionError("unexpected mocked HTTP route")

            def close(self):
                pass

        http = deploy.CompleteDeviceHTTP(FakeBudget(), lambda *args, **kwargs: RoutedConnection())

        class JournalStub:
            def post_before(self, label, posted):
                return {"label": label}

            def post_accepted(self, item):
                pass

            def post_verified(self, item):
                pass

            def update(self, **kwargs):
                pass

        journal = JournalStub()
        deploy._upload_and_readback(
            http, journal, label="probe", device_path="/nand/inbox/probe.bin",
            parent_path="/nand/inbox", name="probe.bin", body=body,
        )
        self.assertEqual(device_files["/nand/inbox/probe.bin"], body)
        self.assertEqual([request[0] for request in requests], ["GET", "POST", "GET"])


class OwnedProbeDeployBoundaryTests(unittest.TestCase):
    def test_remote_namespace_collisions_stop_preflight(self):
        for collision_path, listing in (
            ("app", {"loom_slot_" + NONCE: {"is_dir": True}}),
            ("inbox", {"s_" + NONCE + "-result.json": {"is_dir": False}}),
        ):
            with self.subTest(collision_path=collision_path):
                def fake_listing(_http, path, _stage):
                    if path == "/nand":
                        return {"apps": {"is_dir": True}, "inbox": {"is_dir": True}}
                    if path == "/nand/apps":
                        return listing if collision_path == "app" else {}
                    return listing if collision_path == "inbox" else {}

                with patch.object(deploy.transport, "_verify_device_status"), patch.object(
                    deploy, "_listing", side_effect=fake_listing
                ):
                    with self.assertRaises(deploy.DeployFailure) as caught:
                        deploy._remote_preflight(object(), NONCE)
                self.assertEqual(caught.exception.kind, "remote_artifact_collision")

    def _run_deploy_with_patches(self, root: Path, fail_label: str | None = None):
        # Production rejects non-canonical roots; macOS temp paths can contain
        # /var -> /private/var aliases, so keep this fixture canonical too.
        root = root.resolve()
        ep04 = root / "EP04"
        session = ep04 / "2026-10-22-ep04-owned-probe-deploy-test"
        (session / "代码证据").mkdir(parents=True)
        (session / "日志").mkdir()
        nonce = NONCE
        pending = deploy._canonical_sentinel(nonce, "PENDING")
        artifacts = {
            "launcher.json": b"launcher",
            "scripts/diagnose.lua": b"diagnostic",
            "slot.pending.json": pending,
        }

        class Renderer:
            @staticmethod
            def render(value):
                self.assertEqual(value, nonce)
                return artifacts

            @staticmethod
            def pending_bytes(value):
                return deploy._canonical_sentinel(value, "PENDING")

            @staticmethod
            def app_path(value):
                return "/nand/apps/loom_slot_" + value

            @staticmethod
            def binding_path(value):
                return "/nand/inbox/s_" + value + "-binding.json"

            @staticmethod
            def result_path(value):
                return "/nand/inbox/s_" + value + "-result.json"

        events = []

        class JournalStub:
            def __init__(self, _path):
                pass

            def update(self, **kwargs):
                events.append(("journal", kwargs))

        class BudgetStub:
            def __init__(self, *, session):
                self.session = session
                self.requests = 0

        def mkdir_stub(_http, _journal, *, label, **_kwargs):
            events.append(("mkdir", label))
            if fail_label == label:
                deploy._fail(label, "mocked_step_failure")

        def upload_stub(_http, _journal, *, label, **_kwargs):
            events.append(("upload", label))
            if fail_label == label:
                deploy._fail(label, "mocked_step_failure")

        patches = (
            patch.object(deploy, "EP04", ep04),
            patch.object(deploy, "_validate_recording"),
            patch.object(deploy, "_load_renderer", return_value=Renderer()),
            patch.object(deploy, "_validate_reviewed_inputs", return_value=(artifacts, "a" * 64)),
            patch.object(deploy, "_load_private_binding", return_value=PRIVATE_CANARY.encode("ascii")),
            patch.object(deploy, "Journal", JournalStub),
            patch.object(deploy, "OwnedRequestBudget", BudgetStub),
            patch.object(deploy, "CompleteDeviceHTTP", return_value=object()),
            patch.object(deploy, "_remote_preflight"),
            patch.object(deploy, "_mkdir", side_effect=mkdir_stub),
            patch.object(deploy, "_upload_and_readback", side_effect=upload_stub),
        )
        with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6], patches[7], patches[8], patches[9], patches[10]:
            try:
                result = deploy.deploy(session, nonce)
            except deploy.DeployFailure as error:
                return events, None, error
        return events, result, None

    def test_deploy_upload_order_is_launcher_last_and_execution_remains_disabled(self):
        with tempfile.TemporaryDirectory() as temporary:
            events, result, error = self._run_deploy_with_patches(Path(temporary))
        self.assertNotIn(PRIVATE_CANARY, repr([events, result, error]))
        if error is not None:
            self.fail(f"unexpected DeployFailure before successful deployment: {error.stage}/{error.kind}")
        if not isinstance(result, dict):
            self.fail(f"deploy did not return its success contract: {type(result).__name__}")
        labels = [value for kind, value in events if kind == "upload"]
        self.assertEqual(labels, ["diagnostic_script", "private_binding", "pending_result_slot", "launcher"])
        self.assertEqual(result["phase"], "slot_uploaded_not_run")
        self.assertEqual(result["writes_verified"], 6)
        self.assertEqual(result["diagnostic"], "not_run")
        self.assertEqual(result["validator"], "not_run")
        self.assertEqual(result["runtime"], "not_run")
        self.assertEqual(result["restart"], "not_run")

    def test_deploy_stops_immediately_after_any_failed_directory_or_file_stage(self):
        stages = [
            ("app_directory", "mkdir"),
            ("scripts_directory", "mkdir"),
            ("diagnostic_script", "upload"),
            ("private_binding", "upload"),
            ("pending_result_slot", "upload"),
            ("launcher", "upload"),
        ]
        for index, (failed_label, failed_kind) in enumerate(stages):
            with self.subTest(failed_label=failed_label), tempfile.TemporaryDirectory() as temporary:
                events, result, error = self._run_deploy_with_patches(Path(temporary), fail_label=failed_label)
            if error is None:
                self.fail(f"expected stage failure for {failed_label}, but deploy returned success")
            self.assertNotIn(PRIVATE_CANARY, repr([events, error]))
            self.assertEqual(error.stage, failed_label, f"unexpected failure stage/kind: {error.stage}/{error.kind}")
            self.assertEqual(error.kind, "mocked_step_failure", f"unexpected failure stage/kind: {error.stage}/{error.kind}")
            actual_stages = [(kind, value) for kind, value in events if kind in {"mkdir", "upload"}]
            expected_stages = [(kind, label) for label, kind in stages[:index + 1]]
            self.assertEqual(actual_stages, expected_stages, f"failure: {error.stage}/{error.kind}")
            self.assertIsNone(result)
            self.assertEqual(actual_stages[-1][0], failed_kind)

    def test_per_request_budget_rechecks_gate_and_enforces_count_deadline(self):
        budget = deploy.OwnedRequestBudget(Path("/unused"), started=0)
        with patch.object(deploy.time, "monotonic", return_value=1), patch.object(deploy, "_validate_recording") as gate:
            for _ in range(deploy.TOTAL_REQUESTS):
                budget.before_request()
            self.assertEqual(gate.call_count, deploy.TOTAL_REQUESTS)
            self.assertTrue(all(call.kwargs["minimum_remaining"] == deploy.RECORDING_MARGIN_SECONDS for call in gate.call_args_list))
            with self.assertRaises(deploy.DeployFailure) as caught:
                budget.before_request()
        self.assertEqual(caught.exception.kind, "request_limit_exceeded")

        expired = deploy.OwnedRequestBudget(Path("/unused"), started=0)
        with patch.object(deploy.time, "monotonic", return_value=deploy.TOTAL_SECONDS), patch.object(
            deploy, "_validate_recording"
        ) as gate:
            with self.assertRaises(deploy.DeployFailure) as caught:
                expired.before_request()
        self.assertEqual(caught.exception.kind, "total_deadline_exceeded")
        gate.assert_not_called()

    def test_recording_gate_requires_matching_setup_and_explicit_device_permission(self):
        config = {
            "camera_source": "quicktime_window",
            "preserve_screen_source": True,
            "seconds": 120,
            "device_requests_allowed": True,
        }
        now = datetime.now(timezone.utc)
        formal = {
            "requested_seconds": 120,
            "screen_launch_at": (now - timedelta(seconds=3)).isoformat(),
            "camera_launch_at": (now - timedelta(seconds=2)).isoformat(),
            "both_ready_at": (now - timedelta(seconds=1)).isoformat(),
            "task_started_at": (now - timedelta(milliseconds=500)).isoformat(),
        }

        def verify(state_config, setup_config, recordings):
            with tempfile.TemporaryDirectory() as temporary:
                session = Path(temporary)
                (session / "setup.json").write_text(json.dumps(setup_config), encoding="utf-8")
                (session / "session.json").write_text(json.dumps({
                    "status": "recording", "camera_source": "quicktime_window",
                    "config": state_config, "recordings": recordings,
                }), encoding="utf-8")
                with patch.object(deploy.transport, "validate_recording_gate"):
                    deploy._validate_recording(session)

        verify(dict(config), dict(config), {"formal": formal})
        for state_config, setup_config, recordings in (
            ({**config, "device_requests_allowed": False}, {**config, "device_requests_allowed": False}, {"formal": formal}),
            (dict(config), {**config, "seconds": 121}, {"formal": formal}),
            (dict(config), dict(config), []),
            (
                dict(config), dict(config),
                {"formal": {**formal, "task_started_at": (now - timedelta(seconds=1.5)).isoformat()}},
            ),
        ):
            with self.subTest(recordings=recordings, setup=setup_config):
                with self.assertRaises(deploy.DeployFailure):
                    verify(state_config, setup_config, recordings)

    def test_start_gate_requires_full_request_window_plus_recording_margin(self):
        config = {
            "camera_source": "quicktime_window",
            "preserve_screen_source": True,
            "seconds": deploy.TOTAL_SECONDS + deploy.RECORDING_MARGIN_SECONDS + 2,
            "device_requests_allowed": True,
        }
        now = datetime.now(timezone.utc)
        formal = {
            "requested_seconds": config["seconds"],
            "screen_launch_at": (now - timedelta(seconds=3)).isoformat(),
            "camera_launch_at": (now - timedelta(seconds=2)).isoformat(),
            "both_ready_at": (now - timedelta(seconds=1)).isoformat(),
            "task_started_at": (now - timedelta(milliseconds=500)).isoformat(),
        }
        with tempfile.TemporaryDirectory() as temporary:
            session = Path(temporary)
            (session / "setup.json").write_text(json.dumps(config), encoding="utf-8")
            (session / "session.json").write_text(json.dumps({
                "status": "recording", "camera_source": "quicktime_window",
                "config": config, "recordings": {"formal": formal},
            }), encoding="utf-8")
            with patch.object(deploy.transport, "validate_recording_gate"):
                with self.assertRaises(deploy.DeployFailure) as caught:
                    deploy._validate_recording(session)
        self.assertEqual(caught.exception.kind, "recording_budget_exhausted")

    def test_reviewed_input_paths_cannot_name_secrets(self):
        with self.assertRaises(deploy.DeployFailure) as caught:
            deploy._safe_relative_repo_file(".secrets/loader-binding.json")
        self.assertEqual(caught.exception.kind, "input_path_not_allowed")


if __name__ == "__main__":
    unittest.main()
