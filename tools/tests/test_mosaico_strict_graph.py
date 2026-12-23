"""Synthetic graph/provenance fixtures, never a real configure acceptance."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

import yaml

from tools import mosaico_strict_graph as graph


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
        self.contract = dict(schema=1, stage='prepared_graph_contract_not_solved', workspace=str(self.root),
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


if __name__ == '__main__':
    unittest.main()
