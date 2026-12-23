"""Synthetic graph/provenance fixtures, never a real configure acceptance."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

import yaml

from tools import mosaico_strict_graph_v2 as graph


class StrictGraphTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='loom-strict-graph-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.old, self.new = self.root/'old', self.root/'new'
        self.name = 'espressif/i2c_bus'
        references = {}
        for name, relative in ((self.name, 'vendor/espressif__i2c_bus'), ('consumer', 'components/consumer')):
            before, after = self.old/relative, self.new/relative
            for folder in (before, after):
                folder.mkdir(parents=True)
                (folder/'CMakeLists.txt').write_text('idf_component_register()\n')
            references[name] = dict(before=str(before), after=str(after),
                files_before=graph.inventory(before), files_after=graph.inventory(after),
                provenance=dict(source={'type':'service','registry_url':'https://components.espressif.com'},
                    version='1.5.2',component_hash='a'*64))
        self.edge = dict(name=self.name, version='^1.5', override_path='../../vendor/espressif__i2c_bus',
                         rules=[{'if':'target == esp32s31'}])
        consumer_edges = graph.edges([self.edge], references['consumer']['after'], references,
                                    [self.name], self.new)
        self.contract = dict(schema=2, stage='prepared_graph_contract_not_solved', workspace=str(self.root),
            old_root=str(self.old), new_root=str(self.new), references=references, aliases=[self.name],
            expected_nodes={self.name:dict(version='1.5.2',targets=[],dependencies={}),
                'consumer':dict(version='*',targets=[],dependencies=consumer_edges),
                'idf':dict(version='6.2.0',targets=[],dependencies={})},
            target='esp32s31',lock_version='3.0.0',direct=['consumer','idf'],pins={},
            old_description=dict(build_component_info={'consumer': self.cmake_node(references['consumer']['before'])}),
            strict_graph_accepted=False,deployment_ready=False)
        self.lock = dict(target='esp32s31',version='3.0.0',manifest_hash='b'*64,
            direct_dependencies=['consumer','idf'], dependencies={
                self.name:dict(version='1.5.2',source={'type':'local','path':'vendor/espressif__i2c_bus'}),
                'consumer':dict(version='*',source={'type':'local','path':'components/consumer'},dependencies=[self.edge]),
                'idf':dict(version='6.2.0',source={'type':'idf'})})
        self.description = dict(build_component_info={'consumer':self.cmake_node(references['consumer']['after'])})

    @staticmethod
    def cmake_node(directory):
        return dict(dir=str(directory),reqs=['sdk'],priv_reqs=[],managed_reqs=[],managed_priv_reqs=[],
                    alias='idf::consumer',target='___idf_consumer',prefix='idf',type='LIBRARY',lib='__idf_consumer')

    def differences(self):return graph.lock_differences(self.contract,self.lock)

    def test_equal_synthetic_lock(self):self.assertEqual(self.differences(),{})

    def test_exact_same_source_alias_is_accepted(self):
        self.lock['dependencies']['i2c_bus']=copy.deepcopy(self.lock['dependencies'][self.name])
        self.assertEqual(self.differences(),{})

    def test_alias_different_version_rejected(self):
        self.lock['dependencies']['i2c_bus']=copy.deepcopy(self.lock['dependencies'][self.name])
        self.lock['dependencies']['i2c_bus']['version']='1.5.3'
        with self.assertRaisesRegex(ValueError,'alias'):self.differences()

    def test_alias_different_source_rejected(self):
        self.lock['dependencies']['i2c_bus']=copy.deepcopy(self.lock['dependencies'][self.name])
        self.lock['dependencies']['i2c_bus']['source']['path']='components/consumer'
        with self.assertRaisesRegex(ValueError,'node source differs'):self.differences()

    def test_arbitrary_unqualified_node_not_merged(self):
        self.lock['dependencies']['cmake_utilities']=copy.deepcopy(self.lock['dependencies'][self.name])
        with self.assertRaisesRegex(ValueError,'unreviewed node'):self.differences()

    def test_local_component_is_not_given_default_namespace(self):
        self.assertEqual(graph.identity('consumer',self.contract['references'],[]),'consumer')
        with self.assertRaises(ValueError):graph.identity('espressif/consumer',self.contract['references'],[])

    def test_special_idf_never_gets_namespace(self):
        node=self.lock['dependencies'].pop('idf');self.lock['dependencies']['espressif/idf']=node
        with self.assertRaisesRegex(ValueError,'special idf'):self.differences()

    def test_special_idf_local_source_rejected(self):
        self.lock['dependencies']['idf']['source']={'type':'local','path':'components/consumer'}
        with self.assertRaisesRegex(ValueError,'special idf'):self.differences()

    def test_version_change_is_reported(self):
        self.lock['dependencies'][self.name]['version']='1.5.3'
        self.assertIn(self.name,self.differences())

    def test_target_filter_change_is_reported(self):
        self.lock['dependencies'][self.name]['targets']=['esp32p4']
        self.assertIn(self.name,self.differences())

    def test_dependency_constraint_change_is_reported(self):
        self.edge['version']='*';self.assertIn('consumer',self.differences())

    def test_visibility_change_is_reported(self):
        self.edge['public']=True;self.assertIn('consumer',self.differences())

    def test_require_no_is_not_private(self):
        self.edge['require']='no';self.assertIn('consumer',self.differences())

    def test_default_false_public_is_private(self):
        self.edge['public']=False;self.assertEqual(self.differences(),{})

    def test_ambiguous_visibility_rejected(self):
        self.edge.update(public=True,require='private')
        with self.assertRaisesRegex(ValueError,'ambiguous'):self.differences()

    def test_condition_change_is_reported(self):
        self.edge['rules']=[{'if':'target == esp32p4'}];self.assertIn('consumer',self.differences())

    def test_match_version_change_is_reported(self):
        self.edge['matches']=[{'if':'target == esp32s31','version':'*'}]
        self.assertIn('consumer',self.differences())

    def test_duplicate_edges_are_never_merged(self):
        self.lock['dependencies']['consumer']['dependencies'].append(copy.deepcopy(self.edge))
        with self.assertRaisesRegex(ValueError,'duplicate dependency'):self.differences()

    def test_wrong_edge_target_rejected(self):
        self.edge['override_path']='.'
        with self.assertRaisesRegex(ValueError,'selector targets'):self.differences()

    def test_unknown_registry_rejected(self):
        self.edge['registry_url']='https://example.invalid'
        with self.assertRaisesRegex(ValueError,'registry'):self.differences()

    def test_git_revision_never_silently_removed(self):
        self.edge['git']='https://example.invalid/repo'
        with self.assertRaisesRegex(ValueError,'git selector'):self.differences()

    def test_old_git_to_unproven_local_target_rejected(self):
        edge=dict(name=self.name,git='https://example.invalid/repo',path='components/fixture',version='a'*40)
        with self.assertRaisesRegex(ValueError,'git source/revision'):
            graph.edges([edge],self.old,self.contract['references'],[],self.old,original=True)

    def test_old_git_exact_source_revision_proof(self):
        origin=self.contract['references'][self.name]['provenance']
        origin.update(source=dict(type='git',git='https://example.invalid/repo',path='components/fixture'),version='a'*40)
        edge=dict(name=self.name,git=origin['source']['git'],path='components/fixture',version='a'*40)
        value=graph.edges([edge],self.old,self.contract['references'],[],self.old,original=True)
        self.assertEqual(value[self.name]['version'],'*')
        edge['version']='b'*40
        with self.assertRaisesRegex(ValueError,'revision'):
            graph.edges([edge],self.old,self.contract['references'],[],self.old,original=True)

    def test_direct_change_is_reported(self):
        self.lock['direct_dependencies'].append(self.name);self.assertIn('direct',self.differences())

    def test_duplicate_direct_rejected(self):
        self.lock['direct_dependencies'].append('idf')
        with self.assertRaisesRegex(ValueError,'direct'):self.differences()

    def test_unresolved_direct_rejected(self):
        self.lock['direct_dependencies'].append('unknown')
        with self.assertRaisesRegex(ValueError,'direct'):self.differences()

    def test_missing_node_reported(self):
        del self.lock['dependencies'][self.name];self.assertIn('inventory',self.differences())

    def test_platform_and_lock_format_change_reported(self):
        self.lock.update(target='esp32p4',version='4.0.0')
        self.assertEqual(set(self.differences()),{'target','lock_version'})

    def test_unknown_fields_fail_closed(self):
        self.edge['ignored_security_field']=True
        with self.assertRaisesRegex(ValueError,'unknown dependency'):self.differences()

    def test_unexpected_registry_node_not_accepted_as_local(self):
        self.lock['dependencies'][self.name]['source']={'type':'service'}
        with self.assertRaisesRegex(ValueError,'frozen local'):self.differences()

    def test_path_escape_rejected(self):
        self.lock['dependencies'][self.name]['source']['path']=self.contract['references'][self.name]['before']
        with self.assertRaisesRegex(ValueError,'escapes'):self.differences()

    def test_symlink_parent_rejected(self):
        link=self.new/'redirect';link.symlink_to(self.new/'vendor',target_is_directory=True)
        self.lock['dependencies'][self.name]['source']['path']='redirect/espressif__i2c_bus'
        with self.assertRaisesRegex(ValueError,'symlink'):self.differences()

    def test_full_content_drift_rejected(self):
        p=Path(self.contract['references'][self.name]['after'])/'CMakeLists.txt';p.write_text('drift')
        with self.assertRaisesRegex(ValueError,'content drift'):graph.verify_frozen_inputs(self.contract)

    def test_cmake_equal(self):self.assertEqual(graph.cmake_differences(self.contract,self.description),{})

    def test_each_cmake_edge_channel_checked(self):
        for field in graph.GRAPH_FIELDS:
            with self.subTest(field=field):
                candidate=copy.deepcopy(self.description)
                candidate['build_component_info']['consumer'][field].append('extra')
                self.assertIn(field,graph.cmake_differences(self.contract,candidate)['consumer'])

    def test_cmake_edge_multiplicity_not_erased(self):
        self.description['build_component_info']['consumer']['reqs'].append('sdk')
        self.assertIn('consumer',graph.cmake_differences(self.contract,self.description))

    def test_cmake_name_inventory_not_coalesced(self):
        self.description['build_component_info']['espressif__consumer']=self.description['build_component_info'].pop('consumer')
        self.assertIn('inventory',graph.cmake_differences(self.contract,self.description))

    def test_cmake_missing_channel_rejected(self):
        del self.description['build_component_info']['consumer']['managed_reqs']
        with self.assertRaisesRegex(ValueError,'missing effective'):graph.cmake_differences(self.contract,self.description)

    def test_cmake_directory_substitution_rejected(self):
        self.description['build_component_info']['consumer']['dir']=self.contract['references'][self.name]['after']
        self.assertIn('dir',graph.cmake_differences(self.contract,self.description)['consumer'])

    def setup_solution(self):
        old_lock=self.old/'dependencies.lock';old_lock.write_text('old official lock fixture\n')
        self.contract['pins'][str(old_lock)]=graph.sha(old_lock)
        (self.new/'dependencies.lock').write_text(yaml.safe_dump(self.lock))
        (self.new/'build').mkdir()
        (self.new/'build/project_description.json').write_text(json.dumps(self.description))
        contract_path=self.root/'CONTRACT.json';contract_path.write_text(json.dumps(self.contract))
        return contract_path,graph.sha(contract_path)

    def test_synthetic_two_output_gate_never_approves_deployment(self):
        result=graph.verify_solution(*self.setup_solution())
        self.assertTrue(result['strict_graph_accepted']);self.assertFalse(result['deployment_ready'])

    def test_missing_new_cmake_output_cannot_pass(self):
        path,digest=self.setup_solution();(self.new/'build/project_description.json').unlink()
        with self.assertRaisesRegex(ValueError,'missing'):graph.verify_solution(path,digest)

    def test_preparation_old_lock_cannot_pass(self):
        path,digest=self.setup_solution()
        (self.new/'dependencies.lock').write_bytes((self.old/'dependencies.lock').read_bytes())
        with self.assertRaisesRegex(ValueError,'old lock'):graph.verify_solution(path,digest)

    def test_contract_hash_drift_rejected(self):
        path,digest=self.setup_solution();path.write_text(path.read_text()+' ')
        with self.assertRaisesRegex(ValueError,'hash drift'):graph.verify_solution(path,digest)


    def test_new_lock_source_selector_cannot_be_omitted(self):
        self.edge.pop('override_path')
        with self.assertRaisesRegex(ValueError, 'selector omitted'): self.differences()

    def test_registry_selector_does_not_replace_local_selector(self):
        self.edge.pop('override_path'); self.edge['registry_url']='https://components.espressif.com'
        with self.assertRaisesRegex(ValueError, 'selector omitted'): self.differences()

    def test_path_and_override_are_not_interchangeably_combined(self):
        self.edge['path']=self.edge['override_path']
        with self.assertRaisesRegex(ValueError, 'ambiguous local'): self.differences()

    def test_exact_local_path_selector_is_proven(self):
        self.edge['path']=self.edge.pop('override_path')
        self.assertEqual(self.differences(), {})

    def test_unknown_target_cannot_gain_local_selector(self):
        self.edge['name']='unreviewed'
        with self.assertRaisesRegex(ValueError, 'no frozen target'): self.differences()

    def test_new_lock_git_cannot_replace_local_selector(self):
        self.edge['git']='https://example.invalid/repo'
        with self.assertRaisesRegex(ValueError, 'unexpected git'): self.differences()

    def test_idf_stays_selector_free(self):
        self.lock['dependencies']['consumer']['dependencies'].append(dict(name='idf',version='>=6.2'))
        self.contract['expected_nodes']['consumer']['dependencies']['idf']=dict(
            name='idf',version='>=6.2',require='private',rules=[],matches=[])
        self.assertEqual(self.differences(), {})


class HistoricalSubstitutionTests(unittest.TestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory(prefix='loom-history-proof-')
        self.addCleanup(temporary.cleanup);self.root=Path(temporary.name).resolve()
        self.old,self.new=self.root/'old',self.root/'new'
        self.spec=copy.deepcopy(graph.HISTORY)
        self.spec['target_files']={'CMakeLists.txt': ''}
        self.refs={}
        for name,role in ((self.spec['owner'],'owner'),(self.spec['target'],'target')):
            values={}
            for side,root in (('before',self.old),('after',self.new)):
                relative=self.spec['owner_'+side] if role=='owner' else self.spec['target_relative']
                folder=root/relative;folder.mkdir(parents=True)
                (folder/'CMakeLists.txt').write_text('idf_component_register()\\n')
                if role=='owner':
                    p=folder/'idf_component.yml'
                    p.write_text(yaml.safe_dump(dict(version='0.2.0',dependencies={
                        self.spec['target']:self.spec[side+'_declaration']})))
                    self.spec[side+'_manifest_sha256']=graph.sha(p)
                else:
                    self.spec['target_files']=graph.inventory(folder)
                values[side]=str(folder);values['files_'+side]=graph.inventory(folder)
            self.refs[name]=values
        self.refs[self.spec['target']]['provenance']=copy.deepcopy(self.spec['selected_node'])
        self.old_lock=dict(dependencies={self.spec['owner']:dict(dependencies=[copy.deepcopy(self.spec['locked_edge'])]),
            self.spec['target']:copy.deepcopy(self.spec['selected_node'])})
        name=self.spec['target']
        self.description=dict(build_component_info={name:dict(
            dir=self.refs[name]['before'],alias='idf::'+name,target='___idf_'+name,
            prefix='idf',type='LIBRARY',lib='__idf_'+name,reqs=[],priv_reqs=[],
            managed_reqs=[],managed_priv_reqs=[])})

    def prove(self):
        return graph.prove_history(self.spec,self.old_lock,self.refs,self.description,self.old,self.new)

    def normalize(self, edge=None, owner=None, proof=None):
        return graph.edges([edge or self.old_lock['dependencies'][self.spec['owner']]['dependencies'][0]],
            owner or self.refs[self.spec['owner']]['before'],self.refs,[],self.old,original=True,
            history=[self.prove() if proof is None else proof])

    def test_exact_historical_edge_and_complete_evidence(self):
        p=self.prove()
        self.assertEqual(p['target_files'],self.spec['target_files'])
        self.assertEqual(self.normalize()[self.spec['target']]['version'],'*')

    def test_missing_proof_fails_closed(self):
        with self.assertRaisesRegex(ValueError,'lacks exact historical'):
            graph.edges([self.spec['locked_edge']],self.refs[self.spec['owner']]['before'],
                self.refs,[],self.old,original=True)

    def test_proof_is_owner_specific(self):
        proof=self.prove()
        with self.assertRaisesRegex(ValueError,'lacks exact historical'):
            self.normalize(owner=self.old,proof=proof)

    def test_proof_is_edge_specific(self):
        proof=self.prove();edge=copy.deepcopy(self.spec['locked_edge']);edge['version']='b'*40
        with self.assertRaisesRegex(ValueError,'historical Git edge'):self.normalize(edge=edge,proof=proof)

    def mutate_locked(self,field,value):
        self.old_lock['dependencies'][self.spec['owner']]['dependencies'][0][field]=value
        with self.assertRaisesRegex(ValueError,'locked edge differs'):self.prove()

    def test_git_url_change_rejected(self):self.mutate_locked('git','https://example.invalid/repo')
    def test_git_revision_change_rejected(self):self.mutate_locked('version','b'*40)
    def test_git_subdir_change_rejected(self):self.mutate_locked('path','components/other')
    def test_edge_target_change_rejected(self):self.mutate_locked('name','other')
    def test_visibility_change_rejected(self):self.mutate_locked('public',True)
    def test_condition_change_rejected(self):self.mutate_locked('rules',[dict(if_='target')])
    def test_added_override_rejected(self):self.mutate_locked('override_path','.')
    def test_version_relaxation_rejected(self):self.mutate_locked('version','*')

    def test_duplicate_historical_edge_rejected(self):
        self.old_lock['dependencies'][self.spec['owner']]['dependencies'].append(copy.deepcopy(self.spec['locked_edge']))
        with self.assertRaisesRegex(ValueError,'locked edge'):self.prove()

    def test_selected_node_version_change_rejected(self):
        self.old_lock['dependencies'][self.spec['target']]['version']='0.1.0'
        with self.assertRaisesRegex(ValueError,'selected local'):self.prove()

    def test_selected_node_source_change_rejected(self):
        self.old_lock['dependencies'][self.spec['target']]['source']['path']='components/other'
        with self.assertRaisesRegex(ValueError,'selected local'):self.prove()

    def test_selected_node_dependency_change_rejected(self):
        self.old_lock['dependencies'][self.spec['target']]['dependencies'].append(dict(name='idf',version='*'))
        with self.assertRaisesRegex(ValueError,'selected local'):self.prove()

    def test_reference_provenance_change_rejected(self):
        self.refs[self.spec['target']]['provenance']['version']='0.2.0'
        with self.assertRaisesRegex(ValueError,'selected local'):self.prove()

    def test_owner_reference_change_rejected(self):
        self.refs[self.spec['owner']]['before']=self.refs[self.spec['target']]['before']
        with self.assertRaisesRegex(ValueError,'root differs'):self.prove()

    def test_target_reference_change_rejected(self):
        self.refs[self.spec['target']]['after']=self.refs[self.spec['owner']]['after']
        with self.assertRaisesRegex(ValueError,'root differs'):self.prove()

    def test_owner_manifest_drift_rejected(self):
        p=Path(self.refs[self.spec['owner']]['before'])/'idf_component.yml';p.write_text(p.read_text()+'\\n')
        with self.assertRaisesRegex(ValueError,'manifest hash'):self.prove()

    def test_candidate_manifest_drift_rejected(self):
        p=Path(self.refs[self.spec['owner']]['after'])/'idf_component.yml';p.write_text(p.read_text()+'\\n')
        with self.assertRaisesRegex(ValueError,'manifest hash'):self.prove()

    def test_original_complete_content_drift_rejected(self):
        (Path(self.refs[self.spec['target']]['before'])/'CMakeLists.txt').write_text('drift')
        with self.assertRaisesRegex(ValueError,'complete local content'):self.prove()

    def test_candidate_complete_content_drift_rejected(self):
        (Path(self.refs[self.spec['target']]['after'])/'extra.txt').write_text('extra')
        with self.assertRaisesRegex(ValueError,'complete local content'):self.prove()

    def test_cmake_directory_substitution_rejected(self):
        self.description['build_component_info'][self.spec['target']]['dir']=self.refs[self.spec['owner']]['before']
        with self.assertRaisesRegex(ValueError,'CMake root'):self.prove()

    def test_cmake_identity_substitution_rejected(self):
        self.description['build_component_info'][self.spec['target']]['alias']='idf::other'
        with self.assertRaisesRegex(ValueError,'CMake identity'):self.prove()

    def test_target_parent_symlink_rejected(self):
        target=Path(self.refs[self.spec['target']]['after'])
        moved=target.parent/'moved';target.rename(moved);target.symlink_to(moved,target_is_directory=True)
        with self.assertRaisesRegex(ValueError,'symlink'):self.prove()

    def test_missing_target_does_not_become_git_fallback(self):
        del self.refs[self.spec['target']]
        with self.assertRaisesRegex(ValueError,'owner/target missing'):self.prove()

    def test_exact_244_real_historical_evidence(self):
        old=graph.preparation.NATIVE/'source'
        new=graph.preparation.BUILDS/'2026-10-31-legacy-build-244/source'
        receipt=json.loads((new.parent/'LOCAL.DEPENDENCIES.json').read_text())
        lock=yaml.safe_load((old/'dependencies.lock').read_text())
        refs={}
        for name,record in receipt['components'].items():
            refs[name]=dict(before=str(old/graph.preparation.reviewed.component_path(name)),
                after=str(new/record['relative']),files_before=record['files_before'],
                files_after=record['files_after'],provenance=lock['dependencies'][name])
        for name,record in receipt['local_components'].items():
            refs[name]=dict(before=str(old/record['original_relative']),after=str(new/record['relative']),
                files_before=record['files_before'],files_after=record['files_after'],
                provenance=lock['dependencies'][name])
        description=json.loads((old/'build/project_description.json').read_text())
        proof=graph.prove_history(graph.HISTORY,lock,refs,description,old,new)
        self.assertEqual(len(proof['target_files']),9)
        result=graph.edges([graph.HISTORY['locked_edge']],refs[graph.HISTORY['owner']]['before'],
            refs,receipt['alias_identities'],old,original=True,history=[proof])
        self.assertEqual(result[graph.HISTORY['target']],dict(
            name=graph.HISTORY['target'],version='*',require='private',rules=[],matches=[]))


if __name__ == '__main__':
    unittest.main()

