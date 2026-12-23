"""Pure-text feature closure tests; no CMake, SDK mutation or device access."""
import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools'))
import board_features as m

class BoardFeatureTests(unittest.TestCase):
    def setUp(self):
        self.keys = ('ESP_BOARD_DEV_DISPLAY_LCD_SUPPORT',
            'ESP_BOARD_DEV_DISPLAY_LCD_SUB_SPI_SUPPORT', 'ESP_BOARD_PERIPH_SPI_SUPPORT')
        self.defaults = ''.join('CONFIG_'+k+'=y\n' for k in self.keys)
        self.generated = {'board_manager.defaults':m.START+'\n'+self.defaults+m.END+'\n'}
        for name in m.C_SOURCES:
            header = 'dev_display_lcd.h' if '_device_' in name else 'periph_spi.h'
            self.generated[name] = '#include "'+header+'"\n'

    def inspect(self):return m.inspect_features(self.generated,self.defaults)

    def reject(self,pattern=None):
        with self.assertRaisesRegex(ValueError,pattern or '.'):
            self.inspect()

    def test_enabled_base_and_subtype(self):
        data=self.inspect()
        self.assertEqual(data['required'],sorted(self.keys))
        self.assertEqual(len(data['headers']),4)
        self.assertIn('not_kconfig',data['scope'])

    def test_input_is_unchanged(self):
        before=copy.deepcopy(self.generated);text=self.defaults
        self.inspect()
        self.assertEqual(before,self.generated);self.assertEqual(text,self.defaults)

    def test_missing_explicit_base(self):
        self.defaults=self.defaults.replace('CONFIG_'+self.keys[2]+'=y\n','')
        self.reject('configuration mismatch')

    def test_missing_explicit_subtype(self):
        self.defaults=self.defaults.replace('CONFIG_'+self.keys[1]+'=y\n','')
        self.reject(self.keys[1])

    def test_explicit_n(self):
        self.defaults=self.defaults.replace(self.keys[2]+'=y',self.keys[2]+'=n')
        self.reject('configuration mismatch')

    def test_not_set(self):
        self.defaults=self.defaults.replace('CONFIG_'+self.keys[2]+'=y','# CONFIG_'+self.keys[2]+' is not set')
        self.reject('configuration mismatch')

    def test_duplicate_same_value(self):
        self.defaults+='CONFIG_'+self.keys[2]+'=y\n';self.reject('Duplicate')

    def test_conflicting_not_set(self):
        self.defaults+='# CONFIG_'+self.keys[2]+' is not set\n';self.reject('Duplicate')

    def test_invalid_boolean(self):
        self.defaults=self.defaults.replace(self.keys[2]+'=y',self.keys[2]+'=true')
        self.reject('Invalid')

    def test_missing_source(self):
        self.generated.pop(m.C_SOURCES[0]);self.reject('five')

    def test_extra_source(self):
        self.generated['extra.c']='';self.reject('five')

    def test_nontext_source(self):
        self.generated[m.C_SOURCES[0]]=b'bytes';self.reject('text')

    def test_missing_marker(self):
        self.generated['board_manager.defaults']=self.defaults;self.reject('markers')

    def test_duplicate_marker(self):
        self.generated['board_manager.defaults']+=m.END+'\n';self.reject('markers')

    def test_reversed_markers(self):
        self.generated['board_manager.defaults']=m.END+'\n'+self.defaults+m.START;self.reject('markers')

    def test_empty_section(self):
        self.generated['board_manager.defaults']=m.START+'\n'+m.END;self.reject('Nonempty')

    def test_disabled_generated_feature(self):
        self.generated['board_manager.defaults']=self.generated['board_manager.defaults'].replace(self.keys[0]+'=y',self.keys[0]+'=n')
        self.reject('enabled generated')

    def test_duplicate_generated_declaration(self):
        self.generated['board_manager.defaults']=self.generated['board_manager.defaults'].replace(m.END,'CONFIG_'+self.keys[2]+'=y\n'+m.END)
        self.reject('Duplicate')

    def test_subtype_without_parent(self):
        self.generated['board_manager.defaults']=self.generated['board_manager.defaults'].replace('CONFIG_'+self.keys[0]+'=y\n','')
        self.reject('without parent')

    def test_declarations_headers_mismatch(self):
        self.generated[m.C_SOURCES[0]]='#include "dev_camera.h"\n';self.reject('disagree')

    def test_unknown_header_path(self):
        self.generated[m.C_SOURCES[0]]='#include "private/dev_display_lcd.h"\n';self.reject('Unknown')

    def test_conditional_source(self):
        self.generated[m.C_SOURCES[0]]='#if 1\n'+self.generated[m.C_SOURCES[0]]+'#endif\n'
        self.reject('Conditional')

    def test_macro_include(self):
        self.generated[m.C_SOURCES[0]]='#include SOME_HEADER\n';self.reject('Nonliteral')

    def test_mismatched_include_delimiters(self):
        self.generated[m.C_SOURCES[0]]='#include "dev_display_lcd.h>\n';self.reject('Nonliteral')

    def test_line_continuation_rejected(self):
        self.generated[m.C_SOURCES[0]]='#include \\\n"dev_display_lcd.h"\n';self.reject('continuation')

    def test_empty_source(self):
        self.generated[m.C_SOURCES[0]]='/* #include "dev_display_lcd.h" */\n';self.reject('No board')

    def test_comments_do_not_create_features(self):
        self.generated[m.C_SOURCES[0]]+='// #include "dev_camera.h"\n/* #if 1 */\n'
        self.inspect()

    def override(self,tail):
        key=self.keys[0]
        self.generated['board_manager.defaults']=self.generated['board_manager.defaults'].replace(
            'CONFIG_'+key+'=y', '# BMGR_CONFIG_OVERRIDE by Board sdkconfig defaults from /retained/board: CONFIG_'+key+'=y')+tail

    def test_verified_override(self):
        self.override('CONFIG_'+self.keys[0]+'=y\n')
        self.assertEqual(self.inspect()['verified_overrides'],[self.keys[0]])

    def test_missing_override_assignment(self):
        self.override('');self.reject('not uniquely enabled')

    def test_disabled_override_assignment(self):
        self.override('CONFIG_'+self.keys[0]+'=n\n');self.reject('not uniquely enabled')

    def test_duplicate_override_assignment(self):
        self.override(('CONFIG_'+self.keys[0]+'=y\n')*2);self.reject('not uniquely enabled')

    def test_unrelated_history_not_imported(self):
        self.generated['board_manager.defaults']+='CONFIG_ESP_BOARD_DEV_CAMERA_SUPPORT=y\nCONFIG_BT_ENABLED=y\n'
        self.assertNotIn('ESP_BOARD_DEV_CAMERA_SUPPORT',self.inspect()['required'])

if __name__=='__main__':unittest.main()
