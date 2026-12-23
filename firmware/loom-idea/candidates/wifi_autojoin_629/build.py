"""Build 629 from the frozen 624 board inputs + 628 Agent, without device I/O."""
import importlib.util, json, shutil, subprocess, sys, tempfile
from pathlib import Path
from hashlib import sha256

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("agent628",HERE.with_name("agent_628")/"build.py")
agent=importlib.util.module_from_spec(spec)
spec.loader.exec_module(agent)
edit=agent.edit
BASE=agent.BASE
CACHE=agent.CACHE

def integrate(main):
    agent.integrate(main)
    shutil.copyfile(HERE/'wifi.inc',main/'wifi.inc')
    ui=main/'ui_575.inc'
    raw=ui.read_text()
    event=raw[raw.index("static void m575_event("):raw.index("static bool m575_wifi_init(")]
    edit(ui,event,'static void w629_event(void *,esp_event_base_t,int32_t,void *);\n\n')
    for group in ('IP_EVENT','WIFI_EVENT'):
        edit(ui,group+',ESP_EVENT_ANY_ID,m575_event',group+',ESP_EVENT_ANY_ID,w629_event')
    edit(ui,'static bool m575_connect(const char *ssid,const char *password) {',
         '''static bool m575_connect(const char *ssid,const char *password,bool *configured) {
    *configured=false;
    bool switching=m575_started;''')
    edit(ui,'    (void)esp_wifi_disconnect();','    if(switching) (void)esp_wifi_disconnect();')
    edit(ui,'    return rc==ESP_OK && esp_wifi_connect()==ESP_OK;',
         '    *configured=rc==ESP_OK;\n    return *configured && esp_wifi_connect()==ESP_OK;')
    edit(ui,'#include "agent.inc"','#include "esp_timer.h"\n#include "wifi.inc"\n#include "agent.inc"')
    edit(ui,'return m575_connect(u->ssid,u->pass);','return w629_submit(u->ssid,u->pass);')
    edit(ui,'if(!m575_connect(u->ssid,u->pass))','if(!w629_submit(u->ssid,u->pass))')
    edit(ui,'    unsigned generation;\n    uint32_t started;','    uint32_t started;')
    edit(ui,'        a->generation=atomic_load(&l605_associations);\n','')
    edit(ui,'    const bool done=atomic_load(&m575_lease) &&\n        atomic_load(&l605_associations)!=a->generation &&',
         '''    const bool done=!atomic_load(&w629_request) && atomic_load(&w629_manual_ok) &&
        atomic_load(&m575_lease) &&
        atomic_load(&l605_associations)!=atomic_load(&w629_before_manual) &&''')
    edit(ui,'    if(page==M575_WIFI) u->timer=lv_timer_create(m575_update_address,700,NULL);',
         '''    if(page==M575_WIFI) {
        w629_page(true);
        u->timer=lv_timer_create(m575_update_address,700,NULL);
    }''')
    edit(ui,'        a627_drop(u);','        if(u->page==M575_WIFI) w629_page(false);\n        a627_drop(u);')
    edit(ui,'    if(addr==u->shown_ipv4) return;', '''    if(addr && !atomic_load(&w629_web_ready)) {
        if(u->shown_ipv4!=UINT32_MAX) lv_label_set_text(u->status,"Wi-Fi connected.");
        u->shown_ipv4=UINT32_MAX;
        return;
    }
    if(addr==u->shown_ipv4) return;''')
    edit(ui,'?"Saved. Connect to use this network."', '?"Connected. Network saved."')
    edit(ui,':"Saved. Connect to use this network."', ':"Saved. Joins automatically on startup."')
    edit(main/'loom_launcher_runner.inc','            s_resident_launcher.admitted = true;',
         '''            if(job==1) w629_boot();
            s_resident_launcher.admitted = true;''')
    # Separate status query on the existing USB-only, session-checked service.
    ctl=main/'loom_launcher_control.inc'
    edit(ctl,'    if (!p || p[0] != LOOM506_SCHEMA || (submit &&',
         '''    const bool wifi_query=p && !submit && p[0]==0x57;
    if (!p || (!wifi_query && p[0] != LOOM506_SCHEMA) || (submit &&''')
    edit(ctl,'    const uint32_t revision = submit ?', '''    if(wifi_query) {
        extern uint32_t loom629_wifi_status(void);
        loom506_write(out,iris.boot_id,8);
        loom506_write(out+8,loom629_wifi_status(),4);
        *size=12;
        return ESP_OK;
    }
    const uint32_t revision = submit ?''')

def build():
    db=json.loads((BASE/'base/commands.json').read_bytes())
    dest=CACHE/'loom629'
    dest.mkdir(exist_ok=True)
    board=BASE/'board'
    assert sha256((board/'images/loom_app.bin').read_bytes()).hexdigest()=='be047801ea21cdfce7652d5b6b99772afa81eb2d201703afb0fe87cb6086ae3f'
    with tempfile.TemporaryDirectory(dir=CACHE,prefix='wifi629-') as temp:
        root=Path(temp)
        main=root/'s31/main'
        shutil.copytree(board/'inputs/s31/main',main)
        integrate(main)
        def expand(arg):
            return arg.replace(db['tmp']+'/s31/main/',str(main)+'/').replace(db['tmp'],str(board/'inputs'))
        def run(args):
            subprocess.run(args,cwd=db['cwd'],check=True,timeout=100)
        link=list(map(expand,db['link']))
        tool=Path(link[0]).parent
        def replace_archive(lib,objects):
            archive,={Path(s) for s in link if s.endswith('/'+lib)}
            assert archive.is_relative_to(board)
            copy=root/lib
            shutil.copyfile(archive,copy)
            run([tool/'riscv32-esp-elf-gcc-ar','r',copy,*objects])
            link[:]=[str(copy) if s==str(archive) else s for s in link]
        def compile_src(path,extra=()):
            template='main.c.obj' if path==main/'main.c' else 'loom_platform_display.c.obj'
            cmd=list(map(expand,db['compile'][template]))
            obj=root/(path.name+'.obj')
            run([*cmd[:cmd.index('-o')],*extra,'-Oz','-o',obj,'-c',path])
            return obj
        replace_archive('libmain.a',[compile_src(main/'loom_platform_display.c'),compile_src(main/'main.c')])
        src=root/'src'
        shutil.copytree(agent.CORE/'src',src)
        agent.patch_core(src)
        objects=[compile_src(src/file,['-DLOG_LOCAL_LEVEL=0']) for file in (
            'claw_core_agent_loop.c','claw_core_context.c','llm/claw_llm_http_transport.c',
            'llm/backends/claw_llm_backend_openai_compatible.c',
            'llm/backends/claw_llm_backend_openai_responses.c',
            'llm/backends/claw_llm_backend_anthropic.c')]
        replace_archive('libclaw_core.a',objects)
        elf=dest/'629.elf'
        link[link.index('-o')+1]=str(elf)
        run([f'-Wl,--Map={dest}/629.map' if s.startswith('-Wl,--Map=') else s for s in link])
        app=dest/'loom_app.bin'
        run([sys.executable,'-I','-B','-m','esptool','--chip','esp32s31','elf2image',*agent.FLAGS,'-o',app,elf])
        data=app.read_bytes()
        digest=sha256(elf.read_bytes()).digest()
        assert data[0xb0:0xd0]==digest and len(data)<0x700000
        nm=subprocess.check_output([tool/'riscv32-esp-elf-nm','--defined-only',elf],text=True)
        symbols=['claw_core_agent_loop_task','openai_compatible_chat','openai_responses_chat','anthropic_chat',
                 'a627_lua_start','a627_worker','w629_worker','w629_event','loom629_wifi_status','esp_wifi_connect']
        assert b'api.deepseek.com' not in data and b'/nand/loom-os/wifi-sta-v1' in data
        for s in symbols: assert ' '+s in nm,s
        doc=dict(bytes=len(data),free_bytes=0x700000-len(data),delta_vs_624=len(data)-1941936,
                 elf_sha256=digest.hex(),sha256=sha256(data).hexdigest(),symbols=symbols)
        (dest/'BUILD.json').write_text(json.dumps(doc,indent=2)+'\n')
        print(json.dumps(doc))

if __name__=='__main__':
    if not __debug__: raise RuntimeError('checks required')
    build()
