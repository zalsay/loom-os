"""Fail-closed, unprivileged Darwin recorder identity; never exec setuid ps.

Only a caller-supplied PID is queried. The KERN_PROCARGS2 environment tail is
neither parsed nor returned. No enumeration, subprocess, retry or permission
change. This is an accidental-use guard, not isolation from hostile Python.
"""
from __future__ import annotations

import ctypes as c
import os
import struct
import sys


class IdentityUnavailable(RuntimeError):
    """Missing, denied, malformed or changing identity: never assume success."""


class _BSD(c.Structure):
    _fields_ = [(n, c.c_uint32) for n in (
        'flags', 'status', 'xstatus', 'pid', 'ppid', 'uid', 'gid', 'ruid',
        'rgid', 'svuid', 'svgid', 'reserved')] + [
        ('comm', c.c_char * 16), ('name', c.c_char * 32),
        *[(n, c.c_uint32) for n in ('nfiles', 'pgid', 'jobc', 'tdev', 'tpgid')],
        ('nice', c.c_int32), ('start_sec', c.c_uint64), ('start_usec', c.c_uint64)]


def _parse_args(raw):
    """Apple argc + saved exec_path + NUL padding + argc argv strings."""
    if not isinstance(raw, bytes) or not 6 <= len(raw) <= 2 * 1024 * 1024:
        raise IdentityUnavailable('process argument buffer')
    argc = struct.unpack_from('=i', raw)[0]
    if not 1 <= argc <= 128:
        raise IdentityUnavailable('process argument count')
    end = raw.find(b'\0', 4)
    if end <= 4:
        raise IdentityUnavailable('process executable string')
    pos = end + 1
    while pos < len(raw) and raw[pos] == 0:
        pos += 1
    argv = []
    for _ in range(argc):
        end = raw.find(b'\0', pos)
        if end < 0:
            raise IdentityUnavailable('truncated process arguments')
        try:
            argv.append(raw[pos:end].decode('utf-8', errors='strict'))
        except UnicodeError:
            raise IdentityUnavailable('process argument encoding') from None
        pos = end + 1
    if not argv[0]:
        raise IdentityUnavailable('empty process argv0')
    return argv


class _Darwin:
    def __init__(self):
        if sys.platform != 'darwin' or c.sizeof(_BSD) != 136 or c.sizeof(c.c_int) != 4:
            raise IdentityUnavailable('unsupported process identity ABI')
        try:
            self.lib = c.CDLL('/usr/lib/libSystem.B.dylib', use_errno=True)
            self.lib.proc_pidinfo.argtypes = [c.c_int, c.c_int, c.c_uint64, c.c_void_p, c.c_int]
            self.lib.proc_pidinfo.restype = c.c_int
            self.lib.proc_pidpath.argtypes = [c.c_int, c.c_void_p, c.c_uint32]
            self.lib.proc_pidpath.restype = c.c_int
            self.lib.sysctl.argtypes = [c.POINTER(c.c_int), c.c_uint, c.c_void_p,
                c.POINTER(c.c_size_t), c.c_void_p, c.c_size_t]
            self.lib.sysctl.restype = c.c_int
        except (OSError, AttributeError):
            raise IdentityUnavailable('process query API unavailable') from None

    def stamp(self, pid):
        info = _BSD()
        if self.lib.proc_pidinfo(pid, 3, 0, c.byref(info), c.sizeof(info)) != c.sizeof(info):
            raise IdentityUnavailable('process info unavailable')
        if (info.pid != pid or info.uid != os.geteuid() or info.ruid != os.getuid()
                or info.status not in (1, 2, 3, 4) or info.start_sec == 0
                or info.start_usec >= 1000000):
            raise IdentityUnavailable('process owner, state or birth invalid')
        return info.pid, info.uid, info.ruid, info.start_sec, info.start_usec

    def path(self, pid):
        buf = c.create_string_buffer(4096)
        size = self.lib.proc_pidpath(pid, buf, len(buf))
        if not 0 < size < len(buf) or b'\0' not in buf.raw[:size + 1]:
            raise IdentityUnavailable('process path unavailable')
        try:
            return buf.value.decode('utf-8', errors='strict')
        except UnicodeError:
            raise IdentityUnavailable('process path encoding') from None

    def args(self, pid):
        mib = (c.c_int * 3)(1, 8, 0)  # CTL_KERN / KERN_ARGMAX
        maximum, size = c.c_int(), c.c_size_t(c.sizeof(c.c_int))
        if self.lib.sysctl(mib, 2, c.byref(maximum), c.byref(size), None, 0) != 0:
            raise IdentityUnavailable('process argument bound unavailable')
        if size.value != 4 or not 6 <= maximum.value <= 2 * 1024 * 1024:
            raise IdentityUnavailable('process argument bound invalid')
        buf = c.create_string_buffer(maximum.value)
        size = c.c_size_t(len(buf)); mib[1], mib[2] = 49, pid  # KERN_PROCARGS2
        if self.lib.sysctl(mib, 3, buf, c.byref(size), None, 0) != 0:
            raise IdentityUnavailable('process arguments unavailable')
        if not 6 <= size.value <= len(buf):
            raise IdentityUnavailable('process argument size invalid')
        return _parse_args(buf.raw[:size.value])


def require_process_argv(pid, expected):
    """Check owned, live, stable process path and exact argv, without ps."""
    if (type(pid) is not int or not 1 < pid <= 2147483647 or type(expected) is not list
            or not 1 <= len(expected) <= 128 or not all(type(a) is str and '\0' not in a for a in expected)
            or not expected[0].startswith('/')):
        raise IdentityUnavailable('process query input')
    api = _Darwin()
    before = api.stamp(pid)
    if api.path(pid) != expected[0] or api.args(pid) != expected:
        raise IdentityUnavailable('process executable or argv mismatch')
    if api.stamp(pid) != before or api.path(pid) != expected[0]:
        raise IdentityUnavailable('process identity changed during query')
