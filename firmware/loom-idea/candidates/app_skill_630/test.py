"""Offline: run the documented app and exercise all real Claw backend serializers."""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path
from build import BASE, HERE, ROOT, agent, document, edit, integrate


def example(d):
    source = d/'counter'
    source.mkdir()
    for lang, filename in [('json', 'manifest.json'), ('lua', 'main.lua')]:
        code, = re.findall('```'+lang+r'\n(.*?)```', document()[1], re.S)
        (source/filename).write_text(code)
    subprocess.run([sys.executable, ROOT/'tools/pack_loom_app.py', source, d/'dist'], check=True)
    pkg = json.loads((d/'dist/org.example.counter.json').read_bytes())
    assert pkg['files'] == [dict(path='main.lua', content=(source/'main.lua').read_text())]
    # Convert this text-only fixture to Lua, keeping the package structure.
    def lua(obj):
        if isinstance(obj, dict):
            return '{'+','.join('['+lua(k)+']='+lua(v) for k,v in obj.items())+'}'
        if isinstance(obj, list):
            return '{'+','.join(map(lua,obj))+'}'
        return json.dumps(obj,ensure_ascii=False)
    (d/'package.lua').write_text('return '+lua(pkg))
    shutil.copyfile(HERE/'example.lua', d/'example.lua')
    bundle = zlib.decompress((BASE/'board/images/loom_system.bin').read_bytes(), -15)
    index = (BASE/'board/inputs/s31/components/loom_system_assets/loom_system_assets_generated.h').read_text()
    offsets = re.findall(r'\{"([a-zA-Z0-9_/]+\.lua)", (\d+)U, (\d+)U,', index)
    for name, start, size in offsets:
        path = d/name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(bundle[int(start):int(start)+int(size)])
    shutil.copyfile(d/'system/agent/runtime.lua',d/'runtime.lua')


def harness(d):
    path = d/'test.c'
    shutil.copyfile(agent.HERE/'test.c', path)
    shutil.copyfile(HERE/'test_skill.inc',d/'test_skill.inc')
    edit(path, 'static int scenario;', 'static int scenario;\n#include "test_skill.inc"')
    edit(path, 'assert(cJSON_GetArraySize(cJSON_GetObjectItem(obj,"tools"))==2);', '''
    assert(cJSON_GetArraySize(cJSON_GetObjectItem(obj,"tools"))==3);
    assert(strstr(r->body,"call load_skill once with name loom_app_development"));
    if(scenario==SKILL) {
        skill_peer(obj,out);
        cJSON_Delete(obj);
        return ESP_OK;
    }
    assert(!copies(obj));''')
    edit(path, 'int main(void) {', 'int main(void) {\n    skill_checks();')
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
    puts("PASS exact skill body in round two: Chat, Responses, Anthropic, Gemini; screen history excludes document");
    m575_profile_t invalid=''')


def test(d):
    main = d/'main'
    shutil.copytree(BASE/'board/inputs/s31/main', main)
    integrate(main)
    example(d)
    harness(d)
    src = d/'src'
    shutil.copytree(agent.CORE/'src', src)
    agent.patch_core(src)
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
        '-o',d/'test'],cwd=d,check=True)
    subprocess.run([d/'test'],cwd=d,check=True,timeout=20)


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('checks required')
    with tempfile.TemporaryDirectory() as tmp:
        test(Path(tmp))
