"""Keep v5 cases; compare filesystem identity after macOS path resolution."""
from pathlib import Path
import tempfile

import yaml

from tools import mosaico_local_dependencies_v5 as local
from tools.tests import test_mosaico_local_dependencies_v5 as previous


class PerEdgeDependenciesTests(previous.PerEdgeDependenciesTests):
    def test_official_parser_git_to_local_and_visibility(self):
        from idf_component_tools.manager import ManifestManager
        from tools import mosaico_local_dependencies_v3 as failed
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            directory, target = root / 'main', root / 'vendor/fixture'
            directory.mkdir()
            target.mkdir(parents=True)
            (target / 'CMakeLists.txt').write_text('idf_component_register()\n')
            original = {'dependencies': {'espressif/fixture': {
                'git': 'https://example.invalid/fixture',
                'version': '91e5e0b1aeb49d59697bb2db0f243d3463a786e6',
                'public': True, 'rules': [{'if': 'target == esp32s31'}]}}}
            path = directory / 'idf_component.yml'
            invalid = failed.redirect_manifest(original, directory, {'espressif/fixture': target})
            path.write_text(yaml.safe_dump(invalid))
            negative = ManifestManager(directory, 'main')
            self.assertFalse(negative.is_valid)
            self.assertTrue(any('Invalid version specification' in e for e in negative.validation_errors))
            self.assertFalse(any('Invalid component name' in e for e in negative.validation_errors))
            fixed = local.redirect_manifest(original, directory, {'espressif/fixture': target})
            path.write_text(yaml.safe_dump(fixed))
            parsed = ManifestManager(directory, 'main').load()
            edge = parsed.raw_requirements[0]
            self.assertTrue(edge.is_public)
            self.assertEqual(edge.version, '*')
            # Official LocalSource resolves /var to /private/var on macOS.
            # Compare canonical paths AND inode identity, not weaker suffixes.
            self.assertEqual(edge.source.resolved_path.resolve(), target.resolve())
            self.assertTrue(edge.source.resolved_path.samefile(target))
            self.assertEqual(edge.rules[0].if_clause, 'target == esp32s31')
