"""One-shot S31 pilot acquisition and hard supervisor; no public execution CLI.

Import is inert. execute() requires explicit RAM and CDC-risk approval plus
the current session's two live recorders. Generic stub code is not write-protected.
This is an accidental-operation guard, not protection against hostile Python.
"""
from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import json
import math
import os
from pathlib import Path
import re
import signal
import stat
import subprocess
import sys
import time

from tools import mosaico_ram_reader as core
from tools.mosaico_process_identity import IdentityUnavailable, require_process_argv

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / '.secrets/mosaico-nor-pilot/2026-11-06-ep04-nor-pilot-299'
PRIVATE = ROOT / '.secrets/mosaico-ram-pilot'
SESSIONS = ROOT / 'copis/宣传计划/05-Mosaico实机纪录/EP04-LoomRuntime上传与验证/执行记录'
ACK = '7716B RAM execution; two fixed 4KiB NOR reads; CDC open/close may change lines; no reset or flash writes'
WORK_SECONDS, HARD_SECONDS = 30, 45


def private_read(path, limit):
    path = Path(path)
    if path.parent.resolve() != path.parent:
        raise core.Rejected('noncanonical private parent')
    if stat.S_IMODE(path.parent.stat().st_mode) != 0o700:
        raise core.Rejected('private parent mode')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        s = os.fstat(fd)
        if not stat.S_ISREG(s.st_mode) or stat.S_IMODE(s.st_mode) != 0o600 or s.st_size > limit or s.st_nlink != 1:
            raise core.Rejected('private file metadata')
        with os.fdopen(fd, 'rb', closefd=False) as stream:
            data = stream.read(limit + 1)
        after = os.fstat(fd)
        if len(data) != s.st_size or (s.st_size, s.st_mtime_ns, s.st_ino) != (after.st_size, after.st_mtime_ns, after.st_ino):
            raise core.Rejected('private file changed')
        return data
    finally:
        os.close(fd)


def baseline():
    one = private_read(BASELINE / 'pass1.bin', core.SIZE)
    two = private_read(BASELINE / 'pass2.bin', core.SIZE)
    if one != two or len(one) != core.SIZE or hashlib.sha256(one).hexdigest() != core.BASELINE_299_SHA:
        raise core.Rejected('session299 baseline mismatch')
    return one


class Journal:
    """Exclusive private JSON evidence, bounded/sanitized fields only; no bodies."""
    def __init__(self, folder):
        self.output = core.PrivateOutput(folder)
        self.folder = Path(folder)

    def save(self, name, value):
        if not re.fullmatch(r'[a-z0-9_-]+\.json', name):
            raise core.Rejected('journal name')
        raw = json.dumps(value, sort_keys=True).encode()
        if len(raw) > 32768:
            raise core.Rejected('journal size')
        fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=self.output.fd)
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, 'wb', closefd=False) as f:
                if f.write(raw) != len(raw):
                    raise core.Rejected('journal short write')
                f.flush()
                os.fsync(fd)
            os.fsync(self.output.fd)
        finally:
            os.close(fd)

    def close(self):
        self.output.close()


def authorization(ack, approved_at, *, now=None):
    """Explicit per-attempt approval, without an elapsed-time expiry.

    Keep the original positive, finite timestamp for audit; do not refresh it.
    Session/plan binding and exclusive attempt consumption remain separate gates.
    """
    now = time.time() if now is None else now
    if ack != ACK or isinstance(approved_at, bool) or not isinstance(approved_at, (int, float)):
        raise core.Rejected('separate RAM and CDC approval required')
    if (isinstance(now, bool) or not isinstance(now, (int, float)) or
            not math.isfinite(now) or not math.isfinite(approved_at) or
            not 0 < approved_at <= now):
        raise core.Rejected('invalid approval timestamp')


def recording_gate(session, expected_sha, budget=HARD_SECONDS):
    """Pin ready evidence, exact recorder argv/PID, remaining time and session."""
    session = Path(session)
    if session.parent != SESSIONS or session.resolve() != session:
        raise core.Rejected('recording session boundary')
    p = session / 'formal-RECORDERS.READY.json'
    if p.is_symlink() or p.stat().st_size > 32768:
        raise core.Rejected('recording evidence metadata')
    raw = p.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected_sha:
        raise core.Rejected('recording evidence drift')
    obj = json.loads(raw)
    if obj['method'] != 'live system timer events' or type(obj['seconds']) is not int:
        raise core.Rejected('recording evidence method')
    records = obj['recorders']
    if len(records) != 2 or {r['role'] for r in records} != {'Otty', 'MAC-camera-preview'} or len({r['pid'] for r in records}) != 2:
        raise core.Rejected('two recorders required')
    for r in records:
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(r['started_at'])).total_seconds()
        if not 0 <= age < obj['seconds'] - budget - 15 or type(r['pid']) is not int or r['pid'] <= 1:
            raise core.Rejected('recording deadline')
        argv = r['argv']
        if (len(argv) != 8 or argv[:3] != ['/usr/sbin/screencapture', '-x', '-l'] or
                not re.fullmatch(r'[1-9][0-9]*', argv[3]) or argv[4:6] != ['-v', '-V'] or
                argv[6] != str(obj['seconds'])):
            raise core.Rejected('recording argv')
        if len(argv) != 8 or argv[-1] != str(session / 'formal' / (r['role'] + '.mov')):
            raise core.Rejected('recording output boundary')
        try:
            require_process_argv(r['pid'], argv)
        except IdentityUnavailable:
            raise core.Rejected('recorder identity unavailable or mismatched') from None
    if records[0]['argv'][3] == records[1]['argv'][3]:
        raise core.Rejected('recording windows not distinct')


def inventory(*, owner_pid=None):
    """Darwin IOKit-backed enumerator; narrow lsof to the unique confirmed port."""
    if sys.platform != 'darwin':
        raise core.Rejected('Darwin only')
    from serial.tools.list_ports import comports
    hits = [p for p in comports() if (p.vid, p.pid) == (0x303A, 0x0020)]
    if len(hits) != 1:
        raise core.Rejected('unique S31 CDC endpoint required')
    p = hits[0]
    if not re.fullmatch(r'/dev/cu\.usbmodem[A-Za-z0-9_-]+', p.device) or not p.location:
        raise core.Rejected('CDC identity unavailable')
    s = os.lstat(p.device)
    if not stat.S_ISCHR(s.st_mode):
        raise core.Rejected('CDC is not a character device')
    r = subprocess.run(['/usr/sbin/lsof', '-nP', '-t', p.device], capture_output=True, text=True, timeout=2)
    if r.returncode not in (0, 1) or r.stderr.strip() or (r.returncode == 1 and r.stdout.strip()):
        raise core.Rejected('occupancy unknown')
    owners = {int(n) for n in r.stdout.split()}
    if bool(owners) != (r.returncode == 0):
        raise core.Rejected('occupancy response inconsistent')
    if (owner_pid is None and owners) or (owner_pid is not None and owners != {owner_pid}):
        raise core.Rejected('CDC occupied or owner unknown')
    identity = (p.device, p.vid, p.pid, p.location, p.serial_number, s.st_rdev, s.st_ino)
    return core.Inventory(time.monotonic(), (core.Port(p.device, p.vid, p.pid, False),)), identity


def open_cdc(path):
    """Preconfigure deasserted lines while CLOSED. OS glitches remain possible."""
    if version('pyserial') != '3.5' or version('esptool') != '5.6.0':
        raise core.Rejected('serial tool versions')
    import serial
    port = serial.Serial(port=None, baudrate=115200, timeout=1, write_timeout=1,
                         exclusive=True, rtscts=False, dsrdtr=False)
    try:
        port.dtr = False
        port.rts = False
        port.port = path
        port.open()  # exactly once; never loader.connect(), retry or reset
        return port
    except BaseException:
        port.close()
        raise


def acquire_and_read(session, ready_sha, artifact_path, attempt, journal):
    """Worker body. Tests inject fake lower-level acquisition, not a real port."""
    data = baseline()  # verify both private files before any device enumeration
    raw = Path(artifact_path).read_bytes()
    core.artifact(raw)
    recording_gate(session, ready_sha)
    before, identity = inventory()
    journal.save('opening.json', {'status': 'opening_CDC_once', 'device_state': 'unknown'})
    port, reader = None, None
    try:
        port = open_cdc(before.ports[0].path)
        after, other = inventory(owner_pid=os.getpid())
        actual = os.fstat(port.fileno())
        if identity != other or (actual.st_rdev, actual.st_ino) != identity[-2:]:
            raise core.Rejected('CDC changed during acquisition')
        recording_gate(session, ready_sha)
        # Use an already-open port object, never a string that reopens via URL.
        from esptool.targets.esp32s31 import ESP32S31ROM
        with open(os.devnull, 'w') as sink, redirect_stdout(sink), redirect_stderr(sink):
            loader = ESP32S31ROM(port, baud=115200, trace_enabled=False)
            io = core.EsptoolIO(loader)

        def current():
            recording_gate(session, ready_sha, budget=WORK_SECONDS)
            snapshot, ident = inventory(owner_pid=os.getpid())
            if ident != identity:
                raise core.Rejected('CDC identity drift')
            return snapshot

        journal.save('acquired.json', {'status': 'identity_rechecked', 'trace_enabled': False})
        reader = core.PilotReader(io, raw, data, core.BASELINE_299_SHA, current,
                                  Path(attempt) / 'reads', seconds=WORK_SECONDS)
        return reader.run(ram_execution_authorized=True)
    finally:
        # PilotReader closes on all its paths; cover constructor/acquisition errors.
        if port is not None and port.is_open:
            port.close()


def supervise_process(proc, seconds=HARD_SECONDS):
    """Ordinary process group, bounded TERM grace then KILL; never device reset."""
    timed_out = False
    try:
        if not math.isfinite(seconds) or not 0 < seconds <= HARD_SECONDS:
            raise core.Rejected('supervisor bound')
        if proc.pid <= 1 or proc.pid == os.getpgrp():
            raise core.Rejected('supervisor process group boundary')
        if proc.poll() is None:
            try:
                group = os.getpgid(proc.pid)
            except ProcessLookupError:
                group = proc.pid  # exited during inspection; wait() reaps below
            if group != proc.pid:
                raise core.Rejected('supervisor process group boundary')
        code = proc.wait(timeout=seconds)
    except subprocess.TimeoutExpired:
        timed_out = True
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            code = proc.wait(timeout=.5)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            code = proc.wait(timeout=1)
    except BaseException:
        # Do not kill a foreign/shared process group even on validation failure.
        if proc.pid > 1 and proc.pid != os.getpgrp() and proc.poll() is None:
            if os.getpgid(proc.pid) == proc.pid:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait(timeout=1)
        raise
    return {'returncode': code, 'timed_out': timed_out,
            'device_state': 'unknown_stub_may_remain_running', 'deployment_ready': False}


def execute(session, ready_sha, artifact_path, *, ack=None, approved_at=None):
    """Future live caller only: no CLI, no default permission, no automatic retry.

    Caller must first obtain the user's exact bounded approval and CDC-risk ACK.
    A fresh output directory is the one-shot claim; partial attempts are retained.
    """
    authorization(ack, approved_at)
    session = Path(session)
    recording_gate(session, ready_sha)
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', session.name):
        raise core.Rejected('session name')
    baseline()
    raw = Path(artifact_path).read_bytes()
    core.artifact(raw)
    attempt = PRIVATE / session.name
    journal = Journal(attempt)
    try:
        journal.save('request.json', dict(session=str(session), ready_sha=ready_sha,
            artifact_path=str(Path(artifact_path).resolve()), ack=ack, approved_at=approved_at))
        journal.save('launching.json', {'status': 'worker_launch_attempted', 'device_state': 'unknown'})
        env = {'PATH': '/usr/bin:/bin:/usr/sbin:/sbin', 'PYTHONDONTWRITEBYTECODE': '1'}
        proc = subprocess.Popen([sys.executable, '-B', '-m', 'tools.mosaico_ram_launcher', '--worker', str(attempt)],
            cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, close_fds=True, start_new_session=True)
        report = supervise_process(proc)
        # A zero exit alone never proves a read. Verify private receipt and both files.
        if not report['timed_out'] and report['returncode'] == 0:
            result = json.loads(private_read(attempt / 'worker-result.json', 32768))
            one = private_read(attempt / 'reads/pass1.bin', core.SIZE)
            two = private_read(attempt / 'reads/pass2.bin', core.SIZE)
            if (result['status'] != 'fixed_pilot_verified_against_supplied_baseline' or
                    not result['reference_is_session299'] or one != two or one != baseline()):
                raise core.Rejected('worker result not verified')
            report['status'] = 'fixed_RAM_pilot_verified_against_session299'
        else:
            report['status'] = 'failed_unknown_device_state_no_retry'
        journal.save('supervisor-result.json', report)
        return report
    except BaseException as e:
        journal.save('supervisor-failure.json', {'status': 'failed_unknown_device_state_no_retry', 'error_type': type(e).__name__})
        raise
    finally:
        journal.close()


def worker(attempt):
    attempt = Path(attempt)
    if attempt.parent != PRIVATE or attempt.resolve() != attempt:
        raise core.Rejected('worker directory boundary')
    request = json.loads(private_read(attempt / 'request.json', 32768))
    authorization(request['ack'], request['approved_at'])
    if Path(request['session']).name != attempt.name:
        raise core.Rejected('worker session binding')
    # Reopen the private directory, but claim execution exclusively before IO.
    journal = object.__new__(Journal)
    journal.folder = attempt
    journal.output = object.__new__(core.PrivateOutput)
    journal.output.parent_fd = None
    journal.output.fd = os.open(attempt, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        journal.save('consumed.json', {'status': 'single_worker_consumed'})
        result = acquire_and_read(request['session'], request['ready_sha'], request['artifact_path'], attempt, journal)
        journal.save('worker-result.json', result)
    except BaseException as e:
        journal.save('worker-failure.json', {'status': 'failed_unknown_device_state_no_retry', 'error_type': type(e).__name__})
        raise
    finally:
        journal.close()


if __name__ == '__main__':
    if len(sys.argv) != 3 or sys.argv[1] != '--worker':
        raise SystemExit('No public device execution CLI. Separate bounded authorization required.')
    try:
        worker(sys.argv[2])
    except BaseException:
        # Never print serial data, identifiers or exception bodies.
        raise SystemExit(2)
