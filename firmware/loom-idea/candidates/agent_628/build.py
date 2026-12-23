"""Re-link only the 624 board application. Never invoke a flasher."""
from pathlib import Path
from hashlib import sha256
import json, shutil, subprocess, sys, tempfile

HERE=Path(__file__).resolve().parent
FW=HERE.parents[2]
CACHE=FW/'.build-cache'
BASE=CACHE/'loom624-work'
STABLE=FW/'loom-idea/.deps/display-build-496-stable-display'
CORE=STABLE/'third-party/esp-claw/components/claw_modules/claw_core'
FLAGS='--flash-mode dio --flash-freq 80m --flash-size 16MB --elf-sha256-offset 0xb0 --flash-mmu-page-size 64KB --min-rev-full 0 --max-rev-full 99'.split()

def edit(path,before,after):
    src=path.read_text()
    if src.count(before)!=1: raise ValueError((path,before))
    path.write_text(src.replace(before,after))

def integrate(main):
    for name in ('adapter.inc','history.inc'):
        shutil.copyfile(HERE.with_name('agent_627')/name,main/name)
    for path in HERE.glob('*.inc'): shutil.copyfile(path,main/path.name)
    ui=main/'ui_575.inc'
    edit(ui,'enum { M575_WIFI,','#include "agent.inc"\nenum { M575_WIFI,')
    edit(ui,'    int loaded,pending;','''    int loaded,pending;
    a627_job *agent;
    lv_timer_t *agent_timer;
    char agent_text[3600];
    const char *agent_note;''')
    edit(ui,'static void m575_deleted(','''#include "screen.inc"
#include "adapter.inc"
static void m575_deleted(''')
    edit(ui,'(void)lv_async_call_cancel(m575_do,u);','a627_drop(u);\n        (void)lv_async_call_cancel(m575_do,u);')
    edit(ui,'bool wifi=u->page==M575_WIFI;', '''bool wifi=u->page==M575_WIFI;
    if(!wifi && !u->storage && u->loaded!=M584_LOADING)
        m603_action(u->box,308,10,140,L603_TARGET,"Agent",A627_OPEN,true);''')
    edit(ui,'if(op==M575_EDIT_BACK) return m575_page(NULL);',
         'if(a627_action(u,op)) return;\n    if(op==M575_EDIT_BACK) return m575_page(NULL);')
    edit(ui,'u->edit==M575_KEY?"Replace API key"', 'u->edit==A627_INPUT?"Ask Agent":u->edit==M575_KEY?"Replace API key"')
    edit(ui,'"Done",M575_EDIT_BACK+1','u->edit==A627_INPUT?"Send":"Done",M575_EDIT_BACK+1')
    edit(main/'loom_launcher_entry_499.inc','    /* Call the SYSTEM chunk','    a627_install(vm);\n    /* Call the SYSTEM chunk')

def patch_core(root):
    # Bound peer data before parsing. Never follow a redirect with a bearer
    # credential or return a credential-bearing client to the shared pool.
    transport=root/'llm/claw_llm_http_transport.c'
    edit(transport,'config.keep_alive_enable = true;', 'config.keep_alive_enable = false;')
    edit(transport,'config.url = request->url;', 'config.url = request->url;\n    config.disable_auto_redirect = true;')
    edit(transport,'size_t cap;\n} response_buffer_t;', 'size_t cap;\n    bool failed;\n} response_buffer_t;')
    edit(transport,'return response_buffer_append(ctx->buffer, (const char *)evt->data, evt->data_len);',
         '''if (ctx->buffer->failed || (size_t)evt->data_len > 32768 - ctx->buffer->len ||
            response_buffer_append(ctx->buffer, (const char *)evt->data, evt->data_len) != ESP_OK) {
            ctx->buffer->failed = true;
            return ESP_FAIL;
        }
        return ESP_OK;''')
    edit(transport,'err = esp_http_client_perform(client);',
         'err = esp_http_client_perform(client);\n    if (buffer.failed) err = ESP_ERR_INVALID_SIZE;')
    backend=root/'llm/backends/claw_llm_backend_openai_compatible.c'
    # Carry the configured effort through Chat Completions as well as Responses.
    edit(backend,'    char *auth_type;', '    char *auth_type;\n    char effort[8];')
    edit(backend,'    ctx->timeout_ms = config->timeout_ms;', '''    if (config->reasoning_effort)
        snprintf(ctx->effort, sizeof ctx->effort, "%s", config->reasoning_effort);
    ctx->timeout_ms = config->timeout_ms;''')
    edit(backend,'    cJSON_AddStringToObject(system_msg, "content", request->system_prompt);',
         '''    if (*ctx->effort) cJSON_AddStringToObject(body, "reasoning_effort", ctx->effort);
    cJSON_AddStringToObject(system_msg, "content", request->system_prompt);''')
    responses=root/'llm/backends/claw_llm_backend_openai_responses.c'
    edit(responses,'    cJSON_AddStringToObject(reasoning, "context", "current_turn");','')
    edit(responses,'    cJSON_AddItemToObject(body, "reasoning", reasoning);',
         '''    if (*ctx->reasoning_effort) cJSON_AddItemToObject(body, "reasoning", reasoning);
    else cJSON_Delete(reasoning);''')
    edit(responses,'    ctx->reasoning_effort = strdup(effort);',
         '    ctx->reasoning_effort = strdup(config->reasoning_effort ? effort : "");')
    for source in (responses,root/'llm/backends/claw_llm_backend_anthropic.c'):
        edit(source,'    if (tool_count > 0) {\n        out_response->tool_calls = calloc',
             '''    if (tool_count > 4) {
        cJSON_Delete(root);
        *out_error_message = dup_printf("Too many tool calls");
        return ESP_ERR_INVALID_SIZE;
    }
    if (tool_count > 0) {
        out_response->tool_calls = calloc''')
    # Keep Claw's internal tool status local to the runtime.
    edit(backend,'cJSON_AddItemToArray(messages, dup);',
         '''cJSON_DeleteItemFromObjectCaseSensitive(dup, "is_error");
        cJSON_AddItemToArray(messages, dup);''')
    edit(backend,'if (tool_count > 0) {','''if (tool_count > 4) {
            cJSON_Delete(root);
            *out_error_message = dup_printf("Too many tool calls");
            return ESP_ERR_INVALID_SIZE;
        }
        if (tool_count > 0) {''')
    edit(backend,'if (!id_json || !function_json || !name_json || !args_json) {',
         '''if (!cJSON_IsString(id_json) || !cJSON_IsString(name_json) || !cJSON_IsString(args_json) ||
                !id_json->valuestring[0] || strlen(id_json->valuestring)>128 ||
                !name_json->valuestring[0] || strlen(name_json->valuestring)>64 ||
                strlen(args_json->valuestring)>256) {''')

def build(dest):
    db=json.loads((BASE/'base/commands.json').read_bytes())
    board=BASE/'board'
    original=board/'images/loom_app.bin'
    assert sha256(original.read_bytes()).hexdigest()=='be047801ea21cdfce7652d5b6b99772afa81eb2d201703afb0fe87cb6086ae3f'
    dest.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=CACHE,prefix='agent628-') as temp:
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
            cmd=list(map(expand,db['compile']['loom_platform_display.c.obj']))
            obj=root/(path.name+'.obj')
            run([*cmd[:cmd.index('-o')],*extra,'-Oz','-o',obj,'-c',path])
            return obj
        replace_archive('libmain.a',[compile_src(main/'loom_platform_display.c')])
        src=root/'src'
        shutil.copytree(CORE/'src',src)
        patch_core(src)
        objects=[compile_src(src/file,['-DLOG_LOCAL_LEVEL=0']) for file in (
            'claw_core_agent_loop.c','claw_core_context.c','llm/claw_llm_http_transport.c',
            'llm/backends/claw_llm_backend_openai_compatible.c',
            'llm/backends/claw_llm_backend_openai_responses.c',
            'llm/backends/claw_llm_backend_anthropic.c')]
        replace_archive('libclaw_core.a',objects)
        elf=dest/'628.elf'
        link[link.index('-o')+1]=str(elf)
        run([f'-Wl,--Map={dest}/628.map' if s.startswith('-Wl,--Map=') else s for s in link])
        app=dest/'loom_app.bin'
        run([sys.executable,'-I','-B','-m','esptool','--chip','esp32s31','elf2image',*FLAGS,'-o',app,elf])
        data=app.read_bytes()
        digest=sha256(elf.read_bytes()).digest()
        assert data[0xb0:0xd0]==digest and len(data)<0x700000
        nm=subprocess.check_output([tool/'riscv32-esp-elf-nm','--defined-only',elf],text=True)
        symbols=['claw_core_agent_loop_task','claw_core_start_run','claw_core_llm_chat_messages',
                 'openai_compatible_chat','openai_responses_chat','anthropic_chat',
                 'a627_call','a627_lua_start','a627_worker']
        assert b'api.deepseek.com' not in data and b'Ask DeepSeek' not in data
        for s in symbols: assert ' '+s in nm,s
        doc=dict(bytes=len(data),free_bytes=0x700000-len(data),delta_vs_624=len(data)-len(original.read_bytes()),
                 elf_sha256=digest.hex(),sha256=sha256(data).hexdigest(),symbols=symbols)
        (dest/'BUILD.json').write_text(json.dumps(doc,indent=2)+'\n')
        print(json.dumps(doc))

if __name__=='__main__':
    if not __debug__: raise RuntimeError('checks required')
    build(CACHE/'loom628')
