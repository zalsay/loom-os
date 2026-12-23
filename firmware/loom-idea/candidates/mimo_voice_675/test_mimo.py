"""Real C Voice worker / Claw and mbedTLS Base64. Simulate the codec and HTTPS peers."""
import inspect, tempfile,sys
from pathlib import Path
from build_mimo import HERE, storage, audio, change, once
import test641 as prior
suite=prior.suite

def integrate(main,test_key):
    prior.integrate(main,test_key)
    storage(main)
    audio(main)

def harness(d):
    prior.harness(d)
    path=d/'test.c'
    src=path.read_text()
    a=src.index('static void check_voice(void)'); b=src.index('int main(void)',a)
    legacy=src[a:b].replace('L606_SAVED);','676);').replace('L606_UNCHANGED);','676);').replace('v=sample")==676','v=sample")==675').replace('L606_INVALID);','-675);').replace('strstr(j->error,"ASR")','strstr(j->error,"Speech not saved")')
    path.write_text(src[:a]+legacy+(HERE/'checks.inc').read_text()+src[b:])
    change(path,[('    check_voice();','    check_voice();\n    check_mimo();'),
      ('static char payload[258000];','''#include <mbedtls/base64.h>
static char payload[350000];
static const char *stream675;
static bool mimo675;
static const char *voice675;
static int asr675,tts675;'''),
      ('    assert(playback || !strcmp(cfg->url,', '''    mimo675=!strcmp(cfg->url,"https://api.xiaomimimo.com/v1/chat/completions");
    assert(mimo675 || playback || !strcmp(cfg->url,'''),
      ('    if(!strcmp(key,"Authorization"))', '''    if(mimo675) {
        if(!strcmp(key,"api-key")) assert(!strcmp(value,"mock-speech"));
        else assert(!strcmp(key,"Content-Type") && !strcmp(value,"application/json"));
        return 0;
    }
    if(!strcmp(key,"Authorization"))'''),
      ('    assert(used==expected);','    assert(used==expected);\n'+(HERE/'peer.inc').read_text()),
      ('playback?"abcdefgh":response','playback?(mimo675?stream675:"abcdefgh"):response')])

if __name__=='__main__':
    suite.harness=harness; suite.integrate=integrate
    tls=HERE.parents[2]/'.build-cache/builds/2026-10-27-native-control-01/esp-idf/components/mbedtls/mbedtls/tf-psa-crypto'
    script=once(inspect.getsource(suite.test),"d/'test.c',*", "*[f'-I{tls/x}' for x in ('include','core','utilities','drivers/builtin/include')],tls/'utilities/base64.c',d/'test.c',*")
    scope=dict(vars(suite),tls=tls)
    exec(script,scope)
    with tempfile.TemporaryDirectory() as tmp:scope['test'](Path(tmp))
