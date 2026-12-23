"""Offline-tested process-group deadline for future RAM live orchestration.

No device CLI or automatic launcher integration. Callbacks must not detach
descendants (setsid/setpgid); the legacy execute() is NOT compatible unchanged.
Deadline starts before fork and includes all callback phases and acceptance.
As with OS process supervision, blocked kernel fork/kill/reap and scheduler
stalls cannot be promised an absolute wall-clock upper bound.
"""
import math
import os
import select
import signal
import time

PHASES = ('prepare', 'launch', 'work', 'verify')


def _kill(group, signum):
    try:
        os.killpg(group, signum)
    except ProcessLookupError:
        pass


def run_stages(stages, *, seconds, grace=.1):
    """Run four zero-argument callbacks once in one fresh group, never retry.

Only fixed phase/status bytes cross the pipe; callback errors and return
values are not printed or serialized. Exit 0 without the completion marker
is rejected. Partial files are left to the caller and are never deleted.
The parent never opens device paths. Intended for a single-threaded caller.
"""
    if tuple(stages) != PHASES or not all(callable(stages[n]) for n in PHASES):
        raise ValueError('four ordered stages required')
    if (type(seconds) not in (int, float) or not math.isfinite(seconds) or
            not 0 < seconds <= 60 or type(grace) not in (int, float) or
            not math.isfinite(grace) or not 0 <= grace <= .5):
        raise ValueError('invalid deadline')
    started = time.monotonic()
    deadline = started + seconds
    rd, wr = os.pipe()
    try:
        pid = os.fork()
    except BaseException:
        os.close(rd); os.close(wr)
        raise
    if pid == 0:
        os.close(rd)
        try:
            os.setpgid(0, 0)
            # Silence child and inherited descendants, including tracebacks.
            null = os.open(os.devnull, os.O_RDWR)
            for fd in (0, 1, 2):
                os.dup2(null, fd)
            if null > 2:
                os.close(null)
            for index, name in enumerate(PHASES):
                if time.monotonic() >= deadline:
                    os._exit(124)
                os.write(wr, bytes([index]))
                stages[name]()
            if time.monotonic() >= deadline:
                os._exit(124)
            os.write(wr, b'D')
            os._exit(0)
        except BaseException:
            os._exit(2)
    os.close(wr)
    status = None
    events = bytearray()
    expired = False
    group_ready = False
    try:
        # Both sides setpgid to avoid the kill-before-child-setsid race.
        try:
            os.setpgid(pid, pid)
            group_ready = True
        except ProcessLookupError:
            pass
        os.set_blocking(rd, False)
        while True:
            while True:
                try:
                    chunk = os.read(rd, 32)
                except BlockingIOError:
                    break
                if not chunk:
                    break
                events.extend(chunk)
                if len(events) > 5:
                    raise RuntimeError('unexpected stage protocol')
            found, value = os.waitpid(pid, os.WNOHANG)
            if found:
                status = value
                # Drain completion bytes written just before process exit.
                while True:
                    try:
                        chunk = os.read(rd, 32)
                    except BlockingIOError:
                        break
                    if not chunk:
                        break
                    events.extend(chunk)
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                expired = True
                break
            select.select([rd], [], [], min(remaining, .02))
    finally:
        # Always remove inherited-group descendants, even after leader exit.
        # A child that detaches violates this API contract and is not covered.
        if group_ready:
            _kill(pid, signal.SIGTERM)
            if grace:
                time.sleep(grace)
            _kill(pid, signal.SIGKILL)
        else:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        if status is None:
            _, status = os.waitpid(pid, 0)
        os.close(rd)
    elapsed = time.monotonic() - started
    code = os.waitstatus_to_exitcode(status)
    # Conservative: an exit observed after the deadline is not a success.
    expired = expired or code == 124 or elapsed - grace >= seconds
    success = not expired and code == 0 and events == bytes([0, 1, 2, 3]) + b'D'
    phase_events = [PHASES[n] for n in events if n < len(PHASES)]
    return dict(status='stages_verified' if success else 'failed_no_retry',
                timed_out=expired, returncode=code, phases=phase_events,
                pid=pid, elapsed_seconds=elapsed, deployment_ready=False)
