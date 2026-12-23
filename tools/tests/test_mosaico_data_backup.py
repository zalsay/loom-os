"""Offline safety tests for the Mosaico DATA backup tool."""

import json
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mosaico_data_backup as backup


class FakeSocket:
    def settimeout(self, _timeout):
        pass


class FakeResponse:
    def __init__(self, status=200, body=b""):
        self.status = status
        self.body = body
        self.offset = 0

    def read1(self, size):
        chunk = self.body[self.offset:self.offset + size]
        self.offset += len(chunk)
        return chunk


class FakeConnection:
    def __init__(self, responses, host, port, timeout):
        self.responses = responses
        self.host = host
        self.port = port
        self.timeout = timeout
        self.sock = FakeSocket()
        self.requests = []
        self.closed = False

    def request(self, method, path, headers):
        self.requests.append((method, path, headers))

    def getresponse(self):
        return self.responses.pop(0)

    def close(self):
        self.closed = True


class FakeHTTP:
    def __init__(self, responses):
        self.responses = list(responses)
        self.connections = []

    def __call__(self, host, port, timeout):
        connection = FakeConnection(self.responses, host, port, timeout)
        self.connections.append(connection)
        return connection


def json_response(value, status=200):
    return FakeResponse(status, json.dumps(value, ensure_ascii=False).encode("utf-8"))


class MosaicoDataBackupTests(unittest.TestCase):
    def make_backup(self, http, repo="/tmp/fake-repo"):
        return backup.ReadOnlyBackup(
            "2026-10-20-ep04-deploy-backup-test",
            repo=repo,
            connection_factory=http,
        )

    def test_utf8_segment_is_unsupported_not_percent_encoded(self):
        name = "课堂配置.json"
        self.assertEqual(backup.ReadOnlyBackup._download_name_reason(name), "name_non_ascii_utf8")
        self.assertIsNone(backup.ReadOnlyBackup._query_name_reason(name))
        self.assertEqual(backup.quote(name, safe=""), "%E8%AF%BE%E5%A0%82%E9%85%8D%E7%BD%AE.json")

    def test_uri_reserved_and_percent_are_unsupported(self):
        for name, reason in (
            ("a%b", "name_percent"),
            ("a?b", "name_uri_reserved_ascii"),
            ("a#b", "name_uri_reserved_ascii"),
            ("a&b", "name_uri_reserved_ascii"),
        ):
            with self.subTest(reason=reason):
                self.assertEqual(backup.ReadOnlyBackup._download_name_reason(name), reason)

    def test_separators_dot_segments_and_controls_fail_closed(self):
        cases = (
            ("a/b", "name_path_separator"),
            ("a\\b", "name_path_separator"),
            ("..", "name_dot_segment"),
            ("name..json", "name_dotdot_substring"),
            ("a\x00b", "name_control_character"),
            ("a\x1fb", "name_control_character"),
            ("a\x7fb", "name_control_character"),
        )
        for name, reason in cases:
            with self.subTest(reason=reason):
                self.assertEqual(backup.ReadOnlyBackup._download_name_reason(name), reason)

    def test_directory_listing_skips_unsupported_name_without_leaking_name(self):
        http = FakeHTTP([json_response({"path": "/", "entries": [
            {"name": "课堂.json", "path": "/课堂.json", "is_dir": False, "size": 12},
        ]})])
        worker = self.make_backup(http)
        worker.stage = "inventory_first_pass"
        entries = worker._list_directory("/", count_exclusions=True)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["excluded_reason"], "name_non_ascii_utf8")
        self.assertEqual(worker.excluded_counts, {"name_non_ascii_utf8": 1})
        self.assertNotIn("课堂", repr(worker.excluded_counts))

    def test_directory_name_with_slash_or_percent_is_rejected_not_walked(self):
        for name, reason in (("a/b", "name_path_separator"), ("a%b", "name_percent")):
            http = FakeHTTP([json_response({"path": "/", "entries": [
                {"name": name, "path": "/" + name, "is_dir": True, "size": 0},
            ]})])
            worker = self.make_backup(http)
            worker.stage = "inventory_first_pass"
            entries = worker._list_directory("/", count_exclusions=True)
            self.assertEqual(entries[0]["excluded_reason"], reason)

    def test_download_route_rejects_percent_encoded_utf8(self):
        worker = self.make_backup(FakeHTTP([]))
        worker.stage = "download"
        with self.assertRaises(backup.BackupFailure) as caught:
            worker._request("GET", "/files/%E8%AF%BE%E5%A0%82.json", 1024)
        self.assertEqual(caught.exception.kind, "route_invalid")

    def test_request_allows_only_fixed_get_routes(self):
        http = FakeHTTP([FakeResponse(200, b"{}")])
        worker = self.make_backup(http)
        worker.stage = "preflight"
        self.assertEqual(worker._request("GET", "/api/status", 128), b"{}")
        self.assertEqual(http.connections[0].requests[0][0], "GET")
        for method, path in (
            ("POST", "/api/status"),
            ("GET", "http://10.0.0.129/api/status"),
            ("GET", "/api/restart"),
            ("GET", "/files/../private"),
        ):
            with self.subTest(path=path):
                with self.assertRaises(backup.BackupFailure):
                    worker._request(method, path, 128)

    def test_authentication_failure_is_distinct_and_closes_connection(self):
        http = FakeHTTP([json_response({}, status=401)])
        worker = self.make_backup(http)
        worker.stage = "status_preflight"
        with self.assertRaises(backup.AuthenticationRequired):
            worker._request("GET", "/api/status", 128)
        self.assertTrue(http.connections[0].closed)

    def test_session_id_cannot_escape_destination(self):
        for value in ("../escape", "/absolute", "2026-10-20-../x", "2026-10-20-test%2f"):
            with self.subTest(value_type=type(value).__name__):
                with self.assertRaises(ValueError):
                    backup.ReadOnlyBackup(value, repo="/tmp/fake-repo", connection_factory=FakeHTTP([]))

    def test_http_transport_records_fixed_host_port_timeout_and_no_redirect(self):
        http = FakeHTTP([FakeResponse(302, b"redirect")])
        worker = self.make_backup(http)
        worker.stage = "preflight"
        with self.assertRaises(backup.BackupFailure) as caught:
            worker._request("GET", "/api/status", 128)
        self.assertEqual(caught.exception.kind, "unexpected_http_status")
        connection = http.connections[0]
        self.assertEqual((connection.host, connection.port), (backup.DEVICE_HOST, backup.DEVICE_PORT))
        self.assertLessEqual(connection.timeout, backup.REQUEST_TIMEOUT_SECONDS)
        self.assertTrue(connection.closed)

    def test_local_destination_uses_exclusive_nofollow_files_and_private_modes(self):
        with tempfile.TemporaryDirectory(dir="/private/tmp") as directory:
            repo = Path(directory) / "repo"
            repo.mkdir()
            (repo / ".secrets").mkdir(mode=0o700)
            http = FakeHTTP([])
            worker = self.make_backup(http, repo=repo)
            worker._make_private_destination()
            self.assertEqual(worker.backup_dir.stat().st_mode & 0o777, 0o700)
            self.assertEqual(worker.data_dir.stat().st_mode & 0o777, 0o700)
            local = worker.data_dir / "file.txt"
            local.symlink_to("/tmp/should-not-be-opened")
            http = FakeHTTP([FakeResponse(200, b"")])
            worker.connection_factory = http
            with self.assertRaises(backup.BackupFailure) as caught:
                worker._download_one({"path": "/file.txt", "size": 0})
            self.assertEqual(caught.exception.kind, "FileExistsError")
            self.assertTrue(http.connections[0].closed)
            self.assertEqual(local.readlink(), Path("/tmp/should-not-be-opened"))

    def test_existing_destination_is_neither_written_nor_overwritten(self):
        with tempfile.TemporaryDirectory(dir="/private/tmp") as directory:
            repo = Path(directory) / "repo"
            repo.mkdir()
            secrets = repo / ".secrets"
            secrets.mkdir(mode=0o700)
            root = secrets / "mosaico-backups"
            root.mkdir(mode=0o700)
            destination = root / "2026-10-20-ep04-deploy-backup-test"
            destination.mkdir(mode=0o700)
            marker = destination / "user-file"
            marker.write_text("untouched", encoding="utf-8")
            worker = self.make_backup(FakeHTTP([]), repo=repo)
            worker.backup_dir = destination
            with self.assertRaises(backup.BackupFailure) as caught:
                worker._make_private_destination()
            self.assertEqual(caught.exception.kind, "destination_already_exists")
            self.assertFalse(worker.destination_created)
            self.assertEqual(marker.read_text(encoding="utf-8"), "untouched")
            self.assertFalse((destination / backup.MANIFEST_NAME).exists())

    def test_repo_ancestor_symlink_fails_closed_without_touching_target(self):
        with tempfile.TemporaryDirectory(dir="/private/tmp") as directory:
            root = Path(directory)
            actual_repo = root / "actual"
            actual_repo.mkdir()
            (actual_repo / ".secrets").mkdir(mode=0o700)
            repo_link = root / "repo-link"
            repo_link.symlink_to(actual_repo, target_is_directory=True)
            worker = self.make_backup(FakeHTTP([]), repo=repo_link)
            with self.assertRaises(backup.BackupFailure) as caught:
                worker._make_private_destination()
            self.assertEqual(caught.exception.kind, "repo_ancestor_type_invalid")
            self.assertFalse((actual_repo / ".secrets" / "mosaico-backups").exists())

    def test_preflight_failure_does_not_create_manifest_or_destination(self):
        http = FakeHTTP([json_response({}, status=401)])
        with tempfile.TemporaryDirectory(dir="/private/tmp") as directory:
            repo = Path(directory) / "repo"
            repo.mkdir()
            (repo / ".secrets").mkdir(mode=0o700)
            worker = self.make_backup(http, repo=repo)
            with redirect_stdout(StringIO()):
                result = worker.run()
            self.assertEqual(result, 1)
            self.assertFalse(worker.destination_created)
            self.assertFalse((repo / ".secrets" / "mosaico-backups").exists())

    def test_inventory_records_and_public_summary_are_aggregate(self):
        http = FakeHTTP([json_response({"path": "/", "entries": [
            {"name": "课堂.json", "path": "/课堂.json", "is_dir": False, "size": 12},
        ]})])
        worker = self.make_backup(http)
        worker.stage = "inventory_first_pass"
        worker.inventory = worker._list_directory("/", count_exclusions=True)
        worker._make_private_destination = lambda: None
        worker.backup_dir = Path("/tmp/unused")
        worker.data_dir = Path("/tmp/unused/DATA")
        worker._write_manifest = lambda *_args, **_kwargs: None
        self.assertEqual(worker.excluded_counts, {"name_non_ascii_utf8": 1})
        self.assertNotIn("课堂", json.dumps(worker.excluded_counts, ensure_ascii=False))

    def test_diagnostic_mode_only_emits_aggregate_counts_and_fails_closed(self):
        http = FakeHTTP([
            json_response({"ip": backup.DEVICE_HOST, "storage_base_path": "/nand"}),
            json_response({"path": "/", "entries": [
                {"name": "课堂.json", "path": "/课堂.json", "is_dir": False, "size": 12},
            ]}),
        ])
        with tempfile.TemporaryDirectory(dir="/private/tmp") as directory:
            repo = Path(directory) / "repo"
            repo.mkdir()
            (repo / ".secrets").mkdir(mode=0o700)
            worker = self.make_backup(http, repo=repo)
            output = StringIO()
            with redirect_stdout(output):
                result = worker.run(diagnose_only=True)
            self.assertEqual(result, 1)
            self.assertIn('"name_non_ascii_utf8": 1', output.getvalue())
            self.assertNotIn("课堂", output.getvalue())
            self.assertFalse((repo / ".secrets" / "mosaico-backups").exists())

    def test_partial_backup_saves_safe_ascii_but_returns_failure_and_private_manifest(self):
        http = FakeHTTP([
            json_response({"ip": backup.DEVICE_HOST, "storage_base_path": "/nand"}),
            json_response({"path": "/", "entries": [
                {"name": "safe.txt", "path": "/safe.txt", "is_dir": False, "size": 4},
                {"name": "课堂.json", "path": "/课堂.json", "is_dir": False, "size": 12},
            ]}),
            FakeResponse(200, b"safe"),
            json_response({"path": "/", "entries": [
                {"name": "safe.txt", "path": "/safe.txt", "is_dir": False, "size": 4},
                {"name": "课堂.json", "path": "/课堂.json", "is_dir": False, "size": 12},
            ]}),
        ])
        with tempfile.TemporaryDirectory(dir="/private/tmp") as directory:
            repo = Path(directory) / "repo"
            repo.mkdir()
            secrets = repo / ".secrets"
            secrets.mkdir(mode=0o700)
            worker = self.make_backup(http, repo=repo)
            output = StringIO()
            with redirect_stdout(output):
                result = worker.run()
            self.assertEqual(result, 1)
            self.assertEqual((worker.data_dir / "safe.txt").read_bytes(), b"safe")
            manifest_path = worker.backup_dir / backup.MANIFEST_NAME
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(manifest["result"], "partial_due_to_unsupported_entries")
            self.assertEqual(manifest["failure_type"], "unsupported_or_unseen_entries")
            self.assertEqual(manifest["excluded_entry_counts"], {"name_non_ascii_utf8": 1})
            self.assertIn("课堂", manifest_path.read_text(encoding="utf-8"))
            self.assertNotIn("课堂", output.getvalue())
            self.assertEqual(manifest_path.stat().st_mode & 0o777, 0o600)

    def test_complete_backup_returns_success_with_stable_inventory_and_hash(self):
        http = FakeHTTP([
            json_response({"ip": backup.DEVICE_HOST, "storage_base_path": "/nand"}),
            json_response({"path": "/", "entries": [
                {"name": "safe.txt", "path": "/safe.txt", "is_dir": False, "size": 4},
            ]}),
            FakeResponse(200, b"safe"),
            json_response({"path": "/", "entries": [
                {"name": "safe.txt", "path": "/safe.txt", "is_dir": False, "size": 4},
            ]}),
        ])
        with tempfile.TemporaryDirectory(dir="/private/tmp") as directory:
            repo = Path(directory) / "repo"
            repo.mkdir()
            (repo / ".secrets").mkdir(mode=0o700)
            worker = self.make_backup(http, repo=repo)
            output = StringIO()
            with redirect_stdout(output):
                result = worker.run()
            self.assertEqual(result, 0)
            self.assertEqual((worker.data_dir / "safe.txt").read_bytes(), b"safe")
            manifest = json.loads((worker.backup_dir / backup.MANIFEST_NAME).read_text(encoding="utf-8"))
            self.assertEqual(manifest["result"], "read_only_backup_complete_for_visible_inventory")
            self.assertTrue(manifest["inventory_paths_and_sizes_stable"])
            self.assertEqual(manifest["excluded_entry_counts"], {})
            self.assertIn('"files_verified": 1', output.getvalue())

    def test_important_config_is_fetched_again_and_hash_verified(self):
        config_body = b'{"safe":true}\n'
        http = FakeHTTP([
            json_response({"ip": backup.DEVICE_HOST, "storage_base_path": "/nand"}),
            json_response({"path": "/", "entries": [
                {"name": "state.json", "path": "/state.json", "is_dir": False, "size": len(config_body)},
            ]}),
            FakeResponse(200, config_body),
            json_response({"path": "/", "entries": [
                {"name": "state.json", "path": "/state.json", "is_dir": False, "size": len(config_body)},
            ]}),
            FakeResponse(200, config_body),
        ])
        with tempfile.TemporaryDirectory(dir="/private/tmp") as directory:
            repo = Path(directory) / "repo"
            repo.mkdir()
            (repo / ".secrets").mkdir(mode=0o700)
            worker = self.make_backup(http, repo=repo)
            with redirect_stdout(StringIO()):
                result = worker.run()
            self.assertEqual(result, 0)
            manifest = json.loads((worker.backup_dir / backup.MANIFEST_NAME).read_text(encoding="utf-8"))
            self.assertEqual(manifest["important_config_second_hash_count"], 1)
            self.assertEqual(len(http.connections), 5)


if __name__ == "__main__":
    unittest.main()
