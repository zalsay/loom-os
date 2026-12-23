"""Compile/run the actual owner C policy once with ASan/UBSan; no device/backend."""
from pathlib import Path
import argparse
import hashlib
import json
import re
import subprocess
import tempfile
import time

PROJECT = Path(__file__).resolve().parents[1]
SOURCES = ('components/loom_owner/include/loom_owner.h', 'components/loom_owner/loom_owner.c',
           'components/loom_control/include/loom_control.h', 'tests/test_owner.c',
           'tools/verify_owner.py', 'components/loom_owner/CMakeLists.txt', 'OWNER.md')

def fingerprints():
    return {name: hashlib.sha256((PROJECT/name).read_bytes()).hexdigest() for name in SOURCES}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    # Reserve before compilation. Existing receipts must never allow a rerun.
    with args.output.open('x') as stream:
        report = dict(device_requests=0, backend_calls=0, runtime_verified=False,
                      deployment_ready=False, firmware_build='not_run', passed=False,
                      source_sha256=fingerprints())
        started = time.monotonic()
        try:
            with tempfile.TemporaryDirectory(prefix='loom-owner-host-') as temporary:
                binary = Path(temporary)/'owner-test'
                command = ['/usr/bin/clang', '-std=c11', '-Wall', '-Wextra', '-Werror',
                           '-fsanitize=address,undefined', '-g',
                           '-I'+str(PROJECT/'components/loom_owner/include'),
                           '-I'+str(PROJECT/'components/loom_control/include'),
                           str(PROJECT/'components/loom_owner/loom_owner.c'),
                           str(PROJECT/'tests/test_owner.c'), '-o', str(binary)]
                report['compile_command'] = command
                print('OWNER HOST COMPILE: actual C policy; ASan + UBSan; DEVICE0', flush=True)
                compiled = subprocess.run(command, capture_output=True, text=True, timeout=30)
                report.update(compile_exit=compiled.returncode, compile_output=compiled.stdout+compiled.stderr)
                print(report['compile_output'], flush=True)
                if compiled.returncode == 0:
                    result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=15)
                    report.update(host_exit=result.returncode, host_output=result.stdout+result.stderr)
                    print(report['host_output'], flush=True)
                    names = re.findall(r'^PASS ([a-z_]+)$', result.stdout, re.M)
                    report['scenarios'] = names
                    report['actual_tests'] = len(names)
                    report['passed'] = (result.returncode == 0 and len(names) == len(set(names)) == 24
                        and result.stdout.endswith('24 behavioral scenarios passed; pure owner policy, DEVICE0\n'))
                report['sources_unchanged'] = fingerprints() == report['source_sha256']
                report['passed'] = report['passed'] and report['sources_unchanged']
        except Exception as error:
            report.update(exception_class=type(error).__name__, detail=str(error))
        finally:
            report['seconds'] = round(time.monotonic()-started, 6)
            json.dump(report, stream, ensure_ascii=False, indent=2)
    print('OWNER_HOST_RESULT='+str(report['passed'])+'; no RTOS/backend/device acceptance', flush=True)
    return 0 if report['passed'] else 1

if __name__ == '__main__':
    raise SystemExit(main())
