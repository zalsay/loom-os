"""643: keep the STA listener independent of UI and multiplex active App handlers."""
import gzip, inspect, json, shutil, sys, types, zlib
from pathlib import Path
from hashlib import sha256

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.with_name('voice_641')))
import build_voice as voice
from build_voice import once,patch,FORM,home,assets
OUT=voice.OUT.with_name('loom643')
BASE=home.ARCHIVE/'2026-12-20-ep04-idea-641-voice-asr'
CHANGED=['api/network.lua','main.lua']

def extract():
    modules=voice.extract()
    packed=(BASE/'loom_system.bin').read_bytes()
    assert sha256(packed).hexdigest()=='9a9e85e26b2cc086d58e7051d41f21c2fa9136cfdcbe220859f090c9e122ee4e'
    assert zlib.decompress(packed,-15)==b''.join(modules.values())
    net=once(modules['api/network.lua'].decode(),'local M = {}','local M = {}\n'+(HERE/'routes.lua').read_text())
    modules['api/network.lua']=once(net,'    return api','    extend(api, record, resources)\n    return api').encode()
    lua=once(modules['main.lua'].decode(),'local http_control = require("core.http_control")',
             'local http_control = require("core.http_control")\nlocal app_http = require("api.network")\napp_http.attach_http(owner)')
    modules['main.lua']=once(lua,'        agent_runtime.poll()','        agent_runtime.poll()\n        app_http.poll_http()').encode()
    return modules

def wifi(main):
    path=main/'wifi.inc'
    s=assets.span(path.read_text(),'static void w629_page(', 'static bool w629_submit(','''/* Socket work belongs to this worker, never the LVGL or IP event thread. */
static void w629_web(void) {
    bool up=atomic_load(&m575_lease);
    bool ready=up && loom_config_static_sta_ready(m575_station)==ESP_OK;
    if(!up || !atomic_load(&m575_lease)) {
        (void)loom_config_static_sta_lost();
        ready=false;
    }
    atomic_store(&w629_web_ready,ready);
}

''')
    path.write_text('#include "bridge.h"\n'+s)
    patch(path,[
        ('w629_web_requested,w629_web_ready','w629_web_ready'),
        (' W629_PAGE=4,',''),
        ('        atomic_store(&w629_web_ready,false);','        h643_offline();\n        atomic_store(&w629_web_ready,false);'),
        ('events & (W629_LINK|W629_PAGE)','(events & W629_LINK) || (atomic_load(&m575_lease) && !atomic_load(&w629_web_ready))'),
        ('    if(!s->configured || !s->due || atomic_load(&m575_lease)) return portMAX_DELAY;',
         '''    if(atomic_load(&m575_lease)) return atomic_load(&w629_web_ready)?portMAX_DELAY:pdMS_TO_TICKS(5000);
    if(!s->configured || !s->due) return portMAX_DELAY;''')])

def ui(main):
    patch(main/'ui_575.inc',[
        ('        w629_page(true);\n',''),('        if(u->page==M575_WIFI) w629_page(false);\n',''),
        ('static void m575_update_address(', '#include "bridge.h"\nstatic void m575_update_address('),
        ('    uint32_t storage_started, shown_ipv4;', '    uint32_t storage_started, shown_ipv4;\n    lv_obj_t *web_code;'),
        ('"Wi-Fi connected."','"Wi-Fi connected. Starting HTTP..."'),
        ('    if(addr && !atomic_load(&w629_web_ready)) {','''    if((!addr || !atomic_load(&w629_web_ready)) && u->shown_ipv4)
        lv_label_set_text(u->web_code,"");
    if(addr && !atomic_load(&w629_web_ready)) {'''),
        ('    if(addr) lv_label_set_text_fmt(u->status,','''    if(addr) lv_label_set_text_fmt(u->web_code,"Code %u",h643_code());
    if(addr) lv_label_set_text_fmt(u->status,'''),
        ('?"Wi-Fi setup":u->asr?', '?"Wi-Fi":u->asr?'),
        ('    bool wifi=u->page==M575_WIFI;\n    if(!wifi && !u->storage', '''    bool wifi=u->page==M575_WIFI;
    if(wifi) u->web_code=m603_label(u->box,240,30,208,&lv_font_montserrat_24,L603_INK,"");
    if(!wifi && !u->storage''')])

def route(main):
    raw=(BASE/'config.html').read_bytes()
    assert sha256(raw).hexdigest()=='654884bf98f85af49ec3c633ae8aa6f6830fb2b59b62766e03657dc6a6b512c9'
    form='<form action="/loom/config" method="post" autocomplete="off">'
    assert raw.count(form.encode())==2
    raw=raw.replace(form.encode(),(form+'''
<label>Device code (Tools &gt; Wi-Fi)<input type="password" name="c" required inputmode="numeric" pattern="[0-9]{8}" maxlength="8" autocomplete="off" placeholder="8 digits on the device"></label>''').encode())
    (OUT/'config.html').write_bytes(raw)
    (main/'public_config_page_571.h').write_text('#define LOOM_CFG_PUBLIC_GZIP 1\nstatic const unsigned char loom_public_config_page[]={'+
            ','.join(map(str,gzip.compress(raw,mtime=0)))+'};\n')
    for name in ['gateway.inc','bridge.h','bridge.inc']:
        shutil.copyfile(HERE/name,main/name)
    path=main/'sta_static.c'
    shutil.copyfile(FORM/'sta_static_606.c',path)
    patch(path,[
        ('No HTTPS, no auth,','Plain HTTP, per-boot write code,'),
        ('static uint32_t live_addr;', 'static uint32_t live_addr;\n#include "gateway.inc"'),
        ('    return httpd_resp_send(req, req->method', '''    if(httpd_resp_set_hdr(req,"Content-Security-Policy","frame-ancestors 'none'; base-uri 'none'; form-action 'self'")!=ESP_OK ||
       httpd_resp_set_hdr(req,"X-Content-Type-Options","nosniff")!=ESP_OK) return ESP_FAIL;
    return httpd_resp_send(req, req->method'''),
        ('n > LOOM_CONFIG_FORM_MAX','n > LOOM_CONFIG_FORM_MAX+11'),
        ('result = loom_form_submit(body, n);','result = h643_config(body, n);'),
        ('    case L606_SAVED:', '''    case -403:
        status = "403 Forbidden"; msg = "Check the code on the device under Tools &gt; Wi-Fi."; break;
    case -429:
        status = "429 Too Many Requests"; msg = "Wait 30 seconds before trying again."; break;
    case L606_SAVED:'''),
        ('    char reply[144];','    if(httpd_resp_set_hdr(req,"Cache-Control","no-store")!=ESP_OK) return ESP_FAIL;\n    char reply[144];'),
        ('atomic_store_explicit(&ready, false, memory_order_release);','h643_offline();'),
        ('opts.max_uri_handlers = 4;', 'opts.max_uri_handlers = 5;\n    opts.lru_purge_enable = true;'),
        ('opts.uri_match_fn = NULL;', 'opts.uri_match_fn = httpd_uri_match_wildcard;'),
        ('    if (err == ESP_OK) err = httpd_register_uri_handler(listener, &post);','''    if (err == ESP_OK) err = httpd_register_uri_handler(listener, &post);
    const httpd_uri_t read_app = {.uri=H643_BASE "*",.method=HTTP_GET,.handler=h643_handle};
    const httpd_uri_t write_app = {.uri=H643_BASE "*",.method=HTTP_POST,.handler=h643_handle};
    if (err == ESP_OK) err = httpd_register_uri_handler(listener, &read_app);
    if (err == ESP_OK) err = httpd_register_uri_handler(listener, &write_app);'''),
        ('    live_addr = lease.ip.addr;','    live_addr = lease.ip.addr;\n    if(!h643_code()) atomic_store(&write_code,10000000u+esp_random()%90000000u);')])

def prepare(main):
    types.FunctionType(home.prepare.__code__,dict(vars(home),OUT=OUT,extract=extract))(main)
    voice.storage(main)
    voice.agent(main)
    voice.ui(main)
    route(main)
    wifi(main)
    ui(main)
    patch(main/'loom_launcher_control_lua.inc',[
        ('#include "ui_575.inc"','#include "ui_575.inc"\n#include "bridge.inc"'),
        ('        {"take", loom506_lua_take}', '''        {"http_routes",h643_lua_routes},{"http_take",h643_lua_take},{"http_reply",h643_lua_reply},
        {"take", loom506_lua_take}''')])
    patch(main/'loom_launcher_runner.inc',[
        ('    s_resident_launcher.admitted = false;', '    h643_routes(false);\n    s_resident_launcher.admitted = false;')])

def build():
    src=inspect.getsource(voice.build).replace('641','643').replace('base=639','base=641').replace('speech-profile-dev-643','speech-profile-dev-641')
    scope=dict(vars(voice),prepare=prepare,extract=extract,OUT=OUT,CHANGED=CHANGED)
    exec(src,scope)
    scope['build']()
    data=(OUT/'loom_app.bin').read_bytes()
    for s in (b'/loom/apps/',b'http_take',b'Code %u',b'X-Loom-App'): assert s in data,s
    meta=OUT/'BUILD.json'
    doc=json.loads(meta.read_text())
    doc.update(resident_http=dict(interface='WIFI_STA_DEF',port=80,config='/loom/config',
        save='8 digit device code',apps='/loom/apps/<id>/<name>',retry_seconds=5))
    meta.write_text(json.dumps(doc,indent=2)+'\n')
    print('PASS resident HTTP, config and App bridge')

if __name__=='__main__': build()
