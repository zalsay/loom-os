"""Offline safety tests for the one-shot Mosaico Check deploy driver."""

import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mosaico_check_deploy as deploy
import mosaico_check_loader as check_loader


SOURCE_API_PATH = "/apps/example/one two three four five six seven eight.lua"


def manifest_for_excluded_source(*, file_record=None, entry=None):
    entry = entry or {
        "path": SOURCE_API_PATH,
        "is_dir": False,
        "size": 9,
        "excluded_reason": "name_uri_reserved_ascii",
        "traversable": True,
    }
    file_record = file_record or {
        "path": SOURCE_API_PATH,
        "size": entry["size"],
        "downloaded": False,
        "excluded_reason": "name_uri_reserved_ascii",
    }
    return {
        "result": "partial_due_to_unsupported_entries",
        "inventory_paths_and_sizes_stable": True,
        "inventory_scope_complete": True,
        "storage_base_path": "/nand",
        "data_directory": "DATA",
        "excluded_entry_counts": {"name_uri_reserved_ascii": 1},
        # `entries` deliberately has no `downloaded` field.
        "entries": [entry],
        "files": [file_record],
    }


class FakeResponse:
    def __init__(self, body=b"", status=200):
        self.status = status
        self.body = body

    def read(self, size=-1):
        return self.body if size < 0 else self.body[:size]


class FakeConnection:
    def __init__(self, owner):
        self.owner = owner
        self.request_data = None
        self.closed = False

    def request(self, method, path, *, body=None, headers=None):
        self.request_data = (method, path, body, headers)
        self.owner.requests.append(self.request_data)

    def getresponse(self):
        if self.owner.raise_on_response:
            raise TimeoutError("private path and body must not escape")
        if self.owner.handler is not None:
            return self.owner.handler(self.request_data)
        return self.owner.responses.pop(0)

    def close(self):
        self.closed = True


class FakeConnectionFactory:
    def __init__(self, responses=(), *, raise_on_response=False, handler=None):
        self.responses = list(responses)
        self.raise_on_response = raise_on_response
        self.handler = handler
        self.requests = []
        self.connections = []

    def __call__(self, _host, _port, *, timeout):
        self.timeout = timeout
        connection = FakeConnection(self)
        self.connections.append(connection)
        return connection


def json_response(value, status=200):
    return FakeResponse(json.dumps(value).encode("utf-8"), status)


class MosaicoCheckDeployTests(unittest.TestCase):
    def test_manifest_selects_entry_and_cross_checks_files_record(self):
        selected = deploy.select_excluded_check(manifest_for_excluded_source())
        self.assertEqual(selected.api_path, SOURCE_API_PATH)
        self.assertEqual(selected.device_path, "/nand" + SOURCE_API_PATH)
        self.assertEqual(selected.size, 9)
        self.assertEqual(selected.relative_parts[-1].count(" "), 7)

    def test_manifest_accepts_observed_source_size_but_rejects_over_128_kib(self):
        # Use the production partial-backup manifest shape: the excluded
        # inventory entry and its file record must agree exactly.
        observed = 90189
        selected = deploy.select_excluded_check(manifest_for_excluded_source(
            entry={
                "path": SOURCE_API_PATH,
                "is_dir": False,
                "size": observed,
                "excluded_reason": "name_uri_reserved_ascii",
                "traversable": True,
            },
        ))
        self.assertEqual(selected.size, observed)

        too_large = manifest_for_excluded_source(entry={
            "path": SOURCE_API_PATH,
            "is_dir": False,
            "size": deploy.SOURCE_MAX_BYTES + 1,
            "excluded_reason": "name_uri_reserved_ascii",
            "traversable": True,
        })
        with self.assertRaises(deploy.DeployFailure) as raised:
            deploy.select_excluded_check(too_large)
        self.assertEqual(raised.exception.kind, "excluded_entry_not_supported")

    def test_remote_read_response_budget_supports_full_128_kib_source(self):
        body = b"x" * deploy.SOURCE_MAX_BYTES
        http = deploy.DeviceHTTP(FakeConnectionFactory([FakeResponse(body)]))
        self.assertEqual(deploy._read_remote(
            http,
            "/nand/inbox/source-export.bin",
            "export_readback",
            limit=deploy.SOURCE_MAX_BYTES,
        ), body)

        too_large = deploy.DeviceHTTP(FakeConnectionFactory([
            FakeResponse(b"x" * (deploy.SOURCE_MAX_BYTES + 1)),
        ]))
        with self.assertRaises(deploy.DeployFailure) as raised:
            deploy._read_remote(
                too_large,
                "/nand/inbox/source-export.bin",
                "export_readback",
                limit=deploy.SOURCE_MAX_BYTES,
            )
        self.assertEqual(raised.exception.kind, "response_size_limit")

    def test_remote_read_default_api_response_budget_stays_64_kib(self):
        http = deploy.DeviceHTTP(FakeConnectionFactory([
            FakeResponse(b"x" * (deploy.RESPONSE_MAX_BYTES + 1)),
        ]))
        with self.assertRaises(deploy.DeployFailure) as raised:
            deploy._read_remote(http, "/nand/inbox/small.lua", "small_read")
        self.assertEqual(raised.exception.kind, "response_size_limit")

    def test_manifest_rejects_downloaded_or_mismatched_exclusion_record(self):
        cases = (
            {"downloaded": True},
            {"downloaded": False, "sha256": "a" * 64},
            {"downloaded": False, "partial_download": True},
            {"downloaded": False, "size": 10},
        )
        for replacement in cases:
            with self.subTest(record=replacement):
                record = {
                    "path": SOURCE_API_PATH,
                    "size": 9,
                    "downloaded": False,
                    "excluded_reason": "name_uri_reserved_ascii",
                }
                record.update(replacement)
                with self.assertRaises(deploy.DeployFailure):
                    deploy.select_excluded_check(manifest_for_excluded_source(file_record=record))

    def test_manifest_requires_single_supported_file_and_file_cross_reference(self):
        manifest = manifest_for_excluded_source()
        manifest["entries"].append({
            "path": "/another/unsupported",
            "is_dir": False,
            "size": 1,
            "excluded_reason": "name_uri_reserved_ascii",
            "traversable": True,
        })
        with self.assertRaises(deploy.DeployFailure):
            deploy.select_excluded_check(manifest)

        manifest = manifest_for_excluded_source()
        manifest["files"] = []
        with self.assertRaises(deploy.DeployFailure):
            deploy.select_excluded_check(manifest)

    def test_source_path_is_mapped_from_api_root_to_nand_without_data_prefix(self):
        self.assertEqual(deploy._api_path("/nand"), "/")
        self.assertEqual(deploy._api_path("/nand/apps/check.lua"), "/apps/check.lua")
        with self.assertRaises(deploy.DeployFailure):
            deploy._api_path("/apps/check.lua")

        factory = FakeConnectionFactory([json_response({
            "path": "/",
            "entries": [{"name": "apps", "path": "/apps", "is_dir": True}],
        })])
        listing = deploy._listing(deploy.DeviceHTTP(factory), "/nand", "root_preflight")
        self.assertEqual(listing["apps"]["is_dir"], True)
        self.assertEqual(factory.requests[0][1], "/api/files?path=%2F")

    def test_recording_gate_requires_formal_started_recording_timestamps(self):
        with tempfile.TemporaryDirectory() as temporary:
            session = Path(temporary)
            evidence = session / "session.json"
            evidence.write_text(json.dumps({
                "status": "recording",
                "recordings": {"formal": {
                    "both_ready_at": "2026-10-20T10:00:00+00:00",
                    "task_started_at": "2026-10-20T10:00:01+00:00",
                }},
            }), encoding="utf-8")
            deploy.validate_recording_gate(session)

            state = json.loads(evidence.read_text(encoding="utf-8"))
            state["status"] = "media-validated"
            evidence.write_text(json.dumps(state), encoding="utf-8")
            with self.assertRaises(deploy.DeployFailure):
                deploy.validate_recording_gate(session)

    def test_excluded_file_remains_absent_from_private_data_backup(self):
        selected = deploy.select_excluded_check(manifest_for_excluded_source())
        with tempfile.TemporaryDirectory() as temporary:
            backup = Path(temporary)
            data = backup / "DATA"
            data.mkdir(mode=0o700)
            data.chmod(0o700)
            deploy._verify_excluded_source_absent(backup, selected)
            self.assertFalse((data / Path(*selected.relative_parts)).exists())

            target = data / Path(*selected.relative_parts)
            target.parent.mkdir(parents=True, mode=0o700)
            target.write_bytes(b"must remain a real export")
            with self.assertRaises(deploy.DeployFailure):
                deploy._verify_excluded_source_absent(backup, selected)

    def test_old_check_hash_must_match_before_private_preservation(self):
        original = b"old-check"
        with tempfile.TemporaryDirectory() as temporary:
            backup = Path(temporary)
            backup.chmod(0o700)
            with patch.object(deploy, "CHECK_BYTES", len(original)), patch.object(
                deploy, "CHECK_SHA256", deploy.sha256(original)
            ):
                with self.assertRaises(deploy.DeployFailure):
                    deploy._save_old_check(backup, b"wrong")
                self.assertFalse((backup / "check-entry-before.lua").exists())
                deploy._save_old_check(backup, original)
            saved = backup / "check-entry-before.lua"
            self.assertEqual(saved.read_bytes(), original)
            self.assertEqual(saved.stat().st_mode & 0o777, 0o600)

    def test_remote_preflight_never_reads_the_excluded_source_path(self):
        check_body = b"current-check"
        validator_body = b"current-validator"
        responses = [
            json_response({"path": "/inbox", "entries": []}),
            json_response({"path": "/inbox/r_2679edd93d70", "entries": [
                {"name": "v.lua", "path": "/inbox/r_2679edd93d70/v.lua", "is_dir": False},
            ]}),
            FakeResponse(validator_body),
            json_response({"path": "/apps/loom_check_2b46639ae17e/scripts", "entries": [
                {"name": "check.lua", "path": "/apps/loom_check_2b46639ae17e/scripts/check.lua", "is_dir": False},
            ]}),
            FakeResponse(check_body),
        ]
        factory = FakeConnectionFactory(responses)
        with patch.object(deploy, "CHECK_BYTES", len(check_body)), patch.object(
            deploy, "CHECK_SHA256", deploy.sha256(check_body)
        ), patch.object(deploy, "VALIDATOR_BYTES", len(validator_body)), patch.object(
            deploy, "VALIDATOR_SHA256", deploy.sha256(validator_body)
        ):
            result = deploy._preflight_remote(deploy.DeviceHTTP(factory))
        self.assertEqual(result, (check_body, validator_body))
        self.assertFalse(any(SOURCE_API_PATH in request[1] for request in factory.requests))
        self.assertEqual(
            [request[0] for request in factory.requests],
            ["GET", "GET", "GET", "GET", "GET"],
        )

    def test_deploy_performs_three_one_shot_posts_without_tools_dir_or_source_get(self):
        source_manifest = manifest_for_excluded_source()
        old_check = check_loader.CHECK_SOURCE.read_bytes()
        validator = check_loader.VALIDATOR_SOURCE.read_bytes()
        self.assertEqual(len(old_check), deploy.CHECK_BYTES)
        self.assertEqual(deploy.sha256(old_check), deploy.CHECK_SHA256)
        self.assertEqual(len(validator), deploy.VALIDATOR_BYTES)
        self.assertEqual(deploy.sha256(validator), deploy.VALIDATOR_SHA256)

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            session = root / "session"
            evidence = session / "代码证据"
            logs = session / "日志"
            secrets = root / ".secrets"
            for directory in (session, evidence, logs, secrets):
                directory.mkdir(mode=0o700)
                directory.chmod(0o700)
            (session / "session.json").write_text(json.dumps({
                "status": "recording",
                "recordings": {"formal": {
                    "both_ready_at": "2026-10-20T10:00:00+00:00",
                    "task_started_at": "2026-10-20T10:00:01+00:00",
                }},
            }), encoding="utf-8")
            tools = root / "tools"
            tools.mkdir(mode=0o700)
            tools.chmod(0o700)
            exporter = (Path(__file__).resolve().parents[1] / "mosaico_lua_backup_export.lua").read_bytes()
            (tools / "mosaico_lua_backup_export.lua").write_bytes(exporter)

            class FakeBackup:
                MANIFEST_NAME = "backup-manifest.json"
                REPO = root

                def __init__(self, session_id, *, repo):
                    self.backup_dir = repo / ".secrets" / "mosaico-backups" / session_id
                    self.repo = repo

                def run(self):
                    backup_root = self.backup_dir.parent
                    backup_root.mkdir(mode=0o700)
                    backup_root.chmod(0o700)
                    self.backup_dir.mkdir(mode=0o700)
                    self.backup_dir.chmod(0o700)
                    data = self.backup_dir / "DATA"
                    data.mkdir(mode=0o700)
                    data.chmod(0o700)
                    manifest = dict(source_manifest)
                    manifest.update({
                        "session_id": deploy.SESSION_ID,
                        "format": "mosaico-data-visible-backup-v1",
                        "read_only": True,
                    })
                    manifest_path = self.backup_dir / self.MANIFEST_NAME
                    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
                    manifest_path.chmod(0o600)
                    return 1

            stored = {}
            loader_body = None
            requests = []
            check_api = "/apps/loom_check_2b46639ae17e/scripts/check.lua"
            validator_api = "/inbox/r_2679edd93d70/v.lua"
            batch_api = "/inbox/b_2679edd93d70-"

            def listing(path, entries):
                return json_response({"path": path, "entries": entries})

            def entry(name, parent, is_dir):
                return {"name": name, "path": parent.rstrip("/") + "/" + name, "is_dir": is_dir}

            def handle(request):
                nonlocal loader_body
                method, path, body, _headers = request
                requests.append(request)
                if method == "POST":
                    api_target = parse_qs(urlsplit(path).query)["path"][0]
                    stored[api_target] = body
                    if api_target == check_api:
                        loader_body = body
                    return json_response({"ok": True})

                if path == "/api/files?path=%2F":
                    return listing("/", [entry("inbox", "/", True), entry("apps", "/", True)])
                if path == "/api/files?path=%2Fapps":
                    return listing("/apps", [entry("loom_check_2b46639ae17e", "/apps", True)])
                if path == "/api/files?path=%2Finbox":
                    return listing("/inbox", [])
                if path == "/api/files?path=%2Finbox%2Fr_2679edd93d70":
                    return listing("/inbox/r_2679edd93d70", [entry("v.lua", "/inbox/r_2679edd93d70", False)])
                if path == "/files" + validator_api:
                    return FakeResponse(validator)
                if path == "/api/files?path=%2Fapps%2Floom_check_2b46639ae17e%2Fscripts":
                    return listing("/apps/loom_check_2b46639ae17e/scripts", [entry("check.lua", "/apps/loom_check_2b46639ae17e/scripts", False)])
                if path == "/files" + check_api:
                    return FakeResponse(loader_body if loader_body is not None else old_check)
                if path.startswith("/files" + batch_api):
                    api_path = path[len("/files"):]
                    if api_path not in stored:
                        return FakeResponse(b"not found", 404)
                    return FakeResponse(stored[api_path])
                raise AssertionError("unexpected mocked route")

            factory = FakeConnectionFactory(handler=handle)
            actual_loader_module = check_loader
            fake_backup_module = SimpleNamespace(
                ReadOnlyBackup=FakeBackup,
                MANIFEST_NAME=FakeBackup.MANIFEST_NAME,
                REPO=root,
            )
            with patch.object(deploy, "REPO", root), patch.object(
                deploy, "SESSION_PATH", session
            ), patch.object(deploy, "_load_module", side_effect=lambda name, _path: actual_loader_module), patch.object(
                FakeBackup, "REPO", root
            ):
                result = deploy.deploy(session, backup_module=fake_backup_module, connection_factory=factory)

            posts = [request for request in requests if request[0] == "POST"]
            self.assertEqual(len(posts), 3)
            self.assertEqual(
                [parse_qs(urlsplit(request[1]).query)["path"][0] for request in posts],
                [batch_api + "exporter.lua", batch_api + "binding.json", check_api],
            )
            excluded_api_path = source_manifest["entries"][0]["path"]
            self.assertFalse(any(
                request[0] == "GET" and request[1] == "/files" + excluded_api_path
                for request in requests
            ))
            self.assertFalse(any("/tools" in request[1] for request in requests))
            self.assertEqual(result["phase"], "loader_uploaded_not_run")
            self.assertEqual(result["source_export"], "awaiting_physical_loader_run")
            binding = (root / ".secrets" / "mosaico-backups" / deploy.SESSION_ID / "loader-binding.json").read_text(encoding="utf-8")
            self.assertIn("/nand" + excluded_api_path, binding)
            self.assertFalse((evidence / "check-binding.json").exists())
            journal = json.loads((logs / deploy.LOG_NAME).read_text(encoding="utf-8"))
            self.assertEqual(journal["phase"], "loader_uploaded_not_run")
            self.assertEqual(len(journal["post_attempts"]), 3)
            self.assertTrue(all(item["state"] == "accepted" for item in journal["post_attempts"]))

    def test_ambiguous_post_is_not_retried_and_journal_stays_attempted_unknown(self):
        secret_path = "/nand/private/hidden source.bin"
        with tempfile.TemporaryDirectory() as temporary:
            journal_path = Path(temporary) / "journal.json"
            journal = deploy.Journal(journal_path)
            factory = FakeConnectionFactory(raise_on_response=True)
            http = deploy.DeviceHTTP(factory)
            with self.assertRaises(deploy.DeployFailure) as caught:
                deploy._post_once(http, journal, "binding", "/nand/inbox/batch/binding.json", secret_path.encode())

            persisted = json.loads(journal_path.read_text(encoding="utf-8"))
            self.assertEqual(len(factory.requests), 1)
            self.assertEqual(factory.requests[0][0], "POST")
            self.assertEqual(persisted["post_attempts"][0]["state"], "attempted_unknown")
            self.assertTrue(persisted["device_mutated"])
            self.assertEqual(caught.exception.kind, "transport_failure")
            self.assertNotIn(secret_path, journal_path.read_text(encoding="utf-8"))
            self.assertNotIn(secret_path, str(caught.exception))


if __name__ == "__main__":
    unittest.main()
