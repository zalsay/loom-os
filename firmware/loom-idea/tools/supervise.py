"""Cooperative POSIX process-group supervision; no device or build commands.

Call run() in the recording owner's main thread, not under another hard timeout.
Tasks must not daemonize/setsid. SIGKILL, host failure and hostile children are
outside this contract; this is lifecycle management, not a security sandbox.
"""
import argparse
import ctypes
import hashlib
import json
import math
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time


def _number(value, name, minimum, maximum):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(name + ' must be finite numeric')
    if not minimum <= value <= maximum:
        raise ValueError(name + ' out of range')


def _darwin_group_exists(pgid):
    # libproc.h / sys/proc_info.h: PROC_PGRP_ONLY=2, return PID bytes.
    # Unlike killpg(..., 0), this observes the exact group without a signal.
    lib = ctypes.CDLL('/usr/lib/libSystem.B.dylib', use_errno=True)
    query = lib.proc_listpids
    query.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_int]
    query.restype = ctypes.c_int
    pids = (ctypes.c_int * 16384)()
    capacity = ctypes.sizeof(pids)
    ctypes.set_errno(0)
    count = query(2, pgid, pids, capacity)
    error = ctypes.get_errno()
    if count <= 0 and error:
        exc = OSError(error, 'Process group query unavailable')
        exc.supervision_operation = 'query_group'
        raise exc
    if count < 0 or count >= capacity or count % ctypes.sizeof(ctypes.c_int):
        raise RuntimeError('Incomplete process group query')
    values = list(pids[:count//ctypes.sizeof(ctypes.c_int)])
    if any(pid < 0 for pid in values):
        raise RuntimeError('Malformed process group query')
    return any(values)


def _group_exists(pgid):
    if type(pgid) is not int or pgid <= 1:
        raise ValueError('Specific positive process group required')
    if sys.platform == 'darwin':
        return _darwin_group_exists(pgid)
    try:
        os.killpg(pgid, 0)
        return True
    except ProcessLookupError:
        return False
    except OSError as exc:
        exc.supervision_operation = 'probe_group'
        raise


def _wait_group(proc, seconds):
    end = time.monotonic() + seconds
    while True:
        proc.poll()  # Reap the direct child before checking its group.
        if not _group_exists(proc.pid):
            return True
        if time.monotonic() >= end:
            return False
        time.sleep(.01)


def _cleanup(proc, term_grace, kill_grace):
    stages = []
    proc.poll()
    if not _group_exists(proc.pid):
        return True, stages
    if proc.pid <= 1 or proc.pid == os.getpgrp():
        raise RuntimeError('Refusing to signal non-owned group')
    for signum, grace in ((signal.SIGTERM, term_grace), (signal.SIGKILL, kill_grace)):
        try:
            os.killpg(proc.pid, signum)
            stages.append(signal.Signals(signum).name)
        except ProcessLookupError:
            return True, stages
        except OSError as exc:
            exc.supervision_operation = 'signal_group_'+signal.Signals(signum).name
            raise
        if _wait_group(proc, grace):
            return True, stages
    return False, stages


def run(command, *, cwd, log_path, receipt_path, timeout, recording_deadline,
        term_grace=2, kill_grace=2, reserve=10, env=None):
    """Run once with exclusive evidence paths and a monotonic recording deadline.

    Setup errors after receipt reservation are recorded. An existing receipt is
    refused without mutation. PASS requires exit 0, no cancel/timeout, no leftover
    group and finishing before the reserved recording tail. Group cleanup failure
    remains failure, including unreaped zombies; never infer success from a bin.
    """
    if os.name != 'posix' or threading.current_thread() is not threading.main_thread():
        raise ValueError('POSIX main thread required for cancellation handling')
    if not isinstance(command, (list, tuple)) or not command or not all(
            isinstance(arg, str) and arg and '\0' not in arg for arg in command):
        raise ValueError('Nonempty argv list required')
    _number(timeout, 'timeout', .01, 3600)
    _number(term_grace, 'term_grace', .01, 30)
    _number(kill_grace, 'kill_grace', .01, 30)
    _number(reserve, 'reserve', .01, 120)
    _number(recording_deadline, 'recording_deadline', .01, 1e15)
    log_path, receipt_path = Path(log_path), Path(receipt_path)
    if log_path.resolve() == receipt_path.resolve():
        raise ValueError('Log and receipt must be distinct')
    started = time.monotonic()
    report = dict(schema=1, command=list(command), cwd=str(cwd), spawned=False,
        pid=None, pgid=None, child_exit=None, status='failed', reason='setup_error',
        cancellation_signal=None, cleanup_complete=True, cleanup_signals=[],
        timeout_seconds=timeout, recording_deadline=recording_deadline,
        term_grace=term_grace, kill_grace=kill_grace, reserve=reserve,
        log_path=str(log_path), log_sha256=None, exception_class=None,
        exception_operation=None, exception_errno=None)
    receipt_fd = os.open(receipt_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    proc, log = None, None
    previous, cancelled = {}, [None]

    def cancel(signum, frame):
        if cancelled[0] is None:
            cancelled[0] = signum

    try:
        with os.fdopen(receipt_fd, 'w') as receipt:
            try:
                for signum in (signal.SIGTERM, signal.SIGINT):
                    previous[signum] = signal.signal(signum, cancel)
                log_fd = os.open(log_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                log = os.fdopen(log_fd, 'wb')
                # Check immediately before spawn, including both cleanup stages.
                required = timeout + term_grace + kill_grace + reserve
                if cancelled[0] is not None:
                    report['reason'] = 'cancelled'
                elif recording_deadline - time.monotonic() < required:
                    report.update(status='rejected', reason='insufficient_recording_budget')
                else:
                    proc = subprocess.Popen(command, cwd=cwd, env=env, stdout=log,
                        stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
                    report.update(spawned=True, pid=proc.pid, pgid=proc.pid)
                    task_end = min(time.monotonic() + timeout,
                        recording_deadline-term_grace-kill_grace-reserve)
                    while True:
                        if cancelled[0] is not None:
                            report['reason'] = 'cancelled'
                            break
                        if time.monotonic() >= task_end:
                            report['reason'] = 'timeout'
                            break
                        if proc.poll() is not None:
                            report['reason'] = 'descendants_after_exit' if _group_exists(proc.pid) else 'exited'
                            break
                        time.sleep(.01)
            except Exception as exc:
                report['exception_class'] = type(exc).__name__
                report['exception_operation'] = getattr(exc, 'supervision_operation', None)
                report['exception_errno'] = getattr(exc, 'errno', None)
                report['reason'] = 'spawn_error' if log is not None and proc is None else 'internal_error'
            finally:
                if proc is not None:
                    try:
                        clean, stages = _cleanup(proc, term_grace, kill_grace)
                        report.update(cleanup_complete=clean, cleanup_signals=stages, child_exit=proc.poll())
                    except Exception as exc:
                        report.update(cleanup_complete=False, exception_class=type(exc).__name__,
                            exception_operation=getattr(exc, 'supervision_operation', None),
                            exception_errno=getattr(exc, 'errno', None), child_exit=proc.poll())
                if log is not None:
                    log.flush()
                    os.fsync(log.fileno())
                    log.close()
                    report['log_sha256'] = hashlib.sha256(log_path.read_bytes()).hexdigest()
                report['cancellation_signal'] = cancelled[0]
                if cancelled[0] is not None:
                    report.update(status='cancelled', reason='cancelled')
                elif report['reason'] == 'timeout':
                    report['status'] = 'timed_out'
                elif report['reason'] == 'exited' and report['child_exit'] == 0:
                    report['status'] = 'succeeded'
                if not report['cleanup_complete']:
                    report['status'] = 'cleanup_failed'
                report['seconds'] = round(time.monotonic()-started, 6)
                report['finished_before_recording_tail'] = time.monotonic() < recording_deadline-reserve
                if not report['finished_before_recording_tail'] and report['status'] == 'succeeded':
                    report.update(status='failed', reason='recording_budget_overrun')
                json.dump(report, receipt, ensure_ascii=False, indent=2)
                receipt.flush()
                os.fsync(receipt.fileno())
    finally:
        for signum, handler in previous.items():
            signal.signal(signum, handler)
    return report


def exit_code(report):
    if report['status'] == 'succeeded':
        return 0
    if report['status'] == 'cancelled':
        return 128 + report['cancellation_signal']
    if report['status'] == 'timed_out':
        return 124
    return 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--log', type=Path, required=True)
    parser.add_argument('--receipt', type=Path, required=True)
    parser.add_argument('--cwd', type=Path, required=True)
    parser.add_argument('--timeout', type=float, required=True)
    parser.add_argument('--recording-deadline', type=float, required=True)
    parser.add_argument('--term-grace', type=float, default=2)
    parser.add_argument('--kill-grace', type=float, default=2)
    parser.add_argument('--reserve', type=float, default=10)
    parser.add_argument('command', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ['--'] else args.command
    result = run(command, cwd=args.cwd, log_path=args.log, receipt_path=args.receipt,
        timeout=args.timeout, recording_deadline=args.recording_deadline,
        term_grace=args.term_grace, kill_grace=args.kill_grace, reserve=args.reserve)
    print(json.dumps(result), flush=True)
    return exit_code(result)


if __name__ == '__main__':
    raise SystemExit(main())
