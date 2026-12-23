"""Focused source override contracts; real solver/build checked separately."""
from pathlib import Path
import tempfile
import unittest
import yaml
from tools import mosaico_local_dependencies as local


class LocalDependenciesTests(unittest.TestCase):
    def test_overrides_do_not_change_direct_dependencies(self):
        before = 'dependencies:\n  espressif/button: ^4\n'
        after = yaml.safe_load(local.write_overrides(before, {'espressif/button': {}, 'example': {}}))
        self.assertEqual(after['dependencies'], yaml.safe_load(before)['dependencies'])
        self.assertEqual(len(after['overrides']), 2)
        self.assertEqual(after['overrides'][0]['espressif/button']['with']['espressif/button']['path'], '../managed_components/espressif__button')

    def test_existing_override_rejected(self):
        with self.assertRaises(ValueError):
            local.write_overrides('overrides: [{x: {with: {x: {path: .}}}}]', {'x': {}})

    def test_unlocked_and_missing_inventory_rejected(self):
        for lock in ({'dependencies': {}}, {'dependencies': {'x': {'source': {'type': 'git'}}}}):
            with self.assertRaises(ValueError):
                local.external_components(lock)

    def test_graph_normalizes_only_source_selectors(self):
        old = {'dependencies': [{'name': 'button', 'version': '^4', 'public': True, 'rules': [{'if': 'target == esp32s31'}]}]}
        new = {'dependencies': [{'name': 'espressif/button', 'path': '../managed_components/espressif__button', 'public': True, 'rules': [{'if': 'target == esp32s31'}]}]}
        self.assertEqual(local.edges(old), local.edges(new))
        new['dependencies'][0]['public'] = False
        self.assertNotEqual(local.edges(old), local.edges(new))

    def test_inventory_requires_cmake_and_rejects_symlinks(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            with self.assertRaises(ValueError):
                local.inventory(path)
            (path / 'CMakeLists.txt').write_text('')
            self.assertEqual(len(local.inventory(path)), 1)
            (path / 'link').symlink_to(path / 'CMakeLists.txt')
            with self.assertRaises(ValueError):
                local.inventory(path)

    def test_versions_and_sources_kept_as_provenance(self):
        entry = {'source': {'type': 'git', 'git': 'https://example.invalid/r.git'}, 'version': 'abc', 'component_hash': 'a' * 64}
        self.assertEqual(local.external_components({'dependencies': {'x': entry}})['x'], entry)

    def test_parent_traversal_component_name_rejected(self):
        with self.assertRaises(ValueError):
            local.write_overrides('dependencies: {}', {'../x': {}})
