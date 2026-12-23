"""Host LVGL: real setup layout and navigation, synthetic IP lease and code."""
import inspect, shutil, types
from resident import HERE, OUT, ui, patch, once, extract
import preview641 as old

def bridge(work):
    c=old.bridge(work)
    main=c.parent
    ui(main)
    shutil.copyfile(HERE/'bridge.h',main/'bridge.h')
    patch(c,[
        ('#define IP2STR(p) 0,0,0,0','#define IP2STR(p) 192,0,2,10'),
        ('(void)net; (void)ip; return -1;', '(void)net; ip->ip.addr=1; return 0;'),
        ('static int open_setup(lua_State *L) {','''unsigned h643_code(void) { return 12345678; }
static int open_setup(lua_State *L) {
    m575_lease=true;
    m575_station=&m575_lease;
    w629_web_ready=true;'''),
        ('static int verify_save(lua_State *L) {','''static int verify_code(lua_State *L) {
    assert(!strcmp(lv_label_get_text(m575_ui->web_code),"Code 12345678"));
    assert(!strcmp(lv_label_get_text(m575_ui->status),"http://192.0.2.10/loom/config"));
    w629_web_ready=false; m575_update_address(NULL);
    assert(!*lv_label_get_text(m575_ui->web_code));
    w629_web_ready=true; m575_update_address(NULL);
    assert(!strcmp(lv_label_get_text(m575_ui->web_code),"Code 12345678"));
    return 0;
}
static int verify_save(lua_State *L) {'''),
        ('{"verify_save",verify_save}', '{"verify_code",verify_code},{"verify_save",verify_save}')])
    return c

if __name__=='__main__':
    src=once(inspect.getsource(old.exercise),'    if i==1 then','    if i==0 then wait(12);lv.verify_code();wait(4);lv.capture("wifi.ppm") end\n    if i==1 then')
    scope=dict(vars(old),OUT=OUT,extract=extract)
    exec(src,scope)
    types.FunctionType(old.preview.test.__code__,dict(vars(old.preview),bridge=bridge,exercise=scope['exercise'],OUT=OUT))()
