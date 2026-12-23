import hashlib
import json
from pathlib import Path
import socket
import struct
import tempfile
import unittest
from unittest import mock

from tools import mosaico_legacy_layout as legacy


def metadata(rows=legacy.FIELD_ROWS):
    body = b"".join(struct.pack("<HBBII16sI", 0x50AA, kind, subtype, offset, size,
                                name.encode("ascii"), flags)
                    for name, kind, subtype, offset, size, flags in rows)
    body += b"\xeb\xeb" + b"\xff" * 14 + hashlib.md5(body).digest()
    return body + b"\xff" * (legacy.TABLE_BYTES - len(body))


class LegacyLayoutTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="mosaico-legacy-offline-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.net = mock.patch.object(socket.socket, "connect", side_effect=AssertionError("network forbidden"))
        self.net.start()
        self.addCleanup(self.net.stop)
        self.raw = metadata()
        self.rows = legacy.parse_table(self.raw)

    def private_metadata(self):
        folder = self.root / "private"
        folder.mkdir(mode=0o700)
        path = folder / "table.bin"
        path.write_bytes(self.raw)
        path.chmod(0o600)
        return path

    def candidate(self, files=None):
        folder = self.root / "build"
        folder.mkdir()
        if files is None:
            files = {"0x8000": "table.bin", "0x9000": "ota.bin", "0x210000": "app.bin"}
        for name in set(files.values()):
            if ".." not in name and not name.startswith("/") and "\\" not in name:
                target = folder / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(b"\xff" * (8192 if name == "ota.bin" else 3072))
        (folder / "flasher_args.json").write_text(json.dumps({
            "flash_files": files,
            "extra_esptool_args": {"before": "default-reset", "after": "hard-reset"},
        }))
        return folder

    def test_exact_snapshot_identity_and_six_rows(self):
        self.assertEqual(legacy.sha256(self.raw), legacy.FIELD_SHA256)
        self.assertEqual(legacy.verify_field_table(self.raw), self.rows)
        self.assertEqual(len(self.rows), 6)

    def test_wrong_length(self):
        for raw in (self.raw[:-1], self.raw + b"\xff", b"", bytearray(self.raw)):
            with self.subTest(length=len(raw)), self.assertRaises(legacy.PlanError):
                legacy.parse_table(raw)

    def test_corrupt_magic_and_md5(self):
        for position in (0, 200):
            raw = bytearray(self.raw)
            raw[position] ^= 1
            with self.subTest(position=position), self.assertRaises(legacy.PlanError):
                legacy.parse_table(bytes(raw))

    def test_missing_terminator_or_md5(self):
        for raw in (self.raw[:224] + b"\0" * (legacy.TABLE_BYTES - 224), b"\xff" * legacy.TABLE_BYTES):
            with self.assertRaises(legacy.PlanError):
                legacy.parse_table(raw)

    def test_reject_structurally_valid_changed_snapshot(self):
        rows = list(legacy.FIELD_ROWS)
        row = list(rows[-1])
        row[4] -= 4096
        rows[-1] = tuple(row)
        changed = metadata(rows)
        legacy.parse_table(changed)
        with self.assertRaisesRegex(legacy.PlanError, "not_session219"):
            legacy.verify_field_table(changed)

    def test_overlap_duplicate_flags_and_invalid_range(self):
        changes = [(1, 0, "nvs"), (1, 3, 0xF000), (5, 4, 0x1000000),
                   (0, 5, 8), (0, 4, 0), (3, 3, 0x21000), (0, 3, 0x9000)]
        for index, field, value in changes:
            rows = list(legacy.FIELD_ROWS)
            row = list(rows[index])
            row[field] = value
            rows[index] = tuple(row)
            with self.subTest(change=(index, field, value)), self.assertRaises(legacy.PlanError):
                legacy.parse_table(metadata(rows))

    def test_bad_label_padding(self):
        raw = bytearray(self.raw)
        raw[17] = 65  # non-NUL after nvs's NUL terminator
        with self.assertRaisesRegex(legacy.PlanError, "label"):
            legacy.parse_table(bytes(raw))

    def test_private_file_and_parent_modes(self):
        path = self.private_metadata()
        self.assertEqual(legacy.load_field_table(path), self.rows)
        path.chmod(0o644)
        with self.assertRaisesRegex(legacy.PlanError, "0600"):
            legacy.load_field_table(path)
        path.chmod(0o600)
        path.parent.chmod(0o755)
        with self.assertRaisesRegex(legacy.PlanError, "0700"):
            legacy.load_field_table(path)

    def test_metadata_symlink_and_parent_symlink(self):
        path = self.private_metadata()
        alias = self.root / "alias.bin"
        alias.symlink_to(path)
        with self.assertRaisesRegex(legacy.PlanError, "symlink"):
            legacy.load_field_table(alias)
        folder_alias = self.root / "alias"
        folder_alias.symlink_to(path.parent, target_is_directory=True)
        with self.assertRaisesRegex(legacy.PlanError, "symlink"):
            legacy.load_field_table(folder_alias / path.name)

    def test_candidate_detects_boot_table_and_nvs_erase_intersections(self):
        report = legacy.assess_candidate(self.candidate(), self.rows)
        table, ota, app = report["images"]
        self.assertEqual(table["intersects_field_regions"], ["retained_boot_prefix"])
        self.assertEqual(ota["intersects_field_regions"], ["retained_partition_table", "nvs"])
        self.assertEqual(app["intersects_field_regions"], ["factory"])
        self.assertFalse(report["usable_as_legacy_update"])

    def test_archived_artifact_supports_separate_manifest_and_image_root(self):
        build = self.candidate()
        manifest = self.root / "flasher_args.json"
        (build / "flasher_args.json").rename(manifest)
        report = legacy.assess_candidate(build, self.rows, flasher_args=manifest)
        self.assertEqual(len(report["images"]), 3)
        self.assertEqual(report["flasher_args_sha256"], legacy.sha256(manifest.read_bytes()))

    def test_sector_rounding_is_not_just_payload_range(self):
        build = self.candidate({"0x9fff": "one.bin"})
        (build / "one.bin").write_bytes(b"x")
        record = legacy.assess_candidate(build, self.rows)["images"][0]
        self.assertEqual((record["erase_start"], record["erase_end_exclusive"]), (0x9000, 0xA000))
        self.assertEqual(record["intersects_field_regions"], ["retained_partition_table"])

    def test_reject_path_traversal_absolute_and_empty_segments(self):
        build = self.candidate()
        for name in ("../x.bin", "/tmp/x.bin", "a//x.bin", "a/./x.bin", "C:\\x.bin"):
            (build / "flasher_args.json").write_text(json.dumps({"flash_files": {"0x20000": name}}))
            with self.subTest(name=name), self.assertRaises(legacy.PlanError):
                legacy.assess_candidate(build, self.rows)

    def test_reject_image_symlink(self):
        build = self.candidate()
        image = build / "app.bin"
        image.unlink()
        image.symlink_to(build / "ota.bin")
        with self.assertRaisesRegex(legacy.PlanError, "symlink"):
            legacy.assess_candidate(build, self.rows)

    def test_reject_duplicate_json_and_numeric_offset_aliases(self):
        build = self.candidate()
        args = build / "flasher_args.json"
        args.write_text('{"flash_files":{"0x8000":"table.bin","0x8000":"ota.bin"}}')
        with self.assertRaisesRegex(legacy.PlanError, "duplicate_json"):
            legacy.assess_candidate(build, self.rows)
        args.write_text(json.dumps({"flash_files": {"0x8000": "table.bin", "0x08000": "ota.bin"}}))
        with self.assertRaisesRegex(legacy.PlanError, "duplicate_numeric"):
            legacy.assess_candidate(build, self.rows)

    def test_reject_unbounded_or_empty_input(self):
        path = self.root / "empty"
        path.touch()
        with self.assertRaises(legacy.PlanError):
            legacy.regular_file(path, 1)
        path.write_bytes(b"xx")
        with self.assertRaises(legacy.PlanError):
            legacy.regular_file(path, 1)

    def test_reject_noncanonical_or_out_of_range_offset(self):
        build = self.candidate()
        for offset in ("-1", "65536", "0x1000000", "0x100000000", "0x-1"):
            (build / "flasher_args.json").write_text(json.dumps({"flash_files": {offset: "app.bin"}}))
            with self.subTest(offset=offset), self.assertRaises(legacy.PlanError):
                legacy.assess_candidate(build, self.rows)

    def test_generated_csv_and_config_match_field_not_current_bundle(self):
        csv = legacy.csv_text(self.rows)
        self.assertIn("factory,0x00,0x00,0x20000,0x7d0000,", csv)
        self.assertIn("system,0x01,0x83,0xb10000,0x2ee000,", csv)
        self.assertNotIn("vibe_mode", csv)
        self.assertIn("CONFIG_PARTITION_TABLE_OFFSET=0x9000", legacy.defaults_text())

    def test_bundle_is_exclusive_and_never_deployment_ready(self):
        plan = legacy.build_plan(self.rows, {})
        self.assertFalse(plan["deployment_ready"])
        self.assertFalse(plan["execution_authorized"])
        self.assertEqual(plan["flash_commands"], [])
        self.assertEqual(plan["device_operations"], 0)
        self.assertEqual([row["partition"] for row in plan["future_update_scope_after_all_gates"]],
                         ["factory", "ui_apps", "system"])
        folder = self.root / "review"
        outputs = legacy.write_review_bundle(folder, self.rows, plan)
        self.assertEqual(len(outputs), 3)
        self.assertEqual(folder.stat().st_mode & 0o777, 0o700)
        before = {path.name: path.read_bytes() for path in folder.iterdir()}
        for path in folder.iterdir():
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(legacy.sha256(path.read_bytes()), outputs[path.name])
        with self.assertRaises(FileExistsError):
            legacy.write_review_bundle(folder, self.rows, plan)
        self.assertEqual(before, {path.name: path.read_bytes() for path in folder.iterdir()})

    def test_reject_output_symlink_parent(self):
        alias = self.root / "alias"
        alias.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(legacy.PlanError):
            legacy.write_review_bundle(alias / "review", self.rows, {})

    def test_cli_failure_has_no_output_bundle_or_sensitive_path(self):
        path = self.private_metadata()
        path.chmod(0o644)
        with mock.patch("builtins.print") as output:
            result = legacy.main(["--metadata", str(path), "--candidate-build", str(self.root),
                                  "--output-dir", str(self.root / "output")])
        self.assertEqual(result, 1)
        self.assertNotIn(str(path), str(output.call_args))
        self.assertFalse((self.root / "output").exists())


if __name__ == "__main__":
    unittest.main()
