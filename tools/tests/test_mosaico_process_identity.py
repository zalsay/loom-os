import ctypes as c
import os
import struct
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from tools import mosaico_process_identity as m


def raw_args(argv, tail=b'PRIVATE_ENV=not_returned\0'):
    return struct.pack('=i', len(argv)) + b'/bin/fixture\0\0\0' + b'\0'.join(s.encode() for s in argv) + b'\0' + tail


class ParseTests(unittest.TestCase):
    def test_exact_argv_unicode_and_spaces(self):
        argv=['/bin/tool','a b','中文/画面.mov']
        self.assertEqual(m._parse_args(raw_args(argv)),argv)

    def test_environment_tail_not_decoded_or_returned(self):
        self.assertEqual(m._parse_args(raw_args(['/bin/a'],b'\xffSECRET\0')),['/bin/a'])

    def test_interior_empty_argument(self):
        self.assertEqual(m._parse_args(raw_args(['/bin/a','','last'])),['/bin/a','','last'])

    def test_bad_count(self):
        for n in (0,-1,129,2147483647):
            with self.subTest(n=n), self.assertRaises(m.IdentityUnavailable):
                m._parse_args(struct.pack('=i',n)+b'/bin/a\0a\0')

    def test_bad_bound_type(self):
        for raw in (None,'text',b'',b'a'*5,b'a'*(2*1024*1024+1)):
            with self.assertRaises(m.IdentityUnavailable):m._parse_args(raw)

    def test_missing_exec_or_argv(self):
        for raw in (struct.pack('=i',1)+b'no-nul',struct.pack('=i',1)+b'\0\0\0',
                    struct.pack('=i',1)+b'/bin/a\0\0',struct.pack('=i',2)+b'/bin/a\0a\0'):
            with self.assertRaises(m.IdentityUnavailable):m._parse_args(raw)

    def test_invalid_argv_encoding(self):
        with self.assertRaises(m.IdentityUnavailable):
            m._parse_args(struct.pack('=i',1)+b'/bin/a\0\xff\0')


class IdentityTests(unittest.TestCase):
    def setUp(self):
        self.argv=['/usr/sbin/screencapture','-x','-l','133','-v','-V','120','/tmp/画面.mov']
        self.api=Mock();self.api.stamp.return_value=(123,501,501,1000,1)
        self.api.path.return_value=self.argv[0];self.api.args.return_value=self.argv
        p=patch.object(m,'_Darwin',return_value=self.api);p.start();self.addCleanup(p.stop)

    def test_exact_live_query_no_subprocess(self):
        with patch.object(subprocess,'Popen',side_effect=AssertionError('no exec')):
            m.require_process_argv(123,self.argv)
        self.assertEqual(self.api.stamp.call_count,2);self.assertEqual(self.api.path.call_count,2)
        self.api.args.assert_called_once_with(123)

    def test_invalid_pid(self):
        for pid in (True,0,1,-1,2147483648,'123',123.0):
            with self.assertRaises(m.IdentityUnavailable):m.require_process_argv(pid,self.argv)
        self.api.stamp.assert_not_called()

    def test_invalid_expected(self):
        for value in (None,[],(),['relative'],['/bin/a',None],['/bin/a','x\0y'],['/bin/a']*129):
            with self.assertRaises(m.IdentityUnavailable):m.require_process_argv(123,value)

    def test_path_mismatch_rejected(self):
        self.api.path.return_value='/bin/not-screencapture'
        with self.assertRaises(m.IdentityUnavailable):m.require_process_argv(123,self.argv)

    def test_argv_mismatch_rejected(self):
        self.api.args.return_value=self.argv[:-1]+['/tmp/other.mov']
        with self.assertRaises(m.IdentityUnavailable):m.require_process_argv(123,self.argv)

    def test_joined_command_collision_rejected(self):
        self.api.args.return_value=['/bin/a','a','b']
        self.api.path.return_value='/bin/a'
        with self.assertRaises(m.IdentityUnavailable):m.require_process_argv(123,['/bin/a','a b'])

    def test_birth_change_rejected(self):
        self.api.stamp.side_effect=[(123,501,501,1000,1),(123,501,501,1001,1)]
        with self.assertRaises(m.IdentityUnavailable):m.require_process_argv(123,self.argv)

    def test_executable_change_rejected(self):
        self.api.path.side_effect=[self.argv[0],'/bin/other']
        with self.assertRaises(m.IdentityUnavailable):m.require_process_argv(123,self.argv)

    def test_query_error_fails_closed(self):
        self.api.stamp.side_effect=m.IdentityUnavailable('query denied')
        with self.assertRaises(m.IdentityUnavailable):m.require_process_argv(123,self.argv)


class NativeTests(unittest.TestCase):
    def api(self):
        api=m._Darwin.__new__(m._Darwin);api.lib=SimpleNamespace()
        return api

    def info(self):
        return m._BSD(pid=123,uid=os.geteuid(),ruid=os.getuid(),status=3,start_sec=100,start_usec=9)

    def test_abi_layout(self):
        self.assertEqual(c.sizeof(m._BSD),136)
        self.assertEqual(m._BSD.start_sec.offset,120)
        self.assertEqual(m._BSD.start_usec.offset,128)

    def test_owned_live_info(self):
        api=self.api();info=self.info()
        def query(pid,flavor,arg,dest,size):
            self.assertEqual((pid,flavor,arg,size),(123,3,0,136));c.memmove(dest,c.byref(info),136);return 136
        api.lib.proc_pidinfo=query
        self.assertEqual(api.stamp(123),(123,os.geteuid(),os.getuid(),100,9))

    def test_invalid_info_rejected(self):
        for field,value in (('pid',124),('uid',os.geteuid()+1),('ruid',os.getuid()+1),
                            ('status',5),('status',0),('start_sec',0),('start_usec',1000000)):
            api=self.api();info=self.info();setattr(info,field,value)
            api.lib.proc_pidinfo=lambda a,b,d,out,size:(c.memmove(out,c.byref(info),136),136)[1]
            with self.subTest(field=field),self.assertRaises(m.IdentityUnavailable):api.stamp(123)

    def test_short_or_denied_info_rejected(self):
        for result in (0,-1,135):
            api=self.api();api.lib.proc_pidinfo=lambda *a:result
            with self.assertRaises(m.IdentityUnavailable):api.stamp(123)

    def test_bad_path_result(self):
        for result in (0,-1,4096):
            api=self.api();api.lib.proc_pidpath=lambda *a:result
            with self.assertRaises(m.IdentityUnavailable):api.path(123)

    def test_denied_arguments_rejected(self):
        api=self.api();api.lib.sysctl=lambda *a:-1
        with self.assertRaises(m.IdentityUnavailable):api.args(123)

    def test_platform_refused_without_loading_library(self):
        with patch.object(m.sys,'platform','other'),patch.object(m.c,'CDLL') as lib:
            with self.assertRaises(m.IdentityUnavailable):m._Darwin()
        lib.assert_not_called()


class RealDarwinTests(unittest.TestCase):
    def test_current_owned_process_stamp_and_args(self):
        api=m._Darwin();stamp=api.stamp(os.getpid())
        self.assertEqual(stamp[0],os.getpid());self.assertEqual(stamp[1],os.geteuid())
        argv=api.args(os.getpid());self.assertTrue(argv[0]);self.assertTrue(api.path(os.getpid()).startswith('/'))

    def test_real_child_exact_and_changed_argv(self):
        child=subprocess.Popen(['/bin/sleep','30'],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            m.require_process_argv(child.pid,['/bin/sleep','30'])
            with self.assertRaises(m.IdentityUnavailable):m.require_process_argv(child.pid,['/bin/sleep','31'])
        finally:
            child.terminate();child.wait(timeout=3)
        with self.assertRaises(m.IdentityUnavailable):m.require_process_argv(child.pid,['/bin/sleep','30'])


if __name__=='__main__':unittest.main()
