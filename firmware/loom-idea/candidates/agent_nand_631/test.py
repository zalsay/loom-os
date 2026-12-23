"""Run the NAND module through the real Lua VM and ESP-Claw providers on macOS."""
import json
import re
import shutil
import subprocess
import tempfile
import sys
import zlib
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric import ec
from build import BASE, HERE, agent, edit, integrate, bundle, patch_core

PRIOR = HERE.with_name('app_skill_630')


def fixtures(d, secret):
    def sign(generation,code):
        return bundle.sign(secret,generation,code)
    code = bundle.render()
    valid = sign(1,code)
    cases = dict(valid=valid, damaged=valid[:-1]+bytes([valid[-1]^1]), empty=b'',
        fake_version=valid[:8]+b'\xff'*4+valid[12:], truncated=valid[:-12], oversize=b'0'*18000,
        foreign=bundle.sign(ec.generate_private_key(ec.SECP256R1()),9,code),
        new=sign(2,code.replace(b'round = 1, 4',b'round = 1, 1')),
        syntax=sign(3,b'not lua!'), loop=sign(4,b'while true do end'),
        memory=sign(5,b'local a="a"; for i=1,21 do a=a..a end'),
        forbidden=sign(6,b'os.exit(5)'))
    for name,data in cases.items():
        (d/name).write_bytes(data)
    body = bundle.DOC.read_text().split('\n---\n',1)[1]
    (d/'fixture.h').write_text('#define S630_ID "loom_app_development"\nstatic const char s630_body[]='+
                               json.dumps(body,ensure_ascii=False)+';\n')
    shutil.copyfile(HERE/'verify_host.inc',d/'verify_host.inc')
    shutil.copyfile(HERE/'test_nand.inc',d/'test_nand.inc')
    shutil.copyfile(PRIOR/'test_skill.inc',d/'test_skill.inc')
    edit(d/'test_skill.inc','a627_job j={0};','a627_job j={.skill_id=S630_ID,.skill_body=s630_body};')
    (d/'runtime.lua').write_bytes((HERE.parents[3]/'system/agent/runtime.lua').read_bytes())
    assert (d/'runtime.lua').read_bytes() in zlib.decompress((BASE/'board/images/loom_system.bin').read_bytes(),-15)
    # The example was tested separately in 630. This suite exercises the
    # updated bridge, tools and full skill body through the NAND loader.
    peer = d/'test_skill.inc'
    text = peer.read_text()
    peer.write_text(text[:text.index('    lua_State *vm=luaL_newstate();')]+'}\n')


def harness(d):
    path = d/'test.c'
    shutil.copyfile(agent.HERE/'test.c', path)
    edit(path, '    loop=f;active=a;*t=a;return pdPASS;', '''    assert(!strcmp(c->name,"loom_agent") && !worker);
    worker=f; work=a; *t=a; return pdPASS;''')
    edit(path, '#define esp_timer_get_time() 2000000', '''static bool simulate_timeout;
static int64_t clock631=2000000;
#define esp_timer_get_time() clock631
#include "fixture.h"''')
    edit(path, 'static int scenario;', 'static int scenario;\n#include "test_skill.inc"')
    edit(path, 'assert(cJSON_GetArraySize(cJSON_GetObjectItem(obj,"tools"))==2);', '''
    if(simulate_timeout) {
        clock631+=100000001;
        assert(loom631_http_cancelled());
    }
    assert(cJSON_GetArraySize(cJSON_GetObjectItem(obj,"tools"))==3);
    assert(strstr(r->body,"call load_skill once with name loom_app_development"));
    if(scenario==SKILL) {
        skill_peer(obj,out);
        cJSON_Delete(obj);
        return ESP_OK;
    }
    assert(!copies(obj));''')
    edit(path, 'int main(void) {', '#include "test_nand.inc"\nint main(void) {\n    skill_checks();')
    edit(path, '    ask(TOOL,true);assert(calls==2);', '    nand_checks();\n    ask(TOOL,true);assert(calls==2);')
    edit(path, '    expected_url=url;', '''    expected_url=url;
    scenario=SKILL;calls=0;
    a627_job *job=a627_submit("帮我写一个 Loom App",false,false);
    assert(job);
    run();
    assert(calls==2 && !job->error && !strcmp(job->reply,"skill read"));
    a627_detach(&job);''')
    edit(path, '    m575_profile_t invalid=', '''    scenario=SKILL;calls=0;
    a627_job *screen=a627_submit("Review my Loom App",true,false);
    assert(screen);
    run();
    assert(calls==2 && !screen->error && !strcmp(screen->reply,"skill read"));
    a627_detach(&screen);
    ask(SIMPLE,true);
    puts("PASS exact NAND skill body in round two: Chat, Responses, Anthropic, Gemini; history excludes document");
    m575_profile_t invalid=''')


def test(d):
    main = d/'main'
    shutil.copytree(BASE/'board/inputs/s31/main', main)
    secret = ec.generate_private_key(ec.SECP256R1())
    integrate(main,test_key=secret)
    fixtures(d,secret)
    harness(d)
    src = d/'src'
    shutil.copytree(agent.CORE/'src', src)
    patch_core(src)
    vendor = agent.STABLE/'vendor/loom_frozen_components'
    lua = vendor/'georgik__lua/lua'
    cj = vendor/'espressif__cjson/cJSON'
    for h in ('esp_err','freertos/FreeRTOS','freertos/queue','freertos/semphr','freertos/task',
              'esp_log','claw_utils_string','claw_utils_time','esp_ota_ops','esp_timer'):
        path = d/(h+'.h')
        path.parent.mkdir(exist_ok=True)
        path.touch()
    files = ['claw_core','claw_core_agent_loop','claw_core_context','claw_core_context_persist',
             'claw_core_control','claw_core_messages','claw_core_utils','claw_core_llm',
             'llm/claw_llm_runtime','llm/backends/claw_llm_backend_openai_compatible',
             'llm/backends/claw_llm_backend_openai_responses','llm/backends/claw_llm_backend_anthropic',
             'llm/backends/claw_llm_backend_custom']
    includes = (d,main,src,agent.CORE/'include',lua,lua.parent/'include',cj,agent.HERE, HERE.with_name('agent_627'))
    subprocess.run(['cc','-std=gnu11','-g','-Wno-deprecated-declarations','-fsanitize=address,undefined',
        '-DAGENT_HOST','-DCONFIG_LUA_MAXSTACK=1000000','-DESP_ERR_INVALID_RESPONSE=0x108',
        '-include',HERE.with_name('agent_627')/'host.h', *[f'-I{p}' for p in includes],
        d/'test.c',*[src/(x+'.c') for x in files],cj/'cJSON.c',
        *[p for p in lua.glob('*.c') if p.name not in ('lua.c','luac.c','onelua.c','ltests.c')],
        '-framework','Security','-framework','CoreFoundation','-o',d/'test'],cwd=d,check=True)
    subprocess.run([d/'test'],cwd=d,check=True,timeout=20)


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('checks required')
    with tempfile.TemporaryDirectory() as tmp:
        test(Path(tmp))
