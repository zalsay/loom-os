/* One isolated VM per prompt. Only this worker owns the Claw runtime, Lua
 * state and transcript. No standard libraries or Launcher globals are opened. */
#include "claw_core_internal.h"
#include "claw_task.h"
#include "loader.inc"

typedef struct {
    a627_job *job;
    claw_core_handle_t core;
    claw_core_llm_response_t response;
    cJSON *messages;
    char *error;
    int64_t deadline;
    size_t allocated;
    unsigned calls, ticks;
    bool pending, final;
} n631_run;

/* Only the synchronous HTTP call on this task may observe the borrowed run. */
static _Thread_local n631_run *n631_http;
bool loom631_http_cancelled(void) {
    return n631_http && (atomic_load(&n631_http->job->cancel) ||
                         esp_timer_get_time()>=n631_http->deadline);
}

static void *n631_alloc(void *ud,void *ptr,size_t old,size_t size) {
    n631_run *run=ud;
    if(!ptr) old=0;
    if(!size) {
        run->allocated-=old;
        free(ptr);
        return NULL;
    }
    if(size>128*1024-(run->allocated-old)) return NULL;
#ifdef AGENT_HOST
    void *p=realloc(ptr,size);
#else
    void *p=heap_caps_realloc(ptr,size,MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT);
#endif
    if(p) run->allocated=run->allocated-old+size;
    return p;
}

static n631_run *n631_context(lua_State *vm) {
    void *ud=NULL;
    lua_getallocf(vm,&ud);
    n631_run *run=ud;
    if(atomic_load(&run->job->cancel) || esp_timer_get_time()>=run->deadline)
        luaL_error(vm,"Agent cancelled or timed out");
    return run;
}

static void n631_hook(lua_State *vm,lua_Debug *ar) {
    (void)ar;
    if(++n631_context(vm)->ticks>100) luaL_error(vm,"Agent instruction limit");
}

static const char *n631_text(lua_State *vm,int index,size_t max) {
    size_t len=0;
    const char *text=luaL_checklstring(vm,index,&len);
    if(!len || len>max || memchr(text,0,len)) luaL_error(vm,"Bad Agent field");
    return text;
}

/* C owns the transport, saved profile and wire encoding. Lua sees only the
 * number of requested tools, not the credentials or raw provider response. */
static int n631_model(lua_State *vm) {
    n631_run *run=n631_context(vm);
    if(run->pending || run->final || run->calls>=4) return luaL_error(vm,"Invalid model step");
    const char *prompt=n631_text(vm,1,2048);
    const char *tools=n631_text(vm,2,4096);
    run->calls++;
    n631_http=run;
    esp_err_t rc=claw_core_llm_chat_messages(run->core,prompt,run->messages,tools,&run->response,&run->error);
    n631_http=NULL;
    if(rc!=ESP_OK || run->response.tool_call_count>4) return luaL_error(vm,"Model failed");
    run->pending=run->response.tool_call_count!=0;
    run->final=!run->pending;
    lua_pushinteger(vm,(lua_Integer)run->response.tool_call_count);
    return 1;
}

static int n631_replay(lua_State *vm) {
    n631_run *run=n631_context(vm);
    if(!run->pending) return luaL_error(vm,"No pending tools");
    a627_job *j=run->job;
    const char *name=n631_text(vm,1,48);
    const char *body=n631_text(vm,2,6144);
    const claw_core_request_t request={.request_id=1,.session_id=j->local?"screen":"app",
        .source_channel=j->local?"screen":"app",.user_text=j->prompt};
    char *trace=NULL;
    esp_err_t rc=claw_core_append_assistant_tool_calls(run->messages,&run->response);
    /* Arguments remain rooted on the Lua stack throughout this synchronous call. */
    j->skill_id=name;
    j->skill_body=body;
    if(rc==ESP_OK) rc=claw_core_append_tool_results_messages(run->core,run->messages,
        &run->response,&request,NULL,0,&trace);
    j->skill_id=j->skill_body=NULL;
    cJSON_free(trace);
    claw_core_llm_response_free(&run->response);
    if(rc!=ESP_OK) return luaL_error(vm,"Tool replay failed");
    run->pending=false;
    return 0;
}

static cJSON *n631_messages(a627_job *j) {
    char *prior=j->history?a627_messages(j->history):NULL;
    cJSON *messages=j->history?(prior?cJSON_Parse(prior):NULL):cJSON_CreateArray();
    cJSON_free(prior);
    cJSON *user=cJSON_CreateObject();
    if(!cJSON_IsArray(messages) || !user ||
       !cJSON_AddStringToObject(user,"role","user") ||
       !cJSON_AddStringToObject(user,"content",j->prompt) ||
       !cJSON_AddItemToArray(messages,user)) {
        cJSON_Delete(user);
        cJSON_Delete(messages);
        return NULL;
    }
    return messages;
}

static void n631_infer(a627_job *j,const m575_profile_t *p) {
    a628_route route;
    if(!a628_resolve(p,&route)) { j->error="Check provider and API address."; return; }
    n631_module *module=n631_load();
    if(!module) { j->error="Install a signed Agent package."; return; }
    n631_run run={.job=j,.deadline=esp_timer_get_time()+100000000};
    lua_State *vm=lua_newstate(n631_alloc,&run,631);
    const claw_core_config_t config={
        .instance_id=631,.api_key=p->key,.model=p->model,.backend_type=route.backend,.base_url=route.base,
        .max_tokens_field=route.tokens,.reasoning_effort=route.effort,.timeout_ms=35000,
        .max_tokens=768,.supports_tools=true,.system_prompt="",.call_cap=a627_call,.cap_user_ctx=j,
        .request_queue_len=1,.response_queue_len=1
    };
    run.messages=n631_messages(j);
    j->error="Agent could not start.";
    if(!vm || !run.messages || claw_core_create(&config,&run.core)!=ESP_OK) goto end;
    j->error="Check the Agent package.";
    if(luaL_loadbufferx(vm,(const char *)module->bytes+N631_HEADER,module->size,"@agent.lua","t")!=LUA_OK)
        goto end;
    lua_sethook(vm,n631_hook,LUA_MASKCOUNT,1000);
    lua_pushcfunction(vm,n631_model);
    lua_pushcfunction(vm,n631_replay);
    lua_pushboolean(vm,j->local);
    int rc=lua_pcall(vm,3,1,0);
    if(run.calls) j->error="Check network, model and API key.";
    if(esp_timer_get_time()>=run.deadline) j->error="Request timed out.";
    else if(rc==LUA_OK && lua_isboolean(vm,-1) && lua_toboolean(vm,-1) && run.final &&
            run.response.text && *run.response.text && !atomic_load(&j->cancel)) {
        a627_copy(j->reply,sizeof j->reply,run.response.text);
        j->error=NULL;
    }
end:
    if(vm) lua_close(vm);
    free(module);
    free(run.error);
    claw_core_llm_response_free(&run.response);
    cJSON_Delete(run.messages);
    if(run.core) (void)claw_core_destroy(run.core);
}
