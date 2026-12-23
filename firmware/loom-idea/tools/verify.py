"""Offline host behavior + actual upstream ABI compile; never contacts a device."""
from pathlib import Path
import argparse
import hashlib
import json
import subprocess
import tempfile
import time

PROJECT = Path(__file__).resolve().parents[1]
UPSTREAM = PROJECT / '.deps/esp-mosaico-utils-c5688aec14fa943ecd3813338cf9b7030dc03734'

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    started = time.monotonic()
    header = UPSTREAM / 'ESP-Iris/components/esp_iris/include/esp_iris.h'
    assert header.is_file(), 'Pinned real ESP-Iris header required'
    report = dict(device_requests=0, upstream_commit='c5688aec14fa943ecd3813338cf9b7030dc03734',
                  iris_header_sha256=hashlib.sha256(header.read_bytes()).hexdigest(),
                  firmware_build='not_run', package='not_built', runtime_on_device='not_tested')
    with tempfile.TemporaryDirectory(prefix='loom-idea-host-') as temporary:
        binary = Path(temporary) / 'control-test'
        command = ['/usr/bin/clang', '-std=c11', '-Wall', '-Wextra', '-Werror',
                   '-fsanitize=address,undefined', '-g',
                   '-I' + str(PROJECT / 'tests'),
                   '-I' + str(header.parent),
                   '-I' + str(PROJECT / 'components/loom_control/include'),
                   '-I' + str(PROJECT / 'main'),
                   str(PROJECT / 'components/loom_control/loom_control.c'),
                   str(PROJECT / 'main/loom_rpc.c'), str(PROJECT / 'tests/test_control.c'),
                   '-o', str(binary)]
        print('HOST COMPILE: real pinned esp_iris.h, ASan + UBSan', flush=True)
        compiled = subprocess.run(command, capture_output=True, text=True, timeout=30)
        print(compiled.stdout + compiled.stderr, flush=True)
        report['compile_exit'] = compiled.returncode
        if compiled.returncode == 0:
            result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30)
            print(result.stdout + result.stderr, flush=True)
            report.update(host_exit=result.returncode, host_output=result.stdout + result.stderr)
        report['pass'] = report.get('host_exit') == 0
    report['seconds'] = round(time.monotonic() - started, 3)
    report['source_sha256'] = {str(p.relative_to(PROJECT)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(PROJECT.rglob('*')) if p.is_file() and
        not any(part.startswith('.') or part in ('build', '__pycache__', 'managed_components')
                for part in p.relative_to(PROJECT).parts)}
    with args.output.open('x') as stream:
        json.dump(report, stream, indent=2, ensure_ascii=False)
    print('HOST_RESULT=' + str(report['pass']) + '; firmware/package/device acceptance NOT established', flush=True)
    return 0 if report['pass'] else 1

if __name__ == '__main__':
    raise SystemExit(main())
