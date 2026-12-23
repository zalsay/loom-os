"""Host contract tests for the one-shot Loom storage owner; no device access."""
from pathlib import Path
import argparse
import hashlib
import json
import subprocess
import tempfile
import time

PROJECT = Path(__file__).resolve().parents[1]
SCENARIOS = ('happy', 'empty_path', 'relative_path', 'parent_path',
             'missing_handle', 'space_failure', 'invalid_space',
             'duplicate_init', 'failure_no_retry', 'path_contract')
SOURCES = (
    'components/loom_storage/loom_storage.c',
    'components/loom_storage/include/loom_storage.h',
    'components/loom_storage/CMakeLists.txt',
    'tests/test_storage.c',
    'tests/storage_shim/esp_err.h',
    'tests/storage_shim/claw_paths.h',
    'tests/storage_shim/esp_board_manager.h',
    'tools/verify_storage.py',
)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    started = time.monotonic()
    report = dict(passed=False, device_requests=0, scenarios=[], runtime_ready=False,
                  deployment_ready=False, source_sha256={})
    with args.output.open('x') as stream:
        try:
            report['source_sha256'] = {name: sha(PROJECT / name) for name in SOURCES}
            with tempfile.TemporaryDirectory(prefix='loom-storage-host-') as temporary:
                binary = Path(temporary) / 'test-storage'
                command = [
                    '/usr/bin/clang', '-std=c11', '-Wall', '-Wextra', '-Werror',
                    '-fsanitize=address,undefined', '-g',
                    '-I' + str(PROJECT / 'tests/storage_shim'),
                    '-I' + str(PROJECT / 'components/loom_storage/include'),
                    str(PROJECT / 'components/loom_storage/loom_storage.c'),
                    str(PROJECT / 'tests/test_storage.c'), '-o', str(binary),
                ]
                compiled = subprocess.run(command, text=True, capture_output=True,
                                          timeout=30)
                report['compile'] = dict(exit=compiled.returncode,
                                         output=compiled.stdout + compiled.stderr)
                if compiled.returncode != 0:
                    raise RuntimeError('host storage compile failed')
                for scenario in SCENARIOS:
                    result = subprocess.run([str(binary), scenario], text=True,
                                            capture_output=True, timeout=3)
                    receipt = dict(exit=result.returncode,
                                   output=result.stdout + result.stderr)
                    report.setdefault('receipts', {})[scenario] = receipt
                    if result.returncode != 0 or result.stdout != f'PASS {scenario}\n':
                        raise RuntimeError(f'storage scenario failed: {scenario}')
                    report['scenarios'].append(scenario)
            report['sources_unchanged'] = {
                name: sha(PROJECT / name) for name in SOURCES
            } == report['source_sha256']
            report['passed'] = report['sources_unchanged'] and tuple(report['scenarios']) == SCENARIOS
        except Exception as error:
            report.update(exception_class=type(error).__name__, detail=str(error))
        report['seconds'] = round(time.monotonic() - started, 6)
        json.dump(report, stream, ensure_ascii=False, indent=2)
    print('STORAGE OFFLINE PASS=' + str(report['passed']) + '; RUNTIME_NOT_READY; DEVICE0')
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
