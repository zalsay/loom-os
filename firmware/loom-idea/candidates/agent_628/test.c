#include "claw_core_internal.h"
#include "claw_task.h"
#include "llm/backends/claw_llm_backend_openai_compatible.h"
#include "llm/claw_llm_http_transport.h"
#include "llm/media/claw_media_pipeline.h"
#include "model_profile_575.inc"
#define LOOM606_HOST
#include "../http_plain_save_606/ui_606.inc"
#include <CommonCrypto/CommonDigest.h>
#include "lua.h"
#include "lauxlib.h"
#include "lualib.h"
#define A627_FILE "memory"
static atomic_bool m575_lease=true;
static m575_profile_t profile={.provider=M575_COMPATIBLE,.endpoint="https://api.deepseek.com/v1",
                                .model="deepseek-chat",.key="test-only"};
static const char *expected_url="https://api.deepseek.com/v1/chat/completions";
static void *m575_private(size_t n) { return calloc(1,n); }
static bool l565_owner(lua_State *L) { return true; }
typedef struct { const char *label;unsigned size; } esp_partition_t;
static esp_partition_t app={"loom_app",7340032},data={"data",2097152};
#define ESP_PARTITION_TYPE_DATA 1
static const esp_partition_t *esp_ota_get_running_partition(void) { return &app; }
#define esp_partition_find_first(a,b,c) (&data)
#define esp_timer_get_time() 2000000
#define heap_caps_get_free_size(c) 1024
static TaskFunction_t worker;
static void *work;
#define xTaskCreate(fn,name,stack,arg,priority,handle) (worker=fn,work=arg,pdPASS)
#include "agent.inc"
#include "adapter.inc"

static bool protected=true;
static bool a627_crypt(bool seal,a627_history *h,a627_record *b) {
    if(!protected) return false;
    if(seal) memcpy(b->data,h,sizeof *h); else memcpy(h,b->data,sizeof *h);
    return true;
}
bool loom_system_sha256(const unsigned char *data,size_t n,unsigned char result[32]) {
    return CC_SHA256(data,(CC_LONG)n,result)!=NULL;
}

/* Deterministic one-slot queues: run the real Claw task when the worker
 * first blocks on its reply, then stop at the next idle receive. */
typedef struct { size_t size;bool full;char buf[]; } queue;
static claw_core_handle_t active;
static TaskFunction_t loop;
QueueHandle_t xQueueCreate(unsigned count,size_t size) {
    assert(count==1);
    queue *q=calloc(1,sizeof *q+size); q->size=size;return q;
}
int xQueueSend(QueueHandle_t ptr,const void *item,unsigned ticks) {
    queue *q=ptr; assert(!q->full);memcpy(q->buf,item,q->size);q->full=true;return 1;
}
int xQueueReceive(QueueHandle_t ptr,void *item,unsigned ticks) {
    queue *q=ptr;
    if(active && ptr==active->response_queue && !q->full) loop(active);
    if(!q->full) {
        if(active && ptr==active->request_queue) active->stop_requested=true;
        return 0;
    }
    memcpy(item,q->buf,q->size); q->full=false;return 1;
}
int claw_task_create(const claw_task_config_t *c,TaskFunction_t f,void *a,TaskHandle_t *t) {
    loop=f;active=a;*t=a;return pdPASS;
}
void claw_task_delete(TaskHandle_t h) { active=NULL; }
void claw_core_publish_out_message_if_requested(const claw_core_request_item_t *r,const claw_core_response_item_t *v) {}
void claw_core_publish_stage_tool_calls(const claw_core_request_t *r,const claw_core_llm_response_t *v,uint32_t i) {}
void claw_core_publish_stage_note_for_round(claw_core_state_t *c,const claw_core_request_t *r,uint32_t i) {}
int claw_media_prepare_asset(const claw_media_asset_t *a,const claw_llm_model_profile_t *p,size_t n,claw_media_prepared_t *o,char **e) { abort(); }
void claw_media_prepared_free(claw_media_prepared_t *p) { abort(); }
void claw_llm_http_response_free(claw_llm_http_response_t *r) { free(r->body); }
static int calls;
enum { TOOL, HISTORY, APP, LIMIT, BROKEN, SIMPLE };
static int scenario;
int claw_llm_http_post_json(const claw_llm_http_json_request_t *r,claw_llm_http_response_t *out,char **err) {
    assert(!strcmp(r->url,expected_url));
    assert(!strstr(r->body,profile.key));
    cJSON *obj=cJSON_Parse(r->body);
    assert(cJSON_GetArraySize(cJSON_GetObjectItem(obj,"tools"))==2);
    assert(!strcmp(cJSON_GetStringValue(cJSON_GetObjectItem(obj,"model")),profile.model));
    cJSON *messages=cJSON_GetObjectItem(obj,"messages");
    if(profile.provider==M575_ANTHROPIC) {
        assert(!strcmp(r->auth_type,"none") && !r->api_key && r->header_count==2);
        assert(!strcmp(r->headers[0].name,"x-api-key") && !strcmp(r->headers[0].value,profile.key));
        assert(!strcmp(r->headers[1].name,"anthropic-version") && cJSON_IsString(cJSON_GetObjectItem(obj,"system")));
        assert(cJSON_GetArraySize(messages)==(calls?3:1));
        if(calls) assert(strstr(r->body,"tool_result") && strstr(r->body,"free_ram_bytes"));
        out->body=strdup(calls++?
            "{\"content\":[{\"type\":\"text\",\"text\":\"first answer\"}]}":
            "{\"content\":[{\"type\":\"tool_use\",\"id\":\"a1\",\"name\":\"loom_status\",\"input\":{}}]}");
        cJSON_Delete(obj);
        return ESP_OK;
    }
    assert(!strcmp(r->auth_type,"bearer") && !strcmp(r->api_key,profile.key));
    if(strstr(expected_url,"/responses")) {
        assert(!messages && cJSON_IsArray(cJSON_GetObjectItem(obj,"input")));
        cJSON *reasoning=cJSON_GetObjectItem(obj,"reasoning");
        if(profile.effort) assert(!strcmp(cJSON_GetStringValue(cJSON_GetObjectItem(reasoning,"effort")),"low"));
        else assert(!reasoning);
        if(calls) assert(strstr(r->body,"function_call_output") && strstr(r->body,"free_ram_bytes"));
        out->body=strdup(calls++?
            "{\"output\":[{\"type\":\"message\",\"role\":\"assistant\",\"content\":[{\"type\":\"output_text\",\"text\":\"first answer\"}]}]}":
            "{\"output\":[{\"type\":\"function_call\",\"call_id\":\"a1\",\"name\":\"loom_status\",\"arguments\":\"{}\"}]}");
        cJSON_Delete(obj);
        return ESP_OK;
    }
    if(profile.provider==M575_OPENAI) assert(cJSON_GetObjectItem(obj,"max_completion_tokens"));
    if(profile.effort) assert(!strcmp(cJSON_GetStringValue(cJSON_GetObjectItem(obj,"reasoning_effort")),"high"));
    else assert(!cJSON_GetObjectItem(obj,"reasoning_effort"));
    assert(messages);
    if(scenario==TOOL && !calls) assert(cJSON_GetArraySize(messages)==2);
    if(scenario==TOOL && calls==1) {
        assert(cJSON_GetArraySize(messages)==4 && !strstr(r->body,"is_error") && strstr(r->body,"free_ram_bytes") &&
               strstr(r->body,"tool_call_id") && strstr(r->body,"reasoning_content"));
    }
    if(scenario==HISTORY) assert(cJSON_GetArraySize(messages)==4 && strstr(r->body,"first question") &&
                                 strstr(r->body,"first answer") && !strstr(r->body,"private_reasoning"));
    if(scenario==APP) assert(cJSON_GetArraySize(messages)==2 && !strstr(r->body,"first question"));
    cJSON_Delete(obj);
    calls++;
    const char *msg=scenario==BROKEN?"not-json":scenario==LIMIT || (scenario==TOOL && calls==1)?
        "{\"choices\":[{\"message\":{\"role\":\"assistant\",\"reasoning_content\":\"private_reasoning\","
        "\"tool_calls\":[{\"id\":\"t1\",\"type\":\"function\",\"function\":{\"name\":\"loom_status\",\"arguments\":\"{}\"}}]}}]}":
        "{\"choices\":[{\"message\":{\"role\":\"assistant\",\"content\":\"first answer\"}}]}";
    out->body=strdup(msg);
    return ESP_OK;
}

static void run(void) {
    assert(worker);TaskFunction_t fn=worker;worker=NULL;fn(work);
}
static void ask(int test,bool ok) {
    scenario=test;calls=0;
    a627_job *j=a627_submit(test==TOOL?"first question":"next question",true,false);
    assert(j && !a627_submit("busy",true,false));
    run();
    assert(atomic_load(&j->done) && (!j->error)==ok);
    if(ok) assert(!strcmp(j->reply,"first answer"));
    a627_detach(&j);
}
static void saved(unsigned provider,const char *base,const char *model,unsigned effort,const char *url) {
    char body[512];
    int n=snprintf(body,sizeof body,"p=%u&u=%s&m=%s&e=%u&r=1&k=synthetic-%u",provider,base,model,effort,provider);
    assert(n>0 && (size_t)n<sizeof body && loom_form_submit(body,n)==L606_SAVED);
    assert(m575_load(&profile)==M575_OK && !strcmp(profile.model,model));
    expected_url=url;
    ask(TOOL,true);
    assert(calls==2 && a627_cache->count==1);
}
int main(void) {
    ask(SIMPLE,false);assert(!calls);
    assert(m575_save(&profile));
    ask(TOOL,true);assert(calls==2);
    puts("PASS real Claw tool round, reasoning replay, final answer");
    free(a627_cache);a627_cache=NULL;
    ask(HISTORY,true);
    assert(a627_cache->count==2);
    ask(BROKEN,false);ask(LIMIT,false);
    assert(calls==4 && a627_cache->count==2);
    puts("PASS restored history, malformed response and iteration bound");
    a627_job local={0};claw_core_request_t r={0};char *out=NULL;
    assert(a627_call("loom_storage","{}",&r,&out,&local)==ESP_OK && strstr(out,"7340032"));
    free(out);
    assert(a627_call("reboot","{}",&r,&out,&local)!=ESP_OK && !out);
    assert(a627_call("loom_status","{\"read\":\"key\"}",&r,&out,&local)!=ESP_OK);
    assert(a627_call("loom_status","{}junk",&r,&out,&local)!=ESP_OK);
    puts("PASS storage tool, unknown and invalid tool calls denied");
    scenario=APP;calls=0;
    lua_State *vm=luaL_newstate();luaL_openlibs(vm);
    assert(!luaL_dostring(vm,"package.loaded['core.errors']={}; package.loaded['system.agent.runtime']=dofile('runtime.lua')"));
    a627_install(vm);
    assert(!luaL_dostring(vm,"a=require('system.agent.runtime'); assert(a.available()); "
        "assert(a.ask({prompt='app'},function(v,e) assert(not e); answer=v end)); a.poll(); assert(not answer)"));
    run();
    assert(!luaL_dostring(vm,"a.poll();assert(answer=='first answer');"
        "local id=a.ask({prompt='cancel'},function() answer='bad' end);assert(a.cancel(id))"));
    run();
    assert(calls==1 && a627_cache->count==2);
    lua_close(vm);
    puts("PASS packaged Lua runtime async callback, isolation and cancellation");
    memset(profile.model,0,sizeof profile.model);
    strcpy(profile.model,"changed");
    assert(m575_save(&profile));
    ask(APP,true);assert(a627_cache->count==1);
    for(int i=0;i<5;i++) ask(SIMPLE,true);
    assert(a627_cache->count==4 && a627_clear() && access(A627_FILE,F_OK)!=0);
    saved(M575_COMPATIBLE,"https://gateway.example.org/model-request/v1/","custom-v2",0,
          "https://gateway.example.org/model-request/v1/chat/completions");
    const char *change="p=3&u=https://other.example.org/v1&m=custom-v2&e=0&r=0&k=";
    assert(loom_form_submit(change,strlen(change))==L606_KEY_REQUIRED);
    ask(HISTORY,true);
    saved(M575_COMPATIBLE,"https://other.example.org/v1/chat/completions/","custom-v2",0,
          "https://other.example.org/v1/chat/completions");
    saved(M575_OPENAI,m575_endpoints[M575_OPENAI],"o3",M575_HIGH,
          "https://api.openai.com/v1/chat/completions");
    saved(M575_OPENAI,"https://gateway.example.org/model-request/v1/responses","o3",M575_LOW,
          "https://gateway.example.org/model-request/v1/responses");
    saved(M575_COMPATIBLE,"https://gateway.example.org/v1/responses/","sample",0,
          "https://gateway.example.org/v1/responses");
    saved(M575_ANTHROPIC,m575_endpoints[M575_ANTHROPIC],"claude-test",0,
          "https://api.anthropic.com/v1/messages");
    saved(M575_ANTHROPIC,"https://gateway.example.org/v1/messages","claude-test",0,
          "https://gateway.example.org/v1/messages");
    saved(M575_GEMINI,m575_endpoints[M575_GEMINI],"gemini-test",0,
          "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions");
    saved(M575_GEMINI,"https://gateway.example.org/v1beta/openai/","gemini-test",0,
          "https://gateway.example.org/v1beta/openai/chat/completions");
    saved(M575_GEMINI,"https://gateway.example.org/gemini/v1","gemini-test",0,
          "https://gateway.example.org/gemini/v1/chat/completions");
    scenario=APP;calls=0;
    vm=luaL_newstate();luaL_openlibs(vm);
    assert(!luaL_dostring(vm,"package.loaded['core.errors']={}; package.loaded['system.agent.runtime']=dofile('runtime.lua')"));
    a627_install(vm);
    assert(!luaL_dostring(vm,"a=require('system.agent.runtime'); assert(a.ask({prompt='custom gateway'},function(v) answer=v end))"));
    run();
    assert(!luaL_dostring(vm,"a.poll(); assert(answer=='first answer')"));
    assert(calls==1 && a627_cache->count==1);
    lua_close(vm);
    puts("PASS real form + profile storage, custom prefixes, Chat, Responses, Anthropic, Gemini, tool replay and effort");
    m575_profile_t invalid={.provider=M575_ANTHROPIC,.model="demo",.endpoint="https://gateway.example.org/chat/completions",.key="test-only"};
    assert(m575_save(&invalid));ask(SIMPLE,false);assert(!calls);
    assert(m575_save(&profile) && a627_clear());
    atomic_store(&m575_lease,false);ask(SIMPLE,false);assert(!calls);
    atomic_store(&m575_lease,true);
    protected=false;ask(SIMPLE,true);assert(access(A627_FILE,F_OK)!=0 && a627_clear());
    assert(!truncate(M606_FILE,8));ask(SIMPLE,false);assert(!calls);
    puts("PASS profile isolation, history limit, clear, invalid profile, offline and RAM fallback");
}
