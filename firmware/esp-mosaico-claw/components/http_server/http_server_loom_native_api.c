/* SPDX-License-Identifier: Apache-2.0 */
#include "http_server_priv.h"
#include "loom_native_policy.h"
#include "esp_timer.h"
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>

/* Separate from Lua's request-ID space. Never log the body or credential. */
static loom_native_gate_t s_gate;
#define NATIVE_MAX_BODY 512

static esp_err_t reply_error(httpd_req_t *req, int status)
{
    const char *reason = status==400?"400 Bad Request":status==403?"403 Forbidden":
        status==409?"409 Conflict":status==429?"429 Too Many Requests":"503 Service Unavailable";
    httpd_resp_set_status(req,reason);
    if (status==429) httpd_resp_set_hdr(req,"Retry-After","30");
    cJSON *out=cJSON_CreateObject();
    cJSON_AddBoolToObject(out,"ok",false);
    cJSON_AddStringToObject(out,"error",status==403?"permission_denied":status==409?"stale_or_replayed":
        status==400?"invalid_request":status==429?"rate_limited":"unavailable");
    return http_server_send_json_response(req,out);
}

static cJSON *read_config(void)
{
    char path[HTTP_SERVER_PATH_MAX+40];
    int n=snprintf(path,sizeof(path),"%s/loom-os-runtime/control.json",http_server_ctx()->storage_base_path);
    if (n<0 || (size_t)n>=sizeof(path)) return NULL;
    struct stat st;
    if (stat(path,&st)!=0 || !S_ISREG(st.st_mode) || st.st_size<=0 || st.st_size>NATIVE_MAX_BODY) return NULL;
    FILE *f=fopen(path,"rb");
    if (!f) return NULL;
    char body[NATIVE_MAX_BODY+1];
    size_t count=fread(body,1,sizeof(body),f);
    bool failed=ferror(f)!=0;
    int closed=fclose(f);
    if (failed || closed || count!=(size_t)st.st_size || count>NATIVE_MAX_BODY) return NULL;
    body[count]='\0';
    if (strlen(body)!=count || strstr(body,"\\u0000")) return NULL;
    /* The same strict full-document parsing is used for credentials and HTTP. */
    const char *end=NULL;
    cJSON *out=cJSON_ParseWithLengthOpts(body,count+1,&end,1);
    if (!out || end!=body+count) {cJSON_Delete(out); return NULL;}
    return out;
}

static esp_err_t status_handler(httpd_req_t *req)
{
    http_server_native_status_t state={0};
    http_server_services_t *services=&http_server_ctx()->services;
    if (!services->native_status || services->native_status(&state)!=ESP_OK) return reply_error(req,503);
    cJSON *out=cJSON_CreateObject();
    cJSON_AddNumberToObject(out,"schema",1);
    cJSON_AddStringToObject(out,"boot_id",http_server_ctx()->boot_id);
    cJSON_AddBoolToObject(out,"boot_ready",state.boot_ready);
    cJSON_AddBoolToObject(out,"submission_attempted",state.submission_attempted);
    cJSON_AddBoolToObject(out,"bootstrap_submitted",state.bootstrap_submitted);
    cJSON_AddBoolToObject(out,"touch_available",state.touch_available);
    cJSON_AddNumberToObject(out,"width",state.width);
    cJSON_AddNumberToObject(out,"height",state.height);
    cJSON_AddStringToObject(out,"completion","status_only_not_ui_health");
    return http_server_send_json_response(req,out);
}

static esp_err_t control_handler(httpd_req_t *req)
{
    if (req->content_len<=0 || req->content_len>NATIVE_MAX_BODY) return reply_error(req,400);
    char type[64];
    if (httpd_req_get_hdr_value_str(req,"Content-Type",type,sizeof(type))!=ESP_OK ||
        (strcmp(type,"application/json") && strcmp(type,"application/json; charset=utf-8"))) return reply_error(req,400);
    char body[NATIVE_MAX_BODY+1]; size_t count=0;
    int64_t receive_started=esp_timer_get_time();
    while (count<(size_t)req->content_len) {
        int n=httpd_req_recv(req,body+count,req->content_len-count);
        if (n<=0) return reply_error(req,400);
        count+=(size_t)n;
        if (esp_timer_get_time()-receive_started>2000000) return reply_error(req,400);
    }
    body[count]='\0';
    /* Reject embedded NUL and its JSON escape rather than accepting a prefix. */
    if (strlen(body)!=count || strstr(body,"\\u0000")) return reply_error(req,400);
    const char *end=NULL;
    cJSON *request=cJSON_ParseWithLengthOpts(body,count+1,&end,1);
    if (!request || end!=body+count) {cJSON_Delete(request); return reply_error(req,400);}
    cJSON *config=read_config();
    http_server_native_status_t state={0};
    http_server_services_t *services=&http_server_ctx()->services;
    if (!services->native_status || services->native_status(&state)!=ESP_OK) {
        cJSON_Delete(request);cJSON_Delete(config);return reply_error(req,503);
    }
    loom_native_command_t cmd;
    int status=loom_native_accept(&s_gate,config,request,http_server_ctx()->boot_id,
        (uint64_t)(esp_timer_get_time()/1000),state.width,state.height,&cmd);
    cJSON_Delete(request);
    memset(body,0,sizeof(body));
    if (status!=200) {cJSON_Delete(config);return reply_error(req,status);}
    /* Rotation/revocation may race a request. Recheck immediately before the
     * synchronous action, not just before parsing or waiting in a Lua queue. */
    cJSON *fresh=read_config();
    bool unchanged=fresh && cJSON_Compare(config,fresh,true);
    cJSON_Delete(config);cJSON_Delete(fresh);
    if (!unchanged) return reply_error(req,403);
    esp_err_t err=ESP_ERR_NOT_SUPPORTED;
    if (cmd.tap && services->native_tap)
        err=services->native_tap(cmd.x,cmd.y,cmd.hold_ms);
    else if (cmd.restart && services->restart_device)
        err=services->restart_device();
    else if (!cmd.tap && !cmd.restart && services->native_runtime_start)
        err=services->native_runtime_start();
    /* ID already consumed even on error/unknown response. Never retry a tap. */
    if (err!=ESP_OK) return reply_error(req,503);
    cJSON *out=cJSON_CreateObject();
    char id[11];snprintf(id,sizeof(id),"%lu",(unsigned long)cmd.id);
    cJSON_AddStringToObject(out,"id",id);
    cJSON_AddBoolToObject(out,"accepted",true);
    cJSON_AddStringToObject(out,"completion",cmd.tap?"injected_not_verified":
        cmd.restart?"restart_requested_not_verified":"submitted_not_ui_ready");
    return http_server_send_json_response(req,out);
}

esp_err_t http_server_register_loom_native_routes(httpd_handle_t server)
{
    const httpd_uri_t handlers[]={
        {.uri="/api/loom/native/status",.method=HTTP_GET,.handler=status_handler},
        {.uri="/api/loom/native/control",.method=HTTP_POST,.handler=control_handler},
    };
    for (size_t i=0;i<sizeof(handlers)/sizeof(handlers[0]);++i) {
        esp_err_t err=httpd_register_uri_handler(server,&handlers[i]);
        if (err!=ESP_OK) return err;
    }
    return ESP_OK;
}
