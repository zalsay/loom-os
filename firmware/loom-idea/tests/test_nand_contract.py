"""Pure fixtures: no IDF, generator, subprocess, network or device execution."""
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import nand_contract as m

SIGNATURE = 'esp_err_t spi_nand_flash_init_with_layers(spi_nand_flash_config_t *config, esp_blockdev_handle_t *wl_bdl)'
BOARD = 'ret = spi_nand_flash_init_with_layers((spi_nand_flash_config_t *)&nand_config, &wl_bdl);\n.format_if_mount_failed = false,\n'
HEADER = '#ifdef '+m.SYMBOL+'\n'+SIGNATURE+';\n#endif\n'
IMPL = '#ifdef '+m.SYMBOL+'\n'+SIGNATURE+' { return ESP_OK; }\n#endif\n'
KCONFIG = 'menu "NAND"\n    config NAND_FLASH_ENABLE_BDL\n        bool "BDL"\n        depends on IDF_INIT_VERSION >= "6.0"\n        default n\nendmenu\n'
ENABLED = m.SYMBOL+'=y\n'


class NandContractTests(unittest.TestCase):
    def contract(self,**changes):
        values=dict(board=BOARD,header=HEADER,implementation=IMPL,kconfig=KCONFIG)
        values.update(changes)
        return m.source_contract(**values)

    def test_valid_pinned_shape(self):
        self.assertEqual(self.contract()['guarded_by'],m.SYMBOL)
        self.assertFalse(self.contract()['format_if_mount_failed'])

    def test_enabled_exactly_once(self):
        self.assertEqual(m.explicit_y(ENABLED)['assignments'],1)

    def test_disabled_missing_invalid_rejected(self):
        for value in ('',m.SYMBOL+'=n','# '+m.SYMBOL+' is not set',m.SYMBOL+'=1',m.SYMBOL+'="y"',m.SYMBOL+' = y'):
            with self.subTest(value=value),self.assertRaises(ValueError):m.explicit_y(value)

    def test_duplicates_and_conflicts_rejected(self):
        for extra in (ENABLED,m.SYMBOL+'=n','# '+m.SYMBOL+' is not set'):
            with self.subTest(extra=extra),self.assertRaises(ValueError):m.explicit_y(ENABLED+extra)

    def test_unrelated_config_ignored(self):
        self.assertEqual(m.explicit_y('CONFIG_OTHER=n\n'+ENABLED+'# explanation\n')['value'],'y')

    def test_header_guard_required(self):
        with self.assertRaises(ValueError):self.contract(header=HEADER.replace(m.SYMBOL,'CONFIG_OTHER'))

    def test_implementation_guard_required(self):
        with self.assertRaises(ValueError):self.contract(implementation=IMPL.replace('#ifdef '+m.SYMBOL,'#if 1'))

    def test_changed_signature_rejected(self):
        with self.assertRaises(ValueError):self.contract(header=HEADER.replace('*wl_bdl','**wl_bdl'))

    def test_duplicate_declaration_rejected(self):
        with self.assertRaises(ValueError):self.contract(header=HEADER+HEADER)

    def test_legacy_call_not_accepted(self):
        with self.assertRaises(ValueError):self.contract(board=BOARD.replace(m.API,'spi_nand_flash_init_device'))

    def test_commented_call_not_accepted(self):
        with self.assertRaises(ValueError):self.contract(board='/*'+BOARD+'*/')

    def test_duplicate_board_call_rejected(self):
        with self.assertRaises(ValueError):self.contract(board=BOARD+BOARD)

    def test_formatting_on_mount_failure_rejected(self):
        with self.assertRaises(ValueError):self.contract(board=BOARD.replace('= false','= true'))

    def test_kconfig_default_drift_rejected(self):
        with self.assertRaises(ValueError):self.contract(kconfig=KCONFIG.replace('default n','default y'))

    def test_kconfig_dependency_drift_rejected(self):
        with self.assertRaises(ValueError):self.contract(kconfig=KCONFIG.replace('>= "6.0"','>= "5.0"'))

    def test_duplicate_kconfig_rejected(self):
        with self.assertRaises(ValueError):self.contract(kconfig=KCONFIG+KCONFIG)

    def fixture(self,root):
        board=root/'setup.c';board.write_text(BOARD)
        component=root/'nand';(component/'include').mkdir(parents=True);(component/'src').mkdir()
        (component/'include/spi_nand_flash.h').write_text(HEADER)
        (component/'src/nand.c').write_text(IMPL);(component/'Kconfig').write_text(KCONFIG)
        defaults=root/'defaults';defaults.write_text(ENABLED)
        return board,component,defaults

    def test_inspect_fingerprints_and_readonly(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp).resolve();args=self.fixture(root)
            before={str(p.relative_to(root)):p.read_bytes() for p in root.rglob('*') if p.is_file()}
            self.assertEqual(len(m.inspect(*args)['files']),5)
            self.assertEqual(before,{str(p.relative_to(root)):p.read_bytes() for p in root.rglob('*') if p.is_file()})

    def test_missing_input_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp).resolve();args=self.fixture(root)
            self.assertEqual(len(m.inspect(*args)['files']),5)
            missing=args[1]/'Kconfig';missing.unlink()
            self.assertFalse(missing.exists())
            with self.assertRaises(FileNotFoundError) as caught:m.inspect(*args)
            self.assertIs(type(caught.exception),FileNotFoundError)
            self.assertEqual(caught.exception.filename,str(missing))

    def test_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp).resolve();args=self.fixture(root)
            self.assertEqual(len(m.inspect(*args)['files']),5)
            alias=root/'alias';alias.symlink_to(args[2])
            self.assertTrue(alias.is_symlink())
            self.assertNotEqual(alias,alias.resolve())
            with self.assertRaises(ValueError) as caught:m.inspect(args[0],args[1],alias)
            self.assertEqual(str(caught.exception),'Regular canonical file required: '+str(alias))

    def test_symlink_parent_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp).resolve();real=root/'real';real.mkdir()
            args=self.fixture(real)
            self.assertEqual(len(m.inspect(*args)['files']),5)
            alias=root/'alias';alias.symlink_to(real,target_is_directory=True)
            linked_board=alias/'setup.c'
            self.assertTrue(alias.is_symlink())
            self.assertTrue(linked_board.is_file())
            self.assertFalse(linked_board.is_symlink())
            self.assertNotEqual(linked_board,linked_board.resolve())
            with self.assertRaises(ValueError) as caught:m.inspect(linked_board,args[1],args[2])
            self.assertEqual(str(caught.exception),'Regular canonical file required: '+str(linked_board))

    def test_resolved_config_enabled(self):
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp).resolve()/'sdkconfig';p.write_text(ENABLED)
            self.assertEqual(m.resolved(p)['config']['value'],'y')
            self.assertFalse(m.resolved(p)['runtime_ready'])

    def test_resolved_config_not_set_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp).resolve()/'sdkconfig';p.write_text('# '+m.SYMBOL+' is not set\n')
            self.assertEqual(p,p.resolve())
            self.assertTrue(p.is_file())
            self.assertFalse(p.is_symlink())
            with self.assertRaises(ValueError) as caught:m.resolved(p)
            self.assertEqual(str(caught.exception),'NAND BDL must be uniquely and explicitly enabled')


if __name__=='__main__':unittest.main()
