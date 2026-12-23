"""Exact exceptions only; no firmware/device acceptance inferred."""
import tempfile
from pathlib import Path
import unittest
import yaml
from tools import mosaico_local_dependencies_v2 as local


class ReviewedLocalDependenciesTests(unittest.TestCase):
    def test_exact_sensor_patch_only(self):
        before = {local.SENSOR: local.SENSOR_BEFORE, 'CMakeLists.txt': 'same'}
        after = dict(before, **{local.SENSOR: local.SENSOR_AFTER})
        self.assertEqual(set(local.sensor_difference(before, after)), {local.SENSOR})
        for changed in ({**after, 'new.c': 'x'}, {**after, 'CMakeLists.txt': 'drift'}, before):
            with self.assertRaises(ValueError):
                local.sensor_difference(before, changed)

    def test_stub_has_only_reviewed_two_files(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            (path / 'CMakeLists.txt').write_text('idf_component_register()\n')
            (path / 'idf_component.yml').write_text('dependencies:\n  tda-2030/claw_video:\n    version: ^2.1\n    public: true\n')
            self.assertEqual(len(local.video_stub(path)), 2)
            (path / 'extra').write_text('')
            with self.assertRaises(ValueError):
                local.video_stub(path)

    def test_stub_path_and_direct_graph_preserved(self):
        text = 'dependencies:\n  app_claw:\n    path: ../components/app_claw\n'
        data = yaml.safe_load(local.write_overrides(text, {local.VIDEO: {}}))
        self.assertEqual(data['dependencies'], yaml.safe_load(text)['dependencies'])
        self.assertEqual(data['overrides'][0][local.VIDEO]['with'][local.VIDEO]['path'], '../' + local.VIDEO_PATH)

    def test_graph_allows_only_exact_stub_exception(self):
        old = dict(target='esp32s31', direct_dependencies=['x'], dependencies={
            local.VIDEO: {'dependencies': [{'name': 'old_registry_dependency'}]},
            'x': {'dependencies': [{'name': 'a', 'require': 'private'}]}})
        new = {**old, 'dependencies': {**old['dependencies'], local.VIDEO: {
            'dependencies': [{'name': 'tda-2030/claw_video', 'require': 'public', 'version': '^2.1'}]}}}
        local.check_graph(old, new)
        new['dependencies'][local.VIDEO]['dependencies'][0]['require'] = 'private'
        with self.assertRaises(ValueError):
            local.check_graph(old, new)

    def test_extra_component_or_direct_dependency_rejected(self):
        old = dict(target='esp32s31', direct_dependencies=['x'], dependencies={'x': {}})
        for new in ({**old, 'dependencies': {'x': {}, 'extra': {}}},
                    {**old, 'direct_dependencies': ['x', 'extra']}, {**old, 'target': 'esp32'}):
            with self.assertRaises(ValueError):
                local.check_graph(old, new)
