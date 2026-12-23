"""Run the actual Lua Home and LVGL overlays, simulating just the workers."""
import types
from build_voice import HERE,home,ui,OUT,extract,once
import preview,preview639

def bridge(work):
    c=preview.bridge(work)
    main=c.parent
    ui(main)
    path=main/'ui_575.inc'
    s=path.read_text()
    s=once(s,'enum { M584_WAIT_MS=', '''typedef struct { m575_profile_t asr; char tts[65],voice[33]; } v641_profile;
enum {L606_SAVED=1,L606_UNCHANGED=2};
static bool speech_saved;
static int v641_submit(v641_profile *p,bool replace) {
    assert(!strcmp(p->asr.model,"test-asr") && !strcmp(p->asr.key,synthetic_key));
    speech_saved=true;
    return L606_SAVED;
}
static int v641_load(v641_profile *p) {
    p->asr.provider=M575_COMPATIBLE;
    strcpy(p->asr.endpoint,"https://speech.example.org/v1");
    strcpy(p->asr.model,"test-asr");
    strcpy(p->asr.key,synthetic_key);
    return M575_OK;
}
enum { M584_WAIT_MS=''')
    s=once(s,'    atomic_bool done;\n    bool clear;', '    atomic_bool done, stop;\n    atomic_uint phase;\n    bool clear;')
    s=once(s,'static a627_job job;', '''static a627_job job;
static a627_job *v641_submit_job(const char *text,bool local,bool clear,bool voice) {
    assert(local && !clear && voice);
    job=(a627_job){.phase=V641_RECORD,.prompt="帮我写一个 Loom App。",.reply="好的。你想做一个什么样的应用？"};
    return &job;
}''')
    path.write_text(s)
    s=once(c.read_text(),'static int active_setup(lua_State *L)', '''static int advance_voice(lua_State *L) {
    int phase=luaL_checkinteger(L,1);
    assert(m575_ui && m575_ui->agent==&job && job.stop);
    if(phase==5) job.done=true; else job.phase=phase;
    return 0;
}
static int active_setup(lua_State *L)''')
    s=once(s,'static int active_setup(lua_State *L)', '''static int verify_save(lua_State *L) {
    assert(speech_saved && !saves && !strcmp(lv_label_get_text(m575_ui->status),"Model profile saved."));
    return 0;
}
static int active_setup(lua_State *L)''')
    s=once(s,'{"active_setup",active_setup}', '{"verify_save",verify_save},{"advance_voice",advance_voice},{"active_setup",active_setup}')
    s=once(s,'lua_pushinteger(L,m575_ui?(int)m575_ui->page:-1);',
       'lua_pushinteger(L,m575_ui?(m575_ui->asr?3:(int)m575_ui->page):-1);')
    c.write_text(s)
    return c

def exercise():
    src=(home.GRID/'test.lua').read_text()
    src=once(src,'tap(380,65);page("Voice");assert(current.card.detail=="Voice is not configured.");back("Apps")','''tap(380,65);wait(10);assert(lv.active_setup()==2)
lv.capture("record.ppm")
tap(140,390);assert(lv.active_setup()==-1);page("Apps")
tap(380,65);wait(10);tap(345,390)
for i,title in ipairs({"asr","thinking","speech","reply"}) do
    lv.advance_voice(i+1);wait(10);lv.capture(title..".ppm")
end
tap(140,390);assert(lv.active_setup()==-1);page("Apps")''')
    src=once(src,'    tap(135,390);assert(lv.active_setup()==-1);page("Tools")','''    if i==1 then
        wait(10);lv.capture("model.ppm")
        tap(298,72);wait(10);assert(lv.active_setup()==3);lv.capture("setup.ppm")
        tap(345,390);wait(12);lv.verify_save()
        tap(135,390);assert(lv.active_setup()==1)
    end
    tap(135,390);assert(lv.active_setup()==-1);page("Tools")''')
    out=OUT/'preview'
    (out/'test.lua').write_text(src)
    class Grid:
        def __truediv__(self,name):
            assert name=="test.lua"
            return out/name
    class Mock:
        OUT=OUT
        span=staticmethod(home.assets.span)
    body=__import__('inspect').getsource(preview639.test)
    scope=dict(vars(preview639),assets=Mock,GRID=Grid(),OUT=OUT,extract=extract)
    exec(body,scope)
    scope['test']()

if __name__=='__main__':
    types.FunctionType(preview.test.__code__,dict(vars(preview),bridge=bridge,exercise=exercise,OUT=OUT))()
