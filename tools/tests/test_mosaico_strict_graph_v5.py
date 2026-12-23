"""Inactive edge identity: exact provenance, conflict rejection, both paths."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
import yaml
from tools import mosaico_strict_graph_v5 as graph


class InactiveIdentityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='loom-inactive-identity-')
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.old, self.new = self.root/'old', self.root/'new'
        self.spec = copy.deepcopy(graph.INACTIVE_IDENTITY)
        self.owner = self.spec['owner']
        self.ref = {}
        for side, root in (('before', self.old), ('after', self.new)):
            folder = root/self.spec[side+'_owner']; folder.mkdir(parents=True)
            (folder/'CMakeLists.txt').write_text('idf_component_register()\n')
            path = folder/'idf_component.yml'
            path.write_text(yaml.safe_dump(dict(version='2.4.1~1', dependencies={
                self.spec['raw']: self.spec['declaration']})))
            self.spec[side+'_manifest_sha256'] = graph.sha(path)
            self.ref[side] = str(folder)
            self.ref['files_'+side] = graph.inventory(folder)
        self.node = dict(source=dict(type='service',registry_url='https://components.espressif.com/'),
            version='2.4.1~1', component_hash='a'*64, dependencies=[copy.deepcopy(self.spec['locked_edge'])])
        self.ref['provenance'] = copy.deepcopy(self.node)
        self.refs = {self.owner:self.ref}
        self.lock = dict(target='esp32s31', dependencies={self.owner:self.node})
        key = self.owner.replace('/','__')
        self.description = dict(build_component_info={key:dict(dir=self.ref['before'],
            alias='idf::'+key,target='___idf_'+key,prefix='idf',type='LIBRARY',lib='__idf_'+key)})

    def prove(self):
        return graph.prove_inactive_identity(self.spec,self.lock,self.refs,
            self.description,self.old,self.new)

    def raw(self, name=None):
        return [dict(name=name or self.spec['raw'],**copy.deepcopy(self.spec['declaration']))]

    def normalize(self, raw=None, proof=None, original=False, owner=None):
        return graph.edges(raw if raw is not None else self.raw(),
            owner or self.ref['before' if original else 'after'],self.refs,[],
            self.old if original else self.new,original=original,
            inactive_identities=[self.prove()] if proof is None else proof)

    def change(self, side, action, refresh=False):
        path = Path(self.ref[side])/'idf_component.yml'
        data = yaml.safe_load(path.read_text()); action(data)
        path.write_text(yaml.safe_dump(data))
        if refresh:
            self.spec[side+'_manifest_sha256']=graph.sha(path)
            self.ref['files_'+side]=graph.inventory(path.parent)

    def test_exact_proof_keeps_inactive_edge_not_selected_node(self):
        p=self.prove(); result=self.normalize()
        self.assertEqual(result,{self.spec['canonical']:p['expected_shape']})
        self.assertEqual(set(self.refs),{self.owner})
        self.assertEqual(result[self.spec['canonical']]['rules'],[{'if':'target in [esp32p4]'}])

    def test_original_locked_edge_normalizes_to_same_shape(self):
        self.assertEqual(self.normalize([self.spec['locked_edge']],original=True),self.normalize())

    def test_generated_lock_qualified_spelling_uses_same_identity(self):
        self.assertEqual(self.normalize(self.raw(self.spec['canonical'])),self.normalize())

    def test_unproven_spelling_is_not_globally_qualified(self):
        self.assertIn('esp_ipa',self.normalize(proof=[]))
        self.assertNotIn('espressif/esp_ipa',self.normalize(proof=[]))

    def test_proof_not_transferred_to_another_owner(self):
        self.assertIn('esp_ipa',self.normalize(owner=self.new))

    def test_duplicate_proof_rejected(self):
        p=self.prove()
        with self.assertRaisesRegex(ValueError,'duplicate'):self.normalize(proof=[p,p])

    def test_qualified_and_unqualified_conflict_rejected(self):
        with self.assertRaisesRegex(ValueError,'duplicate'):
            self.normalize(self.raw()+self.raw(self.spec['canonical']))

    def test_missing_edge_rejected(self):
        with self.assertRaisesRegex(ValueError,'missing/duplicate'):self.normalize([])

    def test_original_short_spelling_not_accepted_as_locked_provenance(self):
        with self.assertRaisesRegex(ValueError,'semantics'):
            self.normalize(self.raw(),original=True)

    def test_changed_version_rejected_at_normalization(self):
        raw=self.raw(); raw[0]['version']='*'
        with self.assertRaisesRegex(ValueError,'semantics'):self.normalize(raw)

    def test_changed_visibility_rejected_at_normalization(self):
        raw=self.raw();raw[0]['public']=True
        with self.assertRaisesRegex(ValueError,'semantics'):self.normalize(raw)

    def test_changed_condition_rejected_at_normalization(self):
        raw=self.raw();raw[0]['rules']=[{'if':'target in [esp32s31]'}]
        with self.assertRaisesRegex(ValueError,'semantics'):self.normalize(raw)

    def test_changed_matches_rejected_at_normalization(self):
        raw=self.raw();raw[0]['matches']=[{'if':'target == esp32s31'}]
        with self.assertRaisesRegex(ValueError,'semantics'):self.normalize(raw)

    def test_selector_without_selected_node_rejected(self):
        raw=self.raw();raw[0]['override_path']='.'
        with self.assertRaisesRegex(ValueError,'no frozen target'):self.normalize(raw)

    def test_foreign_registry_rejected(self):
        raw=self.raw();raw[0]['registry_url']='https://example.invalid'
        with self.assertRaisesRegex(ValueError,'registry'):self.normalize(raw)

    def test_wrong_owner_rejected(self):
        self.spec['owner']='other'
        with self.assertRaisesRegex(ValueError,'owner missing'):self.prove()

    def test_wrong_namespace_rejected(self):
        self.spec['canonical']='other/esp_ipa'
        with self.assertRaisesRegex(ValueError,'namespace'):self.prove()

    def test_wrong_name_rejected(self):
        self.spec.update(raw='other',canonical='espressif/other')
        with self.assertRaisesRegex(ValueError,'locked edge'):self.prove()

    def test_special_idf_not_qualified(self):
        self.spec.update(raw='idf',canonical='espressif/idf')
        with self.assertRaisesRegex(ValueError,'namespace'):self.prove()
        self.assertEqual(graph.edges([{'name':'idf','version':'>=5.4'}],self.new,{},[],self.new)['idf']['name'],'idf')

    def test_official_function_hash_drift_rejected(self):
        self.spec['official_utils_sha256']='f'*64
        with self.assertRaisesRegex(ValueError,'namespace'):self.prove()

    def test_selected_reference_short_conflict_rejected(self):
        self.refs['esp_ipa']={}
        with self.assertRaisesRegex(ValueError,'reference conflict'):self.prove()

    def test_selected_reference_qualified_conflict_rejected(self):
        self.refs['espressif/esp_ipa']={}
        with self.assertRaisesRegex(ValueError,'reference conflict'):self.prove()

    def test_selected_reference_added_after_proof_rejected(self):
        p=self.prove();self.refs['espressif/esp_ipa']={}
        with self.assertRaises(ValueError):self.normalize(proof=[p])

    def test_old_selected_node_conflict_rejected(self):
        self.lock['dependencies']['espressif/esp_ipa']={}
        with self.assertRaisesRegex(ValueError,'selected node conflict'):self.prove()

    def test_cmake_node_conflict_rejected(self):
        self.description['build_component_info']['esp_ipa']={}
        with self.assertRaisesRegex(ValueError,'CMake conflict'):self.prove()

    def test_cmake_hidden_alias_conflict_rejected(self):
        self.description['build_component_info']['other']={'alias':'idf::espressif__esp_ipa'}
        with self.assertRaisesRegex(ValueError,'CMake conflict'):self.prove()

    def test_cmake_owner_root_rejected(self):
        self.description['build_component_info'][self.owner.replace('/','__')]['dir']=str(self.old)
        with self.assertRaisesRegex(ValueError,'CMake root'):self.prove()

    def test_cmake_owner_identity_rejected(self):
        self.description['build_component_info'][self.owner.replace('/','__')]['alias']='idf::other'
        with self.assertRaisesRegex(ValueError,'CMake identity'):self.prove()

    def test_target_change_rejected(self):
        self.lock['target']='esp32p4'
        with self.assertRaisesRegex(ValueError,'target/condition'):self.prove()

    def test_active_condition_rejected(self):
        self.spec['excluded_targets']=['esp32s31']
        with self.assertRaisesRegex(ValueError,'target/condition'):self.prove()

    def test_locked_edge_drift_rejected(self):
        self.node['dependencies'][0]['version']='*';self.ref['provenance']=copy.deepcopy(self.node)
        with self.assertRaisesRegex(ValueError,'locked edge'):self.prove()

    def test_duplicate_locked_edge_rejected(self):
        self.node['dependencies'].append(copy.deepcopy(self.node['dependencies'][0]));self.ref['provenance']=copy.deepcopy(self.node)
        with self.assertRaisesRegex(ValueError,'locked edge'):self.prove()

    def test_manifest_bytes_drift_rejected(self):
        self.change('after',lambda d:d.update(description='changed'))
        with self.assertRaisesRegex(ValueError,'complete owner content'):self.prove()

    def test_refreshed_manifest_semantics_not_accepted(self):
        self.change('after',lambda d:d['dependencies']['esp_ipa'].update(version='*'),True)
        with self.assertRaisesRegex(ValueError,'declaration differs'):self.prove()

    def test_manifest_qualified_duplicate_rejected(self):
        self.change('after',lambda d:d['dependencies'].update({'espressif/esp_ipa':self.spec['declaration']}),True)
        with self.assertRaisesRegex(ValueError,'declaration differs'):self.prove()

    def test_symlink_owner_rejected(self):
        p=Path(self.ref['after']);m=p.parent/'moved';p.rename(m);p.symlink_to(m,target_is_directory=True)
        with self.assertRaisesRegex(ValueError,'symlink'):self.prove()

    def candidate(self, spelling):
        p=self.prove()
        contract=dict(references=self.refs,aliases=[],new_root=str(self.new),target='esp32s31',lock_version='3.0.0',
            direct=[self.owner],inactive_identity_proofs=[p],expected_nodes={self.owner:dict(version='2.4.1~1',targets=[],
                dependencies={p['canonical']:p['expected_shape']}),'idf':dict(version='6.2.0',targets=[],dependencies={})})
        candidate=dict(target='esp32s31',version='3.0.0',manifest_hash='b'*64,direct_dependencies=[self.owner],
            dependencies={self.owner:dict(source=dict(type='local',path=self.ref['after']),version='2.4.1~1',dependencies=self.raw(spelling)),
                'idf':dict(source=dict(type='idf'),version='6.2.0')})
        return contract,candidate

    def test_candidate_lock_short_spelling_matches_frozen_graph(self):
        c,n=self.candidate('esp_ipa');self.assertEqual(graph.lock_differences(c,n),{})

    def test_candidate_lock_qualified_spelling_matches_frozen_graph(self):
        c,n=self.candidate('espressif/esp_ipa');self.assertEqual(graph.lock_differences(c,n),{})

    def test_candidate_lock_duplicate_spelling_rejected(self):
        c,n=self.candidate('esp_ipa');n['dependencies'][self.owner]['dependencies']+=self.raw('espressif/esp_ipa')
        with self.assertRaisesRegex(ValueError,'duplicate'):graph.lock_differences(c,n)

    def test_candidate_lock_conditions_still_rejected(self):
        c,n=self.candidate('esp_ipa');n['dependencies'][self.owner]['dependencies'][0]['rules']=[]
        with self.assertRaisesRegex(ValueError,'semantics'):graph.lock_differences(c,n)

    def test_old_contract_cannot_impersonate_v5(self):
        with self.assertRaisesRegex(ValueError,'V5'):graph.verify_frozen_inputs(dict(graph_revision=4))


class Real244Tests(unittest.TestCase):
    def test_real_owner_proof_and_both_declaration_paths(self):
        old=graph.preparation.NATIVE/'source';new=graph.preparation.BUILDS/'2026-10-31-legacy-build-244/source'
        receipt=json.loads((new.parent/'LOCAL.DEPENDENCIES.json').read_text())
        lock=yaml.safe_load((old/'dependencies.lock').read_text());refs={}
        for name,r in receipt['components'].items():
            refs[name]=dict(before=str(old/graph.preparation.reviewed.component_path(name)),after=str(new/r['relative']),
                files_before=r['files_before'],files_after=r['files_after'],provenance=lock['dependencies'][name])
        for name,r in receipt['local_components'].items():
            refs[name]=dict(before=str(old/r['original_relative']),after=str(new/r['relative']),
                files_before=r['files_before'],files_after=r['files_after'],provenance=lock['dependencies'][name])
        description=json.loads((old/'build/project_description.json').read_text())
        p=graph.prove_inactive_identity(graph.INACTIVE_IDENTITY,lock,refs,description,old,new)
        owner=p['owner'];raw=graph.manifest_edges(yaml.safe_load((Path(refs[owner]['after'])/'idf_component.yml').read_text()))
        a=graph.edges(lock['dependencies'][owner]['dependencies'],refs[owner]['before'],refs,[],old,original=True,inactive_identities=[p])
        b=graph.edges(raw,refs[owner]['after'],refs,[],new,inactive_identities=[p])
        self.assertEqual(a,b);self.assertEqual(len(refs),150)
        self.assertNotIn(p['canonical'],refs)


if __name__=='__main__':unittest.main()
