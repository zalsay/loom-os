"""Source redirection must not replace edge conditions or visibility."""
import copy
from pathlib import Path
import tempfile
import unittest
import yaml

from tools import mosaico_local_dependencies_v5 as local


class PerEdgeDependenciesTests(unittest.TestCase):
    def redirect(self, spec):
        data = {'version': '1.0.0', 'dependencies': {'espressif/x': spec, 'idf': '>=5.0'}}
        result = local.redirect_manifest(data, Path('/copy/main'), {'espressif/x': Path('/copy/vendor/frozen/x')})
        self.assertEqual(local.semantic_manifest(data), local.semantic_manifest(result))
        self.assertEqual(result['dependencies']['idf'], '>=5.0')
        return result['dependencies']['espressif/x']

    def test_string_version(self):
        self.assertEqual(self.redirect('^1.2'), {'version': '^1.2', 'override_path': '../vendor/frozen/x'})

    def test_private_default_not_promoted(self):
        self.assertNotIn('public', self.redirect({'version': '*'}))
        self.assertNotIn('require', self.redirect({'version': '*'}))

    def test_each_visibility_preserved(self):
        for flags in ({'public': True}, {'public': False}, {'require': 'public'},
                      {'require': 'private'}, {'require': 'no'}, {'require': False}):
            with self.subTest(flags=flags):
                result = self.redirect({'version': '*', **flags})
                for k, v in flags.items():
                    self.assertEqual(result[k], v)

    def test_conditions_and_rule_versions_preserved(self):
        rules = [{'if': '$CONFIG{X} == True', 'version': '^2'}, {'if': 'target == esp32s31'}]
        matches = [{'if': 'target == esp32s31'}]
        result = self.redirect({'rules': rules, 'matches': matches, 'version': '*', 'require': 'public'})
        self.assertEqual(result['rules'], rules)
        self.assertEqual(result['matches'], matches)

    def test_git_subdirectory_is_replaced_not_used_as_path(self):
        result = self.redirect({'git': 'https://example.invalid/source', 'path': 'components/x', 'version': 'deadbeef'})
        self.assertNotIn('git', result)
        self.assertNotIn('path', result)
        self.assertEqual(result['version'], '*')

    def test_conditional_git_revision_not_silently_removed(self):
        with self.assertRaises(ValueError):
            self.redirect({'git': 'https://example.invalid/source', 'version': 'deadbeef',
                           'rules': [{'if': 'target == esp32s31', 'version': 'other-ref'}]})

    def test_official_parser_git_to_local_and_visibility(self):
        from idf_component_tools.manager import ManifestManager
        from tools import mosaico_local_dependencies_v3 as failed
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            directory, target = root / 'main', root / 'vendor/fixture'
            directory.mkdir()
            target.mkdir(parents=True)
            (target / 'CMakeLists.txt').write_text('idf_component_register()\n')
            original = {'dependencies': {'espressif/fixture': {'git': 'https://example.invalid/fixture',
                'version': '91e5e0b1aeb49d59697bb2db0f243d3463a786e6', 'public': True,
                'rules': [{'if': 'target == esp32s31'}]}}}
            path = directory / 'idf_component.yml'
            invalid = failed.redirect_manifest(original, directory, {'espressif/fixture': target})
            path.write_text(yaml.safe_dump(invalid))
            negative = ManifestManager(directory, 'main')
            self.assertFalse(negative.is_valid)
            self.assertTrue(any('Invalid version specification' in error for error in negative.validation_errors))
            self.assertFalse(any('Invalid component name' in error for error in negative.validation_errors))
            fixed = local.redirect_manifest(original, directory, {'espressif/fixture': target})
            path.write_text(yaml.safe_dump(fixed))
            parsed = ManifestManager(directory, 'main').load()
            edge = parsed.raw_requirements[0]
            self.assertTrue(edge.is_public)
            self.assertEqual(edge.version, '*')
            self.assertEqual(edge.source.resolved_path, target)
            self.assertEqual(edge.rules[0].if_clause, 'target == esp32s31')

    def test_input_not_mutated(self):
        value = {'dependencies': {'x': {'version': '*', 'public': True}}}
        before = copy.deepcopy(value)
        local.redirect_manifest(value, Path('/main'), {'espressif/x': Path('/vendor/x')})
        self.assertEqual(value, before)

    def test_global_overrides_rejected(self):
        with self.assertRaises(ValueError):
            local.redirect_manifest({'overrides': [{'x': {}}]}, Path('/main'), {})

    def test_unsupported_declaration_rejected(self):
        for value in (False, None, 4):
            with self.assertRaises(ValueError):
                self.redirect(value)

    def test_vendor_not_manager_owned(self):
        for name in ('espressif/mdns', 'mosaico_module_mgr', local.reviewed.VIDEO):
            self.assertNotIn('managed_components', local.component_path(name).parts)
        self.assertEqual(local.component_path(local.reviewed.VIDEO), Path(local.reviewed.VIDEO_PATH))

    def test_relocated_git_sibling_selects_historical_project_root(self):
        before = {'dependencies': {'mosaico_boot_splash': {
            'version': '*', 'override_path': '../mosaico_boot_splash', 'public': True}}}
        after = local.redirect_manifest(before, Path('/copy/vendor/frozen/bsp'),
            {'espressif/mosaico_boot_splash': Path('/copy/components/mosaico_boot_splash')})
        edge = after['dependencies']['mosaico_boot_splash']
        self.assertEqual(edge['override_path'], '../../../components/mosaico_boot_splash')
        self.assertTrue(edge['public'])
        self.assertEqual(local.semantic_manifest(before), local.semantic_manifest(after))

    def test_visibility_normalization_only(self):
        edges = local.normalized_edges
        self.assertEqual(edges({'dependencies': [{'name': 'x'}]}),
                         edges({'dependencies': [{'name': 'espressif/x', 'require': 'private'}]}))
        self.assertEqual(edges({'dependencies': [{'name': 'x', 'public': True}]}),
                         edges({'dependencies': [{'name': 'x', 'require': 'public'}]}))
        self.assertNotEqual(edges({'dependencies': [{'name': 'x'}]}),
                            edges({'dependencies': [{'name': 'x', 'require': 'public'}]}))

    def test_changed_condition_is_not_normalized_away(self):
        a = {'dependencies': [{'name': 'x', 'rules': [{'if': 'target == esp32s31'}]}]}
        b = {'dependencies': [{'name': 'x', 'rules': [{'if': 'target == esp32s3'}]}]}
        self.assertNotEqual(local.normalized_edges(a), local.normalized_edges(b))

    def test_lock_diff_reports_inventory_direct_edges_target(self):
        a = {'target': 'esp32s31', 'direct_dependencies': ['x'], 'dependencies': {'x': {}}}
        self.assertEqual(local.graph_differences(a, copy.deepcopy(a)), {})
        b = {'target': 'esp32', 'direct_dependencies': ['x', 'z'], 'dependencies': {
            'x': {'dependencies': [{'name': 'z'}]}, 'z': {}}}
        self.assertEqual(set(local.graph_differences(a, b)), {'target', 'inventory', 'direct', 'edges'})

    def test_cmake_effective_graph_is_separate_and_strict(self):
        a = {'build_component_info': {'x': {'reqs': ['y'], 'priv_reqs': ['z']}}}
        self.assertEqual(local.cmake_graph_differences(a, copy.deepcopy(a)), {})
        b = copy.deepcopy(a)
        b['build_component_info']['x']['reqs'], b['build_component_info']['x']['priv_reqs'] = ['z'], ['y']
        self.assertIn('x', local.cmake_graph_differences(a, b))

    def test_missing_cmake_component_not_allowed(self):
        self.assertEqual(local.cmake_graph_differences({'build_component_info': {'x': {}}},
                                                     {'build_component_info': {}})['inventory']['missing'], ['x'])
