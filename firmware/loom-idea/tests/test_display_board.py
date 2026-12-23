"""Offline generation contract tests. No real generator, IDF or device runs."""
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools'))
import display_board as m


class DisplayBoardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='loom-display-board-test-')
        self.root = Path(self.tmp.name).resolve()
        self.project = self.root/'idea'
        (self.project/'.deps').mkdir(parents=True)
        self.stage = self.project/'.deps/once'
        self.output = self.root/'执行记录/generation'
        self.output.parent.mkdir()
        self.patches = [patch.object(m, 'PROJECT', self.project), patch.object(m, 'ROOT', self.root),
            patch.object(m.profile, 'PROJECT', self.project)]
        for p in self.patches: p.start()

    def tearDown(self):
        for p in reversed(self.patches): p.stop()
        self.tmp.cleanup()

    def put(self, name, text):
        path = self.stage/name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def prepared(self):
        self.put('sdkconfig.defaults', ''.join('CONFIG_'+k+'=y\n' for k in m.REQUIRED))
        m.write_json(self.stage/'PREPARED.json', dict(schema=1, pin_sha256=m.closure.PIN_SHA256,
            selection=m.selection(), files=m.closure.inspect_tree(self.stage)))

    def generated(self):
        self.prepared()
        self.put('boards/esp_mosaico/setup_device.c', '// selected\n')
        self.put('boards/esp_mosaico/setup_nand_flash.c', '// selected\n')
        for path in ('boards/esp_mosaico/components/usb_hs_console',
                     'boards/esp_mosaico/components/mosaico_bsp_bmgr_bridge',
                     'components/mosaico_boot_splash'):
            self.put(path+'/CMakeLists.txt', '# fixture\n')
        self.gen = self.stage/'components/gen_bmgr_codes'
        for name in m.profile.REQUIRED_GEN: self.put('components/gen_bmgr_codes/'+name, '// fixture\n')
        defaults = (self.stage/'sdkconfig.defaults').read_text()
        (self.gen/'board_manager.defaults').write_text(m.board_features.START+'\n'+defaults+m.board_features.END+'\n')
        device_headers = ''.join('#include "dev_'+n+'.h"\n' for n in ('custom','display_lcd','lcd_touch','power_ctrl'))
        (self.gen/'gen_board_device_config.c').write_text(device_headers)
        (self.gen/'gen_board_device_handles.c').write_text(device_headers+''.join('.name = "'+n+'",\n' for n in m.DEVICES))
        (self.gen/'gen_board_periph_config.c').write_text('#include "periph_gpio.h"\n#include "periph_spi.h"\n'+''.join('.name = "'+n+'",\n' for n in m.PERIPHERALS))
        (self.gen/'gen_board_periph_handles.c').write_text(''.join('#include "periph_'+n+'.h"\n.type = "'+n+'",\n' for n in ('gpio','i2c','spi')))
        (self.gen/'gen_board_device_custom.h').write_text(''.join('typedef struct {} dev_custom_'+n+'_config_t;\n' for n in ('usb_hs_console','nand_flash')))
        (self.gen/'CMakeLists.txt').write_text('idf_component_register(SRC_DIRS "." "../../boards/esp_mosaico")\n')
        self.deps = {n:dict(version='*') for n in m.DEPENDENCIES}
        self.deps.update(usb_hs_console=dict(path='../../boards/esp_mosaico/components/usb_hs_console'),
            mosaico_bsp_bmgr_bridge=dict(override_path='../../boards/esp_mosaico/components/mosaico_bsp_bmgr_bridge'),
            mosaico_boot_splash=dict(path='../mosaico_boot_splash'))
        self.save_deps()

    def save_deps(self):
        (self.gen/'idf_component.yml').write_text(json.dumps(dict(dependencies=self.deps)))

    def test_exact_selection(self):
        self.assertEqual(m.selection()['devices'], list(m.DEVICES))

    def test_selection_extra_rejected(self):
        p=self.root/'selection.json'; data=m.selection(); data['extra']=1; p.write_text(json.dumps(data))
        with self.assertRaises(ValueError): m.selection(p)

    def test_selection_reorder_rejected(self):
        p=self.root/'selection.json'; data=m.selection(); data['devices'].reverse(); p.write_text(json.dumps(data))
        with self.assertRaises(ValueError): m.selection(p)

    def test_select_preserves_complete_entries(self):
        data=dict(version='1', devices=[dict(name='a', config=dict(pin=56), init_skip=True),dict(name='b')])
        result=m.select_document(json.dumps(data), 'devices', ('a',))
        self.assertEqual(result['devices'], data['devices'][:1])

    def test_duplicate_entry_rejected(self):
        with self.assertRaises(ValueError): m.select_document('version: 1\ndevices: [{name: a}, {name: a}]', 'devices', ('a',))

    def test_missing_entry_rejected(self):
        with self.assertRaises(ValueError): m.select_document('version: 1\ndevices: [{name: a}]', 'devices', ('b',))

    def test_reordered_entry_rejected(self):
        with self.assertRaises(ValueError): m.select_document('version: 1\ndevices: [{name: b}, {name: a}]', 'devices', ('a','b'))

    def test_document_extra_field_rejected(self):
        with self.assertRaises(ValueError): m.select_document('version: 1\ndevices: []\nextra: 1', 'devices', ())

    def test_unresolved_peripheral_rejected(self):
        with self.assertRaisesRegex(ValueError, 'peripheral'): m.check_references(dict(devices=[dict(peripherals=[dict(name='absent')])]),dict(peripherals=[]))

    def test_real_sources_are_read_only_and_selected(self):
        with patch.object(m, 'PROJECT', m.SELECTION.parents[2]), patch.object(m, 'ROOT', m.closure.ROOT):
            files, docs, selected, provenance = m.inputs()
        self.assertEqual(len(docs['devices']['devices']), 5)
        self.assertEqual(len(docs['peripherals']['peripherals']), 3)
        self.assertEqual(selected, m.selection())
        self.assertNotIn('boards/esp_mosaico/sdkconfig.defaults.board', files)
        self.assertNotIn('boards/esp_mosaico/setup_battery_monitor.c', files)
        self.assertIn('boards/esp_mosaico/setup_nand_flash.c', files)
        self.assertIn('vendor/esp_board_manager/gen_bmgr_config_codes.py', files)
        self.assertEqual(provenance['components']['espressif__esp_board_manager']['tree']['files'],546)

    def test_prepared_binding(self):
        self.prepared(); self.assertEqual(m.validate_prepared(self.stage), self.stage)

    def test_prepared_tamper_rejected(self):
        self.prepared(); self.put('sdkconfig.defaults', 'changed')
        with self.assertRaises(ValueError): m.validate_prepared(self.stage)

    def test_prepared_extra_rejected(self):
        self.prepared(); self.put('extra', 'extra')
        with self.assertRaises(ValueError): m.validate_prepared(self.stage)

    def test_stage_symlink_rejected(self):
        self.prepared(); alias=self.project/'.deps/alias'; alias.symlink_to(self.stage)
        with self.assertRaises(ValueError): m.validate_prepared(alias)

    def test_stage_outside_rejected(self):
        with self.assertRaises(ValueError): m.stage_path(self.root/'outside')

    def test_policy_write_scope_and_no_network(self):
        command, env = m.plan(self.stage, self.output)
        policy=command[2]
        self.assertIn('(deny network*)', policy); self.assertIn('(deny file-write*)',policy)
        self.assertIn('(subpath '+json.dumps(str(self.stage))+')',policy)
        self.assertEqual(command[0],'/usr/bin/sandbox-exec')
        self.assertNotIn('--skip-sdkconfig-check',command); self.assertNotIn('--skip-soc-capability-check',command)
        self.assertEqual(env['IDF_PATH'],str(m.SDK)); self.assertNotIn('HOME',env)

    def test_output_existing_rejected(self):
        self.output.mkdir()
        with self.assertRaises(ValueError): m.plan(self.stage,self.output)

    def test_output_outside_rejected(self):
        with self.assertRaises(ValueError): m.plan(self.stage,self.root/'elsewhere')

    def test_execute_failed_once_no_retry(self):
        self.prepared()
        with patch.object(m,'run',return_value=dict(status='failed')) as fake:
            receipt=m.execute(self.stage,self.output,recording_deadline=time.monotonic()+100)
            self.assertEqual(receipt['status'],'failed'); self.assertEqual(fake.call_count,1)
            with self.assertRaises(ValueError): m.execute(self.stage,self.root/'执行记录/second',recording_deadline=time.monotonic()+100)
            self.assertEqual(fake.call_count,1)
        self.assertTrue((self.stage/'GENERATION.ATTEMPT').exists())
        self.assertFalse((self.stage/'GENERATED.json').exists())

    def test_invalid_timeouts_rejected_before_attempt(self):
        for timeout in (True,0,61,float('nan'),float('inf')):
            with self.subTest(timeout=timeout), self.assertRaises(ValueError):
                m.execute(self.stage,self.output,timeout=timeout,recording_deadline=time.monotonic()+100)
        self.assertFalse(self.output.exists())

    def test_prepare_failure_before_claim(self):
        with patch.object(m,'inputs',side_effect=ValueError('source changed')):
            with self.assertRaisesRegex(ValueError,'source changed'): m.prepare(self.stage)
        self.assertFalse(self.stage.exists())

    def test_prepare_existing_rejected_without_inputs(self):
        self.stage.mkdir()
        with patch.object(m,'inputs') as fake:
            with self.assertRaises(FileExistsError): m.prepare(self.stage)
            fake.assert_not_called()

    def test_prepare_copy_readback(self):
        source=self.root/'input'; source.write_text('original')
        files={'boards/esp_mosaico/board_info.yaml':(source,m.closure.regular(source))}
        docs=dict(devices=dict(version='1',devices=[]),peripherals=dict(version='1',peripherals=[]))
        with patch.object(m,'inputs',return_value=(files,docs,m.selection(),{})):
            state=m.prepare(self.stage)
        self.assertEqual((self.stage/'boards/esp_mosaico/board_info.yaml').read_text(),'original')
        self.assertEqual(source.read_text(),'original'); self.assertFalse(state['compiled'])
        self.assertEqual(m.validate_prepared(self.stage),self.stage)

    def test_successful_execute_binds_result(self):
        self.prepared()
        with patch.object(m,'run',return_value=dict(status='succeeded')) as fake, patch.object(m,'result',return_value=dict(runtime_ready=False)):
            m.execute(self.stage,self.output,recording_deadline=time.monotonic()+100)
            fake.assert_called_once()
            self.assertEqual(m.validate_result(self.stage),dict(runtime_ready=False))

    def test_generated_result(self):
        self.generated(); data=m.result(self.stage)
        self.assertEqual(len(data['features']['required']),10)
        self.assertEqual(len(data['local_dependencies']),3)
        self.assertEqual(len(data['registry_dependencies']),4)
        self.assertFalse(data['runtime_ready']); self.assertFalse(data['compiled'])

    def test_generated_extra_device_rejected(self):
        self.generated(); p=self.gen/'gen_board_device_handles.c'; p.write_text(p.read_text()+'.name = "extra",\n')
        with self.assertRaisesRegex(ValueError,'name order'): m.result(self.stage)

    def test_generated_extra_board_source_rejected(self):
        self.generated(); self.put('boards/esp_mosaico/setup_imu.c','// extra')
        with self.assertRaisesRegex(ValueError,'translation unit'): m.result(self.stage)

    def test_generated_audio_reference_rejected(self):
        self.generated(); self.put('components/gen_bmgr_codes/extra.c','dev_audio_codec_init();')
        with self.assertRaisesRegex(ValueError,'Unselected'): m.result(self.stage)

    def test_generated_local_escape_rejected(self):
        self.generated(); self.deps['usb_hs_console']['path']=str(self.root); self.save_deps()
        with self.assertRaisesRegex(ValueError,'escapes'): m.result(self.stage)

    def test_generated_missing_local_rejected(self):
        self.generated(); self.deps['usb_hs_console']['path']='../missing'; self.save_deps()
        with self.assertRaisesRegex(ValueError,'missing'): m.result(self.stage)

    def test_generated_dependency_extra_rejected(self):
        self.generated(); self.deps['audio']={'version':'*'}; self.save_deps()
        with self.assertRaisesRegex(ValueError,'dependencies'): m.result(self.stage)

    def test_generated_feature_disabled_rejected(self):
        self.generated(); p=self.stage/'sdkconfig.defaults'; p.write_text(p.read_text().replace('PERIPH_SPI_SUPPORT=y','PERIPH_SPI_SUPPORT=n'))
        # Immutable input validation catches it before text preflight.
        with self.assertRaisesRegex(ValueError,'selected input'): m.result(self.stage)

    def test_final_result_tamper_rejected(self):
        self.generated(); data=m.result(self.stage)
        m.write_json(self.stage/'GENERATED.json',dict(result=data,files=m.closure.inspect_tree(self.stage)))
        self.assertEqual(m.validate_result(self.stage),data)
        self.put('components/gen_bmgr_codes/extra.c','// changed')
        with self.assertRaisesRegex(ValueError,'changed'): m.validate_result(self.stage)


if __name__=='__main__': unittest.main()
