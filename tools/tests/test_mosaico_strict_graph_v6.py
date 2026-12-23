"""Inactive local sources: official conditions, exact paths, dual-output gate.

Synthetic output fixtures are not a CMake solve or a device acceptance.
"""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import yaml
from tools import mosaico_strict_graph_v6 as graph


class InactiveLocalTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='loom-inactive-local-')
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.old, self.new = self.root/'old', self.root/'new'
        self.spec = graph.source_spec()
        self.spec['targets'] = [copy.deepcopy(self.spec['targets'][0])]
        self.spec['config_boundary'] = {'ESP_BOARD_DEV_DISPLAY_LCD_SUPPORT': True,
                                       'APP_CLAW_SYSTEM_UI_ENABLE': False}
        target = self.spec['targets'][0]
        self.name = target['name']
        self.edge = dict(name=self.name, **target['declaration'])
        self.refs = {'app_claw': {}}
        for side, root in (('before', self.old), ('after', self.new)):
            owner = root/self.spec[side+'_owner']; owner.mkdir(parents=True)
            (owner/'CMakeLists.txt').write_text('idf_component_register()\n')
            manifest = owner/'idf_component.yml'
            manifest.write_text(yaml.safe_dump({'dependencies': {self.name: target['declaration']}}))
            self.spec[side+'_manifest_sha256'] = graph.sha(manifest)
            self.refs['app_claw'].update({side: str(owner), 'files_'+side: graph.inventory(owner)})
            folder = root/target['relative']; folder.mkdir(parents=True)
            (folder/'CMakeLists.txt').write_text('idf_component_register()\n')
            (folder/'source.c').write_text('void inactive(void) {}\n')
            target['files'] = graph.inventory(folder)
            self.write_config(root, self.spec['config_boundary'])
        self.spec['old_sdkconfig_sha256'] = graph.sha(self.old/'sdkconfig')
        self.spec['old_config_json_sha256'] = graph.sha(self.old/'build/config/sdkconfig.json')
        self.node = dict(source={'type': 'local', 'path': 'components/app_claw'}, version='*',
                         dependencies=[copy.deepcopy(self.edge)])
        self.lock = dict(target='esp32s31', dependencies={'app_claw': self.node})
        self.refs['app_claw']['provenance'] = copy.deepcopy(self.node)
        self.description = {'build_component_info': {'app_claw': self.cmake_node(self.refs['app_claw']['before'])}}

    @staticmethod
    def cmake_node(path):
        return dict(dir=str(path), alias='idf::app_claw', target='___idf_app_claw',
                    prefix='idf', type='LIBRARY', lib='__idf_app_claw',
                    reqs=[], priv_reqs=[], managed_reqs=[], managed_priv_reqs=[])

    @staticmethod
    def write_config(root, values):
        folder = root/'build/config'; folder.mkdir(parents=True, exist_ok=True)
        (folder/'sdkconfig.json').write_text(json.dumps(dict(values, IDF_TARGET='esp32s31')))
        (root/'sdkconfig').write_text(''.join('CONFIG_'+k+'=y\n' if v else '# CONFIG_'+k+' is not set\n'
                                           for k, v in values.items()))

    def prove(self):
        return graph.prove_inactive_locals(self.spec, self.lock, self.refs,
            self.description, self.old, self.new)

    def normalize(self, raw=None, proof=None, owner=None, original=False):
        return graph.edges(raw if raw is not None else [self.edge],
            owner or self.refs['app_claw']['before' if original else 'after'], self.refs, [],
            self.old if original else self.new, original=original,
            inactive_locals=(self.prove() if proof is None else proof)['proofs'])

    def contract(self):
        return dict(new_root=str(self.new), old_root=str(self.old), target='esp32s31',
            inactive_local_sources=self.prove(), references=self.refs, aliases=[],
            old_description=self.description, expected_nodes={
                'app_claw': dict(version='*', targets=[], dependencies=self.normalize()),
                'idf': dict(version='6.2.0', targets=[], dependencies={})},
            direct=['app_claw', 'idf'], lock_version='3.0.0')

    def candidate(self):
        return dict(target='esp32s31', version='3.0.0', manifest_hash='b'*64,
            direct_dependencies=['app_claw', 'idf'], dependencies={
                'app_claw': dict(source={'type':'local', 'path':'components/app_claw'},
                    version='*', dependencies=[copy.deepcopy(self.edge)]),
                'idf': dict(source={'type':'idf'}, version='6.2.0')})

    def test_exact_proof_never_adds_selected_reference(self):
        p = self.prove()
        self.assertEqual(len(p['proofs']), 1)
        self.assertEqual(set(self.refs), {'app_claw'})
        self.assertTrue(p['proofs'][0]['original_inactive'])
        self.assertIn('candidate_config_required', p)

    def test_both_declaration_paths_match(self):
        self.assertEqual(self.normalize(), self.normalize(original=True))

    def test_generated_lock_uses_same_inactive_local_rule(self):
        self.assertEqual(graph.lock_differences(self.contract(), self.candidate()), {})

    def test_candidate_private_representation_is_equivalent(self):
        c, n = self.contract(), self.candidate()
        n['dependencies']['app_claw']['dependencies'][0]['require'] = 'private'
        self.assertEqual(graph.lock_differences(c, n), {})

    def test_no_proof_does_not_allow_unknown_local_selector(self):
        with self.assertRaisesRegex(ValueError, 'no frozen target'):
            self.normalize(proof={'proofs': []})

    def test_wrong_owner_cannot_borrow_proof(self):
        with self.assertRaisesRegex(ValueError, 'no frozen target'):
            self.normalize(owner=self.new)

    def test_missing_owner_rejected(self):
        self.spec['owner'] = 'other'
        with self.assertRaisesRegex(ValueError, 'owner missing'): self.prove()

    def test_duplicate_proof_rejected(self):
        p = self.prove(); p['proofs'] *= 2
        with self.assertRaisesRegex(ValueError, 'duplicate'): self.normalize(proof=p)

    def test_duplicate_spec_rejected(self):
        self.spec['targets'] *= 2
        with self.assertRaisesRegex(ValueError, 'duplicate'): self.prove()

    def test_missing_declaration_rejected(self):
        with self.assertRaisesRegex(ValueError, 'missing/duplicate'): self.normalize([])

    def test_duplicate_declaration_rejected(self):
        with self.assertRaisesRegex(ValueError, 'missing/duplicate'): self.normalize([self.edge, self.edge])

    def test_changed_version_rejected(self):
        e = dict(self.edge, version='^1.0')
        with self.assertRaisesRegex(ValueError, 'semantics'): self.normalize([e])

    def test_changed_visibility_rejected(self):
        with self.assertRaisesRegex(ValueError, 'semantics'): self.normalize([dict(self.edge, public=True)])

    def test_ambiguous_visibility_rejected(self):
        with self.assertRaisesRegex(ValueError, 'ambiguous'):
            self.normalize([dict(self.edge, public=False, require='private')])

    def test_changed_rules_rejected(self):
        with self.assertRaisesRegex(ValueError, 'semantics'): self.normalize([dict(self.edge, rules=[])])

    def test_added_matches_rejected(self):
        with self.assertRaisesRegex(ValueError, 'semantics'):
            self.normalize([dict(self.edge, matches=[{'if':'True == True'}])])

    def test_omitted_selector_rejected(self):
        e = dict(self.edge); del e['path']
        with self.assertRaisesRegex(ValueError, 'selector'): self.normalize([e])

    def test_wrong_selector_rejected(self):
        with self.assertRaisesRegex(ValueError, 'different source'): self.normalize([dict(self.edge, path='.')])

    def test_path_escape_rejected(self):
        with self.assertRaisesRegex(ValueError, 'escapes'): self.normalize([dict(self.edge, path=str(self.root))])

    def test_git_selector_rejected(self):
        with self.assertRaisesRegex(ValueError, 'selector'):
            self.normalize([dict(self.edge, git='https://example.invalid/repo')])

    def test_registry_selector_rejected(self):
        with self.assertRaisesRegex(ValueError, 'selector'):
            self.normalize([dict(self.edge, registry_url='https://components.espressif.com')])

    def test_unknown_field_rejected(self):
        with self.assertRaisesRegex(ValueError, 'semantics'): self.normalize([dict(self.edge, unknown=True)])

    def test_nonlist_rejected(self):
        with self.assertRaisesRegex(ValueError, 'list'): self.normalize(raw={'name':self.name})

    def test_target_content_drift_rejected(self):
        p = self.prove()
        (self.new/self.spec['targets'][0]['relative']/'source.c').write_text('changed\n')
        with self.assertRaisesRegex(ValueError, 'content drift'): self.prove()
        with self.assertRaisesRegex(ValueError, 'content drift'): self.normalize(proof=p)

    def test_unlisted_target_file_rejected(self):
        (self.new/self.spec['targets'][0]['relative']/'extra.c').write_text('extra\n')
        with self.assertRaisesRegex(ValueError, 'content drift'): self.prove()

    def test_original_target_drift_rejected(self):
        (self.old/self.spec['targets'][0]['relative']/'source.c').write_text('changed\n')
        with self.assertRaisesRegex(ValueError, 'content drift'): self.prove()

    def test_target_symlink_rejected(self):
        p = self.new/self.spec['targets'][0]['relative']/'source.c'
        p.unlink(); p.symlink_to(self.old/self.spec['targets'][0]['relative']/'source.c')
        with self.assertRaisesRegex(ValueError, 'symlink'): self.prove()

    def test_missing_target_rejected(self):
        folder = self.new/self.spec['targets'][0]['relative']; folder.rename(folder.with_name('moved'))
        with self.assertRaisesRegex(ValueError, 'missing'): self.prove()

    def test_owner_manifest_drift_rejected(self):
        (Path(self.refs['app_claw']['after'])/'idf_component.yml').write_text('dependencies: {}\n')
        with self.assertRaisesRegex(ValueError, 'owner content'): self.prove()

    def test_locked_edge_drift_rejected(self):
        self.node['dependencies'][0]['rules'] = []
        self.refs['app_claw']['provenance'] = copy.deepcopy(self.node)
        with self.assertRaisesRegex(ValueError, 'locked edge'): self.prove()

    def test_selected_reference_rejected(self):
        self.refs[self.name] = {}
        with self.assertRaisesRegex(ValueError, 'selected node'): self.prove()

    def test_selected_old_node_rejected(self):
        self.lock['dependencies'][self.name] = {}
        with self.assertRaisesRegex(ValueError, 'selected node'): self.prove()

    def test_cmake_name_rejected(self):
        self.description['build_component_info'][self.name] = {}
        with self.assertRaisesRegex(ValueError, 'CMake identity'): self.prove()

    def test_cmake_alias_rejected(self):
        self.description['build_component_info']['hidden'] = {'alias':'idf::system_ui'}
        with self.assertRaisesRegex(ValueError, 'CMake identity'): self.prove()

    def test_cmake_path_rejected(self):
        self.description['build_component_info']['hidden'] = {'dir':str(self.old/self.spec['targets'][0]['relative'])}
        with self.assertRaisesRegex(ValueError, 'CMake source'): self.prove()

    def test_cmake_incoming_edge_rejected(self):
        self.description['build_component_info']['app_claw']['priv_reqs'] = [self.name]
        with self.assertRaisesRegex(ValueError, 'incoming edge'): self.prove()

    def test_cmake_candidate_hidden_source_rejected(self):
        c = self.contract()
        description = {'build_component_info': {'hidden': {'dir':str(self.new/self.spec['targets'][0]['relative'])}}}
        with self.assertRaisesRegex(ValueError, 'CMake source'): graph.cmake_differences(c, description)

    def test_original_config_hash_drift_rejected(self):
        (self.old/'build/config/sdkconfig.json').write_text('{}')
        with self.assertRaisesRegex(ValueError, 'config hash'): self.prove()

    def test_official_engine_hash_drift_rejected(self):
        key = next(iter(self.spec['official'])); self.spec['official'][key] = '0'*64
        with self.assertRaisesRegex(ValueError, 'engine drift'): self.prove()

    def test_candidate_config_required_even_for_matching_graph(self):
        c = self.contract(); (self.new/'build/config/sdkconfig.json').unlink()
        with self.assertRaisesRegex(ValueError, 'missing'): graph.verify_candidate_config(c)

    def test_candidate_config_active_rejected(self):
        c = self.contract()
        self.write_config(self.new, dict(self.spec['config_boundary'], APP_CLAW_SYSTEM_UI_ENABLE=True))
        with self.assertRaisesRegex(ValueError, 'boundary'): graph.verify_candidate_config(c)

    def test_missing_candidate_symbol_rejected(self):
        c = self.contract(); self.write_config(self.new, {'ESP_BOARD_DEV_DISPLAY_LCD_SUPPORT':True})
        with self.assertRaisesRegex(ValueError, 'missing/nonboolean'): graph.verify_candidate_config(c)

    def test_nonboolean_candidate_symbol_rejected(self):
        c = self.contract(); path = self.new/'build/config/sdkconfig.json'
        data = json.loads(path.read_text()); data['APP_CLAW_SYSTEM_UI_ENABLE'] = 'n'
        path.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, 'missing/nonboolean'): graph.verify_candidate_config(c)

    def test_candidate_config_text_disagreement_rejected(self):
        c = self.contract(); (self.new/'sdkconfig').write_text('CONFIG_APP_CLAW_SYSTEM_UI_ENABLE=y\n')
        with self.assertRaisesRegex(ValueError, 'disagreement'): graph.verify_candidate_config(c)

    def test_candidate_config_target_disagreement_rejected(self):
        c = self.contract(); path = self.new/'build/config/sdkconfig.json'
        data = json.loads(path.read_text()); data['IDF_TARGET'] = 'esp32p4'; path.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, 'target differs'): graph.verify_candidate_config(c)

    def test_official_and_semantics_not_any_rule(self):
        ctx = graph.debugger.SdkconfigContext(); ctx.sdkconfig = {'A':True, 'B':False}
        graph.evaluate_inactive(dict(name='x',rules=[{'if':'$CONFIG{A} == True'}, {'if':'$CONFIG{B} == True'}]), ctx)

    def test_official_or_semantics_detects_activation(self):
        ctx = graph.debugger.SdkconfigContext(); ctx.sdkconfig = {'A':True, 'B':False}
        with self.assertRaisesRegex(ValueError, 'became active'):
            graph.evaluate_inactive(dict(name='x',matches=[{'if':'$CONFIG{A} == True'}, {'if':'$CONFIG{B} == True'}]), ctx)

    def test_missing_context_is_not_false_and_context_restored(self):
        old_ctx = graph.debugger.KCONFIG_CONTEXT.get()
        with self.assertRaisesRegex(ValueError, 'missing condition symbol'):
            graph.evaluate_inactive(dict(name='x',rules=[{'if':'$CONFIG{MISSING} == True'}]), graph.debugger.SdkconfigContext())
        self.assertIs(graph.debugger.KCONFIG_CONTEXT.get(), old_ctx)

    def test_active_condition_is_not_proven_inactive(self):
        ctx = graph.debugger.SdkconfigContext(); ctx.sdkconfig={'A':True}
        with self.assertRaisesRegex(ValueError, 'became active'):
            graph.evaluate_inactive(dict(name='x', rules=[{'if':'$CONFIG{A} == True'}]), ctx)

    def test_candidate_lock_missing_edge_rejected(self):
        c, n = self.contract(), self.candidate(); n['dependencies']['app_claw']['dependencies']=[]
        with self.assertRaisesRegex(ValueError, 'missing/duplicate'): graph.lock_differences(c,n)

    def test_candidate_lock_unexpected_selected_node_rejected(self):
        c, n = self.contract(), self.candidate(); n['dependencies'][self.name] = dict(source={'type':'local','path':'.'})
        with self.assertRaisesRegex(ValueError, 'unreviewed node'): graph.lock_differences(c,n)

    def test_candidate_lock_changed_selector_rejected(self):
        c, n = self.contract(), self.candidate(); n['dependencies']['app_claw']['dependencies'][0]['path']='.'
        with self.assertRaisesRegex(ValueError, 'different source'): graph.lock_differences(c,n)

    def test_candidate_lock_changed_rules_rejected(self):
        c, n = self.contract(), self.candidate(); n['dependencies']['app_claw']['dependencies'][0]['rules']=[]
        with self.assertRaisesRegex(ValueError, 'semantics'): graph.lock_differences(c,n)

    def test_old_contract_cannot_impersonate_v6(self):
        with self.assertRaisesRegex(ValueError, 'V6'): graph.verify_frozen_inputs({'graph_revision':5})

    def test_verify_solution_cannot_skip_real_effective_config(self):
        c = self.contract(); c['pins']={str(self.old/'dependencies.lock'):'a'*64}
        path = self.root/'contract.json'; path.write_text(json.dumps(c))
        (self.new/'dependencies.lock').write_text(yaml.safe_dump(self.candidate()))
        (self.new/'build/project_description.json').write_text(json.dumps({'build_component_info':{
            'app_claw':self.cmake_node(self.refs['app_claw']['after'])}}))
        (self.new/'build/config/sdkconfig.json').unlink()
        # Only frozen historical-source verification is mocked; real solution gate,
        # candidate config and lock/CMake paths execute normally against fixtures.
        with mock.patch.object(graph,'verify_frozen_inputs'):
            with self.assertRaisesRegex(ValueError,'missing'): graph.verify_solution(path,graph.sha(path))


class Real244Tests(unittest.TestCase):
    def test_real_eight_sources_official_config_and_both_paths(self):
        old=graph.preparation.NATIVE/'source'; new=graph.preparation.BUILDS/'2026-10-31-legacy-build-244/source'
        receipt=json.loads((new.parent/'LOCAL.DEPENDENCIES.json').read_text())
        lock=yaml.safe_load((old/'dependencies.lock').read_text()); refs={}
        for name,r in receipt['components'].items():
            refs[name]=dict(before=str(old/graph.preparation.reviewed.component_path(name)),after=str(new/r['relative']),
                files_before=r['files_before'],files_after=r['files_after'],provenance=lock['dependencies'][name])
        for name,r in receipt['local_components'].items():
            refs[name]=dict(before=str(old/r['original_relative']),after=str(new/r['relative']),
                files_before=r['files_before'],files_after=r['files_after'],provenance=lock['dependencies'][name])
        p=graph.prove_inactive_locals(graph.source_spec(),lock,refs,
            json.loads((old/'build/project_description.json').read_text()),old,new)
        owner='app_claw'
        a=graph.edges(lock['dependencies'][owner]['dependencies'],refs[owner]['before'],refs,[],old,
            original=True,inactive_locals=p['proofs'])
        b=graph.edges(graph.manifest_edges(yaml.safe_load((Path(refs[owner]['after'])/'idf_component.yml').read_text())),
            refs[owner]['after'],refs,[],new,inactive_locals=p['proofs'])
        self.assertEqual(a,b); self.assertEqual(len(p['proofs']),8)
        self.assertEqual(sum(len(t['target_files']) for t in p['proofs']),71)
        self.assertEqual(len(refs),150)
        self.assertFalse(set(t['name'] for t in p['proofs']) & set(refs))


if __name__ == '__main__': unittest.main()
