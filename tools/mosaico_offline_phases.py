"""Sibling sandbox policies and evidence binding; no device or build operations."""
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import threading
import time

NETWORK_ONLY = '(version 1)(allow default)(deny network*)'


def run(argv, cwd, env, output, seconds):
    """Stream a finite sibling process; deadline cleans its entire process group."""
    if seconds <= 0:
        raise ValueError('positive phase deadline required')
    started = time.monotonic()
    timed_out = threading.Event()
    p = subprocess.Popen(argv, cwd=cwd, env=env, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, start_new_session=True)
    def kill_group(signum):
        try:
            os.killpg(p.pid, signum)
        except ProcessLookupError:
            pass
    def expire():
        timed_out.set()
        kill_group(signal.SIGTERM)
        time.sleep(2)
        kill_group(signal.SIGKILL)
    timer = threading.Timer(seconds, expire)
    timer.start()
    try:
        for line in p.stdout:
            output.write(line); output.flush(); print(line, end='', flush=True)
        p.wait(timeout=5)
    finally:
        if p.poll() is None:
            kill_group(signal.SIGKILL); p.wait(timeout=5)
        timer.cancel(); timer.join(timeout=4)
        p.stdout.close()
    return dict(pid=p.pid, parent_pid=os.getpid(), returncode=p.returncode,
                timed_out=timed_out.is_set(), elapsed_seconds=round(time.monotonic()-started, 3), argv=argv)


def policy(phase, protected=()):
    if phase not in ('regression', 'configure'):
        raise ValueError('unknown phase')
    if phase == 'regression':
        if protected:
            raise ValueError('regression policy must retain original network-only envelope')
        return NETWORK_ONLY
    if not protected:
        raise ValueError('configuration requires read-only source paths')
    paths = []
    for raw in protected:
        p = Path(raw)
        if not p.is_absolute() or p == Path('/') or p != p.resolve() or not p.is_dir():
            raise ValueError('protected path must be an existing canonical absolute directory')
        if p in paths:
            raise ValueError('duplicate protected path')
        paths.append(p)
    return NETWORK_ONLY + ''.join('(deny file-write* (subpath '+json.dumps(str(p))+'))' for p in paths)


def binding(session, sources, host, modules, expected_count, exit_code, log_sha256):
    """Bind a completed full regression, not a bare success flag or old receipt."""
    if not isinstance(session, str) or not session:
        raise ValueError('missing session identity')
    if exit_code != 0 or isinstance(exit_code, bool):
        raise ValueError('regression process did not pass')
    if host != dict(tests=expected_count, failures=0, errors=0, skipped=0):
        raise ValueError('incomplete regression')
    if not modules or len(modules) != len(set(modules)):
        raise ValueError('invalid module list')
    def is_sha(value):
        return isinstance(value, str) and len(value) == 64 and all(c in '0123456789abcdef' for c in value)
    if not sources or any(not isinstance(n, str) or not n or not is_sha(h) for n, h in sources.items()):
        raise ValueError('invalid source binding')
    if not is_sha(log_sha256):
        raise ValueError('invalid log binding')
    value = dict(session=session, sources=sources, host=host, modules=list(modules),
                 process_exit=0, log_sha256=log_sha256, stage='full_regression_passed_not_configured')
    value['sha256'] = hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    return value
