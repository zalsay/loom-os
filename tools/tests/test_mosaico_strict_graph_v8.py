"""Snapshot reconciliation contracts, not a real CMake solve or device test."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import yaml
from tools import mosaico_strict_graph_v8 as graph


class DeclarationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='loom-declaration-v8-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.old, self.new = self.root/'old', self.root/'candidate'/'source'
        self.refs, self.receipt = {}, dict(components={}, local_components={})
        for side, root in (('before', self.old), ('after', self.new)):
            for name in ('owner','target'):
                folder=root/'components'/name;folder.mkdir(parents=True)
                (folder/'CMakeLists.txt').write_text('idf_component_register()\n')
                data={'version':'1.0.0'}
                if name=='owner':
                    data['dependencies']={'target':{'path' if side=='before' else 'override_path':'../target','version':'^1.0'}}
                (folder/'idf_component.yml').write_text(yaml.safe_dump(data))
                self.refs.setdefault(name,{}).update({side:str(folder),'files_'+side:graph.inventory(folder)})
        self.lock=dict(dependencies={name:dict(source=dict(type='local',path='components/'+name),
                  version='1.0.0',dependencies=[]) for name in self.refs})
        self.lock['dependencies']['idf']=dict(source=dict(type='idf'),version='6.2.0')
        for name,ref in self.refs.items():
            ref['provenance']=copy.deepcopy(self.lock['dependencies'][name])
            self.receipt['local_components'][name]=dict(relative='components/'+name,
                original_relative='components/'+name,files_before=ref['files_before'],files_after=ref['files_after'])
        self.description={'build_component_info':{name:self.cmake(name) for name in self.refs}}
        self.description['build_component_info']['owner']['managed_priv_reqs']=['target']
        self.description['build_component_info']['owner']['priv_reqs']=['target']
        row=dict(name='owner',kind='omitted',before='components/owner',after='components/owner',
            node=copy.deepcopy(self.lock['dependencies']['owner']),
            cmake={k:v for k,v in self.description['build_component_info']['owner'].items() if k!='dir'})
        for side in ('before','after'):
            manifest=Path(self.refs['owner'][side])/'idf_component.yml'
            row[side+'_manifest']=yaml.safe_load(manifest.read_text())
            row[side+'_sha256']=graph.sha(manifest)
        self.spec=dict(schema=1,owners=[row])
        self.repin()

    def cmake(self,name):
        return dict(dir=self.refs[name]['before'],alias='idf::'+name,target='___idf_'+name,
            prefix='idf',type='LIBRARY',lib='__idf_'+name,reqs=[],priv_reqs=[],managed_reqs=[],managed_priv_reqs=[])

    def repin(self):
        (self.old/'build').mkdir(exist_ok=True)
        for path,data,field in (
            (self.old/'dependencies.lock',self.lock,'old_lock_sha256'),
            (self.old/'build/project_description.json',self.description,'old_description_sha256'),
            (self.new.parent/'LOCAL.DEPENDENCIES.json',self.receipt,'receipt_sha256')):
            path.write_text(yaml.safe_dump(data) if path.suffix=='.lock' else json.dumps(data))
            self.spec[field]=graph.sha(path)

    def prove(self):
        return graph.prove_declarations(self.spec,self.lock,self.refs,self.description,self.old,self.new)

    def rejected(self):
        with self.assertRaises((ValueError, KeyError)):self.prove()

    def test_exact_empty_lock_reconciled_with_original_manifest_and_cmake(self):
        proofs=self.prove()
        self.assertEqual(proofs[0]['normalized']['target']['version'],'^1.0')
        self.assertEqual(proofs[0]['locked_raw'],[])
        self.assertEqual(self.lock['dependencies']['owner']['dependencies'],[])

    def test_old_empty_lock_no_proof_not_silently_enriched(self):
        self.assertEqual(graph.edges([],self.refs['owner']['before'],self.refs,[],self.old,original=True),{})

    def test_proof_exact_owner_and_raw_lock(self):
        proof=self.prove()
        self.assertEqual(graph.edges([],self.refs['owner']['before'],self.refs,[],self.old,
            original=True,declaration_proofs=proof),proof[0]['normalized'])
        with self.assertRaises(ValueError):graph.edges([{'name':'target'}],self.refs['owner']['before'],
            self.refs,[],self.old,original=True,declaration_proofs=proof)
        self.assertEqual(graph.edges([],self.old,self.refs,[],self.old,original=True,declaration_proofs=proof),{})

    def test_duplicate_proof_rejected(self):
        proof=self.prove()
        with self.assertRaises(ValueError):graph.edges([],self.refs['owner']['before'],self.refs,[],
            self.old,original=True,declaration_proofs=proof*2)

    def test_duplicate_owner_rejected(self):self.spec['owners']*=2;self.rejected()
    def test_empty_owners_rejected(self):self.spec['owners']=[];self.rejected()
    def test_unknown_kind_rejected(self):self.spec['owners'][0]['kind']='unknown';self.rejected()
    def test_original_lock_drift_rejected(self):(self.old/'dependencies.lock').write_text('{}');self.rejected()
    def test_receipt_drift_rejected(self):(self.new.parent/'LOCAL.DEPENDENCIES.json').write_text('{}');self.rejected()
    def test_description_drift_rejected(self):(self.old/'build/project_description.json').write_text('{}');self.rejected()
    def test_supplied_lock_drift_rejected(self):self.lock['dependencies']['owner']['version']='2.0.0';self.rejected()
    def test_reference_provenance_forgery_rejected(self):self.refs['target']['provenance']['version']='2.0.0';self.rejected()
    def test_selected_owner_node_changed_rejected(self):self.spec['owners'][0]['node']['version']='2.0.0';self.rejected()
    def test_original_owner_content_drift_rejected(self):(Path(self.refs['owner']['before'])/'extra.c').write_text('x');self.rejected()
    def test_candidate_owner_content_drift_rejected(self):(Path(self.refs['owner']['after'])/'extra.c').write_text('x');self.rejected()
    def test_original_target_content_drift_rejected(self):(Path(self.refs['target']['before'])/'extra.c').write_text('x');self.rejected()
    def test_candidate_target_content_drift_rejected(self):(Path(self.refs['target']['after'])/'extra.c').write_text('x');self.rejected()
    def test_owner_path_change_rejected(self):self.spec['owners'][0]['before']='components/target';self.rejected()
    def test_manifest_hash_drift_rejected(self):self.spec['owners'][0]['before_sha256']='0'*64;self.rejected()
    def test_manifest_shape_drift_rejected(self):self.spec['owners'][0]['after_manifest']['version']='9.0.0';self.rejected()
    def test_cmake_visibility_channel_change_rejected(self):
        self.description['build_component_info']['owner']['managed_reqs']=['target'];self.repin();self.rejected()
    def test_cmake_target_source_change_rejected(self):
        self.description['build_component_info']['target']['dir']=self.refs['owner']['before'];self.repin();self.rejected()
    def test_nonempty_locked_record_not_accepted_as_omission(self):
        self.spec['owners'][0]['node']['dependencies']=[{'name':'target'}]
        self.lock['dependencies']['owner']=copy.deepcopy(self.spec['owners'][0]['node'])
        self.refs['owner']['provenance']=copy.deepcopy(self.spec['owners'][0]['node'])
        self.repin();self.rejected()

    def test_candidate_selector_is_still_mandatory(self):
        proofs=self.prove()
        with self.assertRaises(ValueError):graph.edges([{'name':'target','version':'^1.0'}],
            self.refs['owner']['after'],self.refs,[],self.new,declaration_proofs=proofs)

    def test_candidate_condition_not_replaced_by_proof(self):
        proofs=self.prove()
        raw=copy.deepcopy(proofs[0]['candidate_raw']);raw[0]['rules']=[{'if':'target == esp32p4'}]
        actual=graph.edges(raw,self.refs['owner']['after'],self.refs,[],self.new,declaration_proofs=proofs)
        self.assertNotEqual(actual,proofs[0]['normalized'])

    def test_frozen_proof_cannot_be_omitted(self):
        contract=dict(graph_revision=8,old_root=str(self.old),new_root=str(self.new),references=self.refs,
            old_description=self.description,declaration_proofs=[])
        with mock.patch.object(graph.previous,'verify_frozen_inputs'),mock.patch.object(graph,'source_spec',return_value=self.spec):
            with self.assertRaisesRegex(ValueError,'frozen proof'):graph.verify_frozen_inputs(contract)


class ShadowedDeclarationTests(unittest.TestCase):
    cmake=DeclarationTests.cmake
    repin=DeclarationTests.repin
    prove=DeclarationTests.prove
    rejected=DeclarationTests.rejected

    def setUp(self):
        DeclarationTests.setUp(self)
        alternate=self.old/'common/target';alternate.mkdir(parents=True)
        (alternate/'CMakeLists.txt').write_text('idf_component_register(SRCS alternate.c)\n')
        row=self.spec['owners'][0];row['kind']='shadowed'
        for side,root in (('before',self.old),('after',self.new)):
            path=Path(self.refs['owner'][side])/'idf_component.yml'
            data={'version':'1.0.0','dependencies':{'target':{
                'path' if side=='before' else 'override_path':
                '../../common/target' if side=='before' else '../target'}}}
            path.write_text(yaml.safe_dump(data))
            self.refs['owner']['files_'+side]=graph.inventory(path.parent)
            self.receipt['local_components']['owner']['files_'+side]=self.refs['owner']['files_'+side]
            row[side+'_manifest']=data;row[side+'_sha256']=graph.sha(path)
            (root/'main').mkdir()
            declaration={'path':'../components/target','rules':[{'if':'$CONFIG{ESP_BOARD_DEV_DISPLAY_LCD_SUPPORT} == True'}]}
            main=root/'main/idf_component.yml';main.write_text(yaml.safe_dump({'dependencies':{'target':declaration}}))
            self.spec['main_'+side+'_sha256']=graph.sha(main)
            self.spec['display_main_'+side]=declaration
        config=self.old/'build/config';config.mkdir()
        (config/'sdkconfig.json').write_text(json.dumps({'ESP_BOARD_DEV_DISPLAY_LCD_SUPPORT':True}))
        (self.old/'sdkconfig').write_text('CONFIG_ESP_BOARD_DEV_DISPLAY_LCD_SUPPORT=y\n')
        row['shadowed']=dict(name='target',relative='common/target',files=graph.inventory(alternate))
        row['node']['dependencies']=graph.manifest_edges(row['before_manifest'])
        self.lock['dependencies']['owner']=copy.deepcopy(row['node'])
        self.refs['owner']['provenance']=copy.deepcopy(row['node'])
        self.repin()

    # Do not inherit omitted-record tests with a different premise.
    def test_shadowed_exact_effective_source_selected(self):
        proofs=self.prove()
        self.assertEqual(proofs[0]['kind'],'shadowed')
        self.assertEqual(proofs[0]['locked_raw'][0]['path'],'../../common/target')
        self.assertEqual(proofs[0]['normalized']['target']['require'],'private')

    def test_shadowed_alternate_content_drift_rejected(self):
        (self.old/'common/target/extra.c').write_text('x');self.rejected()
    def test_shadowed_selector_changed_rejected(self):
        self.spec['owners'][0]['shadowed']['relative']='components/target';self.rejected()
    def test_shadowed_root_main_drift_rejected(self):
        (self.old/'main/idf_component.yml').write_text('{}');self.rejected()
    def test_shadowed_main_inactive_rejected(self):
        (self.old/'build/config/sdkconfig.json').write_text(json.dumps({'ESP_BOARD_DEV_DISPLAY_LCD_SUPPORT':False}))
        (self.old/'sdkconfig').write_text('# CONFIG_ESP_BOARD_DEV_DISPLAY_LCD_SUPPORT is not set\n');self.rejected()
    def test_shadowed_missing_generated_config_rejected(self):
        (self.old/'build/config/sdkconfig.json').unlink();self.rejected()


class SemverOrderTests(unittest.TestCase):
    setUp = DeclarationTests.setUp
    cmake = DeclarationTests.cmake
    repin = DeclarationTests.repin
    prove = DeclarationTests.prove

    def dependency(self, name, version):
        row = self.spec['owners'][0]
        for side in ('before', 'after'):
            path = Path(self.refs['owner'][side])/'idf_component.yml'
            edge = {'version': version}
            if name != 'idf':
                edge['path' if side == 'before' else 'override_path'] = '../target'
            data = {'version': '1.0.0', 'dependencies': {name: edge}}
            path.write_text(yaml.safe_dump(data))
            row[side+'_manifest'] = data
            row[side+'_sha256'] = graph.sha(path)
            files = graph.inventory(path.parent)
            self.refs['owner']['files_'+side] = files
            self.receipt['local_components']['owner']['files_'+side] = files
        if name == 'idf':
            cmake = self.description['build_component_info']['owner']
            cmake['managed_priv_reqs'] = []
            cmake['priv_reqs'] = []
            row['cmake'] = {k: v for k, v in cmake.items() if k != 'dir'}
        self.repin()

    def test_target_range_precedes_concrete_version(self):
        with mock.patch.object(graph, 'match', wraps=graph.match) as matcher:
            self.prove()
        matcher.assert_called_once_with('^1.0', '1.0.0')

    def test_target_incompatible_version_rejected(self):
        self.dependency('target', '^2.0')
        with self.assertRaisesRegex(ValueError, 'target version differs'):
            self.prove()

    def test_target_malformed_range_rejected(self):
        self.dependency('target', 'not-a-range')
        with self.assertRaises(ValueError):
            self.prove()

    def test_idf_range_precedes_concrete_version(self):
        self.dependency('idf', '>=6.1')
        with mock.patch.object(graph, 'match', wraps=graph.match) as matcher:
            self.prove()
        matcher.assert_called_once_with('>=6.1', '6.2.0')

    def test_idf_incompatible_version_rejected(self):
        self.dependency('idf', '>=7.0')
        with self.assertRaisesRegex(ValueError, 'special idf version differs'):
            self.prove()

    def test_idf_malformed_range_rejected(self):
        self.dependency('idf', 'not-a-range')
        with self.assertRaises(ValueError):
            self.prove()

    def test_exact_target_version_still_checked(self):
        self.dependency('target', '1.0.0')
        with mock.patch.object(graph, 'match', wraps=graph.match) as matcher:
            self.prove()
        matcher.assert_called_once_with('1.0.0', '1.0.0')

    def test_v7_failure_retained_and_v8_corrected(self):
        from tools import mosaico_strict_graph_v7 as failed
        with self.assertRaisesRegex(ValueError, 'Invalid version string'):
            failed.prove_declarations(self.spec, self.lock, self.refs,
                self.description, self.old, self.new)
        self.assertEqual(len(self.prove()), 1)


class SnapshotIntegrationTests(unittest.TestCase):
    def test_real_five_owner_snapshot(self):
        root=Path('/Users/sisu/Documents/dev/loom-os')
        old=root/'firmware/.build-cache/builds/2026-10-27-native-control-01/source'
        new=root/'firmware/.build-cache/builds/2026-10-31-legacy-build-244/source'
        receipt=json.loads((new.parent/'LOCAL.DEPENDENCIES.json').read_text())
        locked=yaml.safe_load((old/'dependencies.lock').read_text())
        refs={}
        for name,row in receipt['components'].items():
            refs[name]=dict(before=str(old/graph.preparation.reviewed.component_path(name)),
                after=str(new/row['relative']),files_before=row['files_before'],files_after=row['files_after'],
                provenance=locked['dependencies'][name])
        for name,row in receipt['local_components'].items():
            refs[name]=dict(before=str(old/row['original_relative']),after=str(new/row['relative']),
                files_before=row['files_before'],files_after=row['files_after'],provenance=locked['dependencies'][name])
        desc=json.loads((old/'build/project_description.json').read_text())
        proofs=graph.prove_declarations(graph.source_spec(),locked,refs,desc,old,new)
        self.assertEqual(len(proofs),5)
        self.assertEqual(sum(p['kind']=='omitted' for p in proofs),3)
        self.assertEqual(sum(len(p['normalized']) for p in proofs if p['kind']=='omitted'),11)
        self.assertEqual(len(refs),150)


if __name__=='__main__':unittest.main()
