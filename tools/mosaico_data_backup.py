"""Create a bounded, read-only backup of DATA exposed by the Mosaico file API.

This is not a NAND image. The HTTP API may omit protected files, and the
firmware's current download route cannot safely address every UTF-8 filename.
The script downloads only URI-unreserved ASCII path segments and reports
excluded names as aggregate reason counts on stdout. Detailed inventory data
is written only to the private manifest beneath .secrets/.
"""

from datetime import datetime, timezone
import hashlib
import http.client
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import time
from urllib.parse import parse_qs, quote


DEVICE_HOST = "10.0.0.129"
DEVICE_PORT = 80
TOTAL_BUDGET_SECONDS = 180
REQUEST_TIMEOUT_SECONDS = 4
LIST_RESPONSE_MAX_BYTES = 2 * 1024 * 1024
MAX_FILES = 2000
MAX_ENTRIES = 10000
MAX_FILE_BYTES = 32 * 1024 * 1024
MAX_TOTAL_BYTES = 128 * 1024 * 1024
MAX_DEPTH = 16
IMPORTANT_CONFIG_NAMES = {"config.json", "settings.json", "state.json", "control.json"}
DATA_DIR_NAME = "DATA"
MANIFEST_NAME = "backup-manifest.json"
SESSION_ID_PATTERN = re.compile(r"\A[0-9]{4}-[0-9]{2}-[0-9]{2}-[A-Za-z0-9][A-Za-z0-9._-]{0,79}\Z")
REPO = Path(__file__).resolve().parents[1]


class BackupFailure(Exception):
    """A safe, stable failure category; never includes a remote path."""

    def __init__(self, stage, kind):
        super().__init__(kind)
        self.stage = stage
        self.kind = kind


class AuthenticationRequired(BackupFailure):
    pass


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _json_no_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate_json_key")
        result[key] = value
    return result


class ReadOnlyBackup:
    def __init__(self, session_id, *, repo=REPO, connection_factory=None):
        if not isinstance(session_id, str) or not SESSION_ID_PATTERN.fullmatch(session_id):
            raise ValueError("invalid_session_id")
        self.session_id = session_id
        self.repo = Path(repo)
        self.backup_root = self.repo / ".secrets" / "mosaico-backups"
        self.backup_dir = self.backup_root / session_id
        self.destination_created = False
        self.connection_factory = connection_factory or http.client.HTTPConnection
        self.started = time.monotonic()
        self.stage = "preflight"
        self.data_dir = None
        self.inventory = []
        self.downloaded = []
        self.partial_downloads = {}
        self.excluded_counts = {}
        self.total_bytes = 0
        self.file_count = 0
        self.manifest_sha256 = None
        self.inventory_stable = False
        self.inventory_scope_complete = True
        self.important_hashes_verified = 0

    def _remaining(self):
        remaining = TOTAL_BUDGET_SECONDS - (time.monotonic() - self.started)
        if remaining <= 0:
            raise BackupFailure(self.stage, "total_deadline")
        return remaining

    @staticmethod
    def _query_path_reason(path):
        """Whether path can be unambiguously represented by the listing API."""
        if not isinstance(path, str) or not path.startswith("/"):
            return "path_shape_invalid"
        if path == "/":
            return None
        for segment in path[1:].split("/"):
            if segment in ("", ".", ".."):
                return "name_dot_or_empty_segment"
            if "/" in segment or "\\" in segment:
                return "name_path_separator"
            if "%" in segment:
                return "name_percent"
            if any(ord(ch) < 0x20 or ord(ch) == 0x7f for ch in segment):
                return "name_control_character"
        return None

    @staticmethod
    def _query_name_reason(name):
        if not isinstance(name, str) or not name:
            return "name_invalid"
        if name in (".", ".."):
            return "name_dot_segment"
        if ".." in name:
            return "name_dotdot_substring"
        if "/" in name or "\\" in name:
            return "name_path_separator"
        if "%" in name:
            return "name_percent"
        if any(ord(ch) < 0x20 or ord(ch) == 0x7f for ch in name):
            return "name_control_character"
        return None

    @classmethod
    def _download_name_reason(cls, name):
        """Whether a file path is safe for this firmware's raw-URI download route."""
        if not isinstance(name, str) or not name:
            return "name_invalid"
        if name in (".", ".."):
            return "name_dot_segment"
        if ".." in name:
            return "name_dotdot_substring"
        if "/" in name or "\\" in name:
            return "name_path_separator"
        if any(ord(ch) < 0x20 or ord(ch) == 0x7f for ch in name):
            return "name_control_character"
        if "%" in name:
            return "name_percent"
        if not name.isascii():
            return "name_non_ascii_utf8"
        if any(not (ch.isalnum() or ch in "-._~") for ch in name):
            return "name_uri_reserved_ascii"
        return None

    @classmethod
    def _download_path_reason(cls, path):
        if not isinstance(path, str) or not path.startswith("/"):
            return "path_shape_invalid"
        if path == "/":
            return "path_is_directory"
        for segment in path[1:].split("/"):
            reason = cls._download_name_reason(segment)
            if reason:
                return reason
        return None

    def _validate_route(self, path):
        if not isinstance(path, str) or not path.startswith("/") or "#" in path:
            raise BackupFailure(self.stage, "route_invalid")
        if path == "/api/status":
            return
        if path.startswith("/api/files?"):
            query = path[len("/api/files?"):]
            try:
                parsed = parse_qs(query, strict_parsing=True, keep_blank_values=True)
            except ValueError:
                raise BackupFailure(self.stage, "route_invalid") from None
            paths = parsed.get("path")
            if (
                set(parsed) != {"path"}
                or not isinstance(paths, list)
                or len(paths) != 1
                or self._query_path_reason(paths[0]) is not None
                or query != "path=" + quote(paths[0], safe="")
            ):
                raise BackupFailure(self.stage, "route_invalid")
            return
        if path.startswith("/files"):
            remote_path = path[len("/files"):]
            if (
                self._download_path_reason(remote_path) is not None
                or path != "/files" + quote(remote_path, safe="/")
            ):
                raise BackupFailure(self.stage, "route_invalid")
            return
        raise BackupFailure(self.stage, "route_not_allowed")

    def _request(self, method, path, limit):
        if method != "GET":
            raise BackupFailure(self.stage, "method_not_allowed")
        self._validate_route(path)
        remaining = self._remaining()
        connection = self.connection_factory(
            DEVICE_HOST,
            DEVICE_PORT,
            timeout=min(REQUEST_TIMEOUT_SECONDS, remaining),
        )
        try:
            connection.request("GET", path, headers={
                "Accept-Encoding": "identity",
                "Cache-Control": "no-cache",
                "Connection": "close",
            })
            remaining = self._remaining()
            if connection.sock is not None:
                connection.sock.settimeout(min(REQUEST_TIMEOUT_SECONDS, remaining))
            response = connection.getresponse()
            if response.status in (401, 403):
                raise AuthenticationRequired(self.stage, "authentication_required")
            if response.status != 200:
                raise BackupFailure(self.stage, "unexpected_http_status")

            chunks = []
            received = 0
            while True:
                remaining = self._remaining()
                if connection.sock is not None:
                    connection.sock.settimeout(min(REQUEST_TIMEOUT_SECONDS, remaining))
                chunk = response.read1(min(64 * 1024, limit + 1 - received))
                if not chunk:
                    break
                chunks.append(chunk)
                received += len(chunk)
                if received > limit:
                    raise BackupFailure(self.stage, "response_size_limit")
            return b"".join(chunks)
        except (AuthenticationRequired, BackupFailure):
            raise
        except Exception as error:
            raise BackupFailure(self.stage, type(error).__name__) from None
        finally:
            connection.close()

    def _get_json(self, path):
        body = self._request("GET", path, LIST_RESPONSE_MAX_BYTES)
        try:
            value = json.loads(body, object_pairs_hook=_json_no_duplicate_keys)
        except Exception as error:
            raise BackupFailure(self.stage, type(error).__name__) from None
        if not isinstance(value, dict):
            raise BackupFailure(self.stage, "json_shape_invalid")
        return value

    def _status_preflight(self):
        self.stage = "status_preflight"
        status = self._get_json("/api/status")
        if status.get("ip") != DEVICE_HOST or status.get("storage_base_path") != "/nand":
            raise BackupFailure(self.stage, "device_or_storage_mismatch")

    def _record_exclusion(self, reason):
        self.excluded_counts[reason] = self.excluded_counts.get(reason, 0) + 1

    def _list_directory(self, remote_dir, *, count_exclusions):
        route = "/api/files?path=" + quote(remote_dir, safe="")
        listing = self._get_json(route)
        if listing.get("path") != remote_dir or not isinstance(listing.get("entries"), list):
            raise BackupFailure(self.stage, "listing_shape_invalid")
        if len(listing["entries"]) > MAX_ENTRIES:
            raise BackupFailure(self.stage, "directory_entry_limit")

        entries = []
        seen_in_directory = set()
        for item in listing["entries"]:
            if not isinstance(item, dict):
                raise BackupFailure(self.stage, "entry_type_invalid")
            name = item.get("name")
            path = item.get("path")
            is_dir = item.get("is_dir")
            size = item.get("size")
            if not isinstance(name, str) or not name:
                raise BackupFailure(self.stage, "entry_name_invalid")
            expected_path = ("/" if remote_dir == "/" else remote_dir + "/") + name
            if not isinstance(path, str) or path != expected_path:
                raise BackupFailure(self.stage, "entry_path_invalid")
            if type(is_dir) is not bool:
                raise BackupFailure(self.stage, "entry_type_invalid")
            if type(size) is not int or size < 0:
                raise BackupFailure(self.stage, "entry_size_invalid")
            traversal_reason = self._query_name_reason(name) or self._query_path_reason(path)
            reason = traversal_reason
            if reason is None:
                reason = self._download_path_reason(path)
                if not is_dir and size > MAX_FILE_BYTES:
                    reason = "file_size_limit"

            if path in seen_in_directory:
                raise BackupFailure(self.stage, "entry_duplicate")
            seen_in_directory.add(path)
            if reason and count_exclusions:
                self._record_exclusion(reason)
            entries.append({
                "path": path,
                "is_dir": is_dir,
                "size": size,
                "excluded_reason": reason,
                "traversable": traversal_reason is None,
            })
        return entries

    @staticmethod
    def _inventory_signature(entries):
        return sorted(
            (
                entry["path"], entry["is_dir"], entry["size"],
                entry["excluded_reason"], entry["traversable"],
            )
            for entry in entries
        )

    def _walk_inventory(self, *, count_exclusions):
        found = []
        visited_paths = set()

        def walk(remote_dir, depth):
            if depth > MAX_DEPTH:
                raise BackupFailure(self.stage, "directory_depth_limit")
            for entry in self._list_directory(remote_dir, count_exclusions=count_exclusions):
                path = entry["path"]
                if path in visited_paths:
                    raise BackupFailure(self.stage, "duplicate_path")
                visited_paths.add(path)
                found.append(entry)
                if len(found) > MAX_ENTRIES:
                    raise BackupFailure(self.stage, "entry_count_limit")
                if entry["is_dir"]:
                    if not entry["traversable"]:
                        self.inventory_scope_complete = False
                    else:
                        walk(path, depth + 1)

        walk("/", 0)
        return found

    def _collect_inventory(self):
        self.stage = "inventory_first_pass"
        self.inventory = self._walk_inventory(count_exclusions=True)
        all_files = [entry for entry in self.inventory if not entry["is_dir"]]
        if len(all_files) > MAX_FILES:
            raise BackupFailure(self.stage, "file_count_limit")
        total = sum(entry["size"] for entry in all_files)
        if total > MAX_TOTAL_BYTES:
            raise BackupFailure(self.stage, "total_size_limit")
        self.file_count = len(all_files)
        self.total_bytes = total

    @staticmethod
    def _lstat_directory(path):
        try:
            info = path.lstat()
        except FileNotFoundError:
            return False
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
            raise BackupFailure("local_destination", "ancestor_type_invalid")
        if stat.S_IMODE(info.st_mode) != 0o700:
            raise BackupFailure("local_destination", "directory_mode_invalid")
        return True

    @staticmethod
    def _chmod_directory_private(path):
        flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        fd = os.open(path, flags)
        try:
            if not stat.S_ISDIR(os.fstat(fd).st_mode):
                raise BackupFailure("local_destination", "directory_type_invalid")
            os.fchmod(fd, 0o700)
        finally:
            os.close(fd)

    def _make_private_destination(self):
        self.stage = "local_destination"
        current = Path(self.repo.anchor)
        for segment in self.repo.parts[1:]:
            current = current / segment
            try:
                info = current.lstat()
            except OSError:
                raise BackupFailure(self.stage, "repo_ancestor_unavailable") from None
            if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
                raise BackupFailure(self.stage, "repo_ancestor_type_invalid")
        secrets_dir = self.repo / ".secrets"
        if not secrets_dir.is_dir() or secrets_dir.is_symlink():
            raise BackupFailure(self.stage, "private_parent_missing_or_unsafe")
        self._lstat_directory(secrets_dir)

        if not self._lstat_directory(self.backup_root):
            try:
                self.backup_root.mkdir(mode=0o700)
            except FileExistsError:
                raise BackupFailure(self.stage, "backup_root_race") from None
            self._chmod_directory_private(self.backup_root)
            self._lstat_directory(self.backup_root)
        try:
            self.backup_dir.mkdir(mode=0o700)
        except FileExistsError:
            raise BackupFailure(self.stage, "destination_already_exists") from None
        self.destination_created = True
        self._chmod_directory_private(self.backup_dir)
        self._lstat_directory(self.backup_dir)
        self.data_dir = self.backup_dir / DATA_DIR_NAME
        self.data_dir.mkdir(mode=0o700)
        self._chmod_directory_private(self.data_dir)
        self._lstat_directory(self.data_dir)

    def _local_relative(self, remote_path):
        if self.data_dir is None or self._download_path_reason(remote_path):
            raise BackupFailure(self.stage, "local_relative_path_invalid")
        relative = PurePosixPath(remote_path.lstrip("/"))
        if relative.is_absolute() or not relative.parts or any(part in ("", ".", "..") for part in relative.parts):
            raise BackupFailure(self.stage, "local_relative_path_invalid")
        return relative

    def _ensure_local_parent(self, remote_path):
        relative = self._local_relative(remote_path)
        current = self.data_dir
        for segment in relative.parts[:-1]:
            current = current / segment
            try:
                current.mkdir(mode=0o700)
            except FileExistsError:
                pass
            self._chmod_directory_private(current)
            self._lstat_directory(current)
        return current / relative.parts[-1]

    def _create_local_directory(self, remote_path):
        if remote_path == "/":
            return
        relative = self._local_relative(remote_path)
        current = self.data_dir
        for segment in relative.parts:
            current = current / segment
            try:
                current.mkdir(mode=0o700)
            except FileExistsError:
                pass
            self._chmod_directory_private(current)
            self._lstat_directory(current)

    def _download_one(self, entry):
        self.stage = "download"
        remote_path = entry["path"]
        local_path = self._ensure_local_parent(remote_path)
        route = "/files" + quote(remote_path, safe="/")
        self._validate_route(route)

        remaining = self._remaining()
        connection = self.connection_factory(
            DEVICE_HOST,
            DEVICE_PORT,
            timeout=min(REQUEST_TIMEOUT_SECONDS, remaining),
        )
        digest = hashlib.sha256()
        size = 0
        fd = None
        local_file_created = False
        try:
            connection.request("GET", route, headers={
                "Accept-Encoding": "identity",
                "Cache-Control": "no-cache",
                "Connection": "close",
            })
            remaining = self._remaining()
            if connection.sock is not None:
                connection.sock.settimeout(min(REQUEST_TIMEOUT_SECONDS, remaining))
            response = connection.getresponse()
            if response.status in (401, 403):
                raise AuthenticationRequired(self.stage, "authentication_required")
            if response.status != 200:
                raise BackupFailure(self.stage, "unexpected_http_status")

            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
            if hasattr(os, "O_NOFOLLOW"):
                flags |= os.O_NOFOLLOW
            try:
                fd = os.open(local_path, flags, 0o600)
                os.fchmod(fd, 0o600)
                local_file_created = True
            except Exception as error:
                raise BackupFailure(self.stage, type(error).__name__) from None
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise BackupFailure(self.stage, "local_file_type_invalid")

            with os.fdopen(fd, "wb", closefd=True) as output:
                fd = None
                while True:
                    remaining = self._remaining()
                    if connection.sock is not None:
                        connection.sock.settimeout(min(REQUEST_TIMEOUT_SECONDS, remaining))
                    chunk = response.read1(min(64 * 1024, entry["size"] + 1 - size))
                    if not chunk:
                        break
                    size += len(chunk)
                    if size > entry["size"] or size > MAX_FILE_BYTES:
                        raise BackupFailure(self.stage, "download_size_exceeded")
                    output.write(chunk)
                    digest.update(chunk)
                output.flush()
                os.fsync(output.fileno())
            if size != entry["size"]:
                raise BackupFailure(self.stage, "download_size_mismatch")
        except (AuthenticationRequired, BackupFailure):
            if local_file_created:
                self.partial_downloads[remote_path] = {"size": size, "sha256": digest.hexdigest()}
            raise
        except Exception as error:
            if local_file_created:
                self.partial_downloads[remote_path] = {"size": size, "sha256": digest.hexdigest()}
            raise BackupFailure(self.stage, type(error).__name__) from None
        finally:
            if fd is not None:
                os.close(fd)
            connection.close()

        self.downloaded.append({"path": remote_path, "size": size, "sha256": digest.hexdigest()})

    def _download_inventory(self):
        self.stage = "download"
        for entry in self.inventory:
            if entry["excluded_reason"]:
                continue
            if entry["is_dir"]:
                self._create_local_directory(entry["path"])
            else:
                self._download_one(entry)

    def _second_inventory(self):
        self.stage = "inventory_second_pass"
        before = self._inventory_signature(self.inventory)
        found = self._walk_inventory(count_exclusions=False)
        if before != self._inventory_signature(found):
            raise BackupFailure(self.stage, "inventory_changed")
        self.inventory_stable = True

    def _verify_important_config_files(self):
        self.stage = "important_config_hashes"
        expected = {
            record["path"]: record["sha256"]
            for record in self.downloaded
            if PurePosixPath(record["path"]).name.casefold() in IMPORTANT_CONFIG_NAMES
        }
        for remote_path, expected_hash in expected.items():
            body = self._request("GET", "/files" + quote(remote_path, safe="/"), MAX_FILE_BYTES)
            if hashlib.sha256(body).hexdigest() != expected_hash:
                raise BackupFailure(self.stage, "important_config_hash_mismatch")
            self.important_hashes_verified += 1

    def _write_manifest(self, outcome, failure=None):
        if self.backup_dir is None:
            return
        self.stage = "manifest_write"
        verified_by_path = {item["path"]: item for item in self.downloaded}
        files = []
        for entry in self.inventory:
            if entry["is_dir"]:
                continue
            record = verified_by_path.get(entry["path"])
            item = {
                "path": entry["path"],
                "size": entry["size"],
                "downloaded": record is not None,
            }
            if entry["excluded_reason"]:
                item["excluded_reason"] = entry["excluded_reason"]
            if record is not None:
                item["sha256"] = record["sha256"]
            elif entry["path"] in self.partial_downloads:
                partial = self.partial_downloads[entry["path"]]
                item["partial_download"] = True
                item["partial_size"] = partial["size"]
                item["partial_sha256"] = partial["sha256"]
            files.append(item)
        manifest = {
            "format": "mosaico-data-visible-backup-v1",
            "session_id": self.session_id,
            "created_at": _now(),
            "device_host": DEVICE_HOST,
            "device_port": DEVICE_PORT,
            "storage_base_path": "/nand",
            "result": outcome,
            "whole_DATA_completeness": "not_provable_from_HTTP_file_API",
            "scope_note": "Only API-enumerated and URI-addressable files are included under DATA/.",
            "data_directory": DATA_DIR_NAME,
            "inventory_paths_and_sizes_stable": self.inventory_stable,
            "inventory_scope_complete": self.inventory_scope_complete,
            "excluded_entry_counts": dict(sorted(self.excluded_counts.items())),
            "important_config_second_hash_count": self.important_hashes_verified,
            "limits": {
                "total_budget_seconds": TOTAL_BUDGET_SECONDS,
                "max_files": MAX_FILES,
                "max_entries": MAX_ENTRIES,
                "max_file_bytes": MAX_FILE_BYTES,
                "max_total_bytes": MAX_TOTAL_BYTES,
                "max_depth": MAX_DEPTH,
            },
            "inventory_entry_count": len(self.inventory),
            "entries": [
                {
                    "path": entry["path"],
                    "is_dir": entry["is_dir"],
                    "size": entry["size"],
                    "excluded_reason": entry["excluded_reason"],
                    "traversable": entry["traversable"],
                }
                for entry in self.inventory
            ],
            "inventory_file_count": self.file_count,
            "verified_download_count": len(self.downloaded),
            "verified_download_bytes": sum(item["size"] for item in self.downloaded),
            "files": files,
            "read_only": True,
            "failure_stage": failure.stage if failure else None,
            "failure_type": failure.kind if failure else None,
        }
        payload = (json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        fd = os.open(self.backup_dir / MANIFEST_NAME, flags, 0o600)
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as output:
            output.write(payload)
            output.flush()
            os.fsync(output.fileno())
        self.manifest_sha256 = hashlib.sha256(payload).hexdigest()

    def run(self, *, diagnose_only=False):
        failure = None
        outcome = "failed"
        try:
            self._status_preflight()
            self._collect_inventory()
            if diagnose_only:
                outcome = (
                    "inventory_diagnostic_incomplete"
                    if self.excluded_counts or not self.inventory_scope_complete
                    else "inventory_diagnostic_complete"
                )
                if self.excluded_counts or not self.inventory_scope_complete:
                    failure = BackupFailure("inventory_diagnostic", "unsupported_or_unseen_entries")
            else:
                self._make_private_destination()
                self._download_inventory()
                self._second_inventory()
                self._verify_important_config_files()
                outcome = "read_only_backup_complete_for_visible_inventory"
                if self.excluded_counts or not self.inventory_scope_complete:
                    outcome = "partial_due_to_unsupported_entries"
                    failure = BackupFailure("inventory_scope", "unsupported_or_unseen_entries")
        except BackupFailure as error:
            failure = error
            outcome = "partial_or_failed"
        except KeyboardInterrupt:
            failure = BackupFailure(self.stage, "KeyboardInterrupt")
            outcome = "partial_or_failed"
        except Exception as error:
            failure = BackupFailure(self.stage, type(error).__name__)
            outcome = "partial_or_failed"
        finally:
            if self.destination_created and not diagnose_only:
                try:
                    self._write_manifest(outcome, failure)
                except Exception as error:
                    if failure is None:
                        failure = BackupFailure("manifest_write", type(error).__name__)
                        outcome = "partial_or_failed"

        # Do not print inventory paths, names, file contents, credentials, or
        # local backup paths. Detailed names exist only in the private manifest.
        summary = {
            "status": outcome,
            "failure_stage": failure.stage if failure else None,
            "failure_type": failure.kind if failure else None,
            "files_verified": len(self.downloaded),
            "bytes_verified": sum(item["size"] for item in self.downloaded),
            "excluded_entry_counts": dict(sorted(self.excluded_counts.items())),
            "manifest_sha256": self.manifest_sha256,
        }
        print(json.dumps(summary, sort_keys=True), flush=True)
        successful = (
            outcome == "read_only_backup_complete_for_visible_inventory"
            if not diagnose_only
            else outcome == "inventory_diagnostic_complete"
        )
        return 0 if successful else 1


def main(argv=None):
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session_id", help="unique local archive id, e.g. 2026-10-20-ep04-deploy-backup-55")
    parser.add_argument(
        "--diagnose",
        action="store_true",
        help="read API listings only and print aggregate unsupported-entry counts; do not create local files",
    )
    args = parser.parse_args(argv)
    return ReadOnlyBackup(args.session_id).run(diagnose_only=args.diagnose)


if __name__ == "__main__":
    raise SystemExit(main())
