/* Only one request at a time. The worker owns the Claw core and all file I/O.
 * The display / Lua VM owns a separate reference, never a worker callback. */
#include "claw_core.h"
#include "cJSON.h"
#include "esp_ota_ops.h"
#include "esp_timer.h"
#include <inttypes.h>
#include "history.inc"

typedef struct {
    atomic_uint refs;
    atomic_bool done, cancel;
    bool local, clear;
    const char *error;
    const char *note;
    char prompt[513], reply[3073];
    a627_history *history;
} a627_job;

static atomic_flag a627_busy=ATOMIC_FLAG_INIT;
static const char a627_tools[] =
    "[{\"type\":\"function\",\"function\":{\"name\":\"loom_status\","
    "\"description\":\"Read uptime, Wi-Fi connectivity and available RAM\","
    "\"parameters\":{\"type\":\"object\",\"properties\":{},\"additionalProperties\":false}}},"
    "{\"type\":\"function\",\"function\":{\"name\":\"loom_storage\","
    "\"description\":\"Read current firmware slot and flash partition capacities in bytes\","
    "\"parameters\":{\"type\":\"object\",\"properties\":{},\"additionalProperties\":false}}}]";

static esp_err_t a627_call(const char *name,const char *args,const claw_core_request_t *req,
                           char **out,void *ctx) {
    a627_job *j=ctx;
    if(!out || !req || !j || atomic_load(&j->cancel)) return ESP_ERR_INVALID_STATE;
    *out=NULL;
    if(!name || !args || strlen(args)>32) return ESP_ERR_INVALID_ARG;
    cJSON *obj=cJSON_ParseWithOpts(args,NULL,true);
    bool valid=cJSON_IsObject(obj) && !obj->child;
    cJSON_Delete(obj);
    if(!valid) return ESP_ERR_INVALID_ARG;
    char result[192];
    if(!strcmp(name,"loom_status")) {
        snprintf(result,sizeof result,"{\"uptime_s\":%" PRId64 ",\"wifi\":%s,\"free_ram_bytes\":%u}",
            (int64_t)(esp_timer_get_time()/1000000),atomic_load(&m575_lease)?"true":"false",
            (unsigned)heap_caps_get_free_size(MALLOC_CAP_8BIT));
    } else if(!strcmp(name,"loom_storage")) {
        const esp_partition_t *app=esp_ota_get_running_partition();
        const esp_partition_t *system=esp_partition_find_first(ESP_PARTITION_TYPE_DATA,0x42,"loom_system");
        const esp_partition_t *ui=esp_partition_find_first(ESP_PARTITION_TYPE_DATA,0x41,"loom_ui");
        if(!app || !system || !ui || strcmp(app->label,"loom_app")) return ESP_ERR_INVALID_STATE;
        snprintf(result,sizeof result,"{\"slot\":\"loom_app\",\"app_bytes\":%u,\"system_bytes\":%u,\"ui_bytes\":%u}",
            (unsigned)app->size,(unsigned)system->size,(unsigned)ui->size);
    } else return ESP_ERR_NOT_SUPPORTED;
    *out=strdup(result);
    return *out?ESP_OK:ESP_ERR_NO_MEM;
}

static esp_err_t a627_collect(const claw_core_request_t *req,claw_core_context_t *out,void *ctx) {
    a627_job *j=ctx;
    out->kind=j?CLAW_CORE_CONTEXT_KIND_MESSAGES:CLAW_CORE_CONTEXT_KIND_TOOLS;
    out->content=j?a627_messages(j->history):strdup(a627_tools);
    return out->content?ESP_OK:ESP_ERR_NO_MEM;
}

/* Pin the destination, including path. The inherited profile is also editable
 * over the LAN. Never send device data to an arbitrary saved URL. */
static const char *a627_endpoint(const m575_profile_t *p) {
    if(!m575_profile_valid(p) || (p->provider!=M575_OPENAI && p->provider!=M575_COMPATIBLE)) return NULL;
    const char *s=p->endpoint;
    static const char host[]="https://api.deepseek.com";
    if(!strncmp(s,host,sizeof host-1)) {
        const char *path=s+sizeof host-1;
        if(!*path || !strcmp(path,"/") || !strcmp(path,"/chat/completions")) return host;
        if(!strcmp(path,"/v1") || !strcmp(path,"/v1/") || !strcmp(path,"/v1/chat/completions"))
            return "https://api.deepseek.com/v1";
    }
    return NULL;
}

static esp_err_t a627_start_core(a627_job *j,const m575_profile_t *p,claw_core_handle_t *core) {
    const char *url=a627_endpoint(p);
    if(!url) return ESP_ERR_INVALID_ARG;
    claw_core_config_t config={
        .instance_id=627,.api_key=p->key,.backend_type="openai_compatible",
        .model=p->model,.base_url=url,.auth_type="bearer",.max_tokens_field="max_tokens",
        .timeout_ms=35000,.max_tokens=768,.supports_tools=true,
        .system_prompt="You are Loom on ESP-Mosaico. Use tools for live device facts. "
            "Never claim an action you cannot perform. Never request keys or passwords. "
            "Use short plain text. For the local screen use concise ASCII English.",
        .call_cap=a627_call,.cap_user_ctx=j,.task_stack_size=24576,
        .task_priority=3,.task_core=tskNO_AFFINITY,.max_tool_iterations=4,
        .request_queue_len=1,.response_queue_len=1,.max_context_providers=2
    };
    const claw_core_context_provider_t tools={.name="loom",.collect=a627_collect,
        .flags=CLAW_CORE_CONTEXT_PROVIDER_FLAG_REQUEST_START_ONLY};
    const claw_core_context_provider_t memory={.name="history",.collect=a627_collect,.user_ctx=j,
        .flags=CLAW_CORE_CONTEXT_PROVIDER_FLAG_REQUEST_START_ONLY};
    esp_err_t err=claw_core_create(&config,core);
    if(err==ESP_OK) err=claw_core_add_context_provider(*core,&tools);
    if(err==ESP_OK && j->history && j->history->count) err=claw_core_add_context_provider(*core,&memory);
    if(err==ESP_OK) err=claw_core_start(*core);
    if(err!=ESP_OK) return err;
    const claw_core_request_t request={.request_id=1,.session_id=j->local?"screen":"app",
        .source_channel=j->local?"screen":"app",.user_text=j->prompt};
    return claw_core_start_run(*core,&request,250);
}

static void a627_release(a627_job *j) {
    if(j && atomic_fetch_sub(&j->refs,1)==1) {
        m575_wipe(j,sizeof *j);
        free(j);
    }
}
static void a627_detach(a627_job **ptr) {
    a627_job *j=*ptr;
    *ptr=NULL;
    if(j) { atomic_store(&j->cancel,true); a627_release(j); }
}

static void a627_worker(void *arg) {
    a627_job *j=arg;
    m575_profile_t p={0};
    claw_core_response_t r={0};
    claw_core_handle_t core=NULL;
    bool stopped=true;
    if(j->clear) {
        if(!a627_clear()) j->error="Could not clear history.";
        else j->note="History cleared.";
        goto finish;
    }
    if(!atomic_load(&m575_lease)) { j->error="Connect Wi-Fi first."; goto finish; }
    if(m575_load(&p)!=M575_OK || !a627_endpoint(&p)) {
        j->error="Save a DeepSeek profile first."; goto finish;
    }
    if(j->local) j->history=a627_load(&p);
    if(atomic_load(&j->cancel)) goto finish;
    esp_err_t err=a627_start_core(j,&p,&core);
    const int64_t limit=esp_timer_get_time()+100000000;
    if(err==ESP_OK) {
        do {
            err=claw_core_receive_for(core,1,&r,200);
        } while(err==ESP_ERR_TIMEOUT && esp_timer_get_time()<limit && !atomic_load(&j->cancel));
        if(err==ESP_ERR_TIMEOUT) {
            (void)claw_core_cancel_request(core,1);
            /* A blocking TLS read can outlast destroy's default five seconds.
             * The UI is already detached on Back, so wait on the worker. */
            (void)claw_core_stop(core,40000);
        }
    }
    if(core && claw_core_destroy(core)!=ESP_OK) {
        /* Keep the contexts alive if the transport has not yet returned. */
        stopped=false;
        j->error="Agent stopped responding. Restart device.";
        goto finish;
    }
    if(err!=ESP_OK || r.status!=CLAW_CORE_RESPONSE_STATUS_OK || !r.text || !*r.text) {
        j->error=err==ESP_ERR_TIMEOUT?"Request timed out.":"Check network, model and API key.";
        goto finish;
    }
    if(!atomic_load(&j->cancel)) {
        a627_copy(j->reply,sizeof j->reply,r.text);
        if(j->local && (!j->history || !a627_remember(j->history,j->prompt,j->reply)))
            j->note="Screen memory only. Not saved.";
    }
finish:
    m575_wipe(&p,sizeof p);
    claw_core_response_free(&r);
    if(stopped) atomic_flag_clear(&a627_busy);
    atomic_store(&j->done,true);
    if(stopped) a627_release(j);
    vTaskDelete(NULL);
}

static a627_job *a627_submit(const char *text,bool local,bool clear) {
    if(!text || (!clear && (!*text || strlen(text)>512)) || atomic_flag_test_and_set(&a627_busy)) return NULL;
    a627_job *j=m575_private(sizeof *j);
    if(j) {
        atomic_init(&j->refs,2);
        atomic_init(&j->done,false);
        atomic_init(&j->cancel,false);
        j->local=local;
        j->clear=clear;
        if(!clear) strcpy(j->prompt,text);
        if(xTaskCreate(a627_worker,"loom_agent",9216,j,tskIDLE_PRIORITY+2,NULL)==pdPASS) return j;
        m575_wipe(j,sizeof *j);
        free(j);
    }
    atomic_flag_clear(&a627_busy);
    return NULL;
}
