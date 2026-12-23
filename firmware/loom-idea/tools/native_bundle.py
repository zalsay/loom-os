"""Offline diagnostic app bundle, never a device installer or Recovery build.

Uses the pinned official lightweight packager, not the Gateway server/CLI.
Unsigned local artifacts are intentional; no device trust policy is changed.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shlex
import struct
import sys
import zipfile

import native_build_v2
from supervise import run

PROJECT = native_build_v2.PROJECT
UPSTREAM = PROJECT/'.deps/esp-mosaico-utils-c5688aec14fa943ecd3813338cf9b7030dc03734'
IRIS_TOOLS = UPSTREAM/'ESP-Iris/components/esp_iris/tools'
RELEASE = '0.1.0'
APP_CAPACITY = 0xcf0000
LAYOUT = (
    ('otadata', 1, 0, 0x9000, 0x2000),
    ('phy_init', 1, 1, 0xb000, 0x1000),
    ('sysmeta', 1, 2, 0xc000, 0x14000),
    ('vibe_mode', 0, 0x20, 0x20000, 0x1c0000),
    ('coredump', 1, 3, 0x1e0000, 0x20000),
    ('nvs', 1, 2, 0x200000, 0x10000),
    ('main_app', 0, 0x10, 0x210000, APP_CAPACITY),
    ('ui_apps', 1, 0x40, 0xf00000, 0x100000),
)


def official_tools():
    if str(IRIS_TOOLS) not in sys.path:
        sys.path.insert(0, str(IRIS_TOOLS))
    from iris_gateway import system_update
    return system_update


def plan(output_directory):
    requested = Path(output_directory).absolute()
    if '..' in requested.parts or requested != requested.resolve():
        raise ValueError('Canonical evidence path without symlinks required')
    _, env, build = native_build_v2.plan(requested, 'app')
    python = str(Path(env['IDF_PYTHON_ENV_PATH'])/'bin/python')
    stage = build/'system-update-local'
    bundle = build/'loom_idea.irisfw'
    commands = [
        ['idf.py', '-B', str(build), 'app', 'partition-table'],
        [python, '-B', str(UPSTREAM/'mosaico-tools/tools/prepare_system_update.py'),
         '--partition-csv', str(PROJECT/'partitions.csv'),
         '--partition-table', str(build/'partition_table/partition-table.bin'),
         '--application', str(build/'loom_idea.bin'), '--stage-dir', str(stage),
         '--release', RELEASE],
        [python, '-B', str(IRIS_TOOLS/'system_update_bundle.py'), str(stage/'manifest.json'),
         '--component-root', str(stage), '--target-layout', str(build/'partition_table/partition-table.bin'),
         '--output', str(bundle)],
        [python, '-B', str(Path(__file__).resolve()), '--verify-build', str(build),
         '--report', str(requested/'bundle-report.json')],
    ]
    shell = 'source "$IDF_PATH/export.sh" && ' + ' && '.join(shlex.join(c) for c in commands)
    return ['/bin/bash', '--noprofile', '--norc', '-c', shell], env, build


def execute(output_directory, *, recording_deadline, timeout=180):
    command, env, build = plan(output_directory)
    if build.exists() or build.is_symlink():
        raise FileExistsError('New build required; no resumption or retry')
    output = Path(output_directory)
    output.mkdir(mode=0o700)
    return run(command, cwd=PROJECT, env=env, log_path=output/'build.log',
               receipt_path=output/'process-receipt.json', timeout=timeout,
               recording_deadline=recording_deadline, term_grace=3, kill_grace=3, reserve=15)


def validate_layout(data):
    """Require the exact retained ABI, checksum, and erased tail, not just a hash."""
    if not 32 <= len(data) <= 4096 or len(data) % 32:
        raise ValueError('Invalid partition table size')
    entries = []
    for offset in range(0, len(data), 32):
        row = data[offset:offset+32]
        if row[:2] == b'\xeb\xeb':
            if row[2:16] != b'\xff'*14 or row[16:] != hashlib.md5(data[:offset]).digest():
                raise ValueError('Partition MD5 mismatch')
            if data[offset+32:] != b'\xff'*(len(data)-offset-32):
                raise ValueError('Non-erased partition tail')
            if tuple(entries) != LAYOUT:
                raise ValueError('Unexpected retained partition ABI')
            return
        magic, typ, sub, address, size, label, flags = struct.unpack('<HBBII16sI', row)
        if magic != 0x50aa or flags != 0:
            raise ValueError('Invalid partition entry or flags')
        name = label.rstrip(b'\0').decode('ascii')
        entries.append((name, typ, sub, address, size))
    raise ValueError('Partition checksum missing')


def verify_bundle(bundle_path, application_path, partition_path):
    """Official loader plus strict local identity/ABI/payload equality checks.

    Descriptor inspection is not an ESP image checksum/boot health test. Actual
    image integrity must additionally be checked by esptool image-info offline.
    """
    from importlib.metadata import version
    official = official_tools()
    from iris_gateway.firmware import inspect_firmware_image
    app = Path(application_path).read_bytes()
    partition = Path(partition_path).read_bytes()
    validate_layout(partition)
    if not 1 <= len(app) <= APP_CAPACITY:
        raise ValueError('Application exceeds retained partition')
    firmware = inspect_firmware_image(app)
    if (firmware.chip_id, firmware.project_name, firmware.version) != (32, 'loom_idea', RELEASE):
        raise ValueError('Unexpected diagnostic application identity')
    bundle = official.load_system_update_bundle(Path(bundle_path))
    if (bundle.chip_id, bundle.flash_size, bundle.manifest.get('release'),
        bundle.manifest.get('minimum_recovery_version')) != (32, 16*1024*1024, RELEASE, '0.2.0'):
        raise ValueError('Unexpected bundle product identity')
    if bundle.signature or bundle.signature_verified or bundle.key_id is not None:
        raise ValueError('Only explicit unsigned local artifacts supported')
    expected = ((1, 'partition_table', 0x8000, 'partition-table.bin', partition.ljust(4096, b'\xff')),
                (2, 'application', 0x210000, 'ota_0.bin', app))
    if len(bundle.components) != len(expected):
        raise ValueError('Exactly partition table and application required')
    for component, (identifier, kind, offset, filename, payload) in zip(bundle.components, expected):
        if (component.id, component.kind.name.lower(), component.target_offset,
            component.filename, component.flags, component.data) != (identifier, kind, offset, filename, 0, payload):
            raise ValueError('Unexpected component or non-identical payload')
    with zipfile.ZipFile(bundle_path) as archive:
        if sorted(archive.namelist()) != ['manifest.json', 'ota_0.bin', 'partition-table.bin']:
            raise ValueError('Unexpected archive members')
    report = bundle.as_dict()
    report.update(application=firmware.as_dict(), bundle_sha256=hashlib.sha256(Path(bundle_path).read_bytes()).hexdigest(),
                  bundle_bytes=Path(bundle_path).stat().st_size, retained_layout_valid=True,
                  payloads_byte_identical=True, unsigned_local_only=True,
                  cryptography_version=version('cryptography'), device_requests=0,
                  deployment_ready=False, image_integrity='requires_separate_esptool_check')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-build', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    _, _, expected_build = plan(args.report.parent)
    if args.verify_build != expected_build or args.report.name != 'bundle-report.json':
        raise ValueError('Build/report path binding mismatch')
    if (expected_build/'bootloader/bootloader.bin').exists():
        raise ValueError('Unexpected bootloader generated in app-only build')
    report = verify_bundle(expected_build/'loom_idea.irisfw', expected_build/'loom_idea.bin',
                           expected_build/'partition_table/partition-table.bin')
    with args.report.open('x') as handle:
        json.dump(report, handle, indent=2)
        handle.write('\n')
    print('APP_ONLY_BUNDLE_VERIFIED; UNSIGNED_LOCAL; DEVICE0; RUNTIME_NOT_READY', flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
