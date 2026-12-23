"""Exact five spelling proofs; semantic comparisons remain V8's own code."""
import copy
import json
import os
from pathlib import Path
import tempfile
import unittest

import yaml
from tools import mosaico_strict_graph_v9 as graph


class AliasTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='loom-alias-v9-')
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.old, self.new = self.root/'old', self.root/'new'
        self.contract = dict(old_root=str(self.old),new_root=str(self.new),references={},aliases=[],
            expected_nodes={},direct=[],target='esp32s31',lock_version='2.0.0')
        self.lock = dict(dependencies={},direct_dependencies=[],target='esp32s31',version='2.0.0',manifest_hash='1'*64)
        self.description = dict(build_component_info={})
        old_description = dict(build_component_info={})
        self.pins = {}
        for raw,(version,_) in graph.PROVEN.items():
            canonical='espressif/'+raw;relative='vendor/loom_frozen_components/espressif__'+raw
            ref={}
            for side,root in (('before',self.old),('after',self.new)):
                folder=root/relative;folder.mkdir(parents=True)
                (folder/'CMakeLists.txt').write_text('idf_component_register()\n')
                (folder/'idf_component.yml').write_text(yaml.safe_dump(dict(version=version)))
                ref[side]=str(folder);ref['files_'+side]=graph.previous.inventory(folder)
            ref['provenance']=dict(version=version,source=dict(type='service'),dependencies=[])
            self.contract['references'][canonical]=ref
            self.contract['expected_nodes'][canonical]=dict(version=version,targets=[],dependencies={})
            self.lock['dependencies'][raw]=dict(version=version,source=dict(type='local',path=relative),dependencies=[])
            self.lock['direct_dependencies'].append(raw);self.contract['direct'].append(canonical)
            key=canonical.replace('/','__')
            cmake=dict(dir=ref['after'],alias='idf::'+key,target='___idf_'+key,prefix='idf',
                type='LIBRARY',lib='__idf_'+key,reqs=[],priv_reqs=[],managed_reqs=[],managed_priv_reqs=[])
            self.description['build_component_info'][key]=cmake
            old_description['build_component_info'][key]=dict(cmake,dir=ref['before'])
            self.pins[raw]=graph.previous.sha(Path(ref['after'])/'idf_component.yml')
        self.contract['old_description']=old_description
        self.contract['direct'].sort()

    def prove(self):return graph.prove_aliases(self.contract,self.lock,self.description,self.pins)
    def compare(self):return graph.differences(self.contract,self.lock,self.description,self.pins)
    def rejected(self):
        with self.assertRaises((ValueError,KeyError)):self.compare()
    def path(self,side='after'):
        return Path(self.contract['references']['espressif/usb'][side])

    def test_all_five_exact_proofs(self):
        p=self.prove();self.assertEqual({r['raw'] for r in p},set(graph.PROVEN))
        self.assertEqual(len(p),5)
    def test_cmake_utilities_exact(self):self.assertEqual(self.prove()[0]['identity'],'espressif/cmake_utilities')
    def test_cam_sensor_exact(self):self.assertEqual(self.prove()[1]['identity'],'espressif/esp_cam_sensor')
    def test_sccb_exact(self):self.assertEqual(self.prove()[2]['identity'],'espressif/esp_sccb_intf')
    def test_usb_exact(self):self.assertEqual(self.prove()[3]['identity'],'espressif/usb')
    def test_uvc_exact(self):self.assertEqual(self.prove()[4]['identity'],'espressif/usb_host_uvc')
    def test_full_lock_and_cmake_equal(self):self.assertTrue(self.compare()['strict_graph_accepted'])
    def test_does_not_mutate_contract_lock_or_description(self):
        before=copy.deepcopy((self.contract,self.lock,self.description));self.compare()
        self.assertEqual(before,(self.contract,self.lock,self.description))
    def test_old_v8_still_rejects_short_node(self):
        with self.assertRaisesRegex(ValueError,'unreviewed node'):graph.previous.lock_differences(self.contract,self.lock)
    def test_missing_manifest_pin(self):self.pins.pop('usb');self.rejected()
    def test_extra_manifest_pin(self):self.pins['unknown']='0'*64;self.rejected()
    def test_wrong_manifest_pin(self):self.pins['usb']='0'*64;self.rejected()
    def test_wrong_namespace(self):
        self.contract['references']['other/usb']=self.contract['references'].pop('espressif/usb');self.rejected()
    def test_reference_points_to_another_component(self):
        self.contract['references']['espressif/usb']['after']=str(self.path().parent/'espressif__usb_host_uvc');self.rejected()
    def test_duplicate_reference_path(self):
        self.contract['references']['other/usb']=copy.deepcopy(self.contract['references']['espressif/usb']);self.rejected()
    def test_short_reference_collision(self):
        self.contract['references']['usb']=copy.deepcopy(self.contract['references']['espressif/usb']);self.rejected()
    def test_preexisting_alias_not_new_proof(self):self.contract['aliases'].append('espressif/usb');self.rejected()
    def test_missing_short_node(self):self.lock['dependencies'].pop('usb');self.rejected()
    def test_canonical_node_collision(self):
        self.lock['dependencies']['espressif/usb']=copy.deepcopy(self.lock['dependencies']['usb']);self.rejected()
    def test_wrong_local_path(self):self.lock['dependencies']['usb']['source']['path']='vendor/wrong';self.rejected()
    def test_directory_escape(self):self.lock['dependencies']['usb']['source']['path']='../../outside';self.rejected()
    def test_absolute_spelling_not_exact(self):self.lock['dependencies']['usb']['source']['path']=str(self.path());self.rejected()
    def test_registry_source(self):self.lock['dependencies']['usb']['source']=dict(type='service');self.rejected()
    def test_extra_source_field(self):self.lock['dependencies']['usb']['source']['extra']=True;self.rejected()
    def test_candidate_content_changed(self):(self.path()/'CMakeLists.txt').write_text('changed');self.rejected()
    def test_original_content_changed(self):(self.path('before')/'CMakeLists.txt').write_text('changed');self.rejected()
    def test_extra_candidate_file(self):(self.path()/'extra').write_text('x');self.rejected()
    def test_symlink_file(self):
        (self.path()/'alias').symlink_to('CMakeLists.txt');self.rejected()
    def test_hardlink_file(self):
        os.link(self.path()/'CMakeLists.txt',self.path()/'hardlink');self.rejected()
    def test_symlink_directory(self):
        p=self.path();saved=p.with_name('saved');p.rename(saved);p.symlink_to(saved,target_is_directory=True);self.rejected()
    def test_wrong_version(self):self.lock['dependencies']['usb']['version']='9.0.0';self.rejected()
    def test_wrong_provenance_version(self):self.contract['references']['espressif/usb']['provenance']['version']='9';self.rejected()
    def test_targets_still_compared(self):
        self.lock['dependencies']['usb']['targets']=['esp32p4'];self.assertFalse(self.compare()['strict_graph_accepted'])
    def test_target_still_compared(self):self.lock['target']='esp32p4';self.assertIn('target',self.compare()['differences']['lock'])
    def test_lock_schema_still_compared(self):self.lock['unknown']=1;self.rejected()
    def test_unknown_node_still_rejected(self):
        self.lock['dependencies']['unknown']=copy.deepcopy(self.lock['dependencies']['usb']);self.rejected()
    def test_duplicate_direct_still_rejected(self):self.lock['direct_dependencies'].append('usb');self.rejected()
    def test_unresolved_direct_still_rejected(self):self.lock['direct_dependencies'].append('unknown');self.rejected()
    def test_missing_direct_still_compared(self):self.lock['direct_dependencies'].remove('usb');self.assertIn('direct',self.compare()['differences']['lock'])
    def test_dependency_selector_still_required(self):
        self.lock['dependencies']['usb']['dependencies']=[dict(name='usb_host_uvc',version='*')];self.rejected()
    def test_condition_still_compared(self):
        self.lock['dependencies']['usb']['dependencies']=[dict(name='idf',version='*',rules=[dict(if_='x')])]
        self.assertFalse(self.compare()['strict_graph_accepted'])
    def test_cmake_source_mismatch(self):self.description['build_component_info']['espressif__usb']['dir']=str(self.old);self.rejected()
    def test_cmake_alias_mismatch(self):self.description['build_component_info']['espressif__usb']['alias']='other';self.rejected()
    def test_cmake_duplicate_source(self):
        self.description['build_component_info']['other']=copy.deepcopy(self.description['build_component_info']['espressif__usb']);self.rejected()
    def test_cmake_edges_still_compared(self):
        self.description['build_component_info']['espressif__usb']['managed_reqs']=['other']
        self.assertFalse(self.compare()['strict_graph_accepted'])
    def test_incomplete_spelling_proof(self):
        with self.assertRaises(ValueError):graph.spelling_view(self.lock,self.prove()[:-1])
    def test_duplicate_spelling_proof(self):
        p=self.prove()
        with self.assertRaises(ValueError):graph.spelling_view(self.lock,p+[p[0]])
    def test_snapshot_missing_bindings(self):
        with self.assertRaisesRegex(ValueError,'incomplete snapshot'):graph.compare_snapshot(self.contract,{})
    def test_snapshot_stale_digest(self):
        p=self.root/'empty.json';p.write_text('{}')
        with self.assertRaisesRegex(ValueError,'snapshot digest'):graph.compare_snapshot(self.contract,{n:p for n in graph.SNAPSHOT})
    def test_snapshot_hardlink(self):
        p=self.root/'empty.json';p.write_text('{}');os.link(p,self.root/'copy.json')
        with self.assertRaisesRegex(ValueError,'unshared'):graph.compare_snapshot(self.contract,{n:p for n in graph.SNAPSHOT})
