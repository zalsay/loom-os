"""Pure policy/ticket checks; original GSP downloader tests remain unchanged."""
from pathlib import Path
import tempfile
import unittest
from tools import mosaico_offline_phases as phases


class PhaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name).resolve()
        self.args = dict(session='new-session', sources={'script': '1'*64},
                         host=dict(tests=881, failures=0, errors=0, skipped=0),
                         modules=['a', 'b'], expected_count=881, exit_code=0, log_sha256='2'*64)

    def test_regression_exact_original_policy(self):
        self.assertEqual(phases.policy('regression'), '(version 1)(allow default)(deny network*)')

    def test_configuration_retains_network_and_source_denial(self):
        value = phases.policy('configure', [self.directory])
        self.assertTrue(value.startswith(phases.NETWORK_ONLY))
        self.assertIn('(deny file-write* (subpath "'+str(self.directory)+'"))', value)

    def test_unknown_phase(self):
        with self.assertRaises(ValueError): phases.policy('other')

    def test_regression_extra_restriction_rejected(self):
        with self.assertRaises(ValueError): phases.policy('regression', [self.directory])

    def test_config_without_protection(self):
        with self.assertRaises(ValueError): phases.policy('configure')

    def test_config_root_rejected(self):
        with self.assertRaises(ValueError): phases.policy('configure', ['/'])

    def test_config_relative_rejected(self):
        with self.assertRaises(ValueError): phases.policy('configure', ['relative'])

    def test_config_symlink_rejected(self):
        link = self.directory/'link'; link.symlink_to(self.directory, target_is_directory=True)
        with self.assertRaises(ValueError): phases.policy('configure', [link])

    def test_config_duplicate_rejected(self):
        with self.assertRaises(ValueError): phases.policy('configure', [self.directory, self.directory])

    def test_complete_binding_is_deterministic(self):
        self.assertEqual(phases.binding(**self.args), phases.binding(**self.args))

    def test_nonzero_process_not_accepted(self):
        with self.assertRaises(ValueError): phases.binding(**dict(self.args, exit_code=2))

    def test_failed_test_not_accepted(self):
        self.args['host']['failures'] = 1
        with self.assertRaises(ValueError): phases.binding(**self.args)

    def test_skipped_test_not_accepted(self):
        self.args['host']['skipped'] = 1
        with self.assertRaises(ValueError): phases.binding(**self.args)

    def test_changed_session_changes_binding(self):
        self.assertNotEqual(phases.binding(**self.args), phases.binding(**dict(self.args, session='old-session')))

    def test_changed_source_changes_binding(self):
        self.assertNotEqual(phases.binding(**self.args), phases.binding(**dict(self.args, sources={'script': '3'*64})))

    def test_invalid_digest_rejected(self):
        with self.assertRaises(ValueError): phases.binding(**dict(self.args, log_sha256='bad'))
