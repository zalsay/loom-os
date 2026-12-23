"""Offline visibility guard and real official local-root lock serialization."""
import copy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import yaml
from idf_component_manager.version_solver.version_solver import VersionSolver
from idf_component_tools.lock.manager import LockManager
from idf_component_tools.manager import ManifestManager
from idf_component_tools.manifest import ComponentRequirement
from idf_component_tools.utils import ProjectRequirements
from tools import mosaico_manifest_semantics as guard
from tools import mosaico_dependency_contract as old


class SemanticsTests(unittest.TestCase):
    def setUp(self):
        p = patch('socket.socket.connect', side_effect=AssertionError('network forbidden'))
        p.start(); self.addCleanup(p.stop)
        env = patch.dict(os.environ, IDF_TARGET='esp32s31')
        env.start(); self.addCleanup(env.stop)
        self.original = dict(version='1.0.0', description='preserve', dependencies={
            'espressif/fixture': dict(version='^1.0', require='public')})
        self.metadata = dict(dependencies={'espressif/fixture': dict(
            name='espressif/fixture', version='^1.0', require='private', rules=[], matches=[])})
        self.raw = dict(source='service', name='fixture', namespace='espressif',
                        spec='^1.0', is_public=False, require=True, rules=[], matches=[])

    def audit(self): return guard.audit_manifest(self.original, self.metadata)

    def test_conflict_report(self):
        self.assertEqual(self.audit()['conflicts'][0]['native'], 'public')
        self.assertEqual(self.audit()['conflicts'][0]['api'], 'private')

    def test_conflict_rejected(self):
        with self.assertRaisesRegex(ValueError, 'visibility conflict'):
            guard.bind_native_manifest(self.original, self.metadata)

    def test_inputs_immutable(self):
        a, b = copy.deepcopy(self.original), copy.deepcopy(self.metadata)
        self.audit(); self.assertEqual(self.original, a); self.assertEqual(self.metadata, b)

    def test_public_agreement(self):
        self.metadata['dependencies']['espressif/fixture']['require'] = 'public'
        self.assertEqual(guard.bind_native_manifest(self.original, self.metadata), self.original)

    def test_private_agreement(self):
        self.original['dependencies']['espressif/fixture']['require'] = 'private'
        self.assertTrue(self.audit()['equivalent'])

    def test_no_agreement(self):
        self.original['dependencies']['espressif/fixture']['require'] = 'no'
        self.metadata['dependencies']['espressif/fixture']['require'] = 'no'
        self.assertEqual(guard.bind_native_manifest(self.original, self.metadata), self.original)

    def test_default_private_preserved(self):
        del self.original['dependencies']['espressif/fixture']['require']
        self.assertEqual(guard.bind_native_manifest(self.original, self.metadata), self.original)

    def test_string_private_preserved(self):
        self.original['dependencies']['espressif/fixture'] = '^1.0'
        self.assertEqual(guard.bind_native_manifest(self.original, self.metadata), self.original)

    def test_deprecated_public_preserved(self):
        self.original['dependencies']['espressif/fixture'] = dict(version='^1.0', public=True)
        self.metadata['dependencies']['espressif/fixture']['require'] = 'public'
        self.assertEqual(guard.bind_native_manifest(self.original, self.metadata), self.original)

    def test_bool_false_no(self):
        self.original['dependencies']['espressif/fixture']['require'] = False
        self.metadata['dependencies']['espressif/fixture']['require'] = 'no'
        self.assertEqual(guard.bind_native_manifest(self.original, self.metadata), self.original)

    def test_deep_copy(self):
        self.metadata['dependencies']['espressif/fixture']['require'] = 'public'
        bound = guard.bind_native_manifest(self.original, self.metadata)
        bound['dependencies'].clear(); self.assertTrue(self.original['dependencies'])

    def test_condition_preserved(self):
        rule = [{'if':'target == esp32s31', 'version':'~1.0'}]
        self.original['dependencies']['espressif/fixture']['rules'] = copy.deepcopy(rule)
        self.metadata['dependencies']['espressif/fixture']['rules'] = copy.deepcopy(rule)
        self.assertEqual(self.audit()['edges'][0]['shape']['rules'], rule)

    def test_inactive_condition_conflict_not_ignored(self):
        rule = [{'if':'target == esp32'}]
        self.original['dependencies']['espressif/fixture']['matches'] = copy.deepcopy(rule)
        self.metadata['dependencies']['espressif/fixture']['matches'] = copy.deepcopy(rule)
        self.assertFalse(self.audit()['equivalent'])

    def test_constraint_drift(self):
        self.metadata['dependencies']['espressif/fixture']['version'] = '^2.0'
        with self.assertRaisesRegex(ValueError, 'constraint or'): self.audit()

    def test_condition_drift(self):
        self.metadata['dependencies']['espressif/fixture']['matches'] = [{'if':'target == esp32'}]
        with self.assertRaisesRegex(ValueError, 'condition'): self.audit()

    def test_missing_edge(self):
        self.original['dependencies'].clear()
        with self.assertRaisesRegex(ValueError, 'inventory'): self.audit()

    def test_duplicate_alias(self):
        self.original['dependencies']['fixture'] = '^1.0'
        with self.assertRaisesRegex(ValueError, 'duplicate'): self.audit()

    def test_git_not_rebound(self):
        self.original['dependencies']['espressif/fixture']['git'] = 'https://invalid.test/source'
        with self.assertRaisesRegex(ValueError, 'local/git'): self.audit()

    def test_global_override_rejected(self):
        self.original['overrides'] = {'x': 'y'}
        with self.assertRaisesRegex(ValueError, 'override'): self.audit()

    def test_unknown_api_require(self):
        self.metadata['dependencies']['espressif/fixture']['require'] = 'unknown'
        with self.assertRaisesRegex(ValueError, 'visibility'): self.audit()

    def test_api_private(self): self.assertEqual(guard.api_visibility(self.raw), 'private')
    def test_api_public(self):
        self.raw['is_public'] = True
        self.assertEqual(guard.api_visibility(self.raw), 'public')
    def test_api_no(self):
        self.raw['require'] = False
        self.assertEqual(guard.api_visibility(self.raw), 'no')
    def test_api_missing_flag(self):
        del self.raw['is_public']
        with self.assertRaisesRegex(ValueError, 'explicit boolean'): guard.api_visibility(self.raw)
    def test_api_integer_flag(self):
        self.raw['require'] = 1
        with self.assertRaisesRegex(ValueError, 'explicit boolean'): guard.api_visibility(self.raw)
    def test_old_behavior_retained(self):
        self.assertEqual(old.bind_api_manifest(self.original, self.metadata)
                         ['dependencies']['espressif/fixture']['require'], 'private')
        self.assertEqual(self.original['dependencies']['espressif/fixture']['require'], 'public')
    def test_audit_does_not_accept_graph(self):
        self.assertFalse(self.audit()['strict_graph_accepted'])
        self.assertFalse(self.audit()['deployment_ready'])


class RootSerializationTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup)
        self.root = Path(t.name).resolve()
        p = patch('socket.socket.connect', side_effect=AssertionError('network forbidden'))
        p.start(); self.addCleanup(p.stop)
        e = patch.dict(os.environ, IDF_TARGET='esp32s31'); e.start(); self.addCleanup(e.stop)

    def manifest(self, name, deps):
        folder = self.root/name; folder.mkdir()
        (folder/'idf_component.yml').write_text(yaml.safe_dump(dict(version='1.0.0', dependencies=deps)))
        (folder/'CMakeLists.txt').write_text('idf_component_register()\n')
        return ManifestManager(folder, name).load()

    def solve(self, visibility='private'):
        main = self.manifest('main', {'owner':dict(path='../owner', version='^1.0')})
        owner = self.manifest('owner', {'leaf':dict(path='../leaf', version='^1.0', require=visibility)})
        leaf = self.manifest('leaf', {})
        solved = VersionSolver(ProjectRequirements([main, owner, leaf])).solve()
        path = self.root/'dependencies.lock'; LockManager(str(path)).dump(solved)
        return owner, solved, yaml.safe_load(path.read_text())

    def test_real_root_lock_empty(self):
        owner, solved, lock = self.solve()
        self.assertEqual(lock['dependencies']['owner']['dependencies'], [])
        self.assertEqual(len(owner.requirements), 1)
        self.assertIn('leaf', solved.solved_components)

    def test_public_root_lock_empty(self):
        owner, _, lock = self.solve('public')
        self.assertTrue(owner.requirements[0].is_public)
        self.assertEqual(lock['dependencies']['owner']['dependencies'], [])

    def test_no_root_lock_empty_does_not_remove_source(self):
        owner, solved, lock = self.solve('no')
        self.assertFalse(owner.requirements[0].is_required)
        self.assertIn('leaf', solved.solved_components)
        self.assertEqual(lock['dependencies']['owner']['dependencies'], [])

    def test_lock_roundtrip_retains_empty_record(self):
        _, _, lock = self.solve()
        loaded = LockManager(str(self.root/'dependencies.lock')).load()
        self.assertEqual(loaded.model_dump()['dependencies']['owner']['dependencies'], [])
        self.assertIn('leaf', lock['direct_dependencies'])

    def test_parser_edge_survives_lock_dump(self):
        owner, _, _ = self.solve('public')
        self.assertEqual(owner.requirements[0].name, 'leaf')
        self.assertEqual(owner.requirements[0].version, '^1.0')
        self.assertEqual(guard.effective(owner.requirements[0]), 'public')
