"""Offline filesystem/profile tests, not hardware or owner lifecycle tests."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
import shutil
from unittest.mock import patch

REAL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REAL/'tools'))
import display_profile as m
import pack_runtime as runtime_assets
USB_ORIGINAL_BYTES = (m.LEGACY/m.USB_TARGET).read_bytes()

class DisplayProfileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.project = self.root/'firmware/loom-idea'
        self.legacy = self.root/'retained/source'
        (self.project/'.deps').mkdir(parents=True)
        for name, _, _ in runtime_assets.PINS:
            target = self.root/name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((runtime_assets.ROOT/name).read_bytes())
        self.stage = self.project/'.deps/test-profile'
        self.output = self.root/'执行记录/session/build-evidence'
        self.output.parent.mkdir(parents=True)
        for n in ('profiles/display/CMakeLists.txt','profiles/display/main.CMakeLists.txt',
                  'profiles/display/sdkconfig.defaults','profiles/display/usb_hs_console.CMakeLists.txt','partitions.csv',
                  'main/main.c','main/loom_rpc.c','main/loom_rpc.h','main/loom_platform.h',
                  'main/loom_platform_display.c','main/Kconfig.projbuild',
                  'components/loom_control/CMakeLists.txt',
                  'components/loom_control/include/loom_control.h',
                  'components/loom_control/loom_control.c'):
            p=self.project/n; p.parent.mkdir(parents=True,exist_ok=True)
            p.write_bytes((REAL/n).read_bytes())
        for directory in ('components/loom_owner', 'components/loom_display',
                          'components/loom_storage', m.SYSTEM_SOURCE,
                          m.SYSTEM_VFS_SOURCE):
            for source in (REAL/directory).rglob('*'):
                if source.is_file():
                    target = self.project/source.relative_to(REAL)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(source.read_bytes())
        for _, (relative, _) in m.LUA_MODULES.items():
            source = m.LEGACY/relative
            target = self.legacy/relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(source, target)
        self.report = dict(components={}, missing_sources=[dict(component='sdk',path='generated.c')])
        for name, rel in (('gen_bmgr_codes','components/gen_bmgr_codes'),
                          ('espressif__esp_tinyusb','vendor/loom_frozen_components/espressif__esp_tinyusb')):
            p=self.legacy/rel;p.mkdir(parents=True)
            (p/'CMakeLists.txt').write_text('fixture; never executed\n')
            if name == 'gen_bmgr_codes':
                for required in m.REQUIRED_GEN[1:]:
                    (p/required).write_text('fixture; never executed\n')
                features = ('PERIPH_GPIO', 'PERIPH_I2C', 'PERIPH_SPI', 'DEV_CUSTOM',
                    'DEV_DISPLAY_LCD', 'DEV_LCD_TOUCH', 'DEV_POWER_CTRL',
                    'DEV_DISPLAY_LCD_SUB_SPI', 'DEV_LCD_TOUCH_SUB_I2C', 'DEV_POWER_CTRL_SUB_GPIO')
                (p/'board_manager.defaults').write_text(m.board_features.START+'\n'+
                    ''.join('CONFIG_ESP_BOARD_'+f+'_SUPPORT=y\n' for f in features)+m.board_features.END+'\n')
                for kind, headers in (('device', ('dev_custom', 'dev_display_lcd', 'dev_lcd_touch', 'dev_power_ctrl')),
                                      ('periph', ('periph_gpio', 'periph_i2c', 'periph_spi'))):
                    for part in ('config', 'handles'):
                        (p/('gen_board_'+kind+'_'+part+'.c')).write_text(
                            ''.join('#include "'+h+'.h"\n' for h in headers))
            found=m.closure.inspect_tree(p)
            self.report['components'][name]=dict(sdk=False,path=str(p.relative_to(self.root)),
                version='3.0.0' if 'tinyusb' in name else None, files=found)
        self.board=self.legacy/'boards/esp_mosaico';self.board.mkdir(parents=True)
        (self.board/'board.yml').write_text('fixture: true\n')
        self.console=self.legacy/m.USB_TARGET
        self.console.parent.mkdir(parents=True)
        self.console.write_bytes(USB_ORIGINAL_BYTES)
        native=self.project/'managed_components/espressif__esp_tinyusb';native.mkdir(parents=True)
        (native/'CMakeLists.txt').write_text('fixture adapter 2.4.0\n')
        self.native={'espressif__esp_tinyusb':('2.4.0',m.closure.tree_summary(m.closure.inspect_tree(native)))}
        for key,value in dict(ROOT=self.root,PROJECT=self.project,LEGACY=self.legacy,
            SDK=self.root/'sdk',TOOLS=self.root/'tools',NATIVE=self.native,
            BOARD=m.closure.tree_summary(m.closure.inspect_tree(self.board))).items():
            p=patch.object(m,key,value);p.start();self.addCleanup(p.stop)
        p=patch.object(m.closure,'inspect_inputs',return_value=self.report)
        self.inspect=p.start();self.addCleanup(p.stop)

    def prepared(self): return m.prepare(self.stage)

    def test_runtime_asset_drift_rejected_before_stage_claim(self):
        (self.root/'ui/launcher.lua').write_text('changed')
        with self.assertRaisesRegex(ValueError, 'Pinned SYSTEM asset mismatch'):
            self.prepared()
        self.inspect.assert_not_called()
        self.assertFalse(self.stage.exists())

    def test_runtime_asset_missing_binding_rejected_before_build(self):
        state = self.prepared()
        self.assertEqual(len(state['runtime_assets']['files']), 70)
        del state['runtime_assets']
        (self.stage/'PREPARED.json').write_text(json.dumps(state))
        with patch.object(m, 'run') as run:
            with self.assertRaisesRegex(ValueError, 'Prepared SYSTEM asset metadata'):
                m.execute(self.stage, self.output, recording_deadline=12345)
            run.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_runtime_asset_rewritten_receipt_cannot_authorize_drift(self):
        state = self.prepared()
        name = 'ui/launcher.lua'
        relative = runtime_assets.ASSET_DIR+'/'+name
        (self.stage/relative).write_text('changed')
        state['files'][relative] = m.closure.regular(self.stage/relative)
        state['runtime_assets']['files'][name] = state['files'][relative]
        (self.stage/'PREPARED.json').write_text(json.dumps(state))
        with self.assertRaisesRegex(ValueError, 'Staged SYSTEM asset changed'):
            m.validate_stage(self.stage)

    def test_feature_disabled_rejected_before_stage_claim(self):
        p=self.project/'profiles/display/sdkconfig.defaults'
        p.write_text(p.read_text().replace('CONFIG_ESP_BOARD_PERIPH_SPI_SUPPORT=y',
            '# CONFIG_ESP_BOARD_PERIPH_SPI_SUPPORT is not set'))
        with self.assertRaisesRegex(ValueError,'Board feature configuration mismatch'):self.prepared()
        self.assertFalse(self.stage.exists())

    def test_feature_metadata_tamper_rejected(self):
        state=self.prepared()
        self.assertEqual(len(state['board_features']['required']),10)
        state['board_features']['required']=[]
        (self.stage/'PREPARED.json').write_text(json.dumps(state))
        with self.assertRaisesRegex(ValueError,'board feature metadata'):m.validate_stage(self.stage)

    def test_01_stage_outside_rejected_before_inspection(self):
        with self.assertRaises(ValueError): m.prepare(self.root/'elsewhere')
        self.inspect.assert_not_called()

    def test_02_existing_stage_not_resumed(self):
        self.stage.mkdir()
        with self.assertRaises(FileExistsError): m.prepare(self.stage)
        self.inspect.assert_not_called()

    def test_03_linked_stage_rejected(self):
        self.stage.symlink_to(self.board)
        with self.assertRaises(ValueError): m.prepare(self.stage)

    def test_04_noncanonical_stage_rejected(self):
        with self.assertRaises(ValueError): m.new_stage(str(self.stage)+'/../other')

    def test_05_stage_name_bounded(self):
        for name in ('bad;name','x'*81,'with space'):
            with self.subTest(name=name),self.assertRaises(ValueError):
                m.new_stage(self.stage.with_name(name))

    def test_06_namespace_mapping(self):
        self.assertEqual(m.component_name('lvgl__lvgl'),'lvgl/lvgl')
        self.assertEqual(m.component_name('tda-2030__claw_video'),'tda-2030/claw_video')
        self.assertEqual(m.component_name('display_service'),'display_service')

    def test_07_bad_names_rejected(self):
        for name in ('../bad','a/b','a____b','__b','a__','a b'):
            with self.subTest(name=name),self.assertRaises(ValueError):m.component_name(name)

    def test_08_manifest_local_paths_only(self):
        result=m.manifest({'lvgl__lvgl':('vendor/lvgl__lvgl','9.5.0')})
        self.assertEqual(result['dependencies']['lvgl/lvgl'],
            dict(version='9.5.0',override_path='../vendor/lvgl__lvgl'))
        self.assertEqual(result['dependencies']['idf'],'>=6.2')

    def test_09_manifest_path_escape_rejected(self):
        with self.assertRaises(ValueError):m.manifest({'display':('../outside','*')})

    def test_10_layout_preserved(self):
        self.prepared()
        self.assertEqual((self.stage/'boards/esp_mosaico/board.yml').read_bytes(),
            (self.board/'board.yml').read_bytes())
        self.assertTrue((self.stage/'components/gen_bmgr_codes/CMakeLists.txt').is_file())
        self.assertFalse((self.stage/'source').exists())

    def test_11_adapter_selected_separately_from_legacy(self):
        state=self.prepared()
        self.assertEqual(state['selected']['espressif__esp_tinyusb']['version'],'2.4.0')
        self.assertTrue((self.stage/'vendor/loom_frozen_components/espressif__esp_tinyusb/CMakeLists.txt').is_file())
        doc=json.loads((self.stage/'main/idf_component.yml').read_text())
        self.assertEqual(doc['dependencies']['espressif/esp_tinyusb']['override_path'],
            '../native/espressif__esp_tinyusb')

    def test_12_display_provider_and_single_lua(self):
        self.prepared()
        main=(self.stage/'main/CMakeLists.txt').read_text()
        self.assertIn('loom_platform_display.c',main)
        self.assertIn('loom_display',main)
        self.assertIn('loom_storage',main)
        self.assertIn('loom_system_assets',main)
        self.assertTrue((self.stage/m.SYSTEM_COMPONENT/'loom_system_assets.c').is_file())
        self.assertTrue((self.stage/m.SYSTEM_VFS_COMPONENT/'loom_system_vfs.c').is_file())
        self.assertIn('lua_module_json',main)
        self.assertIn('lua_module_storage',main)
        self.assertIn('mosaico_bsp_bmgr_bridge',main)
        self.assertNotIn('loom_platform_lua_probe.c',main)
        self.assertNotIn('loom_lua',main)
        self.assertFalse((self.stage/'main/loom_platform_lua_probe.c').exists())
        top=(self.stage/'CMakeLists.txt').read_text()
        self.assertIn('georgik__lua',top)
        self.assertNotIn('lua_5_5_0_7',top)

    def test_13_no_readiness_in_preparation(self):
        state=self.prepared()
        for key in ('idea_graph_resolved','compiled','linked','owner_initialized','runtime_ready','deployment_ready'):
            self.assertFalse(state[key])
        self.assertEqual(state['device_requests'],0)
        self.assertEqual(state['capabilities'],0)
        self.assertEqual(state['historical_missing_sources'],self.report['missing_sources'])

    def test_14_board_change_rejected_before_claim(self):
        (self.board/'extra').write_text('changed')
        with self.assertRaises(ValueError):self.prepared()
        self.assertFalse(self.stage.exists())

    def test_15_native_adapter_change_rejected(self):
        (self.project/'managed_components/espressif__esp_tinyusb/extra').write_text('changed')
        with self.assertRaises(ValueError):self.prepared()
        self.assertFalse(self.stage.exists())

    def test_16_source_drift_rejected(self):
        (self.legacy/'components/gen_bmgr_codes/extra').write_text('changed')
        with self.assertRaises(ValueError):self.prepared()

    def test_17_overlapping_inputs_deduplicated(self):
        files={};found=m.closure.inspect_tree(self.board)
        m._merge(files,self.board,'boards/esp_mosaico',found)
        m._merge(files,self.board,'boards/esp_mosaico',found)
        self.assertEqual(len(files),len(found))

    def test_18_conflicting_overlap_rejected(self):
        files={'dest/board.yml':(self.board/'board.yml',dict(bytes=0,sha256='bad'))}
        with self.assertRaises(ValueError):m._merge(files,self.board,'dest',m.closure.inspect_tree(self.board))

    def test_19_corrupt_copy_retained_no_resume(self):
        with patch.object(m.shutil,'copyfileobj',side_effect=lambda src,dst:dst.write(b'corrupt')):
            with self.assertRaises(ValueError):self.prepared()
        self.assertTrue(self.stage.exists())
        self.assertFalse((self.stage/'PREPARED.json').exists())
        with self.assertRaises(FileExistsError):self.prepared()

    def test_20_stage_validates_then_drift_fails(self):
        self.prepared();self.assertEqual(m.validate_stage(self.stage),self.stage)
        (self.stage/'main/main.c').write_text('changed')
        with self.assertRaises(ValueError):m.validate_stage(self.stage)

    def test_21_extra_stage_file_rejected(self):
        self.prepared();(self.stage/'extra').write_text('extra')
        with self.assertRaises(ValueError):m.validate_stage(self.stage)

    def test_22_plan_offline_sdk_readonly_app_only(self):
        command,env=m.plan(self.stage,self.output)
        self.assertEqual(command[0],'/usr/bin/sandbox-exec')
        self.assertIn('(deny network*)',command[2])
        self.assertIn('(deny file-write*',command[2])
        self.assertIn(str(m.SDK),command[2])
        self.assertTrue(command[-1].endswith('app partition-table'))
        for action in (' flash',' monitor',' recover',' install',' build'):
            self.assertNotIn(action,command[-1])
        self.assertEqual(env['IDF_COMPONENT_MANAGER'],'1')
        self.assertEqual(env['IDF_COMPONENT_CACHE_PATH'],str(self.stage/'component-cache'))

    def test_23_output_path_escape_rejected(self):
        with self.assertRaises(ValueError):m.plan(self.stage,self.root/'elsewhere')

    def test_24_no_supervision_without_valid_stage(self):
        with patch.object(m,'run') as run:
            with self.assertRaises(FileNotFoundError):m.execute(self.stage,self.output,recording_deadline=100)
            run.assert_not_called()

    def test_25_execute_propagates_deadline_and_retains_failure(self):
        self.prepared()
        with patch.object(m,'run',return_value={'status':'failed'}) as run:
            result=m.execute(self.stage,self.output,recording_deadline=12345,timeout=29)
        self.assertEqual(result['status'],'failed')
        self.assertEqual(run.call_args.kwargs['recording_deadline'],12345)
        self.assertEqual(run.call_args.kwargs['timeout'],29)
        self.assertEqual(run.call_args.kwargs['reserve'],15)
        self.assertTrue((self.stage/'BUILD.ATTEMPT').exists())
        with self.assertRaises(ValueError):m.execute(self.stage,self.output,recording_deadline=12345)

    def test_26_build_timeout_bounded(self):
        self.prepared()
        with patch.object(m,'run') as run:
            with self.assertRaises(ValueError):m.execute(self.stage,self.output,recording_deadline=1,timeout=301)
            run.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_27_report_existing_never_overwritten(self):
        out=self.root/'report.json';out.write_text('original')
        with patch.object(sys,'argv',['profile','--prepare',str(self.stage),'--report',str(out)]):
            with self.assertRaises(FileExistsError):m.main()
        self.assertEqual(out.read_text(),'original')

    def test_28_failed_report_preserved(self):
        out=self.root/'report.json'
        with patch.object(sys,'argv',['profile','--prepare',str(self.stage),'--report',str(out)]),\
             patch.object(m,'prepare',side_effect=ValueError('fixture failure')):
            with self.assertRaises(ValueError):m.main()
        self.assertEqual(json.loads(out.read_text())['status'],'failed')

    def test_29_safety_defaults_explicit(self):
        body=(REAL/'profiles/display/sdkconfig.defaults').read_text()
        for key in ('ESP_IRIS_OTA','ESP_IRIS_SYSTEM_UPDATE','ESP_MOSAICO_APP_AUTO_ACCEPT',
                    'LOOM_IDEA_AUTOSTART','USB_HS_CONSOLE_USB_CDC_AUTO_INIT',
                    'USB_HS_CONSOLE_USB_CDC_AUTO_DOWNLOAD','BSP_DISPLAY_ENABLE'):
            self.assertIn('# CONFIG_'+key+' is not set',body)
        self.assertIn('# CONFIG_LV_BUILD_EXAMPLES is not set',body)
        self.assertNotIn('CONFIG_LV_BUILD_EXAMPLES=y',body)
        self.assertIn('CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE=y',body)
        self.assertNotIn('board_manager.defaults',body)

    def test_31_real_helper_accepts_root_layout(self):
        state=self.prepared()
        self.assertEqual(m.artifact_check.list_missing_gen_files(self.stage),[])
        self.assertEqual(len(state['board_layout']['required']),8)
        self.assertEqual(m.project_paths.gen_bmgr_codes_dir(self.stage),
            self.stage/'components/gen_bmgr_codes')

    def test_32_old_source_wrapper_rejected(self):
        self.prepared()
        (self.stage/'source').mkdir()
        (self.stage/'components').rename(self.stage/'source/components')
        self.assertEqual(len(m.artifact_check.list_missing_gen_files(self.stage)),8)
        with self.assertRaisesRegex(ValueError,'Missing root-level'):m.verify_board_layout(self.stage)

    def test_33_missing_artifact_leaves_failed_stage(self):
        gen=self.legacy/'components/gen_bmgr_codes'
        (gen/'gen_board_info.c').unlink()
        self.report['components']['gen_bmgr_codes']['files']=m.closure.inspect_tree(gen)
        with self.assertRaisesRegex(ValueError,'gen_board_info.c'):self.prepared()
        self.assertTrue(self.stage.exists())
        self.assertFalse((self.stage/'PREPARED.json').exists())

    def test_34_helper_pin_drift_rejected(self):
        self.prepared()
        with patch.dict(m.HELPER_PINS,artifact_check='changed'):
            with self.assertRaisesRegex(ValueError,'helper changed'):m.validate_stage(self.stage)

    def test_35_layout_metadata_tamper_rejected(self):
        state=self.prepared();state['board_layout']['required']=[]
        (self.stage/'PREPARED.json').write_text(json.dumps(state))
        with self.assertRaisesRegex(ValueError,'contract changed'):m.validate_stage(self.stage)

    def test_36_inherited_preflight_bypass_overridden(self):
        with patch.dict(m.os.environ,ESP_BMGR_ASSIST_PREFLIGHT='0',
            ESP_BOARD_MANAGER_SKIP_GEN_CHECK='1',ESP_BOARD_MANAGER_SKIP_SDKCONFIG_CHECK='1'):
            _,env=m.plan(self.stage,self.output)
        self.assertEqual(env['ESP_BMGR_ASSIST_PREFLIGHT'],'2')
        self.assertEqual(env['ESP_BOARD_MANAGER_SKIP_GEN_CHECK'],'0')
        self.assertEqual(env['ESP_BOARD_MANAGER_SKIP_SDKCONFIG_CHECK'],'0')

    def test_37_missing_board_directory_rejected(self):
        self.prepared()
        (self.stage/'boards/esp_mosaico').rename(self.stage/'boards/moved')
        with self.assertRaisesRegex(ValueError,'relative layout'):m.verify_board_layout(self.stage)

    def test_38_required_set_and_relative_board_contract(self):
        self.prepared()
        gen=self.stage/'components/gen_bmgr_codes'
        self.assertEqual((gen/'../../boards/esp_mosaico').resolve(),self.stage/'boards/esp_mosaico')
        with patch.object(m.artifact_check,'REQUIRED_GEN_BMGR_CODE_FILES',('CMakeLists.txt',)):
            with self.assertRaisesRegex(ValueError,'required artifacts'):m.verify_board_layout(self.stage)

    def test_30_original_recovery_layout_preserved(self):
        self.prepared()
        self.assertEqual((self.stage/'partitions.csv').read_bytes(),(REAL/'partitions.csv').read_bytes())
        main=(self.stage/'main/main.c').read_text()
        self.assertIn('esp_iris_boot_probe()',main)
        top=(self.stage/'CMakeLists.txt').read_text()
        self.assertIn('mosaico_idf_project.cmake',top)
        self.assertNotIn('esp_idf_patch.cmake',top)

    def test_39_overlay_exact_change_and_original_preserved(self):
        state=self.prepared()
        self.assertEqual(self.console.read_bytes(),USB_ORIGINAL_BYTES)
        self.assertEqual((self.stage/m.USB_ORIGINAL).read_bytes(),USB_ORIGINAL_BYTES)
        self.assertEqual(m.closure.regular(self.stage/m.USB_TARGET),m.USB_AFTER)
        self.assertEqual(state['overlays'],[m.verify_console_overlay(self.stage)])
        m._console_change(USB_ORIGINAL_BYTES,(self.stage/m.USB_TARGET).read_bytes())

    def test_40_original_drift_rejected_before_claim(self):
        self.console.write_bytes(USB_ORIGINAL_BYTES+b'# drift\n')
        with patch.object(m,'BOARD',m.closure.tree_summary(m.closure.inspect_tree(self.board))):
            with self.assertRaisesRegex(ValueError,'original changed'):self.prepared()
        self.assertFalse(self.stage.exists())

    def test_41_template_drift_rejected_before_claim(self):
        (self.project/m.USB_TEMPLATE).write_text('wrong overlay\n')
        with self.assertRaisesRegex(ValueError,'template changed'):self.prepared()
        self.assertFalse(self.stage.exists())

    def test_42_overlay_duplicate_application_rejected(self):
        files={m.USB_TARGET:(self.console,m.closure.regular(self.console))}
        m.console_overlay(files)
        with self.assertRaises(ValueError):m.console_overlay(files)
        files.pop(m.USB_ORIGINAL)
        with self.assertRaisesRegex(ValueError,'already applied'):m.console_overlay(files)

    def test_43_no_arbitrary_overlay_target(self):
        files={'../outside':(self.console,m.closure.regular(self.console))}
        with self.assertRaises(ValueError):m.console_overlay(files)
        self.assertEqual(set(files),{'../outside'})

    def test_44_existing_provenance_not_overwritten(self):
        files={m.USB_TARGET:(self.console,m.closure.regular(self.console)),
            m.USB_ORIGINAL:(self.board/'board.yml',{})}
        previous=dict(files)
        with self.assertRaises(ValueError):m.console_overlay(files)
        self.assertEqual(files,previous)

    def test_45_overlay_metadata_tamper_rejected(self):
        state=self.prepared();state['overlays'][0]['private_dependency']='other'
        (self.stage/'PREPARED.json').write_text(json.dumps(state))
        with self.assertRaisesRegex(ValueError,'overlay metadata changed'):m.validate_stage(self.stage)

    def test_46_original_copy_tamper_rejected(self):
        self.prepared();(self.stage/m.USB_ORIGINAL).write_text('changed')
        with self.assertRaisesRegex(ValueError,'overlay changed'):m.verify_console_overlay(self.stage)
        with self.assertRaises(ValueError):m.validate_stage(self.stage)

if __name__ == '__main__': unittest.main()
