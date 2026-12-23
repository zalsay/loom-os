"""641: add native speech to the pinned 639 image, without modifying its inputs."""
import gzip, inspect, json, shutil, sys, types, zlib
from pathlib import Path
from hashlib import sha256

HERE=Path(__file__).resolve().parent
FORM=HERE.with_name("http_plain_save_606")
sys.path.insert(0,str(HERE.with_name("home_639")))
import home
from home import once, assets
OUT=assets.OUT.with_name("loom641")
BASE=home.ARCHIVE/"2026-12-20-ep04-idea-639-home-title"
CHANGED=["ui/launcher.lua"]

def extract():
    modules=home.extract()
    packed=(BASE/"loom_system.bin").read_bytes()
    assert sha256(packed).hexdigest()=="aaf9cb53884799898a0bf272e597651818c8d746165c4e3ed4d9e1e8dc7f1eb8"
    assert zlib.decompress(packed,-15)==b"".join(modules.values())
    lua=modules[CHANGED[0]].decode()
    lua=assets.span(lua,"    local observing = false","    -- Physical page",'''    local function start_voice()
        if owner and owner.disarm_install then owner.disarm_install() end
        if not (owner and owner.open_local_setup and owner.open_local_setup(2)) then
            view.dialog {title="Voice unavailable", detail="Try again in a moment."}
        end
    end

''')
    lua=assets.span(lua,"    local step = view.step\n    function view.step(ms)","    function view.close()","")
    lua=once(lua,"        if observing then voice.cancel() end\n        observing = false\n","")
    assert 'observing' not in lua
    modules[CHANGED[0]]=lua.encode()
    return modules

def storage(main):
    # Specialize only the record codec, sharing the existing mutex and CRC routine.
    src=(FORM/'model_store_606.inc').read_text()
    src=src[src.index('#ifdef LOOM606_HOST'):src.index('static bool m575_save')]
    for a,b in [('M606_FILE','V641_FILE'),('model-profile-dev-606','speech-profile-dev-641'),
                ('M606_MAGIC','0x56363431u'),('M606_RECORD_SIZE','(8+sizeof(v641_profile))'),
                ('m575_profile_t','v641_profile'),('m575_profile_valid','v641_valid'),
                ('m575_load','v641_load'),('m606_write','v641_write')]:
        assert a in src
        src=src.replace(a,b)
    (main/'speech_io.inc').write_text(src)
    (main/'profiles.inc').write_text(f'''#include "{FORM}/model_store_606.inc"
#define loom_form_submit chat606_submit
#include "{FORM}/model_submit_606.inc"
#undef loom_form_submit
#include "speech_store.inc"
''')
    shutil.copyfile(HERE/'speech_store.inc',main/'speech_store.inc')

def route(main):
    page=once((FORM/'model_config_form.html').read_text(),'</main>',
              (HERE/'speech.html').read_text()+'</main>')
    page=once(page,'<h1>AI Model</h1>','<h1>AI Model</h1>\n<p><a style="color:var(--accent)" href="#speech">Set up Voice / ASR</a></p>')
    page=once(page,'<section>','<section id="speech">')
    raw=page.encode()
    (OUT/'config.html').write_bytes(raw)
    compressed=gzip.compress(raw,mtime=0)
    (main/'public_config_page_571.h').write_text('#define LOOM_CFG_PUBLIC_GZIP 1\nstatic const unsigned char loom_public_config_page[]={' +
            ','.join(map(str,compressed))+'};\n')
    shutil.copyfile(FORM/'sta_static_606.c',main/'sta_static.c')

def patch(path,changes):
    s=path.read_text()
    for a,b in changes: s=once(s,a,b)
    path.write_text(s)

def agent(main):
    for name in ('wire.inc','speech.inc','playback.inc'):
        shutil.copyfile(HERE/name,main/name)
    patch(main/'agent.inc',[
        ('    atomic_bool done, cancel;', '''    atomic_bool done, cancel, stop;
    atomic_uint phase;
    bool voice;'''),
        ('#include "runtime.inc"','''#include "runtime.inc"
#include "speech.inc"
#include "playback.inc"'''),
        ('    m575_profile_t p={0};','    m575_profile_t p={0};\n    v641_profile speech={0};'),
        ('    if(j->local) j->history=a627_load(&p);','''    if(j->voice) {
        j->error=v641_listen(j,&speech);
        if(j->error || atomic_load(&j->cancel)) goto finish;
        atomic_store(&j->phase,V641_THINK);
    }
    if(j->local) j->history=a627_load(&p);'''),
        ('finish:\n    m575_wipe(&p,sizeof p);','''    if(j->voice && !j->error && *speech.tts && !atomic_load(&j->cancel) &&
       !v641_play(j,&speech) && !j->note) j->note="Playback failed. Check TTS settings.";
finish:
    m575_wipe(&speech,sizeof speech);
    m575_wipe(&p,sizeof p);'''),
        ('a627_submit(const char *text,bool local,bool clear)', 'v641_submit_job(const char *text,bool local,bool clear,bool voice)'),
        ('(!clear && (!*text || strlen(text)>512))','(voice && (!local || clear)) || (!clear && !voice && (!*text || strlen(text)>512))'),
        ('        j->local=local;','''        atomic_init(&j->stop,false);
        atomic_init(&j->phase,V641_INIT);
        j->voice=voice;
        j->local=local;'''),
        ('        if(!clear) strcpy(j->prompt,text);','        if(!clear && !voice) strcpy(j->prompt,text);'),
        ('#include "ask.inc"','''static a627_job *a627_submit(const char *text,bool local,bool clear) {
    return v641_submit_job(text,local,clear,false);
}
#include "ask.inc"''')])

def ui(main):
    shutil.copyfile(OUT/'voice_han.c',main/'voice_han.c')
    shutil.copyfile(HERE/'voice_screen.inc',main/'voice_screen.inc')
    patch(main/'screen.inc',[
        ('enum { A627_OPEN=40', '''#include "voice_han.c"
/* LVGL retains the font pointer for the lifetime of the label. */
static const lv_font_t *v641_font(void) {
    static lv_font_t transcript;
    if(!transcript.fallback) {
        transcript=lv_font_montserrat_24;
        transcript.fallback=&voice_han;
    }
    return &transcript;
}
enum { A627_OPEN=40'''),
        ('&lv_font_montserrat_24,L603_INK,body','v641_font(),L603_INK,body')])
    patch(main/'ui_575.inc',[
        (f'#include "{FORM}/ui_606.inc"','#include "profiles.inc"'),
        ('    uint8_t operation;', '''    uint8_t operation;
    v641_profile speech;
    int speech_state;
    bool asr;'''),
        ('static m584_storage_job *m584_job;', '''static m584_storage_job *m584_job;
enum { V641_INIT,V641_RECORD,V641_ASR,V641_THINK,V641_TTS,V641_END };'''),
        ('    m575_profile_t form;', '''    m575_profile_t form;
    v641_profile speech;
    int other_state;
    unsigned voice_shown;
    bool asr;'''),
        ('case 1: job->result=m575_save(&job->profile); break;', '''case 1:
            if(job->asr) {
                int rc=v641_submit(&job->speech,true);
                job->result=rc==L606_SAVED || rc==L606_UNCHANGED;
            } else job->result=m575_save(&job->profile);
            break;'''),
        ('default: job->result=m575_load(&job->profile); break;', '''default:
            job->result=m575_load(&job->profile);
            job->speech_state=v641_load(&job->speech);
            break;'''),
        ('if(u->loaded==M575_OK) u->form=job->profile;', '''if(u->loaded==M575_OK) u->form=job->profile;
                u->other_state=job->speech_state;
                u->speech=job->speech;
                if(u->other_state!=M575_OK) u->speech.asr.provider=M575_COMPATIBLE;'''),
        ('    if(op==1) job->profile=u->form;', '''    if(op==1) {
        job->asr=u->asr;
        if(u->asr) {
            job->speech.asr=u->form;
            memcpy(job->speech.tts,u->speech.tts,sizeof job->speech.tts);
            memcpy(job->speech.voice,u->speech.voice,sizeof job->speech.voice);
        } else job->profile=u->form;
    }'''),
        ('#include "screen.inc"','#include "screen.inc"\n#include "voice_screen.inc"'),
        ('?"Wi-Fi setup":"AI Model"', '?"Wi-Fi setup":u->asr?"Voice ASR":"AI Model"'),
        ('''    if(!wifi && !u->storage && u->loaded!=M584_LOADING)
        m603_action(u->box,308,10,140,L603_TARGET,"Agent",A627_OPEN,true);''',
         '''    if(!wifi && !u->storage && u->loaded!=M584_LOADING && u->loaded!=M575_UNAVAILABLE && !u->asr) {
        m603_action(u->box,255,10,87,L603_TARGET,"ASR",V641_SWITCH,false);
        m603_action(u->box,350,10,98,L603_TARGET,"Agent",A627_OPEN,true);
    }'''),
        ('L603_FOOTER,"Back",M575_EXIT,false);','L603_FOOTER,"Back",u->asr?V641_SWITCH:M575_EXIT,false);'),
        ('            m603_action(o,16,10,384,L603_TARGET,m575_providers[u->form.provider],M575_PROV,false);',
         '''            if(u->asr) m603_meta(o,18,384,"OpenAI-compatible speech API");
            else m603_action(o,16,10,384,L603_TARGET,m575_providers[u->form.provider],M575_PROV,false);'''),
        ('            if(m575_reasoning(u->form.provider,u->form.model))','''            if(u->asr) m603_meta(o,228,384,*u->speech.tts?"Playback enabled":"Text replies only");
            else if(m575_reasoning(u->form.provider,u->form.model))'''),
        ('message="Scroll for thinking depth and API key.";', 'message=u->asr?"Scroll for key. Set TTS via Wi-Fi page.":"Scroll for thinking depth and API key.";'),
        ('if(u->edit==M575_ENDPOINT && strcmp(dest,u->value)) m575_wipe(u->form.key,sizeof u->form.key);',
         '''if(u->edit==M575_ENDPOINT && strcmp(dest,u->value)) {
        m575_wipe(u->form.key,sizeof u->form.key);
        if(u->asr) {
            m575_wipe(u->speech.tts,sizeof u->speech.tts);
            m575_wipe(u->speech.voice,sizeof u->speech.voice);
        }
    }'''),
        ('    if(a627_action(u,op)) return;', '''    if(u->page==V641_PAGE) {
        if(op==V641_SEND && u->agent && atomic_load(&u->agent->phase)==V641_RECORD)
            atomic_store(&u->agent->stop,true);
        if(op==V641_AGAIN && !u->agent) v641_start(u);
        return;
    }
    if(op==V641_SWITCH && u->page==M575_MODEL && !u->agent) return v641_switch(u);
    if(a627_action(u,op)) return;'''),
        ('    if(page==M575_WIFI) {\n        w629_page(true);','''    if(page==V641_PAGE) {
        v641_start(u);
        return true;
    }
    if(page==M575_WIFI) {
        w629_page(true);'''),
        ('page==M575_WIFI || page==M575_MODEL)', 'page==M575_WIFI || page==M575_MODEL || page==V641_PAGE)')])

def prepare(main):
    from font641 import generate
    generate(OUT)
    types.FunctionType(home.prepare.__code__,dict(vars(home),OUT=OUT,extract=extract))(main)
    storage(main)
    route(main)
    agent(main)
    ui(main)

def build():
    src=inspect.getsource(home.build).replace('base=637','base=639').replace("'639.elf'","'641.elf'").replace("'631','639'","'631','641'").replace("'639-link'","'641-link'").replace('PASS 639','PASS 641')
    src=once(src,"    exec(compile(recipe,",'''    recipe=once(recipe,"        src=root/'src' ", """        route_index,=[i for i,x in enumerate(link) if x.endswith('/compact-route/sta_static.o')]
        http,=[x for x in db['compile']['loom_platform_display.c.obj'] if x.endswith('/esp_http_client/include')]
        link[route_index]=str(compile_src(main/'sta_static.c',['-I'+str(FORM),http.replace('esp_http_client','esp_http_server')]))
        src=root/'src' """)
    recipe=once(recipe,'DISPLAY=DISPLAY','DISPLAY=DISPLAY,FORM=FORM')
    exec(compile(recipe,''')
    scope=dict(vars(home),prepare=prepare,extract=extract,OUT=OUT,CHANGED=CHANGED,FORM=FORM)
    exec(src,scope)
    scope["build"]()
    data=(OUT/'loom_app.bin').read_bytes()
    assert gzip.compress((OUT/'config.html').read_bytes(),mtime=0) in data
    for s in (b'/nand/loom-os/speech-profile-dev-641',b'/nand/loom-os/model-profile-dev-606',
              b'transcriptions',b'multipart/form-data',b'Reading reply...'):
        assert s in data,s
    doc=json.loads((OUT/'BUILD.json').read_text())
    doc.update(voice='ASR -> local agent -> optional TTS',config_sha256=sha256((OUT/'config.html').read_bytes()).hexdigest())
    (OUT/'BUILD.json').write_text(json.dumps(doc,indent=2)+'\n')
    print('PASS embedded ASR form and independent speech profile')

if __name__=='__main__': build()
