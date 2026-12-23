"""675: reuse the 673 launcher, storage layout and UI. Change speech and the web form only."""
from pathlib import Path
import gzip, inspect, json, shutil, sys, types
from urllib.parse import quote

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.with_name('store_loading_673')))
import build_loading as base
from build_loading import once,old
OUT=base.OUT.with_name('loom675')
BASE=base.BASE.with_name('2026-12-22-ep04-idea-673-store-loading')

def change(file, edits):
    s=file.read_text()
    for before,after in edits: s=once(s,before,after)
    file.write_text(s)

def storage(main):
    # Accept the four official UTF-8 voice IDs without relaxing the URL, key or model decoder.
    aliases=''
    for voice in ('冰糖','茉莉','苏打','白桦'):
        val=quote(voice)
        aliases+=f'''            if(a-body-2=={len(val)} && !strncasecmp(body+2,"{val}",{len(val)})) alias="{voice}";\n'''
    change(main/'speech_store.inc',[
        ('/* Keep the 606', '#include <strings.h>\n/* Keep the 606'),
        ('static bool v641_valid(','''static bool mimo_chinese_voice(const v641_profile *p) {
    if(strcmp(p->tts,"mimo-v2.5-tts")) return false;
    static const char ids[][33]={"冰糖","茉莉","苏打","白桦"};
    for(size_t i=0;i<sizeof ids/sizeof ids[0];i++) if(!memcmp(p->voice,ids[i],sizeof p->voice)) return true;
    return false;
}
static bool v641_valid('''),
        ('m575_safe(p->voice,sizeof p->voice,"._-")','(m575_safe(p->voice,sizeof p->voice,"._-") || mimo_chinese_voice(p))'),
        ('    int result=L606_INVALID;', '    int result=L606_INVALID;\n    const char *alias=NULL;'),
        ('        if((seen&bit) || !loom_form_text(dst,cap,body+2,a)) goto out;', '''        if(seen&bit) goto out;
        if(dst==p.voice) {
'''+aliases+'''        }
        if(dst==p.voice && alias) strcpy(dst,alias);
        else if(!loom_form_text(dst,cap,body+2,a)) goto out;'''),
        ('    if(seen==63 &&', '''    if(!strcmp(p.tts,"mimo-v2.5-tts")) {
        if(!*p.voice) strcpy(p.voice,"mimo_default");
    } else if(alias) goto out;
    if(seen==63 &&'''),
        ('    m575_wipe(&current,sizeof current);', '''    if(result==L606_SAVED && (v641_load(&current)!=M575_OK || memcmp(&current,p,sizeof current)))
        result=L606_READ_FAILED;
    m575_wipe(&current,sizeof current);'''),
        ('    m575_wipe(&p,sizeof p);', '''    if(result==L606_SAVED || result==L606_UNCHANGED) result=*p.tts?675:676;
    else if(result==L606_INVALID) result=-675;
    m575_wipe(&p,sizeof p);''')])

def audio(main):
    shutil.copyfile(HERE/'mimo.inc',main/'mimo.inc')
    wire=main/'wire.inc'
    s=wire.read_text()
    a=s.index('static const char *v641_parse('); b=s.index('    cJSON *obj=',a)
    check=s[s.index('    /* cJSON strings',a):b].replace('return "Invalid ASR response.";', 'return false;')
    wire.write_text(s[:a]+'''static bool v675_json_ok(const char *body,size_t len) {
'''+check+'''    return !quoted && !depth;
}
static const char *v641_parse(char *body,size_t len,char *out,size_t cap,bool mimo) {
    if(!v675_json_ok(body,len)) return "Invalid ASR response.";
'''+s[b:])
    change(wire,[('    cJSON *field=cJSON_GetObjectItemCaseSensitive(obj,"text");','''    cJSON *source=obj;
    if(mimo) {
        cJSON *choices=cJSON_GetObjectItemCaseSensitive(obj,"choices");
        source=cJSON_GetObjectItemCaseSensitive(cJSON_GetArrayItem(choices,0),"message");
    }
    const char *key=mimo?"content":"text";
    cJSON *field=cJSON_GetObjectItemCaseSensitive(source,key);'''),('strcmp(q->string,"text")','strcmp(q->string,key)')])
    change(main/'speech.inc',[
        ('    bool audio;', '    bool audio, events;'),
        ('        ((v641_request *)e->user_data)->audio=', '''        ((v641_request *)e->user_data)->events=n==17 && !strncasecmp(v,"text/event-stream",n);
        ((v641_request *)e->user_data)->audio='''),
        ('bool tts,int bytes)', 'bool tts,bool mimo,int bytes)'),
        ('"%s%saudio/%s"','"%s%s%s"'),('tts?"speech":"transcriptions"','mimo?"chat/completions":tts?"audio/speech":"audio/transcriptions"'),
        ('snprintf(auth,sizeof auth,"Bearer %s",p->key);','snprintf(auth,sizeof auth,"%s%s",mimo?"":"Bearer ",p->key);'),
        ('r->client,"Authorization",auth','r->client,mimo?"api-key":"Authorization",auth'),
        ('"Content-Type",tts?', '"Content-Type",(tts || mimo)?'),
        ('static const char *v641_transcribe(', '#include "mimo.inc"\nstatic const char *v641_transcribe('),
        ('    int n=v641_form(', '    bool mimo=mimo_asr(p);\n    int n=v641_form('),
        ('    if(!n || !v641_open(&r,p,false,n+', '''    if(mimo) {
        if(!n || !mimo_recording(&r,p,wav,V641_WAV+pcm)) goto end;
    } else if(!n || !v641_open(&r,p,false,false,n+'''),
        ('sizeof v641_end-1) || !v641_live(&r) ||','sizeof v641_end-1)) goto end;\n    if(!v641_live(&r) ||'),
        ('v641_parse(body,used,j->prompt,sizeof j->prompt)', 'v641_parse(body,used,j->prompt,sizeof j->prompt,mimo)'),
        ('Open Tools > AI Model > ASR to set up speech recognition.', 'Speech not saved. Use Voice / ASR at /loom/config.')])
    change(main/'playback.inc',[
        ('char *body=v641_synthesis(p,j->reply);','bool mimo=mimo_tts(p->tts);\n    char *body=mimo?mimo_synthesis(p,j->reply):v641_synthesis(p,j->reply);'),
        ('v641_open(&r,&p->asr,true,strlen(body))','v641_open(&r,&p->asr,true,mimo,strlen(body))'),
        ('|| !r.audio ||','|| !(mimo?r.events:r.audio) ||'),
        ('        while(v641_live(&r)) {','        if(mimo) ok=mimo_stream(&r,speaker,buf);\n        else while(v641_live(&r)) {')])

def extend(main,out):
    base.public.extend(main,out)
    page=out/'config.html'
    assert page.read_bytes()==(BASE/'config.html').read_bytes()
    change(page,[('Use an OpenAI-compatible base URL without /audio/transcriptions.',
        'Use the API base URL only. MiMo 2.5 models use /chat/completions automatically.'),
        ('<label>Speech API base URL', (HERE/'preset.html').read_text()+'<label>Speech API base URL'),
        ('<button type="submit">Save speech settings', '''<p>MiMo voices: 冰糖, 茉莉, 苏打, 白桦, Mia, Chloe, Milo, Dean. An empty MiMo voice selects mimo_default.</p>
<button type="submit">Save speech settings''')])
    packed=gzip.compress(page.read_bytes(),mtime=0)
    (main/'public_config_page_571.h').write_text('#define LOOM_CFG_PUBLIC_GZIP 1\nstatic const unsigned char loom_public_config_page[]={'+','.join(map(str,packed))+'};\n')
    change(main/'sta_static.c', [('    case L606_SAVED:', '''    case 675:
        status = "200 OK"; msg = "Speech settings verified. ASR and playback enabled."; break;
    case 676:
        status = "200 OK"; msg = "Speech settings verified. ASR only (text replies)."; break;
    case -675:
        status = "422 Unprocessable Content"; msg = "Speech not saved. Check HTTPS base URL, key, ASR model and TTS voice."; break;
    case L606_SAVED:''')])

def prepare(main):
    types.FunctionType(old.prepare.__code__,dict(vars(old),OUT=OUT,extract=base.extract,extend=extend))(main)
    storage(main)
    audio(main)
    change(main/'ui_575.inc', [('OpenAI-compatible speech API','Speech API / MiMo 2.5')])

def build():
    scope=dict(vars(old),OUT=OUT,extract=base.extract,prepare=prepare)
    exec(inspect.getsource(old.build).replace('669','675'),scope)
    scope['build']()
    meta=OUT/'BUILD.json'
    doc=json.loads(meta.read_bytes()); prior=json.loads((BASE/'BUILD.json').read_bytes())
    assert (OUT/'loom_system.bin').read_bytes()==(BASE/'loom_system.bin').read_bytes()
    app=(OUT/'loom_app.bin').read_bytes()
    assert len(app)<=0x2f0000 and all(x in app for x in [b'mimo-v2.5-asr',b'mimo-v2.5-tts',b'api-key',b'input_audio',b'text/event-stream',b'Speech settings verified.',b'audio/transcriptions',b'audio/speech'])
    for k in ('resident_http','store_loading'): doc[k]=prior[k]
    doc.update(voice='MiMo 2.5 WAV ASR and SSE TTS, or compatible audio endpoints',base=673,requires_system_write=False)
    meta.write_text(json.dumps(doc,indent=2)+'\n')
    print('PASS 675 MiMo ASR + TTS; 673 SYSTEM identical; main bytes left in partition:',0x2f0000-len(app))

if __name__=='__main__':
    if not __debug__: raise RuntimeError('checks required')
    build()
