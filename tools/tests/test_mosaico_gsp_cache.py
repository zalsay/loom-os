"""Offline official cache/downloader resolution and fail-closed input contracts."""
import copy
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from tools import mosaico_gsp_cache as cache
from tools import mosaico_legacy_build as build


class CacheTests(unittest.TestCase):
    def test_metadata_exact_reviewed_artifact(self):
        cache.validate_metadata(dict(version=cache.VERSION, manifest_url=cache.MANIFEST_URL, artifact=copy.deepcopy(cache.ARTIFACT)))

    def test_metadata_rejects_changed_version(self):
        with self.assertRaises(ValueError):
            cache.validate_metadata(dict(version='0.9.1', manifest_url=cache.MANIFEST_URL, artifact=cache.ARTIFACT))

    def test_metadata_rejects_changed_signing_identity(self):
        artifact = dict(cache.ARTIFACT, key_id='other')
        with self.assertRaises(ValueError):
            cache.validate_metadata(dict(version=cache.VERSION, manifest_url=cache.MANIFEST_URL, artifact=artifact))

    def test_metadata_rejects_wrong_host(self):
        with self.assertRaises(ValueError):
            cache.validate_metadata(dict(version=cache.VERSION, manifest_url=cache.MANIFEST_URL, artifact=dict(cache.ARTIFACT, arch='x86_64')))

    def test_environment_is_child_only_and_clears_direct_bypasses(self):
        original = dict(PATH='/example/bin', **{key: 'unreviewed' for key in cache.AMBIENT_OVERRIDES},
                        GSP_TOOLS_CACHE_DIR='/wrong', GSP_TOOLS_NO_AUTO_DOWNLOAD='0')
        before = dict(original)
        result = cache.offline_environment(original, cache.ROOT / cache.CACHE_RELATIVE)
        self.assertEqual(original, before)
        self.assertEqual(result['PATH'], '/example/bin')
        self.assertEqual(result['GSP_TOOLS_CACHE_DIR'], str(cache.ROOT / cache.CACHE_RELATIVE))
        self.assertEqual(result['GSP_TOOLS_NO_AUTO_DOWNLOAD'], '1')
        self.assertFalse(set(cache.AMBIENT_OVERRIDES) & set(result))

    def test_environment_rejects_relative_cache(self):
        with self.assertRaises(ValueError):
            cache.offline_environment({}, Path('relative'))

    def test_existing_cache_receipt_metadata_and_binary_match(self):
        result, evidence = cache.verified_environment(build.build_environment())
        self.assertFalse(evidence['deployment_ready'])
        self.assertEqual(evidence['executable_sha256'], cache.BINARY_SHA)
        self.assertEqual(result['GSP_TOOLS_NO_AUTO_DOWNLOAD'], '1')

    def test_changed_binary_digest_stops_before_execution(self):
        real_digest = cache.digest
        def changed(path):
            return '0' * 64 if path.name == 'gspc' else real_digest(path)
        with patch.object(cache, 'digest', side_effect=changed), self.assertRaisesRegex(ValueError, 'digest'):
            cache.verified_environment({})

    def test_missing_inputs_fail_closed(self):
        with tempfile.TemporaryDirectory() as directory, self.assertRaisesRegex(ValueError, 'missing'):
            cache.verified_environment({}, Path(directory))

    def test_official_cached_validates_existing_binary_without_network(self):
        from gsp.manager import GspManager
        _, evidence = cache.verified_environment({})
        with patch.object(socket.socket, 'connect', side_effect=AssertionError('network forbidden')):
            actual = GspManager(cache_dir=Path(evidence['cache'])).cached(cache.VERSION)
        self.assertEqual(actual, Path(evidence['executable']))

    def run_downloader(self, environment):
        # Exact official snapshot source, with OS denial inherited by every child.
        downloader = build.NATIVE / 'source/components/mosaic_ui/tools/download_gspc.py'
        self.assertEqual(cache.digest(downloader), 'b4986a7a83af55777f15954f210adc5224c8c32f703d5e1a6ad714a9a411c34a')
        component = build.NATIVE / 'source/managed_components/espressif__esp-gsp'
        return subprocess.run(['/usr/bin/sandbox-exec', '-p', '(version 1)(allow default)(deny network*)',
                               sys.executable, str(downloader), '--component-dir', str(component)],
                              env=environment, capture_output=True, text=True, timeout=20)

    def test_actual_official_downloader_selects_verified_cache(self):
        environment, evidence = cache.verified_environment(build.build_environment())
        result = self.run_downloader(environment)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), evidence['executable'])

    def test_actual_official_downloader_missing_cache_never_downloads(self):
        with tempfile.TemporaryDirectory() as directory:
            result = self.run_downloader(cache.offline_environment(build.build_environment(), Path(directory)))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('automatic download is disabled', result.stderr)
            self.assertNotIn('failed to download', result.stderr)
            self.assertEqual(list(Path(directory).iterdir()), [])


if __name__ == '__main__':
    unittest.main()
