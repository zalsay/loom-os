"""Offline seams only: no generator, IDF, network or device execution."""
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import yaml

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import display_build as m


class DisplayBuildTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='loom-display-build-')
        self.root=Path(self.tmp.name).resolve()
        self.project=self.root/'idea'
        (self.project/'.deps').mkdir(parents=True)
        self.stage=self.project/'.deps/new'
        self.source=self.project/'.deps/sealed'
        self.output=self.root/'执行记录/build'
        self.output.parent.mkdir()

    def tearDown(self): self.tmp.cleanup()

    def original(self,name):
        if name=='CMakeLists.txt':
            return ('message(STATUS "Board Path: '+str(self.source/'boards/esp_mosaico')+'")\nSRC_DIRS "." "../../boards/esp_mosaico"\n').encode()
        dependencies={n:'^1.0' for n in m.board.DEPENDENCIES}
        for n in m.LOCAL:
            suffix='/../../components/mosaico_boot_splash' if n=='mosaico_boot_splash' else '/components/'+n
            dependencies[n]={'path':str(self.source/'boards/esp_mosaico')+suffix}
        return yaml.safe_dump(dict(dependencies=dependencies)).encode()

    def test_cmake_exact_path_only(self):
        original=self.original('CMakeLists.txt')
        expected=original.replace(str(self.source).encode(),str(self.stage).encode())
        self.assertEqual(m.relocate('CMakeLists.txt',original,self.source,self.stage),expected)

    def test_cmake_missing_path_rejected(self):
        with self.assertRaises(ValueError): m.relocate('CMakeLists.txt',b'SRC_DIRS "."',self.source,self.stage)

    def test_cmake_duplicate_path_rejected(self):
        with self.assertRaises(ValueError): m.relocate('CMakeLists.txt',self.original('CMakeLists.txt')*2,self.source,self.stage)

    def test_stale_second_reference_rejected(self):
        original=self.original('CMakeLists.txt')+str(self.source).encode()
        with self.assertRaises(ValueError): m.relocate('CMakeLists.txt',original,self.source,self.stage)

    def test_manifest_three_paths_four_constraints(self):
        original=self.original('idf_component.yml')
        result=yaml.safe_load(m.relocate('idf_component.yml',original,self.source,self.stage))['dependencies']
        self.assertEqual(len(result),7)
        for n in result: self.assertEqual(result[n],{'path':m.LOCAL[n]} if n in m.LOCAL else '^1.0')

    def test_manifest_extra_dependency_rejected(self):
        data=yaml.safe_load(self.original('idf_component.yml'));data['dependencies']['extra']='*'
        with self.assertRaises(ValueError): m.relocate('idf_component.yml',yaml.safe_dump(data).encode(),self.source,self.stage)

    def test_manifest_changed_local_path_rejected(self):
        data=yaml.safe_load(self.original('idf_component.yml'));data['dependencies']['usb_hs_console']={'path':'/outside'}
        with self.assertRaises(ValueError): m.relocate('idf_component.yml',yaml.safe_dump(data).encode(),self.source,self.stage)

    def test_manifest_ambiguous_local_rejected(self):
        data=yaml.safe_load(self.original('idf_component.yml'));data['dependencies']['usb_hs_console']['override_path']='other'
        with self.assertRaises(ValueError): m.relocate('idf_component.yml',yaml.safe_dump(data).encode(),self.source,self.stage)

    def test_unknown_relocation_rejected(self):
        with self.assertRaises(ValueError): m.relocate('extra.c',b'',self.source,self.stage)

    def test_policy_and_command(self):
        with patch.object(m,'ROOT',self.root),patch.object(m.profile,'PROJECT',self.project),patch.object(m.profile,'ROOT',self.root):
            command,env=m.plan(self.stage,self.output)
        self.assertIn('(deny network*)',command[2])
        self.assertIn('(deny file-write* (subpath '+json.dumps(str(self.root))+'))',command[2])
        self.assertIn('(allow file-write* (subpath '+json.dumps(str(self.stage))+'))',command[2])
        self.assertIn('app partition-table',command[-1])
        self.assertNotIn(' flash',command[-1]);self.assertNotIn(' monitor',command[-1])
        self.assertEqual(env['TMPDIR'],str(self.stage/'tmp'))
        self.assertEqual(env['IDF_COMPONENT_CHECK_NEW_VERSION'],'0')
        self.assertEqual(env['IDF_CCACHE_ENABLE'],'0')

    def test_existing_output_rejected(self):
        self.output.mkdir()
        with patch.object(m.profile,'PROJECT',self.project),patch.object(m.profile,'ROOT',self.root):
            with self.assertRaises(FileExistsError): m.plan(self.stage,self.output)

    def test_output_outside_rejected(self):
        with patch.object(m.profile,'PROJECT',self.project),patch.object(m.profile,'ROOT',self.root):
            with self.assertRaises(ValueError): m.plan(self.stage,self.root/'elsewhere')

    def test_stage_symlink_rejected(self):
        self.stage.mkdir();alias=self.project/'.deps/alias';alias.symlink_to(self.stage)
        with patch.object(m.profile,'PROJECT',self.project):
            with self.assertRaises(ValueError): m.plan(alias,self.output)

    def test_invalid_timeouts_before_claim(self):
        for timeout in (True,False,0,-1,301,float('nan'),float('inf'),'300'):
            with self.subTest(timeout=timeout),self.assertRaises(ValueError):
                m.execute(self.stage,self.output,recording_deadline=time.monotonic()+400,timeout=timeout)
        self.assertFalse(self.output.exists())

    def test_validation_failure_no_run(self):
        with patch.object(m,'validate_stage',side_effect=ValueError('tamper')),patch.object(m,'run') as fake:
            with self.assertRaises(ValueError): m.execute(self.stage,self.output,recording_deadline=time.monotonic()+400)
            fake.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_one_failed_run_consumes_attempt(self):
        self.stage.mkdir()
        with patch.object(m,'validate_stage',return_value=self.stage),patch.object(m,'plan',return_value=(['fake'],{})),patch.object(m,'run',return_value={'status':'failed'}) as fake:
            self.assertEqual(m.execute(self.stage,self.output,recording_deadline=time.monotonic()+400)['status'],'failed')
            with self.assertRaises(FileExistsError): m.execute(self.stage,self.output,recording_deadline=time.monotonic()+400)
            self.assertEqual(fake.call_count,1)
        self.assertTrue((self.stage/'BUILD.ATTEMPT').is_file())

    def test_existing_stage_rejected_without_inputs(self):
        self.stage.mkdir()
        with patch.object(m.profile,'PROJECT',self.project),patch.object(m,'inputs') as fake:
            with self.assertRaises(FileExistsError): m.prepare(self.stage)
            fake.assert_not_called()

    def test_source_failure_before_stage_claim(self):
        with patch.object(m.profile,'PROJECT',self.project),patch.object(m,'inputs',side_effect=ValueError('source')):
            with self.assertRaises(ValueError): m.prepare(self.stage)
        self.assertFalse(self.stage.exists())

    def test_real_sealed_inputs_read_only(self):
        files,selected,report,overlay,binding=m.inputs()
        self.assertEqual(len(selected),49)
        self.assertEqual(sum(not c['sdk'] for c in report['components'].values()),45)
        for module in ('lua_module_json', 'lua_module_storage'):
            self.assertEqual(selected[module], ('third-party/esp-claw/components/lua_modules/'+module, '*'))
        self.assertEqual(len(binding['files']),588)
        self.assertEqual(sorted(n for n in files if n.startswith('boards/esp_mosaico/') and Path(n).suffix=='.c' and '/components/' not in n),
            ['boards/esp_mosaico/setup_device.c','boards/esp_mosaico/setup_nand_flash.c'])
        self.assertNotIn('boards/esp_mosaico/sdkconfig.defaults.board',files)
        self.assertEqual(files[m.GEN+'/gen_board_device_handles.c'][0],m.GENERATED/(m.GEN+'/gen_board_device_handles.c'))
        self.assertEqual(selected['espressif__esp_tinyusb'],('native/espressif__esp_tinyusb','2.4.0'))
        self.assertEqual(overlay['private_dependency'],'esp_timer')


if __name__=='__main__':unittest.main()
