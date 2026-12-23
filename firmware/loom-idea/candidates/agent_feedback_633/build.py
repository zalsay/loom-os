"""633: extend the frozen 631 build in a separate staging tree. No flashing."""
from pathlib import Path
import inspect, sys, shutil

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.with_name('agent_nand_631')))
import build as prior
edit=prior.edit

def integrate(main, *, test_key=None):
    prior.integrate(main,test_key=test_key)
    ui=main/'ui_575.inc'
    edit(ui,'    lv_timer_t *agent_timer;', '''    lv_timer_t *agent_timer;
    uint32_t agent_started, agent_seconds;''')
    edit(ui,'    size_t n=strlen(u->value);','''    if(u->edit==A627_INPUT && (!strcmp(c,LV_SYMBOL_NEW_LINE) || !strcmp(c,"Enter")))
        return m575_queue(M575_EDIT_BACK+1);
    size_t n=strlen(u->value);''')
    screen=main/'screen.inc'
    edit(screen,'    m603_action(u->box,308,10,140,L603_TARGET,confirm?',
         '    if(!u->agent) m603_action(u->box,308,10,140,L603_TARGET,confirm?')
    edit(screen,'    m603_action(u->box,246,L603_FOOT,202,L603_FOOTER,confirm?',
         '    if(!u->agent) m603_action(u->box,246,L603_FOOT,202,L603_FOOTER,confirm?')
    edit(screen,'u->agent_note?u->agent_note:"Uses saved AI Model settings."',
         'u->agent?"Starting...":u->agent_note?u->agent_note:"Uses saved AI Model settings."')
    edit(screen,'    if(!u || u->agent_timer!=timer || !u->agent || !atomic_load(&u->agent->done)) return;',
         '''    if(!u || u->agent_timer!=timer || !u->agent) return;
    if(!atomic_load(&u->agent->done)) {
        uint32_t seconds=lv_tick_elaps(u->agent_started)/1000;
        if(seconds>=100) {
            a627_drop(u);
            strcpy(u->agent_text,"Request timed out.");
            a627_screen(u,false);
        } else if(seconds!=u->agent_seconds) {
            u->agent_seconds=seconds;
            const char *stage="Starting";
            switch(loom633_agent_status()&255u) {
            case F633_PROFILE: stage="Loading settings"; break;
            case F633_PACKAGE: stage="Loading Agent"; break;
            case F633_MODEL: stage="Waiting for model"; break;
            case F633_TOOLS: stage="Running tool"; break;
            case F633_SAVE: stage="Saving history"; break;
            }
            lv_label_set_text_fmt(u->status,"%s  %us",stage,(unsigned)seconds);
        }
        return;
    }''')
    edit(screen,'    if(!clear && !u->value[0]) return true;', '''    if(!clear && !u->value[strspn(u->value," ")]) {
        lv_label_set_text(u->value_label,"Type a message first.");
        return true;
    }
    u->agent_started=lv_tick_get();
    u->agent_seconds=UINT32_MAX;''')
    path=main/'agent.inc'
    shutil.copyfile(HERE/'feedback.inc',main/'feedback.inc')
    edit(path,'#include "runtime.inc"','#include "feedback.inc"\n#include "runtime.inc"')
    edit(path,'    if(j->clear) {','    f633_begin();\n    if(j->clear) {')
    edit(path,'    n631_infer(j,&p);','''    f633_step(F633_PACKAGE);
    n631_infer(j,&p);
    if(!j->error) f633_step(F633_SAVE);''')
    edit(path,'    atomic_flag_clear(&a627_busy);\n    atomic_store','''    unsigned stage=loom633_agent_status()&255u;
    unsigned final=F633_OK;
    if(atomic_load(&j->cancel)) final=F633_CANCELLED;
    else if(j->error) {
        if(!strcmp(j->error,"Request timed out.")) final=F633_TIMEOUT;
        else if(stage==F633_PROFILE) final=atomic_load(&m575_lease)?F633_CONFIG:F633_NETWORK;
        else if(stage==F633_PACKAGE) final=F633_MODULE_ERROR;
        else if(stage==F633_MODEL) final=F633_RESPONSE;
        else final=F633_FAILED;
    }
    f633_step(final);
    atomic_flag_clear(&a627_busy);
    atomic_store''')
    run=main/'runtime.inc'
    edit(run,'    run->calls++;','    run->calls++;\n    f633_step(F633_MODEL);\n    f633_http(0);')
    edit(run,'    j->skill_id=name;','    f633_step(F633_TOOLS);\n    j->skill_id=name;')
    edit(run,'    if(run.calls) j->error="Check network, model and API key.";','    if(run.calls) j->error=f633_failure(run.error);')
    edit(run,'bool loom631_http_cancelled(void) {','''void loom633_http_status(unsigned code) {
    if(n631_http) f633_http(code);
}
bool loom631_http_cancelled(void) {''')
    ctl=main/'loom_launcher_control.inc'
    edit(ctl,'    if (!p || (!wifi_query && p[0] != LOOM506_SCHEMA)', '''    const bool agent_query=p && !submit && p[0]==0x41;
    if (!p || (!wifi_query && !agent_query && p[0] != LOOM506_SCHEMA)''')
    edit(ctl,'    if(wifi_query) {','    if(wifi_query || agent_query) {\n        extern uint32_t loom633_agent_status(void);')
    edit(ctl,'loom506_write(out+8,loom629_wifi_status(),4);','loom506_write(out+8,agent_query?loom633_agent_status():loom629_wifi_status(),4);')

def patch_core(src):
    prior.patch_core(src)
    edit(src/'llm/claw_llm_http_transport.c','    status_code = esp_http_client_get_status_code(client);',
         '''    status_code = esp_http_client_get_status_code(client);
    extern void loom633_http_status(unsigned);
    loom633_http_status((unsigned)status_code);''')

def build_candidate():
    # Use 631's link and integrity checks with independent output names.
    recipe=inspect.getsource(prior.build)
    for name in ('loom631','631.elf','631.map'):
        assert recipe.count(name)==1
        recipe=recipe.replace(name,name.replace('631','633'))
    scope=dict(vars(prior),integrate=integrate,patch_core=patch_core)
    exec(compile(recipe,'633-link','exec'),scope)
    scope['build']()

if __name__=='__main__':
    if not __debug__: raise RuntimeError('checks required')
    build_candidate()
