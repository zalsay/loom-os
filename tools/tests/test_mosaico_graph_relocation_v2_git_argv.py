"""Independent correction of session257's one test-fixture mock collision.

Inherit the same 49 other tests; replace only the Git argv check. This module
is for the next recorded session, not a rewrite or rerun of session257.
"""
import os
from unittest import mock

from tools.tests import test_mosaico_graph_relocation_v2 as previous

# Capture the real implementation at collection time, before fixture setUp
# intentionally substitutes r.git_read for all synthetic provenance tests.
_git_read_implementation = previous.r.git_read


class CorrectedLinkRelocationTests(previous.LinkRelocationTests):
    def test_readonly_git_argv_and_environment(self):
        with mock.patch.dict(os.environ, {'GIT_DIR': 'untrusted'}), mock.patch.object(
                previous.r.subprocess, 'check_output', return_value=b'fixed') as call:
            self.assertEqual(_git_read_implementation(self.root, 'rev-parse', 'HEAD'), b'fixed')
        args, kwargs = call.call_args
        self.assertIn('--no-optional-locks', args[0])
        self.assertIn('core.fsmonitor=false', args[0])
        self.assertEqual(kwargs['env']['GIT_NO_REPLACE_OBJECTS'], '1')
        self.assertEqual(kwargs['env']['GIT_OPTIONAL_LOCKS'], '0')
        self.assertNotIn('GIT_DIR', kwargs['env'])
        self.assertEqual(kwargs['timeout'], 15)
