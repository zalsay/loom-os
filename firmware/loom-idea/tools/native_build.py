"""Single bounded IDF build. No flash/monitor/recovery/device operations."""
from pathlib import Path
import argparse
import hashlib
import json
import os
import signal
import subprocess
import time

PROJECT = Path(__file__).resolve().parents[1]
ROOT = PROJECT.parents[1]

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--attempt', choices=('1', '2', '3'), default='1')
    args = parser.parse_args()
    lock = PROJECT / ('.deps/native-build-attempt.lock' if args.attempt == '1'
                      else '.deps/native-build-attempt-' + args.attempt + '.lock')
    lock.open('x').close()  # Explicit one attempt; do not silently repeat a failed build.
    sdk = ROOT / 'firmware/.build-cache/builds/2026-10-27-native-control-01/esp-idf'
    tools = ROOT / 'firmware/.build-cache/idf-tools'
    env = dict(os.environ)
    env.update(IDF_PATH=str(sdk), IDF_TOOLS_PATH=str(tools),
               IDF_PYTHON_ENV_PATH=str(tools / 'python_env/idf6.2_py3.12_env'),
               IDF_COMPONENT_CACHE_PATH=str(PROJECT / '.deps/idf-component-cache'),
               IDF_CCACHE_ENABLE='0', CCACHE_DISABLE='1', PYTHONDONTWRITEBYTECODE='1',
               IDF_COMPONENT_CHECK_NEW_VERSION='0')
    env['PATH'] = str(tools / 'python_env/idf6.2_py3.12_env/bin') + os.pathsep + env.get('PATH', '/usr/bin:/bin')
    # Use the observed macOS system proxy for public dependency downloads only.
    env.update(HTTPS_PROXY='http://127.0.0.1:7897', HTTP_PROXY='http://127.0.0.1:7897',
               ALL_PROXY='http://127.0.0.1:7897', NO_PROXY='')
    command = ['/bin/bash', '--noprofile', '--norc', '-c',
               ('source "$IDF_PATH/export.sh" && exec idf.py -B build app partition-table'
                if args.attempt == '3' else 'source "$IDF_PATH/export.sh" && exec idf.py -B build build')]
    log_path = args.output.with_name('idf-build-full.log' if args.attempt == '1' else 'idf-build-full-' + args.attempt + '.log')
    started = time.monotonic()
    timed_out = False
    print('NATIVE BUILD: new isolated project; fixed idf.py build; DEVICE0', flush=True)
    with log_path.open('x') as log:
        proc = subprocess.Popen(command, cwd=PROJECT, env=env, stdout=log,
                                stderr=subprocess.STDOUT, start_new_session=True)
        try:
            code = proc.wait(timeout={'1': 150, '2': 240, '3': 95}[args.attempt])
        except subprocess.TimeoutExpired:
            timed_out = True
            os.killpg(proc.pid, signal.SIGTERM)
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait(timeout=5)
            code = proc.returncode
        finally:
            # Catch any child surviving its shell, only in our owned group.
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
    text = log_path.read_text(errors='replace')
    print('\n'.join(text.splitlines()[-35:]), flush=True)
    binary = PROJECT / 'build/loom_idea.bin'
    passed = code == 0 and not timed_out and binary.is_file()
    report = dict(command=command, exit_code=code, timeout=timed_out,
                  attempt=args.attempt,
                  seconds=round(time.monotonic() - started, 3),
                  firmware_build_pass=passed and args.attempt != '3',
                  application_build_pass=passed if args.attempt == '3' else False,
                  log=str(log_path), log_sha256=hashlib.sha256(log_path.read_bytes()).hexdigest(),
                  device_requests=0, deployment_ready=False,
                  platform_provider='unavailable_fail_closed', package='not_built')
    if binary.is_file():
        report['diagnostic_binary_sha256'] = hashlib.sha256(binary.read_bytes()).hexdigest()
    with args.output.open('x') as stream:
        json.dump(report, stream, indent=2)
    print(('APPLICATION_BUILD_PASS=' if args.attempt == '3' else 'NATIVE_BUILD_PASS=') +
          str(passed) + '; Runtime provider/device acceptance NOT established', flush=True)
    return 0 if passed else 1

if __name__ == '__main__':
    raise SystemExit(main())
