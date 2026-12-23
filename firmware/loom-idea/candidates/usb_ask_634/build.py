"""634 USB Ask diagnostic: separate debug public key; preserve 633 and NAND payload."""
from pathlib import Path
import hashlib, inspect, json, runpy, shutil, sys

HERE=Path(__file__).resolve().parent
base=runpy.run_path(str(HERE.with_name('agent_feedback_633')/'build.py'))
prior=base['prior']
edit=prior.edit
from auth634 import debug_key

def integrate(main, *, test_key=None, debug=None):
    base['integrate'](main,test_key=test_key)
    if debug is None:
        if test_key is not None: raise ValueError('host tests must supply a separate test key')
        debug=debug_key()
    pub=prior.bundle.public(debug)
    if test_key is not None and prior.bundle.public(test_key)==pub:
        raise ValueError('separate debug key required')
    loader=main/'loader.inc'
    edit(loader,'#include "verify_host.inc"',(prior.HERE/'verify_host.inc').read_text())
    text=loader.read_text()
    assert text.count('static bool n631_verify(')==2 and text.count('n631_public_key')==4
    text=text.replace('static bool n631_verify(', 'static bool verify634_with_key(const uint8_t *pub,')
    text=text.replace('sizeof n631_public_key','65').replace('n631_public_key','pub')
    loader.write_text(text)
    edit(loader,'enum { N631_HEADER=', '''static const uint8_t q634_public_key[65]={'''+','.join(map(str,pub))+'''};
static bool n631_verify(const uint8_t *p,size_t n,const uint8_t *sig) {
    return verify634_with_key(n631_public_key,p,n,sig);
}
static bool q634_verify(const uint8_t *p,size_t n,const uint8_t *sig) {
    return verify634_with_key(q634_public_key,p,n,sig);
}

enum { N631_HEADER=''')
    path=main/'agent.inc'
    edit(path,'    atomic_uint refs;', '    atomic_uint refs,progress;')
    edit(path,'        atomic_init(&j->refs,2);','        atomic_init(&j->refs,2);\n        atomic_init(&j->progress,0);')
    edit(path,'    f633_begin();','    q634_progress=&j->progress;\n    f633_begin();')
    edit(path,'    f633_step(final);','    f633_step(final);\n    q634_progress=NULL;')
    progress=main/'feedback.inc'
    edit(progress,'static atomic_uint f633_status;', '''static atomic_uint f633_status;
static _Thread_local atomic_uint *q634_progress;
static void q634_publish(unsigned v) {
    atomic_store(&f633_status,v);
    if(q634_progress) atomic_store(q634_progress,v);
}''')
    for value in ('(serial<<16)|F633_PROFILE','(old&0xffffff00u)|phase','(old&0xffff00ffu)|((code/100u&255u)<<8)'):
        edit(progress,'atomic_store(&f633_status,'+value+');','q634_publish('+value+');')
    shutil.copyfile(HERE/'ask.inc',main/'ask.inc')
    with path.open('a') as out: out.write('\n#include "ask.inc"\n')
    ctl=main/'loom_launcher_control.inc'
    edit(ctl,'static esp_err_t loom506_rpc(','''extern esp_err_t loom634_rpc(uint64_t,uint32_t,const uint8_t *,size_t,uint8_t *,size_t,size_t *);
bool loom634_connected(uint64_t boot,uint32_t session) {
    esp_iris_status_t i;
    return l565_link(&i) && i.boot_id==boot && i.session_id==session;
}
static esp_err_t loom506_rpc(''')
    edit(ctl,'    if (request->payload && request->payload_size>=2', '''    if(request->payload && request->payload_size>=4 && !memcmp(request->payload,"LQ1",3)) {
        esp_iris_status_t i;
        if(!l565_link(&i)) return ESP_ERR_INVALID_STATE;
        return loom634_rpc(i.boot_id,i.session_id,request->payload,request->payload_size,out,capacity,size);
    }
    if (request->payload && request->payload_size>=2''')
    edit(main/'main.c','        if (complete) loom_platform_poll_launcher();','''        if (complete) loom_platform_poll_launcher();
        extern void loom634_reap(void);
        static uint64_t next_check;
        if(now_ms()>=next_check) {
            next_check=now_ms()+500;
            loom634_reap();
        }''')

def build_candidate():
    public=prior.bundle.public(debug_key(init=True))
    assert public!=prior.bundle.public(prior.bundle.key())
    recipe=inspect.getsource(prior.build)
    for name in ('loom631','631.elf','631.map'):
        assert recipe.count(name)==1
        recipe=recipe.replace(name,name.replace('631','634'))
    scope=dict(vars(prior),integrate=integrate,patch_core=base['patch_core'])
    exec(compile(recipe,'634-link','exec'),scope)
    scope['build']()
    folder=prior.CACHE/'loom634'
    meta=folder/'BUILD.json'
    result=json.loads(meta.read_bytes())
    assert public in (folder/'loom_app.bin').read_bytes()
    symbols=(folder/'634.map').read_text()
    for name in ['loom634_rpc','loom634_reap','loom634_connected','loom633_agent_status']:
        assert '  '+name+'\n' in symbols
    result.update(debug_key_sha256=hashlib.sha256(public).hexdigest(),usb_ask='LQ1')
    meta.write_text(json.dumps(result,indent=2)+'\n')

if __name__=='__main__':
    if not __debug__: raise RuntimeError('checks required')
    build_candidate()
