"""Real installed Espressif solver, no registry/network and no version invention."""
from collections import OrderedDict
import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import yaml

from idf_component_manager.core import ComponentManager
from idf_component_manager.version_solver.version_solver import VersionSolver
from idf_component_manager.version_solver.mixology.failure import SolverFailure
from idf_component_tools.manager import ManifestManager
from idf_component_tools.utils import ProjectRequirements
from idf_component_manager.cmake_component_requirements import ComponentName, CMakeRequirementsManager

from tools import mosaico_local_dependencies_v5 as previous
from tools import mosaico_local_dependencies_v6 as local


class VideoReplacementTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.env = patch.dict(os.environ, IDF_TARGET='esp32s31')
        self.env.start()
        self.addCleanup(self.env.stop)
        network = patch('socket.socket.connect', side_effect=AssertionError('network forbidden'))
        network.start()
        self.addCleanup(network.stop)
        self.claw = self.component('claw_video', {'version': '2.1.0'})
        self.wrapper = self.component('esp_video', {'dependencies': {'tda-2030/claw_video': {
            'version': '^2.1', 'public': True, 'override_path': str(self.claw)}}})

    def component(self, name, data):
        folder = self.root / name
        folder.mkdir()
        (folder / 'CMakeLists.txt').write_text('idf_component_register()\n')
        (folder / 'idf_component.yml').write_text(yaml.safe_dump(data))
        return folder

    def load(self, path):
        return ManifestManager(path, path.name).load()

    def project(self, flags=None, fixed=True):
        spec = {'version': '^2.4.1', **(flags or {})}
        data = {'version': '0.2.0', 'dependencies': {'espressif/esp_video': spec}}
        if not fixed:
            data = previous.redirect_manifest(data, self.root / 'camera', {local.reviewed.VIDEO: self.wrapper})
        camera = self.component('camera', data)
        main_data = {'dependencies': {'camera': {'path': str(camera)}}}
        if fixed:
            main_data = local.video_override(main_data, self.root / 'main', self.wrapper)
        main = self.component('main', main_data)
        return ProjectRequirements([self.load(main)]), camera

    def test_reproduces_v5_constrained_versionless_wrapper_failure(self):
        requirements, _ = self.project(fixed=False)
        with self.assertRaises(SolverFailure):
            VersionSolver(requirements).solve()

    def test_official_solver_resolves_explicit_historical_replacement(self):
        requirements, _ = self.project({'public': True})
        solved = VersionSolver(requirements).solve().solved_components
        self.assertIn(local.reviewed.VIDEO, solved)
        video = solved[local.reviewed.VIDEO]
        self.assertEqual(video.source.resolved_path, self.wrapper)
        self.assertEqual(str(video.version), '*')
        self.assertIn('tda-2030/claw_video', solved)
        self.assertIsNone(self.load(self.wrapper).version)

    def test_inactive_original_edge_does_not_pull_replacement(self):
        requirements, _ = self.project({'rules': [{'if': 'target == esp32s3'}]})
        solved = VersionSolver(requirements).solve().solved_components
        self.assertNotIn(local.reviewed.VIDEO, solved)
        self.assertNotIn('tda-2030/claw_video', solved)

    def test_active_original_edge_keeps_original_constraint_and_condition(self):
        flags = {'public': True, 'rules': [{'if': 'target == esp32s31'}]}
        requirements, camera = self.project(flags)
        VersionSolver(requirements).solve()
        edge = self.load(camera).raw_requirements[0]
        self.assertEqual(edge.version, '^2.4.1')
        self.assertTrue(edge.is_public)
        self.assertEqual(edge.rules[0].if_clause, 'target == esp32s31')

    def test_redirect_does_not_change_incoming_video_spec(self):
        original = {'dependencies': {'espressif/esp_video': {
            'version': '^2.4.1', 'public': True, 'matches': [{'if': 'target == esp32s31'}]}}}
        after = local.redirect_manifest(original, self.root, {local.reviewed.VIDEO: self.wrapper})
        self.assertEqual(after, original)
        self.assertIsNot(after, original)

    def test_explicit_replacement_has_no_version_or_visibility(self):
        before = {'dependencies': {'idf': '>=6.2'}}
        after = local.video_override(before, self.root / 'main', self.wrapper)
        self.assertEqual(after['dependencies'], before['dependencies'])
        replacement = after['overrides'][0][local.reviewed.VIDEO]['with'][local.reviewed.VIDEO]
        self.assertEqual(replacement, {'path': '../esp_video'})
        self.assertNotIn('overrides', before)

    def test_existing_overrides_rejected(self):
        with self.assertRaises(ValueError):
            local.video_override({'overrides': [{'other': {}}]}, self.root, self.wrapper)

    def test_official_cmake_injection_retains_each_original_edge_visibility(self):
        # Execute official injection, not a reimplementation of its rules.
        cases = ({'public': True}, {'require': 'private'}, {'require': 'no'})
        names = ('consumer_public', 'consumer_private', 'consumer_no')
        folders = []
        for name, flags in zip(names, cases):
            folders.append(self.component(name, {'dependencies': {
                'espressif/esp_video': {'version': '^2.4.1', **flags}}}))
        main = self.component('main', local.video_override({}, self.root / 'main', self.wrapper))
        requirements = ProjectRequirements([self.load(main)])
        mapping = ComponentManager._cmake_override_requirements(requirements)
        self.assertEqual(mapping, {'espressif__esp_video': {'name': 'espressif__esp_video'}})
        cm = self.root / 'requirements.cmake'
        manager = CMakeRequirementsManager(cm)
        rows = OrderedDict((ComponentName('idf', n), {
            '__COMPONENT_SOURCE': '"project_extra_components"',
            'COMPONENT_DIR': str(self.root / n)}) for n in (*names, 'esp_video'))
        manager.dump(rows)
        listing = self.root / 'components.txt'
        listing.write_text('\n'.join(str(p) for p in folders))
        Path(str(listing) + '.overrides').write_text(json.dumps(mapping))
        ComponentManager(str(self.root), interface_version=3).inject_requirements(cm, listing, 0)
        actual = manager.load()
        public = actual[ComponentName('idf', names[0])]
        private = actual[ComponentName('idf', names[1])]
        no = actual[ComponentName('idf', names[2])]
        self.assertEqual(public['REQUIRES'], ['esp_video'])
        self.assertEqual(public['MANAGED_REQUIRES'], ['esp_video'])
        self.assertEqual(private['PRIV_REQUIRES'], ['esp_video'])
        self.assertEqual(private['MANAGED_PRIV_REQUIRES'], ['esp_video'])
        self.assertFalse(set(no) & {'REQUIRES', 'PRIV_REQUIRES', 'MANAGED_REQUIRES', 'MANAGED_PRIV_REQUIRES'})

    def test_graph_gate_remains_strict(self):
        original = {'target': 'esp32s31', 'direct_dependencies': ['x'], 'dependencies': {'x': {}}}
        changed = copy.deepcopy(original)
        changed['dependencies']['y'] = {}
        self.assertIn('inventory', local.graph_differences(original, changed))
        cmake = {'build_component_info': {'camera': {'reqs': ['esp_video']}}}
        changed_cmake = copy.deepcopy(cmake)
        changed_cmake['build_component_info']['camera']['reqs'] = []
        self.assertIn('camera', local.cmake_graph_differences(cmake, changed_cmake))
