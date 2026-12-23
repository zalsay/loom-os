#include "claw_core_internal.h"
#include "claw_task.h"
#include "llm/backends/claw_llm_backend_openai_compatible.h"
#include "llm/claw_llm_http_transport.h"
#include "llm/media/claw_media_pipeline.h"
#include "model_profile_575.inc"
#include "lua.h"
#include "lauxlib.h"
#include "lualib.h"
#define A627_FILE "memory"
static atomic_bool m575_lease=true;
static m575_profile_t profile={.provider=M575_COMPATIBLE,.endpoint="https://api.deepseek.com/v1",
                                .model="deepseek-chat",.key="test-only"};
static int m575_load(m575_profile_t *p) { *p=profile;return M575_OK; }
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
    const m575_profile_t *p=(const m575_profile_t *)data;
    memcpy(result,p->model,32);
    return true;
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
int claw_llm_register_custom_backend(const claw_llm_custom_backend_registration_t *r) { abort(); }
const claw_llm_backend_registration_t *claw_llm_find_backend_registration(const char *id) {
    assert(!strcmp(id,"openai_compatible"));return claw_llm_backend_openai_compatible_registration();
}
void claw_llm_http_response_free(claw_llm_http_response_t *r) { free(r->body); }
static int calls;
enum { TOOL, HISTORY, APP, LIMIT, BROKEN, SIMPLE };
static int scenario;
int claw_llm_http_post_json(const claw_llm_http_json_request_t *r,claw_llm_http_response_t *out,char **err) {
    assert(!strcmp(r->url,"https://api.deepseek.com/v1/chat/completions"));
    assert(!strcmp(r->auth_type,"bearer") && !strcmp(r->api_key,"test-only"));
    assert(!strstr(r->body,r->api_key));
    cJSON *obj=cJSON_Parse(r->body);
    assert(cJSON_GetArraySize(cJSON_GetObjectItem(obj,"tools"))==2);
    cJSON *messages=cJSON_GetObjectItem(obj,"messages");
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
int main(void) {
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
    ask(APP,true);assert(a627_cache->count==1);
    for(int i=0;i<5;i++) ask(SIMPLE,true);
    assert(a627_cache->count==4 && a627_clear() && access(A627_FILE,F_OK)!=0);
    strcpy(profile.endpoint,"https://api.deepseek.com.example.org");ask(SIMPLE,false);assert(!calls);
    memset(profile.endpoint,0,sizeof profile.endpoint);
    strcpy(profile.endpoint,"https://api.deepseek.com/v1");
    atomic_store(&m575_lease,false);ask(SIMPLE,false);assert(!calls);
    atomic_store(&m575_lease,true);
    protected=false;ask(SIMPLE,true);assert(access(A627_FILE,F_OK)!=0 && a627_clear());
    puts("PASS profile isolation, retention limit, clear, wrong host, offline and RAM fallback");
}
