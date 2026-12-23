"""Offline package contract fixtures, not firmware or hardware acceptance."""
import hashlib
import io
import json
from pathlib import Path
import shlex
import struct
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools'))
import native_bundle as bundle


def partition_fixture():
    rows = b''.join(struct.pack('<HBBII16sI', 0x50aa, typ, sub, offset, size,
                               name.encode(), 0) for name, typ, sub, offset, size in bundle.LAYOUT)
    return (rows+b'\xeb\xeb'+b'\xff'*14+hashlib.md5(rows).digest()).ljust(3072, b'\xff')


def app_fixture():
    image = bytearray(288)
    image[0] = 0xe9
    struct.pack_into('<H', image, 12, 32)
    struct.pack_into('<I', image, 32, 0xabcd5432)
    image[48:53] = b'0.1.0'
    image[80:89] = b'loom_idea'
    return bytes(image)


class BundleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='loom-bundle-test-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.app = self.root/'ota_0.bin'
        self.table = self.root/'partition-table.bin'
        self.path = self.root/'test.irisfw'
        self.app.write_bytes(app_fixture())
        self.table.write_bytes(partition_fixture())
        manifest = dict(schema='esp-iris-system-update/0.2', release='0.1.0',
                        minimum_recovery_version='0.2.0', target=dict(chip_id=32, flash_size=16*1024*1024),
                        components=[dict(id=1, kind='partition_table', target_offset=0x8000, file=self.table.name),
                                    dict(id=2, kind='application', target_offset=0x210000, file=self.app.name)])
        bundle.official_tools().build_system_update_bundle(self.path, manifest, self.root)

    def verify(self):
        return bundle.verify_bundle(self.path, self.app, self.table)

    def mutate(self, change):
        with zipfile.ZipFile(self.path) as archive:
            members = {n:archive.read(n) for n in archive.namelist()}
        manifest = json.loads(members['manifest.json'])
        change(manifest, members)
        members['manifest.json'] = json.dumps(manifest).encode()
        out = io.BytesIO()
        with zipfile.ZipFile(out, 'w') as archive:
            for name, data in members.items():
                archive.writestr(name, data)
        self.path.write_bytes(out.getvalue())

    def test_accept_official_unsigned_fixture(self):
        result = self.verify()
        self.assertTrue(result['payloads_byte_identical'])
        self.assertFalse(result['signature_verified'])
        self.assertFalse(result['deployment_ready'])

    def test_bad_project(self):
        self.app.write_bytes(app_fixture().replace(b'loom_idea', b'wrong_app'))
        with self.assertRaises(ValueError): self.verify()

    def test_bad_version(self):
        self.app.write_bytes(app_fixture().replace(b'0.1.0', b'9.9.9'))
        with self.assertRaises(ValueError): self.verify()

    def test_wrong_payload_even_with_valid_bundle(self):
        self.app.write_bytes(app_fixture()+b'x')
        with self.assertRaises(ValueError): self.verify()

    def test_tampered_archive_payload(self):
        self.mutate(lambda m, a: a.__setitem__('ota_0.bin', app_fixture()+b'x'))
        with self.assertRaises(ValueError): self.verify()

    def test_wrong_chip(self):
        self.mutate(lambda m, a: m['target'].__setitem__('chip_id', 9))
        with self.assertRaises(ValueError): self.verify()

    def test_wrong_flash(self):
        self.mutate(lambda m, a: m['target'].__setitem__('flash_size', 32*1024*1024))
        with self.assertRaises(ValueError): self.verify()

    def test_wrong_layout_digest(self):
        self.mutate(lambda m, a: m.__setitem__('target_layout_sha256', '0'*64))
        with self.assertRaises(ValueError): self.verify()

    def test_wrong_offset(self):
        self.mutate(lambda m, a: m['components'][1].__setitem__('target_offset', 0x220000))
        with self.assertRaises(ValueError): self.verify()

    def test_bootloader_kind(self):
        self.mutate(lambda m, a: m['components'][1].__setitem__('kind', 'bootloader'))
        with self.assertRaises(ValueError): self.verify()

    def test_data_kind(self):
        self.mutate(lambda m, a: m['components'][1].__setitem__('kind', 'data'))
        with self.assertRaises(ValueError): self.verify()

    def test_extra_member(self):
        self.mutate(lambda m, a: a.__setitem__('bootloader.bin', b'forbidden'))
        with self.assertRaises(ValueError): self.verify()

    def test_recovery_requirement(self):
        self.mutate(lambda m, a: m.__setitem__('minimum_recovery_version', '0.1.0'))
        with self.assertRaises(ValueError): self.verify()

    def test_layout_checksum(self):
        self.table.write_bytes(b'x'+partition_fixture()[1:])
        with self.assertRaises(ValueError): self.verify()

    def test_layout_abi_even_with_valid_md5(self):
        rows = bytearray(partition_fixture()[:256])
        rows[4] ^= 1
        data = bytes(rows)+b'\xeb\xeb'+b'\xff'*14+hashlib.md5(rows).digest()
        with self.assertRaises(ValueError): bundle.validate_layout(data)

    def test_layout_requires_checksum(self):
        with self.assertRaises(ValueError): bundle.validate_layout(partition_fixture()[:256])


class PlanTests(unittest.TestCase):
    def test_fixed_official_commands(self):
        output = bundle.native_build_v2.ROOT/'copis/执行记录/session with spaces/bundle-test-327'
        command, env, build = bundle.plan(output)
        parts = command[-1].split(' && ')
        self.assertEqual(shlex.split(parts[1]), ['idf.py', '-B', str(build), 'app', 'partition-table'])
        self.assertIn('prepare_system_update.py', shlex.split(parts[2])[2])
        self.assertIn('system_update_bundle.py', shlex.split(parts[3])[2])
        self.assertEqual(shlex.split(parts[4])[-1], str(output/'bundle-report.json'))
        self.assertNotIn('exec idf.py', command[-1])
        self.assertNotIn('iris_gateway.cli', command[-1])
        for forbidden in (' flash', ' monitor', ' recover', '--port', '--ui-apps', '--data'):
            self.assertNotIn(forbidden, command[-1])

    def test_invalid_output(self):
        for path in ('/tmp/bundle', bundle.PROJECT/'bad',
                     bundle.native_build_v2.ROOT/'执行记录/a/../bad',
                     bundle.native_build_v2.ROOT/'执行记录/bad name'):
            with self.subTest(path=path), self.assertRaises(ValueError): bundle.plan(path)

    def test_existing_build_is_not_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            build = root/'build'; build.mkdir()
            with mock.patch.object(bundle, 'plan', return_value=(['false'], {}, build)), mock.patch.object(bundle, 'run') as run:
                with self.assertRaises(FileExistsError): bundle.execute(root/'evidence', recording_deadline=1)
                run.assert_not_called()

    def test_existing_evidence_is_not_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with mock.patch.object(bundle, 'plan', return_value=(['false'], {}, root/'build')), mock.patch.object(bundle, 'run') as run:
                with self.assertRaises(FileExistsError): bundle.execute(root, recording_deadline=1)
                run.assert_not_called()

    def test_in_process_supervision_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with mock.patch.object(bundle, 'plan', return_value=(['false'], {}, root/'build')), mock.patch.object(bundle, 'run', return_value={'status':'succeeded'}) as run:
                bundle.execute(root/'evidence', recording_deadline=999, timeout=180)
                self.assertEqual(run.call_args.kwargs['recording_deadline'], 999)
                self.assertEqual(run.call_args.kwargs['reserve'], 15)


if __name__ == '__main__':
    unittest.main()
