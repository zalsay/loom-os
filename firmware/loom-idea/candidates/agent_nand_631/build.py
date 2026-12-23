"""Build a NOR host for the independent NAND Agent; never write a device."""
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
from hashlib import sha256
from pathlib import Path
import bundle

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('wifi629', HERE.with_name('wifi_autojoin_629')/'build.py')
parent = importlib.util.module_from_spec(spec)
spec.loader.exec_module(parent)
agent, BASE, CACHE, edit = parent.agent, parent.BASE, parent.CACHE, parent.edit


def integrate(main, *, test_key=None):
    parent.integrate(main)
    pub = bundle.public(bundle.key() if test_key is None else test_key)
    (main/'agent_public.h').write_text('static const uint8_t n631_public_key[65]={'+
                                      ','.join(map(str,pub))+'};\n')
    for name in ('loader.inc', 'runtime.inc'):
        shutil.copyfile(HERE/name,main/name)
    path = main/'agent.inc'
    def replace_section(start, stop, text):
        src = path.read_text()
        i = src.index(start)
        edit(path,src[i:src.index(stop,i)],text)
    edit(path, 'bool local, clear;', 'bool local, clear, skill_loaded;\n    const char *skill_id, *skill_body;')
    skill = (HERE.with_name('app_skill_630')/'skill.inc').read_text()
    skill = skill[skill.index('static esp_err_t s630_load'):]
    skill = skill.replace('S630_ID','job->skill_id').replace('s630_body','job->skill_body')
    replace_section('static const char a627_tools[]','static esp_err_t a627_call',skill+'\n')
    edit(path,'if(!name || !args || strlen(args)>32)', '''if(name && args && !strcmp(name,"load_skill") && j->skill_id && j->skill_body)
        return s630_load(j,args,out);
    if(!name || !args || strlen(args)>32)''')
    replace_section('static esp_err_t a627_collect','static void a627_release',
                    '#include "profile.inc"\n#include "runtime.inc"\n\n')
    replace_section('    claw_core_response_t r=', '    if(j->clear)', '')
    replace_section('    esp_err_t err=a627_start_core','finish:', '''    n631_infer(j,&p);
    if(!j->error && j->local && !atomic_load(&j->cancel) &&
       (!j->history || !a627_remember(j->history,j->prompt,j->reply)))
        j->note="Screen memory only. Not saved.";
''')
    edit(path,'    claw_core_response_free(&r);\n    if(stopped) atomic_flag_clear','    atomic_flag_clear')
    edit(path,'if(stopped) a627_release(j);','a627_release(j);')
    edit(path,'    vTaskDelete(NULL);','    claw_task_delete(NULL);')
    edit(path,'if(xTaskCreate(a627_worker,"loom_agent",9216,j,tskIDLE_PRIORITY+2,NULL)==pdPASS) return j;',
         '''TaskHandle_t task=NULL;
        const claw_task_config_t cfg={.name="loom_agent",.stack_size=32768,.priority=3,
            .core_id=tskNO_AFFINITY,.stack_policy=CLAW_TASK_STACK_PREFER_PSRAM};
        if(claw_task_create(&cfg,a627_worker,j,&task)==pdPASS) return j;''')


def patch_core(src):
    agent.patch_core(src)
    # The blocking HTTP event callback runs on the worker. Propagate cancellation
    # from the screen/app and deadline without sharing an unowned core pointer.
    transport=src/'llm/claw_llm_http_transport.c'
    edit(transport, 'return ctx && ctx->abort_flag && *ctx->abort_flag;',
         '''extern bool loom631_http_cancelled(void);
    return loom631_http_cancelled() || (ctx && ctx->abort_flag && *ctx->abort_flag);''')


def build():
    db=json.loads((BASE/'base/commands.json').read_bytes())
    dest=CACHE/'loom631'
    dest.mkdir(exist_ok=True)
    board=BASE/'board'
    assert sha256((board/'images/loom_app.bin').read_bytes()).hexdigest()=='be047801ea21cdfce7652d5b6b99772afa81eb2d201703afb0fe87cb6086ae3f'
    with tempfile.TemporaryDirectory(dir=CACHE,prefix='nand631-') as temp:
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
        patch_core(src)
        objects=[compile_src(src/file,['-DLOG_LOCAL_LEVEL=0']) for file in (
            'claw_core_context.c','llm/claw_llm_http_transport.c',
            'llm/backends/claw_llm_backend_openai_compatible.c',
            'llm/backends/claw_llm_backend_openai_responses.c',
            'llm/backends/claw_llm_backend_anthropic.c')]
        replace_archive('libclaw_core.a',objects)
        elf=dest/'631.elf'
        link[link.index('-o')+1]=str(elf)
        run([f'-Wl,--Map={dest}/631.map' if s.startswith('-Wl,--Map=') else s for s in link])
        app=dest/'loom_app.bin'
        run([sys.executable,'-I','-B','-m','esptool','--chip','esp32s31','elf2image',*agent.FLAGS,'-o',app,elf])
        data=app.read_bytes()
        digest=sha256(elf.read_bytes()).digest()
        assert data[0xb0:0xd0]==digest and len(data)<0x700000
        nm=subprocess.check_output([tool/'riscv32-esp-elf-nm','--defined-only',elf],text=True)
        symbols=['claw_core_llm_chat_messages','claw_core_append_tool_results_messages','openai_compatible_chat','openai_responses_chat','anthropic_chat',
                 'a627_lua_start','a627_worker','w629_worker','w629_event','loom629_wifi_status','esp_wifi_connect']
        assert b'api.deepseek.com' not in data and b'/nand/loom-os/wifi-sta-v1' in data
        assert ' claw_core_agent_loop_task' not in nm
        assert b'You are Loom on ESP-Mosaico' not in data and b'loom_app_development' not in data
        assert b'/nand/loom-os/packages/agent-a.lna' in data and b'/nand/loom-os/packages/agent-b.lna' in data
        public_key=bundle.public(bundle.key())
        assert public_key in data
        for s in symbols: assert ' '+s in nm,s
        doc=dict(bytes=len(data),delta_vs_630=len(data)-2143744,signer_sha256=sha256(public_key).hexdigest(),free_bytes=0x700000-len(data),delta_vs_624=len(data)-1941936,
                 elf_sha256=digest.hex(),sha256=sha256(data).hexdigest(),symbols=symbols)
        (dest/'BUILD.json').write_text(json.dumps(doc,indent=2)+'\n')
        print(json.dumps(doc))

if __name__=='__main__':
    if not __debug__: raise RuntimeError('checks required')
    build()
