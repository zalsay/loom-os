"""Synthetic graph/provenance fixtures, never a real configure acceptance."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

import yaml

from tools import mosaico_strict_graph_v3 as graph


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
        self.contract = dict(schema=3, stage='prepared_graph_contract_not_solved', workspace=str(self.root),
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


class RootOverrideProofTests(unittest.TestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory(prefix='loom-root-override-')
        self.addCleanup(temporary.cleanup); self.root=Path(temporary.name).resolve()
        self.old,self.new=self.root/'old',self.root/'new'
        self.spec=copy.deepcopy(graph.ROOT_OVERRIDE); self.refs={}
        name=self.spec['target']; native=graph.preparation.NATIVE/'source'
        real_new=graph.preparation.BUILDS/'2026-10-31-legacy-build-244/source'
        for side,root,real in (('before',self.old,native),('after',self.new,real_new)):
            folder=root/self.spec['target_relative']; folder.mkdir(parents=True)
            for filename in self.spec['target_files_'+side]:
                (folder/filename).write_bytes((real/self.spec['target_relative']/filename).read_bytes())
            self.refs.setdefault(name,{})[side]=str(folder)
            self.refs[name]['files_'+side]=graph.inventory(folder)
            p=root/self.spec['main_relative'];p.parent.mkdir(parents=True)
            p.write_text(yaml.safe_dump({} if side=='before' else {'overrides':self.spec['root_overrides']}))
            self.spec['main_'+side+'_sha256']=graph.sha(p)
        self.refs[name]['provenance']=copy.deepcopy(self.spec['target_node'])
        self.lock=dict(dependencies={name:copy.deepcopy(self.spec['target_node'])})
        for owner,record in self.spec['owners'].items():
            ref={}
            for side,root in (('before',self.old),('after',self.new)):
                folder=root/record[side+'_relative'];folder.mkdir(parents=True)
                (folder/'CMakeLists.txt').write_text('idf_component_register()\n')
                p=folder/'idf_component.yml';p.write_text(yaml.safe_dump({
                    'dependencies':{name:record[side]}}))
                record[side+'_sha256']=graph.sha(p)
                ref[side]=str(folder);ref['files_'+side]=graph.inventory(folder)
            self.refs[owner]=ref
            self.lock['dependencies'][owner]=dict(dependencies=[copy.deepcopy(record['locked_edge'])])
        node=copy.deepcopy(self.spec['cmake_node']);node['dir']=self.refs[name]['before']
        self.description=dict(build_component_info={self.spec['cmake_name']:node})

    def prove(self):
        return graph.prove_root_override(self.spec,self.lock,self.refs,self.description,self.old,self.new)

    def edge(self,owner='mosaico_module_camera'):
        value=self.spec['owners'][owner]['after']
        return dict(name=self.spec['target'],**({'version':value} if isinstance(value,str) else value))

    def normalize(self,edge=None,owner='mosaico_module_camera',proof=None):
        return graph.edges([self.edge(owner) if edge is None else edge],self.refs[owner]['after'],
            self.refs,[],self.new,root_overrides=[self.prove() if proof is None else proof])

    def change_main(self, mutate):
        p=self.new/self.spec['main_relative'];data=yaml.safe_load(p.read_text());mutate(data)
        p.write_text(yaml.safe_dump(data))
        with self.assertRaisesRegex(ValueError,'main manifest hash'):self.prove()

    def test_exact_root_proof_accepts_three_reviewed_edges(self):
        proof=self.prove();self.assertEqual(len(proof['owners']),3)
        for owner,record in proof['owners'].items():
            self.assertEqual(self.normalize(owner=owner,proof=proof)[proof['target']],record['expected_shape'])

    def test_no_proof_still_rejects_missing_selector(self):
        with self.assertRaisesRegex(ValueError,'selector omitted'):
            graph.edges([self.edge()],self.refs['mosaico_module_camera']['after'],self.refs,[],self.new)

    def test_root_proof_is_owner_specific(self):
        proof=self.prove()
        with self.assertRaisesRegex(ValueError,'selector omitted'):
            graph.edges([self.edge()],self.new,self.refs,[],self.new,root_overrides=[proof])

    def test_wrong_main_override_path_rejected(self):
        self.change_main(lambda d:d['overrides'][0][self.spec['target']]['with'][self.spec['target']].update(path='.'))

    def test_main_override_removed_rejected(self):self.change_main(lambda d:d.pop('overrides'))

    def test_main_override_version_invention_rejected(self):
        self.change_main(lambda d:d['overrides'][0][self.spec['target']]['with'][self.spec['target']].update(version='2.4.1'))

    def test_extra_main_override_rejected(self):
        self.change_main(lambda d:d['overrides'].append(copy.deepcopy(d['overrides'][0])))

    def test_second_manifest_override_rejected(self):
        p=Path(self.refs['lua_module_camera']['after'])/'idf_component.yml'
        data=yaml.safe_load(p.read_text());data['overrides']=self.spec['root_overrides'];p.write_text(yaml.safe_dump(data))
        with self.assertRaisesRegex(ValueError,'another manifest'):self.prove()

    def test_target_complete_content_drift_rejected(self):
        (Path(self.refs[self.spec['target']]['after'])/'extra.txt').write_text('drift')
        with self.assertRaisesRegex(ValueError,'complete wrapper content'):self.prove()

    def test_target_original_content_drift_rejected(self):
        (Path(self.refs[self.spec['target']]['before'])/'CMakeLists.txt').write_text('drift')
        with self.assertRaisesRegex(ValueError,'complete wrapper content'):self.prove()

    def test_target_version_provenance_drift_rejected(self):
        self.lock['dependencies'][self.spec['target']]['version']='2.4.2'
        with self.assertRaisesRegex(ValueError,'node provenance'):self.prove()

    def test_target_source_provenance_drift_rejected(self):
        self.lock['dependencies'][self.spec['target']]['source']['registry_url']='https://example.invalid'
        with self.assertRaisesRegex(ValueError,'node provenance'):self.prove()

    def test_target_reference_substitution_rejected(self):
        self.refs[self.spec['target']]['after']=self.refs['mosaico_module_camera']['after']
        with self.assertRaisesRegex(ValueError,'target path'):self.prove()

    def test_target_symlink_parent_rejected(self):
        p=Path(self.refs[self.spec['target']]['after']);moved=p.parent/'other'
        p.rename(moved);p.symlink_to(moved,target_is_directory=True)
        with self.assertRaisesRegex(ValueError,'symlink'):self.prove()

    def test_local_precedence_identity_collision_rejected(self):
        self.refs['esp_video']=copy.deepcopy(self.refs[self.spec['target']])
        with self.assertRaisesRegex(ValueError,'precedence identity collision'):self.prove()

    def test_legacy_cmake_wrong_root_rejected(self):
        self.description['build_component_info'][self.spec['cmake_name']]['dir']=self.refs['mosaico_module_camera']['before']
        with self.assertRaisesRegex(ValueError,'historical CMake root'):self.prove()

    def test_legacy_cmake_changed_edges_rejected(self):
        self.description['build_component_info'][self.spec['cmake_name']]['managed_reqs']=[]
        with self.assertRaisesRegex(ValueError,'historical CMake node'):self.prove()

    def test_original_owner_manifest_drift_rejected(self):
        p=Path(self.refs['mosaico_module_camera']['before'])/'idf_component.yml';p.write_text(p.read_text()+'\n')
        with self.assertRaisesRegex(ValueError,'incoming manifest hash'):self.prove()

    def test_candidate_owner_manifest_drift_rejected(self):
        p=Path(self.refs['mosaico_module_camera']['after'])/'idf_component.yml';p.write_text(p.read_text()+'\n')
        with self.assertRaisesRegex(ValueError,'incoming manifest hash'):self.prove()

    def test_locked_incoming_version_drift_rejected(self):
        self.lock['dependencies']['mosaico_module_camera']['dependencies'][0]['version']='*'
        with self.assertRaisesRegex(ValueError,'original locked edge'):self.prove()

    def test_locked_incoming_visibility_drift_rejected(self):
        self.lock['dependencies']['mosaico_module_camera']['dependencies'][0]['public']=False
        with self.assertRaisesRegex(ValueError,'original locked edge'):self.prove()

    def test_locked_incoming_condition_drift_rejected(self):
        self.lock['dependencies']['espressif/esp_board_manager']['dependencies'][0]['matches']=[]
        with self.assertRaisesRegex(ValueError,'original locked edge'):self.prove()

    def test_duplicate_locked_incoming_edge_rejected(self):
        d=self.lock['dependencies']['mosaico_module_camera']['dependencies'];d.append(copy.deepcopy(d[0]))
        with self.assertRaisesRegex(ValueError,'original locked edge'):self.prove()

    def test_incoming_target_inventory_change_rejected(self):
        p=Path(self.refs['mosaico_module_camera']['after'])/'idf_component.yml';p.write_text('{}')
        with self.assertRaisesRegex(ValueError,'owner/edge inventory'):self.prove()

    def test_candidate_edge_version_drift_rejected(self):
        proof=self.prove();edge=self.edge();edge['version']='*'
        with self.assertRaisesRegex(ValueError,'inherited edge semantics'):self.normalize(edge,proof=proof)

    def test_candidate_edge_visibility_drift_rejected(self):
        proof=self.prove();edge=self.edge();edge['public']=False
        with self.assertRaisesRegex(ValueError,'inherited edge semantics'):self.normalize(edge,proof=proof)

    def test_candidate_edge_condition_drift_rejected(self):
        proof=self.prove();edge=self.edge('espressif/esp_board_manager');edge['matches']=[]
        with self.assertRaisesRegex(ValueError,'inherited edge semantics'):
            self.normalize(edge,'espressif/esp_board_manager',proof)

    def test_registry_selector_cannot_claim_inheritance(self):
        proof=self.prove();edge=self.edge();edge['registry_url']='https://components.espressif.com'
        with self.assertRaisesRegex(ValueError,'conflicting selector'):self.normalize(edge,proof=proof)

    def test_candidate_wrong_selector_not_hidden_by_proof(self):
        proof=self.prove();edge=self.edge();edge['override_path']='.'
        with self.assertRaisesRegex(ValueError,'selector targets'):self.normalize(edge,proof=proof)

    def test_frozen_proof_detects_main_drift(self):
        proof=self.prove();p=self.new/self.spec['main_relative'];p.write_text(p.read_text()+'\n')
        with self.assertRaisesRegex(ValueError,'inherited main hash'):self.normalize(proof=proof)

    def test_frozen_proof_detects_wrapper_drift(self):
        proof=self.prove();(Path(proof['replacement_root'])/'CMakeLists.txt').write_text('drift')
        with self.assertRaisesRegex(ValueError,'inherited source proof'):self.normalize(proof=proof)

    def test_equivalent_private_representation_is_not_source_loss(self):
        proof=self.prove();edge=self.edge('lua_module_camera');edge['require']='private'
        self.assertEqual(self.normalize(edge,'lua_module_camera',proof)[self.spec['target']]['require'],'private')

    def test_real_244_root_override_exact_evidence(self):
        old=graph.preparation.NATIVE/'source';new=graph.preparation.BUILDS/'2026-10-31-legacy-build-244/source'
        receipt=json.loads((new.parent/'LOCAL.DEPENDENCIES.json').read_text())
        lock=yaml.safe_load((old/'dependencies.lock').read_text());refs={}
        for name,record in receipt['components'].items():
            refs[name]=dict(before=str(old/graph.preparation.reviewed.component_path(name)),
                after=str(new/record['relative']),files_before=record['files_before'],
                files_after=record['files_after'],provenance=lock['dependencies'][name])
        for name,record in receipt['local_components'].items():
            refs[name]=dict(before=str(old/record['original_relative']),after=str(new/record['relative']),
                files_before=record['files_before'],files_after=record['files_after'],provenance=lock['dependencies'][name])
        description=json.loads((old/'build/project_description.json').read_text())
        proof=graph.prove_root_override(graph.ROOT_OVERRIDE,lock,refs,description,old,new)
        self.assertEqual(len(proof['owners']),3);self.assertEqual(len(proof['target_files']),2)
        for owner,record in proof['owners'].items():
            manifest=yaml.safe_load((Path(refs[owner]['after'])/'idf_component.yml').read_text())
            edge=next(e for e in graph.manifest_edges(manifest) if e['name']==proof['target'])
            actual=graph.edges([edge],refs[owner]['after'],refs,[],new,root_overrides=[proof])
            self.assertEqual(actual[proof['target']],record['expected_shape'])


# Reuse official fixtures, not a reimplementation or a patched manager.
from tools.tests import test_mosaico_local_dependencies_v6 as official_fixtures
from idf_component_tools.manager import ManifestManager
from idf_component_tools.errors import ManifestError
from idf_component_tools.utils import ProjectRequirements
from idf_component_manager.version_solver.version_solver import VersionSolver


class OfficialRootOverrideTests(official_fixtures.VideoReplacementTests):
    def test_matches_inactive_edge_does_not_pull_wrapper(self):
        requirements,_=self.project({'matches':[{'if':'target == esp32s3'}]})
        solved=VersionSolver(requirements).solve().solved_components
        self.assertNotIn('espressif/esp_video',solved)

    def test_root_rule_inactive_does_not_become_effective(self):
        requirements,_=self.project()
        data=yaml.safe_load((self.root/'main/idf_component.yml').read_text())
        data['overrides'][0]['espressif/esp_video']['with']['espressif/esp_video']['rules']=[{'if':'target == esp32s3'}]
        (self.root/'main/idf_component.yml').write_text(yaml.safe_dump(data))
        requirements=ProjectRequirements([self.load(self.root/'main')])
        self.assertNotIn('espressif/esp_video',requirements.override_rules)

    def test_multiple_override_roots_rejected_by_official_parser(self):
        requirements,_=self.project()
        other=self.component('other',{'overrides':copy.deepcopy(
            yaml.safe_load((self.root/'main/idf_component.yml').read_text())['overrides'])})
        with self.assertRaisesRegex(ManifestError,'only one manifest'):
            ProjectRequirements([requirements.manifests[0],self.load(other)])

    def test_project_local_root_wins_over_override_in_official_solver(self):
        requirements,_=self.project()
        shadow=self.component('project_video',{'version':'8.0.0'})
        manifest=ManifestManager(shadow,'esp_video').load()
        requirements=ProjectRequirements([requirements.manifests[0],manifest])
        solved=VersionSolver(requirements).solve().solved_components
        self.assertTrue(any(node.source.resolved_path.samefile(shadow) for node in solved.values()
                            if hasattr(node.source,'resolved_path')))
        self.assertFalse(any(node.source.resolved_path.samefile(self.wrapper) for node in solved.values()
                             if hasattr(node.source,'resolved_path')))


if __name__ == '__main__':
    unittest.main()
