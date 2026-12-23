"""Compile real native HTTP/policy/boot code against pinned cJSON and fake I/O."""
from pathlib import Path
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import MagicMock, patch
from tools import loom_native

ROOT = Path(__file__).resolve().parents[2]
HTTP = ROOT / 'firmware/esp-mosaico-claw/components/http_server'
MAIN = ROOT / 'firmware/esp-mosaico-claw/main'
CJSON = ROOT / 'firmware/.build-cache/builds/2026-10-20-runtime-secure-04/source/managed_components/espressif__cjson/cJSON'

STUBS = {
    'esp_err.h': '''#pragma once
typedef int esp_err_t;
#define ESP_OK 0
#define ESP_FAIL 1
#define ESP_ERR_INVALID_STATE 2
#define ESP_ERR_NOT_SUPPORTED 3
#define ESP_ERR_INVALID_SIZE 4
#define ESP_ERR_INVALID_ARG 5
#define ESP_ERR_NOT_FOUND 6
''',
    'app_config.h': '#pragma once\ntypedef struct { int unused; } app_config_t;\n',
    'freertos/FreeRTOS.h': '#pragma once\n',
    'freertos/semphr.h': '#pragma once\ntypedef void *SemaphoreHandle_t;\n',
    'freertos/portmacro.h': '''#pragma once
typedef int portMUX_TYPE;
#define portMUX_INITIALIZER_UNLOCKED 0
#define taskENTER_CRITICAL(p) ((void)(p))
#define taskEXIT_CRITICAL(p) ((void)(p))
''',
    'esp_log.h': '''#pragma once
#define ESP_LOGI(...) ((void)0)
#define ESP_LOGW(...) ((void)0)
static inline const char *esp_err_to_name(int err) {(void)err;return "test";}
''',
    'sdkconfig.h': '#pragma once\n#define CONFIG_APP_CLAW_CAP_LUA 1\n',
    'app_fs.h': '#pragma once\nconst char *app_fs_storage_base_path(void);\n',
    'cap_lua.h': '''#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "esp_err.h"
esp_err_t cap_lua_run_script_async(const char *,const char *,uint32_t,const char *,const char *,bool,char *,size_t);
''',
    'esp_timer.h': '#pragma once\n#include <stdint.h>\nint64_t esp_timer_get_time(void);\n',
    'esp_http_server.h': '''#pragma once
#include <stddef.h>
#include "esp_err.h"
typedef void *httpd_handle_t;
typedef int httpd_err_code_t;
typedef struct {int content_len;const char *input;size_t received;const char *type;} httpd_req_t;
typedef struct {const char *uri;int method;esp_err_t (*handler)(httpd_req_t *);} httpd_uri_t;
#define HTTP_GET 0
#define HTTP_POST 1
esp_err_t httpd_resp_set_status(httpd_req_t *,const char *);
esp_err_t httpd_resp_set_hdr(httpd_req_t *,const char *,const char *);
esp_err_t httpd_req_get_hdr_value_str(httpd_req_t *,const char *,char *,size_t);
int httpd_req_recv(httpd_req_t *,char *,size_t);
esp_err_t httpd_register_uri_handler(httpd_handle_t,const httpd_uri_t *);
''',
}

HARNESS = r'''
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <sys/stat.h>
#include "http_server_priv.h"
#include "loom_native_policy.h"
static http_server_ctx_t ctx;
static const char *data_root;
static int status_code, taps, submissions, tap_error, submit_error, routes;
static int restarts;
static int64_t now_us;
static char result[2048];
http_server_ctx_t *http_server_ctx(void) {return &ctx;}
const char *app_fs_storage_base_path(void) {return data_root;}
int64_t esp_timer_get_time(void) {return now_us;}
esp_err_t httpd_resp_set_status(httpd_req_t *r,const char *s) {(void)r;status_code=atoi(s);return 0;}
esp_err_t httpd_resp_set_hdr(httpd_req_t *r,const char *k,const char *v) {(void)r;(void)k;(void)v;return 0;}
esp_err_t httpd_req_get_hdr_value_str(httpd_req_t *r,const char *k,char *v,size_t n) {
    assert(!strcmp(k,"Content-Type")); if (!r->type || strlen(r->type)>=n) return 1;
    strcpy(v,r->type);return 0;
}
int httpd_req_recv(httpd_req_t *r,char *out,size_t n) {
    size_t left=(size_t)r->content_len-r->received; if (n>left)n=left;if(n>3)n=3;
    memcpy(out,r->input+r->received,n);r->received+=n;return (int)n;
}
esp_err_t httpd_register_uri_handler(httpd_handle_t h,const httpd_uri_t *u) {
    (void)h;assert(u->handler);assert(!strcmp(u->uri,routes?"/api/loom/native/control":"/api/loom/native/status"));
    assert(u->method==(routes?HTTP_POST:HTTP_GET));++routes;return 0;
}
esp_err_t http_server_send_json_response(httpd_req_t *r,cJSON *root) {
    (void)r;char *s=cJSON_PrintUnformatted(root);assert(s&&strlen(s)<sizeof(result));strcpy(result,s);
    free(s);cJSON_Delete(root);return 0;
}
esp_err_t cap_lua_run_script_async(const char *p,const char *a,uint32_t timeout,const char *name,
    const char *exclusive,bool replace,char *out,size_t n) {
    char fixed[1024];snprintf(fixed,sizeof(fixed),"%s/loom-os-runtime/bootstrap.lua",data_root);
    assert(!strcmp(p,fixed)&&!a&&!timeout&&!replace&&out&&n==256);
    assert(!strcmp(name,"loom_runtime_bootstrap")&&!strcmp(exclusive,name));++submissions;return submit_error;
}
#include "http_server_loom_native_api.c"
#include "loom_runtime_boot.c"
static int native_status(http_server_native_status_t *s) {
    memset(s,0,sizeof(*s));s->width=480;s->height=480;s->touch_available=true;
    loom_runtime_boot_status(&s->boot_ready,&s->submission_attempted,&s->bootstrap_submitted);return 0;
}
static int native_tap(uint16_t x,uint16_t y,uint16_t ms) {
    assert(x<480&&y<480&&ms>=16&&ms<=250);++taps;return tap_error;
}
static int native_restart(void) {++restarts;return 0;}
static void file(const char *leaf,const char *body) {
    char path[1024];snprintf(path,sizeof(path),"%s/loom-os-runtime/%s",data_root,leaf);
    FILE *f=fopen(path,"wb");assert(f);assert(fwrite(body,1,strlen(body),f)==strlen(body));assert(!fclose(f));
}
static void credential(void) {file("control.json","{\"schema\":1,\"enabled\":true,\"token\":\"aB09\",\"epoch\":1}");}
static int post(const char *body,const char *type) {
    status_code=200;result[0]=0;httpd_req_t r={(int)strlen(body),body,0,type};
    assert(!control_handler(&r));assert(!strstr(result,"aB09")&&!strstr(result,"control.json"));return status_code;
}
static int command(const char *id,const char *action,const char *params) {
    char s[1024];snprintf(s,sizeof(s),"{\"token\":\"aB09\",\"boot_id\":\"0123456789abcdef\",\"id\":\"%s\",\"action\":\"%s\",\"params\":%s}",id,action,params);
    return post(s,"application/json");
}
static void reset_boot(void) {s_attempted=s_ready=s_submit_attempted=s_submitted=false;submissions=submit_error=0;}
static void boot_tests(void) {
    reset_boot();assert(loom_runtime_boot_request_start()==ESP_ERR_INVALID_STATE);assert(!submissions);
    assert(!loom_runtime_boot_start());assert(!submissions);assert(!loom_runtime_boot_request_start());assert(submissions==1);
    assert(loom_runtime_boot_request_start()==ESP_ERR_INVALID_STATE);assert(submissions==1);
    bool ready,attempted,submitted;loom_runtime_boot_status(&ready,&attempted,&submitted);assert(ready&&attempted&&submitted);
    reset_boot();file("autostart.json","{\"schema\":1,\"enabled\":true}");
    assert(!loom_runtime_boot_start()&&submissions==1);assert(loom_runtime_boot_start()==ESP_ERR_INVALID_STATE&&submissions==1);
    reset_boot();submit_error=ESP_FAIL;assert(loom_runtime_boot_start()==ESP_FAIL&&submissions==1);
    assert(loom_runtime_boot_request_start()==ESP_ERR_INVALID_STATE);loom_runtime_boot_status(&ready,&attempted,&submitted);assert(ready&&attempted&&!submitted);
    reset_boot();file("autostart.json","{\"schema\":1,\"enabled\":true,\"path\":\"evil.lua\"}");assert(loom_runtime_boot_start()!=ESP_OK&&!submissions);
    reset_boot();file("autostart.json","{\"schema\":1,\"enabled\":false}");assert(!loom_runtime_boot_start()&&!submissions);
}
static void policy_tests(void) {
    const char *bad[]={"{\"x\":480,\"y\":0}","{\"x\":-1,\"y\":0}","{\"x\":1.5,\"y\":0}",
        "{\"x\":1e999,\"y\":0}","{\"x\":0,\"y\":0,\"hold_ms\":15}","{\"x\":0,\"y\":0,\"hold_ms\":251}",
        "{\"x\":0,\"y\":0,\"repeat\":2}","{\"x\":0,\"x\":1,\"y\":0}","{\"x\":\"1\",\"y\":0}"};
    for (size_t i=0;i<sizeof(bad)/sizeof(bad[0]);++i) assert(command("1","input.tap",bad[i])==400&&!taps);
    assert(command("01","input.tap","{\"x\":0,\"y\":0}")==400);
    assert(command("2147483648","input.tap","{\"x\":0,\"y\":0}")==400);
    assert(command("1","lua.eval","{}")==400&&!submissions);
    assert(command("1","runtime.start","{\"path\":\"evil.lua\"}")==400&&!submissions);
    assert(command("1","input.tap","{\"x\":0,\"y\":479}")==200&&taps==1);
    assert(strstr(result,"injected_not_verified"));
    assert(command("1","input.tap","{\"x\":0,\"y\":479}")==409&&taps==1);
    tap_error=1;assert(command("2","input.tap","{\"x\":479,\"y\":0,\"hold_ms\":250}")==503&&taps==2);
    tap_error=0;assert(command("2","input.tap","{\"x\":0,\"y\":0}")==409&&taps==2);
    assert(post("{} trailing","application/json")==400);assert(post("{}","text/plain")==400);
    const char *stale="{\"token\":\"aB09\",\"id\":\"3\",\"boot_id\":\"deadbeefdeadbeef\",\"action\":\"runtime.start\",\"params\":{}}";
    assert(post(stale,"application/json")==409&&!submissions);
    file("control.json","{\"schema\":1,\"enabled\":false,\"token\":\"aB09\",\"epoch\":2}");assert(command("3","runtime.start","{}")==503&&!submissions);
    credential();assert(command("3","runtime.start","{}")==200&&submissions==1);assert(strstr(result,"submitted_not_ui_ready"));
    assert(command("4","runtime.start","{}")==503&&submissions==1);assert(command("4","runtime.start","{}")==409);
    file("control.json","{\"schema\":1,\"enabled\":true,\"token\":\"aB09\",\"epoch\":2}");
    assert(command("1","input.tap","{\"x\":0,\"y\":0}")==200&&taps==3);
    credential();assert(command("9","input.tap","{\"x\":0,\"y\":0}")==409&&taps==3);
    memset(&s_gate,0,sizeof(s_gate));credential();
    const char *wrong="{\"token\":\"xxxx\",\"id\":\"1\",\"boot_id\":\"0123456789abcdef\",\"action\":\"runtime.start\",\"params\":{}}";
    for(int i=0;i<5;++i)assert(post(wrong,"application/json")==403);
    assert(post(wrong,"application/json")==429);assert(command("10","input.tap","{\"x\":0,\"y\":0}")==429&&taps==3);
    now_us=30000000;assert(command("10","input.tap","{\"x\":0,\"y\":0}")==200&&taps==4);
    assert(command("11","device.restart","{}")==200&&restarts==1);assert(strstr(result,"restart_requested_not_verified"));
    assert(command("11","device.restart","{}")==409&&restarts==1);
}
int main(int argc,char **argv) {
    assert(argc==2);data_root=argv[1];snprintf(ctx.storage_base_path,sizeof(ctx.storage_base_path),"%s",data_root);
    strcpy(ctx.boot_id,"0123456789abcdef");char dir[1024];snprintf(dir,sizeof(dir),"%s/loom-os-runtime",data_root);assert(!mkdir(dir,0700));
    file("bootstrap.lua","-- fixture only\n");credential();
    boot_tests();reset_boot();file("autostart.json","{\"schema\":1,\"enabled\":false}");assert(!loom_runtime_boot_start());
    ctx.services.native_status=native_status;ctx.services.native_tap=native_tap;ctx.services.native_runtime_start=loom_runtime_boot_request_start;
    ctx.services.restart_device=native_restart;
    assert(!http_server_register_loom_native_routes(NULL)&&routes==2);
    httpd_req_t get={0};status_code=200;assert(!status_handler(&get));assert(strstr(result,"status_only_not_ui_health")&&!strstr(result,"token"));
    policy_tests();return 0;
}
'''


class NativeControlTest(unittest.TestCase):
    def test_real_http_policy_boot_and_fixed_paths(self):
        clang = shutil.which('clang')
        self.assertIsNotNone(clang, 'clang required; no silent skip')
        self.assertTrue((CJSON / 'cJSON.c').is_file(), 'pinned build cJSON source required')
        with tempfile.TemporaryDirectory(prefix='loom-native-control-') as tmp:
            folder = Path(tmp)
            for name, body in STUBS.items():
                path = folder / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(body)
            source = folder / 'harness.c'
            source.write_text(HARNESS)
            binary = folder / 'harness'
            subprocess.run([clang,'-std=c11','-Wall','-Wextra','-Werror','-Wno-unused-const-variable',
                            '-I',str(folder),'-I',str(HTTP),'-I',str(HTTP/'include'),'-I',str(MAIN),'-I',str(CJSON),
                            str(source),str(CJSON/'cJSON.c'),'-o',str(binary)],check=True,timeout=25)
            subprocess.run([str(binary),str(folder)],check=True,timeout=5)


class NativeClientTest(unittest.TestCase):
    def test_private_credential_and_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            root.chmod(0o700)
            path = root / 'credential.json'
            path.write_text(json.dumps({'schema':1,'device':loom_native.ORIGIN,'token':'aB09'}))
            path.chmod(0o600)
            self.assertEqual(loom_native.read_credential(path),'aB09')
            path.chmod(0o644)
            with self.assertRaises(ValueError): loom_native.read_credential(path)
            path.chmod(0o600)
            link = root / 'link'
            link.symlink_to(path)
            with self.assertRaises(OSError): loom_native.read_credential(link)
            path.write_text(json.dumps({'schema':1,'device':'http://10.0.0.13','token':'aB09'}))
            with self.assertRaises(ValueError): loom_native.read_credential(path)

    def setup_transport(self, results):
        opener = MagicMock()
        responses = []
        for value in results:
            response = MagicMock()
            response.__enter__.return_value.read.return_value = json.dumps(value).encode()
            responses.append(response)
        opener.open.side_effect = responses
        self.addCleanup(patch.stopall)
        patch.object(loom_native,'read_credential',return_value='aB09').start()
        guard = patch.object(loom_native,'recording_guard').start()
        patch.object(loom_native.urllib.request,'build_opener',return_value=opener).start()
        return opener,guard

    def status(self):
        return {'schema':1,'boot_id':'0123456789abcdef','touch_available':True,'width':480,'height':480,
                'boot_ready':True,'submission_attempted':False}

    def test_tap_get_then_single_post_and_no_secret_output(self):
        opener,guard = self.setup_transport([self.status(),{'id':'7','accepted':True,'completion':'injected_not_verified','token':'do-not-return'}])
        result = loom_native.invoke('credential','live','input.tap','7',{'x':0,'y':479})
        self.assertEqual(opener.open.call_count,2)
        self.assertEqual(guard.call_count,2)
        request = opener.open.call_args.args[0]
        self.assertEqual(json.loads(request.data)['boot_id'],'0123456789abcdef')
        self.assertNotIn('aB09',request.full_url)
        self.assertNotIn('token',result)

    def test_timeout_does_not_retry(self):
        opener,_ = self.setup_transport([self.status()])
        first = opener.open.side_effect
        response = next(first)
        opener.open.side_effect = [response,TimeoutError()]
        with self.assertRaises(TimeoutError):
            loom_native.invoke('credential','live','input.tap','7',{'x':1,'y':2})
        self.assertEqual(opener.open.call_count,2)

    def test_bad_boot_no_post(self):
        state=self.status();state['boot_id']='invalid'
        opener,_=self.setup_transport([state])
        with self.assertRaises(ValueError): loom_native.invoke('credential','live','runtime.start','1')
        self.assertEqual(opener.open.call_count,1)

    def test_already_attempted_no_post(self):
        state=self.status();state['submission_attempted']=True
        opener,_=self.setup_transport([state])
        with self.assertRaises(ValueError): loom_native.invoke('credential','live','runtime.start','1')
        self.assertEqual(opener.open.call_count,1)

    def test_outside_display_no_post(self):
        opener,_=self.setup_transport([self.status()])
        with self.assertRaises(ValueError): loom_native.invoke('credential','live','input.tap','1',{'x':480,'y':0})
        self.assertEqual(opener.open.call_count,1)

    def test_invalid_request_before_reading_credential(self):
        with patch.object(loom_native,'read_credential') as read:
            for action,id_,params in [('eval','1',{}),('runtime.start','01',{}),('input.tap','1',{'x':True,'y':2}),('input.tap','1',{'x':0,'y':0,'loop':True})]:
                with self.assertRaises(ValueError): loom_native.invoke('credential','live',action,id_,params)
            read.assert_not_called()


if __name__ == '__main__':
    unittest.main()
