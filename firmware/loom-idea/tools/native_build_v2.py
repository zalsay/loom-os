"""New build entry using in-process supervision. Never flash/monitor/install.

Not exercised against IDF in session 322. Old native_build.py and attempts remain
sealed. A recording owner should import execute(), not kill this CLI by timeout.
"""
import argparse
import os
from pathlib import Path
import re
import shlex

from supervise import run, exit_code

PROJECT = Path(__file__).resolve().parents[1]
ROOT = PROJECT.parents[1]


def plan(output_directory, kind='app'):
    output = Path(output_directory).resolve()
    if ROOT not in output.parents or '执行记录' not in output.parts:
        raise ValueError('Evidence must be in a new repository session directory')
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', output.name):
        raise ValueError('Bounded ASCII run identifier required')
    if kind not in ('app', 'full'):
        raise ValueError('Only app or full build permitted')
    sdk = ROOT/'firmware/.build-cache/builds/2026-10-27-native-control-01/esp-idf'
    tools = ROOT/'firmware/.build-cache/idf-tools'
    build = PROJECT/'.deps/build-v2'/output.name
    env = dict(os.environ)
    env.update(IDF_PATH=str(sdk), IDF_TOOLS_PATH=str(tools),
        IDF_PYTHON_ENV_PATH=str(tools/'python_env/idf6.2_py3.12_env'),
        IDF_COMPONENT_CACHE_PATH=str(PROJECT/'.deps/idf-component-cache'),
        PYTHONDONTWRITEBYTECODE='1', IDF_CCACHE_ENABLE='0', CCACHE_DISABLE='1',
        IDF_COMPONENT_CHECK_NEW_VERSION='0')
    env['PATH'] = str(tools/'python_env/idf6.2_py3.12_env/bin') + os.pathsep + env.get('PATH', '/usr/bin:/bin')
    action = 'app partition-table' if kind == 'app' else 'build'
    command = ['/bin/bash', '--noprofile', '--norc', '-c',
        'source "$IDF_PATH/export.sh" && exec idf.py -B ' + shlex.quote(str(build)) + ' ' + action]
    return command, env, build


def execute(output_directory, *, recording_deadline, timeout=180, kind='app'):
    command, env, build = plan(output_directory, kind)
    if build.exists() or build.is_symlink():
        raise FileExistsError('New build directory required; old attempts are not reused')
    output = Path(output_directory)
    output.mkdir(mode=0o700)  # One-shot evidence reservation; no overwrite/retry.
    return run(command, cwd=PROJECT, env=env, log_path=output/'build.log',
        receipt_path=output/'process-receipt.json', timeout=timeout,
        recording_deadline=recording_deadline, term_grace=3, kill_grace=3, reserve=15)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-directory', type=Path, required=True)
    parser.add_argument('--recording-deadline', type=float, required=True)
    parser.add_argument('--timeout', type=float, default=180)
    parser.add_argument('--kind', choices=('app', 'full'), default='app')
    args = parser.parse_args()
    return exit_code(execute(args.output_directory, recording_deadline=args.recording_deadline,
        timeout=args.timeout, kind=args.kind))


if __name__ == '__main__':
    raise SystemExit(main())
