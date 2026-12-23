"""Real production -m entry, rejection paths only; never a valid live request.

Children use execute()'s cwd/environment and unchanged argv prefix. This covers
module resolution and CLI/worker rejection, not successful hardware acquisition.
Run under the session's OS sandbox denying network and /dev access.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from tools import mosaico_ram_launcher as m


class ProductionCLI(unittest.TestCase):
    def call(self, *args):
        return subprocess.run(
            [sys.executable, '-B', '-m', 'tools.mosaico_ram_launcher', *args],
            cwd=m.ROOT,
            env={'PATH': '/usr/bin:/bin:/usr/sbin:/sbin', 'PYTHONDONTWRITEBYTECODE': '1'},
            stdin=subprocess.DEVNULL, capture_output=True, timeout=5,
            close_fds=True, start_new_session=True)

    def request_case(self, raw):
        existed = m.PRIVATE.exists()
        if not existed:
            m.PRIVATE.mkdir(mode=0o700)
        try:
            with tempfile.TemporaryDirectory(prefix='offline-cli-', dir=m.PRIVATE) as d:
                path = Path(d)
                os.chmod(path, 0o700)
                if raw is not None:
                    fd = os.open(path/'request.json', os.O_WRONLY|os.O_CREAT|os.O_EXCL, 0o600)
                    with os.fdopen(fd, 'wb') as stream:
                        stream.write(raw)
                before = {p.name: p.read_bytes() for p in path.iterdir()}
                result = self.call('--worker', str(path))
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b'')
                self.assertEqual(result.stderr, b'')
                self.assertEqual({p.name: p.read_bytes() for p in path.iterdir()}, before)
        finally:
            if not existed:
                m.PRIVATE.rmdir()  # Only remove the empty directory created here.

    def test_no_arguments_refuses_public_execution(self):
        result = self.call()
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, b'')
        self.assertEqual(result.stderr, b'No public device execution CLI. Separate bounded authorization required.\n')

    def test_unknown_mode_refuses_public_execution(self):
        result = self.call('--execute', 'OFFLINE_SENTINEL')
        self.assertEqual(result.returncode, 1)
        self.assertNotIn(b'OFFLINE_SENTINEL', result.stderr)
        self.assertIn(b'No public device execution CLI.', result.stderr)

    def test_external_worker_path_is_silent_and_untouched(self):
        with tempfile.TemporaryDirectory(prefix='loom-offline-cli-') as d:
            result = self.call('--worker', d)
            self.assertEqual((result.returncode, result.stdout, result.stderr), (2, b'', b''))
            self.assertEqual(list(Path(d).iterdir()), [])

    def test_missing_request_is_silent_and_unconsumed(self):
        self.request_case(None)

    def test_malformed_request_is_silent_and_unconsumed(self):
        self.request_case(b'PRIVATE_ERROR_SENTINEL{')

    def test_missing_authorization_is_silent_and_unconsumed(self):
        self.request_case(json.dumps({'ack': 'OFFLINE_NOT_AUTHORIZED', 'approved_at': 0}).encode())

    def test_invalid_authorization_timestamp_is_silent_and_unconsumed(self):
        self.request_case(json.dumps({'ack': m.ACK, 'approved_at': 0}).encode())


if __name__ == '__main__':
    unittest.main()
