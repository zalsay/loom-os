"""Test the integrated NAND, display provider and both audio protocols on host."""
import inspect, tempfile
from pathlib import Path
from build_settings import levels, change, once, prior
import test_mimo as voice
suite=voice.suite

def integrate(main,test_key):
    voice.integrate(main,test_key)
    levels(main)

def harness(d):
    voice.harness(d)
    change(d/'test.c',[
        ('#include "profiles.inc"','''typedef void *esp_lcd_panel_handle_t;
static int applied, rejected, codec_level;
static esp_err_t (*provider)(esp_lcd_panel_handle_t,uint8_t,void *);
static void display_service_set_brightness_provider(esp_err_t (*fn)(esp_lcd_panel_handle_t,uint8_t,void *),void *ctx) {provider=fn;}
esp_err_t lcd_panel_set_brightness_entry_t(esp_lcd_panel_handle_t panel,uint8_t percent) {
    if(rejected) return -1;
    applied=percent;
    return ESP_OK;
}
static esp_err_t display_service_set_brightness(uint8_t percent) {return provider(NULL,percent,NULL);}
#include "profiles.inc"'''),
        ('static int esp_codec_dev_set_out_vol(int c,int vol){','static int esp_codec_dev_set_out_vol(int c,int vol){codec_level=vol;'),
        ('    check_voice();','''    restore676();
    assert(brightness676==100 && volume676==40);
    assert(!change676(0,4) && !change676(1,-1) && !change676(1,101));
    assert(change676(0,5) && applied==5 && change676(1,65));
    rejected=1;
    assert(!change676(0,10) && brightness676==5);
    rejected=0;
    assert(!mkdir(LEVEL_FILE ".new",0700));
    assert(!change676(0,30) && applied==5 && !change676(1,25) && volume676==65);
    assert(!rmdir(LEVEL_FILE ".new"));
    brightness676=100;volume676=40;applied=100;
    restore676();
    assert(brightness676==5 && applied==5 && volume676==65);
    puts("PASS levels: defaults, limits, panel failure, storage failure rollback, reload");
    check_voice();
    assert(codec_level==65 && change676(1,25));'''),
        ('    stop_at=15;', '''    assert(codec_level==25 && change676(1,0));
    played=0;
    j=voice(SIMPLE,true);
    assert(!j->note && !played && tts675==1 && !strcmp(j->reply,"first answer"));
    a627_detach(&j);
    assert(change676(1,100));
    puts("PASS levels: compatible PCM at 65%, MiMo at 25%, mute skips TTS and retains reply");
    stop_at=15;''')])

if __name__=='__main__':
    suite.harness=harness; suite.integrate=integrate
    tls=prior.HERE.parents[2]/'.build-cache/builds/2026-10-27-native-control-01/esp-idf/components/mbedtls/mbedtls/tf-psa-crypto'
    script=once(inspect.getsource(suite.test),"d/'test.c',*", "*[f'-I{tls/x}' for x in ('include','core','utilities','drivers/builtin/include')],tls/'utilities/base64.c',d/'test.c',*")
    scope=dict(vars(suite),tls=tls)
    exec(script,scope)
    with tempfile.TemporaryDirectory() as tmp:scope['test'](Path(tmp))
