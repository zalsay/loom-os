"""Host execution of the pinned Claw loop + compatible backend and Lua 5.5.
Only the RTOS, hardware and HTTPS peer use test doubles. No credentials required."""
from pathlib import Path
import shutil, subprocess, tempfile
from build import CORE, HERE, STABLE, BASE, patch_core
import zlib

with tempfile.TemporaryDirectory() as tmp:
    d=Path(tmp)
    src=d/'src'
    shutil.copytree(CORE/'src',src)
    patch_core(src)
    vendor=STABLE/'vendor/loom_frozen_components'
    lua=vendor/'georgik__lua/lua'
    cj=vendor/'espressif__cjson/cJSON'
    for h in ('esp_err','freertos/FreeRTOS','freertos/queue','freertos/semphr','freertos/task',
              'esp_log','claw_utils_string','claw_utils_time','esp_ota_ops','esp_timer'):
        p=d/(h+'.h')
        p.parent.mkdir(exist_ok=True)
        p.touch()
    system=zlib.decompress((BASE/'board/images/loom_system.bin').read_bytes(),-15)
    runtime=(HERE.parents[3]/'system/agent/runtime.lua').read_bytes()
    assert runtime in system
    (d/'runtime.lua').write_bytes(runtime)
    files=['claw_core','claw_core_agent_loop','claw_core_context','claw_core_context_persist',
           'claw_core_control','claw_core_messages','claw_core_utils','claw_core_llm',
           'llm/claw_llm_runtime','llm/backends/claw_llm_backend_openai_compatible',
           'llm/backends/claw_llm_backend_openai_responses','llm/backends/claw_llm_backend_anthropic',
           'llm/backends/claw_llm_backend_custom']
    subprocess.run(['cc','-std=gnu11','-g','-Wno-deprecated-declarations','-fsanitize=address,undefined','-DAGENT_HOST',
        '-DCONFIG_LUA_MAXSTACK=1000000','-DESP_ERR_INVALID_RESPONSE=0x108',
        '-include',HERE.with_name('agent_627')/'host.h',
        *[f'-I{p}' for p in (d,src,CORE/'include',lua,lua.parent/'include',cj,BASE/'board/inputs/s31/main',
                            HERE.with_name('agent_627'))],
        HERE/'test.c',*[src/(x+'.c') for x in files],cj/'cJSON.c',
        *[p for p in lua.glob('*.c') if p.name not in ('lua.c','luac.c','onelua.c','ltests.c')],
        '-o',d/'test'],cwd=d,check=True)
    subprocess.run([d/'test'],cwd=d,check=True,timeout=20)
