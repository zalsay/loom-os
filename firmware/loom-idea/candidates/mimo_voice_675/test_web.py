"""Run the generated preset, then POST it to the native handler using fake STA and keys."""
import inspect,json,re,subprocess,tempfile
from pathlib import Path
from urllib.parse import urlencode
from build_mimo import HERE,OUT,base,extend,storage,once

def preset():
    page=(OUT/'config.html').read_text().split('<section id="speech">')[1].split('</section>')[0]
    script,=re.findall('<script>(.*?)</script>',page,re.S)
    node='''const fields=Object.fromEntries([..."cumrtvk"].map(k=>[k,{value:""}]));
fields.k.value="previous-secret";
const button={};const document={querySelector:()=>({elements:fields,addEventListener(){}}),getElementById:()=>button};
''' + script + '''\nbutton.onclick();console.log(JSON.stringify(Object.fromEntries(Object.entries(fields).map(([k,o])=>[k,o.value]))));'''
    fields=json.loads(subprocess.check_output(['node','-e',node]))
    assert fields==dict(c='',u='https://api.xiaomimimo.com/v1',m='mimo-v2.5-asr',r='1',k='',t='mimo-v2.5-tts',v='冰糖')
    fields.update(k='fake-key',s='1')
    return urlencode([(x,fields[x]) for x in 'sumrktv'])

def test(d):
    prev=HERE.with_name('app_store_669')/'test_store.py'
    scope={'__file__':str(prev)}
    exec(prev.read_text().split('root=HERE.parents')[0],scope)
    scope.update(OUT=OUT,extend=extend)
    old=scope['old']
    def route(tmp):
        scope['route'](tmp)
        storage(tmp)
    def harness(c):
        c=scope['harness'](c)
        # Exercise the seven registered handlers, without starting a real store origin.
        c=once(c,'    check_uploads();','')
        c=once(c,'    assert(!atomic_flag_test_and_set(&m606_busy));', '''    POST("'''+preset()+'''",200);
    assert(strstr(sent,"Speech settings verified. ASR and playback enabled."));
    assert(v641_load(&speech)==M575_OK && !strcmp(speech.voice,"冰糖") && !strcmp(speech.asr.model,"mimo-v2.5-asr"));
    POST("s=1&u=https://api.xiaomimimo.com/v1&m=mimo-v2.5-asr&r=0&k=&t=&v=",200);
    assert(strstr(sent,"ASR only") && v641_load(&speech)==M575_OK && !*speech.tts);
    assert(!strcmp(speech.asr.key,"fake-key"));
    puts("PASS 675 preset, device code, fragmented form, speech confirmation and ASR-only mode");
    assert(!atomic_flag_test_and_set(&m606_busy));''')
        return c
    src=once(inspect.getsource(old.test),"cj/'cJSON.c',js,'-o'","cj/'cJSON.c',js,'-lcurl','-o'")
    env=dict(vars(old),OUT=OUT,route=route,harness=harness,extract=base.extract)
    exec(src,env);env['test'](d)

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as tmp:test(Path(tmp))
