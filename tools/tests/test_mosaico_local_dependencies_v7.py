"""Offline preparation integration; synthetic hash validators are explicit mocks.

The live task independently exercises official hashes on all real components.
The official parser/solver below are real and network connections are denied.
"""
import copy
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import yaml
from idf_component_manager.version_solver.version_solver import VersionSolver
from idf_component_tools.manager import ManifestManager
from idf_component_tools.utils import ProjectRequirements
from tools import mosaico_local_dependencies_v7 as local


class PreparationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='loom-v7-contract-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.native = self.root / 'native/source'
        self.builds = self.root / 'builds'
        self.source = self.builds / '2026-10-31-legacy-build-240/source'
        self.native.mkdir(parents=True)
        self.owner = 'espressif/fixture_owner'
        self.components = (*local.ALIASES, self.owner, local.reviewed.VIDEO, 'tda-2030/claw_video')
        self.lock = dict(target='esp32s31', direct_dependencies=[self.owner], dependencies={})
        for name in self.components:
            data = {'version': '1.2.3'}
            if name == 'tda-2030/claw_video':data = {'version': '2.1.0'}
            if name == self.owner:
                data['dependencies'] = {'i2c_bus': {'version': '*', 'public': True, 'rules': [{'if': 'target == esp32s31'}]}}
            if name == local.reviewed.VIDEO:
                data = {'dependencies': {'tda-2030/claw_video': {'version': '^2.1', 'public': True}}}
            self.component(Path(local.reviewed.component_path(name)), data)
            self.lock['dependencies'][name] = dict(version='1.2.3', component_hash='a'*64, source={'type':'service'})
        self.component(Path('components/local_consumer'), {'dependencies': {'touch_sensor_lowlevel': '*'}})
        self.lock['dependencies']['local_consumer'] = {'source': {'type':'local', 'path':'components/local_consumer'}}
        self.component(Path('main'), {'dependencies': {self.owner:'*', 'idf':'>=6.0',
            'local_consumer': {'path':'../components/local_consumer'}}})
        (self.native/'dependencies.lock').write_text(yaml.safe_dump(self.lock))
        (self.native/'build').mkdir()
        (self.native/'build/project_description.json').write_text(json.dumps({'build_component_info': {
            'main': {'dir': str(self.native/'main')}, 'local_consumer': {'dir':str(self.native/'components/local_consumer')}}}))
        shutil.copytree(self.native, self.source, ignore=shutil.ignore_patterns('build'))
        snapshot=self.root/'snapshot';(snapshot/'followed').mkdir(parents=True)
        raw=dict(source='service',name='i2c_bus',namespace='espressif',spec='*',is_public=False,require=True,
            registry_url='https://components.espressif.com',rules=[{'if':'target == esp32s31'}],matches=[])
        body=snapshot/'followed/espressif__fixture_owner.body'
        body.write_text(json.dumps(dict(namespace='espressif',name='fixture_owner',versions=[dict(
            version='1.2.3',component_hash='a'*64,dependencies=[raw])])) )
        self.index=snapshot/'FOLLOWED.RESPONSES.json'
        self.index.write_text(json.dumps([dict(component=self.owner,version='1.2.3',http_status=200,
            url='https://components-file.espressif.com.cn/components/'+self.owner+'.json',
            file='followed/espressif__fixture_owner.body',bytes=body.stat().st_size,sha256=local.contract.sha(body))]))
        self.index_hash=local.contract.sha(self.index)
        patches=[patch.object(local,'NATIVE',self.native.parent),patch.object(local,'BUILDS',self.builds),
            patch.dict(os.environ,IDF_TARGET='esp32s31'),
            patch('socket.socket.connect',side_effect=AssertionError('network forbidden'))]
        for name in ('validate_hash_eq_hashfile','validate_hashfile_eq_hashdir','validate_hash_eq_hashdir'):
            patches.append(patch('idf_component_tools.hash_tools.validate.'+name))
        for item in patches:item.start();self.addCleanup(item.stop)

    def component(self, relative, manifest):
        folder=self.native/relative;folder.mkdir(parents=True)
        (folder/'CMakeLists.txt').write_text('idf_component_register()\n')
        (folder/'idf_component.yml').write_text(yaml.safe_dump(manifest,sort_keys=False))
        return folder

    def prepare(self):return local.prepare(self.source,self.index,self.index_hash)

    def receipt(self):return local.contract.sha(self.source.parent/'LOCAL.DEPENDENCIES.json')

    def test_full_staging_api_and_alias_before_local_sources(self):
        original=local.base.inventory(self.native/'managed_components/espressif__fixture_owner')
        report=self.prepare()
        self.assertEqual(report['schema'],7);self.assertEqual(len(report['visibility_changes']),1)
        self.assertEqual(len(report['name_qualifications']),2)
        self.assertEqual(report['official_manifest_parse_count'],7)
        self.assertFalse(report['strict_graph_accepted']);self.assertFalse(report['deployment_ready'])
        self.assertEqual(original,local.base.inventory(self.native/'managed_components/espressif__fixture_owner'))
        data=yaml.safe_load((self.source/local.VENDOR/'espressif__fixture_owner/idf_component.yml').read_text())
        edge=data['dependencies']['espressif/i2c_bus']
        self.assertEqual(edge['require'],'private');self.assertEqual(edge['version'],'*')
        self.assertEqual(edge['rules'],[{'if':'target == esp32s31'}])
        self.assertNotIn('i2c_bus',data['dependencies'])
        self.assertEqual((self.source/local.VENDOR/'espressif__fixture_owner'/edge['override_path']).resolve(),
                         self.source/local.VENDOR/'espressif__i2c_bus')
        self.assertEqual((self.source/'dependencies.lock').read_bytes(),(self.native/'dependencies.lock').read_bytes())
        self.assertFalse((self.source/'managed_components').exists())
        self.assertEqual(local.verify_prepared(self.source,self.receipt())['status'],'frozen_preparation_verified_not_solved')

    def test_real_official_solver_has_single_qualified_identity(self):
        self.prepare()
        requirements=ProjectRequirements([ManifestManager(self.source/'main','main').load()])
        solved=VersionSolver(requirements).solve().solved_components
        self.assertIn('espressif/i2c_bus',solved);self.assertNotIn('i2c_bus',solved)
        self.assertIn('espressif/touch_sensor_lowlevel',solved);self.assertNotIn('touch_sensor_lowlevel',solved)

    def test_metadata_drift_rejected_before_source_mutation(self):
        self.index.write_text('[]')
        with self.assertRaisesRegex(ValueError,'index drift'):self.prepare()
        self.assertTrue((self.source/'managed_components').exists());self.assertFalse((self.source/local.VENDOR).exists())

    def test_source_drift_before_relocation(self):
        (self.source/'managed_components/espressif__fixture_owner/CMakeLists.txt').write_text('drift')
        with self.assertRaisesRegex(ValueError,'copy differs'):self.prepare()
        self.assertTrue((self.source/'managed_components').exists())

    def test_local_root_content_drift_before_relocation(self):
        (self.source/'components/local_consumer/CMakeLists.txt').write_text('drift')
        with self.assertRaisesRegex(ValueError,'local root change'):self.prepare()
        self.assertTrue((self.source/'managed_components').exists())

    def test_main_manifest_drift_before_relocation(self):
        (self.source/'main/idf_component.yml').write_text('{}')
        with self.assertRaisesRegex(ValueError,'original declaration drift'):self.prepare()
        self.assertTrue((self.source/'managed_components').exists())

    def test_duplicate_declaration_rejected_before_relocation(self):
        for root in (self.native,self.source):
            p=root/'main/idf_component.yml'
            data=yaml.safe_load(p.read_text());data['dependencies'].update({'i2c_bus':'*','espressif/i2c_bus':'*'})
            p.write_text(yaml.safe_dump(data))
        with self.assertRaisesRegex(ValueError,'duplicate qualified'):self.prepare()
        self.assertTrue((self.source/'managed_components').exists())

    def test_existing_stage_is_not_reused(self):
        self.prepare()
        with self.assertRaisesRegex(ValueError,'fresh'):self.prepare()

    def test_receipt_drift_rejected(self):
        self.prepare();digest=self.receipt()
        with (self.source.parent/'LOCAL.DEPENDENCIES.json').open('a') as f:f.write(' ')
        with self.assertRaisesRegex(ValueError,'receipt drift'):local.verify_prepared(self.source,digest)

    def test_prepared_non_manifest_drift_rejected(self):
        self.prepare();digest=self.receipt()
        (self.source/local.VENDOR/'espressif__fixture_owner/CMakeLists.txt').write_text('drift')
        with self.assertRaisesRegex(ValueError,'prepared component drift'):local.verify_prepared(self.source,digest)

    def test_prepared_manifest_drift_rejected(self):
        self.prepare();digest=self.receipt()
        (self.source/'main/idf_component.yml').write_text('{}')
        with self.assertRaisesRegex(ValueError,'prepared manifest drift'):local.verify_prepared(self.source,digest)

    def test_prepared_local_root_drift_rejected(self):
        self.prepare();digest=self.receipt()
        (self.source/'components/local_consumer/CMakeLists.txt').write_text('drift')
        with self.assertRaisesRegex(ValueError,'local component drift'):local.verify_prepared(self.source,digest)

    def test_original_component_drift_rejected(self):
        self.prepare();digest=self.receipt()
        (self.native/'managed_components/espressif__i2c_bus/CMakeLists.txt').write_text('drift')
        with self.assertRaisesRegex(ValueError,'original component drift'):local.verify_prepared(self.source,digest)

    def test_prepared_lock_not_manually_adjusted(self):
        self.prepare();digest=self.receipt();(self.source/'dependencies.lock').write_text('{}')
        with self.assertRaisesRegex(ValueError,'lock/description drift'):local.verify_prepared(self.source,digest)

    def test_relocated_path_rejects_escape(self):
        for path in ('/tmp/elsewhere','../elsewhere','managed_components/../../elsewhere'):
            with self.subTest(path=path),self.assertRaises(ValueError):local.relocated(path)

    def test_relocated_path_maps_only_manager_directory(self):
        self.assertEqual(local.relocated('managed_components/a'),local.VENDOR/'a')
        self.assertEqual(local.relocated('vendor/a'),Path('vendor/a'))

    def test_visibility_defaults_and_public_alias_are_semantic(self):
        before={'dependencies':{'idf':'>=6.0','fixture':{'version':'*','public':True}}}
        after={'dependencies':{'idf':{'version':'>=6.0','require':'private'},'fixture':{'version':'*','require':'public'}}}
        self.assertEqual(local.visibility_changes(before,after),[])

    def test_visibility_inventory_drift_is_rejected(self):
        with self.assertRaisesRegex(ValueError,'inventory changed'):
            local.visibility_changes({'dependencies':{'idf':'*'}},{})

    def test_disabled_visibility_is_not_private(self):
        changes=local.visibility_changes({'dependencies':{'fixture':{'require':'no'}}},{'dependencies':{'fixture':'*'}})
        self.assertEqual(changes,[dict(name='espressif/fixture',before='no',after='private')])

    def test_special_idf_is_not_renamed(self):
        data={'dependencies':{'idf':'>=6.0'}}
        self.assertEqual(local.candidate_manifest(data,None,self.root,{},{}),data)

    def test_symlink_source_is_rejected(self):
        link=self.builds/'other/source';link.parent.mkdir();link.symlink_to(self.source,target_is_directory=True)
        with self.assertRaisesRegex(ValueError,'isolated'):local.prepare(link,self.index,self.index_hash)

    def test_only_exact_legacy_local_patch_is_allowed(self):
        relative=Path('components/app_claw')
        folder=self.component(relative,{})
        original=local.legacy.NATIVE/'source/components/app_claw/app_claw_cli.c'
        shutil.copyfile(original,folder/'app_claw_cli.c')
        destination=self.source/relative;shutil.copytree(folder,destination)
        p=destination/'app_claw_cli.c';p.write_text(local.legacy.transform('components/app_claw/app_claw_cli.c',original.read_text()))
        local.verify_local_copy(self.native,self.source,relative)
        p.write_text(p.read_text()+'\n')
        with self.assertRaisesRegex(ValueError,'legacy local patch differs'):
            local.verify_local_copy(self.native,self.source,relative)

    def test_v6_strict_graph_not_relaxed(self):
        old={'target':'esp32s31','direct_dependencies':['fixture'],'dependencies':{'fixture':{}}}
        new=copy.deepcopy(old);new['dependencies']['espressif/fixture']={}
        with self.assertRaisesRegex(ValueError,'alias collision'):local.previous.graph_differences(old,new)
