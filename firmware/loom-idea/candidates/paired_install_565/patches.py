"""A narrowly scoped pairing protocol over the existing resident 562 USB dispatcher."""
from pathlib import Path
import sys

CAND = Path(__file__).resolve().parent
sys.path.insert(0,str(CAND.with_name("install_bridge_560")))
import changes as old
H, C, BIND = old.H, old.C, old.BIND
MAIN = "main/main.c"
TRUST = "main/loom_install_trust.inc"
replace=old.replace


def native(files):
    files=dict(files)
    def edit(name,a,b): files[name]=replace(files[name],a,b)
    edit(H, """bool loom560_arm_install(void);
void loom560_disarm_install(void);
void loom560_finish_install(bool opened);""","""void loom560_finish_install(bool opened);
void l565_cancel(void);
unsigned l565_pair_state(void);
bool l565_pair_begin(void);
bool l565_pair_peek(uint8_t *mark);
bool l565_pair_accept(const uint8_t *mark);
bool l565_revoke(void);""")
    edit(H,"#include <stdbool.h>","#include <stdbool.h>\n#include <stdint.h>")
    c=files[C].decode()
    start=c.index("/* This opt-in is made by the resident owner")
    finish=c.index("void loom560_finish_install",start)
    files[C]=(c[:start]+c[finish:]).encode()
    edit(C,"        loom560_arm_until = 0;\n        loom560_arm_session = 0;\n        loom506.view = view;", "        loom506.view = view;")
    edit(C,"static esp_err_t loom506_rpc(", '#include "loom_install_trust.inc"\n\nstatic esp_err_t loom506_rpc(')
    edit(C,"    if (capacity < LOOM506_REPLY_BYTES ||", """    if (request->payload && request->payload_size>=2 && request->payload[0]==2)
        return l565_rpc(request->payload,request->payload_size,out,capacity,size);
    if (capacity < LOOM506_REPLY_BYTES ||""")
    edit(C,"(loom506_source(p[1]) == LOOM506_OFF || p[2] || p[3])",
         "(p[1]==LOOM560_OPEN_INSTALL || loom506_source(p[1]) == LOOM506_OFF || p[2] || p[3])")
    c=files[C].decode()
    start=c.index("    if (submit && p[1] == LOOM560_OPEN_INSTALL")
    end=c.index("        loom506.ticket++;",start)
    files[C]=(c[:start]+"    if (submit) {\n"+c[end:]).encode()
    edit(MAIN,"void app_main(void)\n{", "void app_main(void)\n{\n    l565_init();")
    files[TRUST]=(CAND/"loom_install_trust.inc").read_bytes()
    b=files[BIND].decode()
    start=b.index("static int loom560_lua_arm")
    end=b.index("static int loom560_lua_finish",start)
    funcs='''static bool l565_owner(lua_State *vm)
{
    return loom506_lua_owner(vm) && s_resident_launcher.admitted;
}
static int l565_lua_begin(lua_State *vm)
{
    if (!l565_owner(vm)) return luaL_error(vm, "Launcher not admitted");
    lua_pushboolean(vm,l565_pair_begin()); return 1;
}
static int l565_lua_cancel(lua_State *vm)
{
    if (!l565_owner(vm)) return luaL_error(vm, "Launcher not admitted");
    l565_cancel(); return 0;
}
static int l565_lua_state(lua_State *vm)
{
    if (!l565_owner(vm)) return luaL_error(vm, "Launcher not admitted");
    lua_pushinteger(vm,l565_pair_state()); return 1;
}
static int l565_lua_peek(lua_State *vm)
{
    if (!l565_owner(vm)) return luaL_error(vm, "Launcher not admitted");
    uint8_t mark[12];
    if (l565_pair_peek(mark)) lua_pushlstring(vm,(const char *)mark,sizeof(mark));
    else lua_pushnil(vm);
    return 1;
}
static int l565_lua_accept(lua_State *vm)
{
    if (!l565_owner(vm)) return luaL_error(vm, "Launcher not admitted");
    size_t len=0;
    const char *mark=luaL_checklstring(vm,1,&len);
    lua_pushboolean(vm,len==12 && l565_pair_accept((const uint8_t *)mark)); return 1;
}
static int l565_lua_revoke(lua_State *vm)
{
    if (!l565_owner(vm)) return luaL_error(vm, "Launcher not admitted");
    lua_pushboolean(vm,l565_revoke()); return 1;
}

'''
    files[BIND]=(b[:start]+funcs+b[end:]).encode()
    edit(BIND,'{"arm_install", loom560_lua_arm}, {"disarm_install", loom560_lua_disarm},',
         '''{"pair_install_state", l565_lua_state}, {"pair_install_begin", l565_lua_begin},
        {"pair_install_peek", l565_lua_peek}, {"pair_install_accept", l565_lua_accept},
        {"pair_install_revoke", l565_lua_revoke}, {"disarm_install", l565_lua_cancel},''')
    return files


def launcher(raw):
    return replace(raw, '''        if owner and owner.arm_install then
            rows[3] = {label = "Allow USB Install (45s)", onPress = function()
                if owner.arm_install() then
                    home()
                else
                    view.dialog {title = "USB not ready", detail = "Start the local bridge first."}
                end
            end}
        end''','''        if owner and owner.pair_install_state then
            local state = owner.pair_install_state()
            local function untrust()
                view.show {title = "Forget Mac?", rows = {{label = "Stops USB Install access", value = ""}},
                    actions = {action("Cancel", idea_settings), action("Forget", function()
                        if owner.pair_install_revoke() then idea_settings()
                        else view.dialog {title = "Could not save", detail = "USB off until reboot."} end
                    end)}}
            end
            local function begin_pair()
                if not owner.pair_install_begin() then
                    return view.dialog {title = "USB not ready", detail = "Start the Mac pairing tool first."}
                end
                local show_request
                local function prompt(missing)
                    view.show {title = "Pair Mac",
                        rows = {{label = missing and "Waiting for Mac request" or "Send the request on Mac", value = ""}},
                        actions = {action("Cancel", idea_settings), action("Check", show_request)}}
                end
                show_request = function()
                    local key_mark = owner.pair_install_peek()
                    if not key_mark then return prompt(true) end
                    local hex = key_mark:gsub(".", function(c) return ("%02X"):format(c:byte()) end)
                    view.show {title = "Compare code",
                        rows = {{label = hex:sub(1, 8), value = ""}, {label = hex:sub(9, 16), value = ""},
                            {label = hex:sub(17, 24), value = ""}},
                        actions = {action("Cancel", idea_settings), action("Trust Mac", function()
                            if owner.pair_install_accept(key_mark) then home()
                            else
                                owner.disarm_install()
                                view.dialog {title = "Pairing not saved", detail = "Try pairing again later."}
                            end
                        end)}}
                end
                prompt(false)
            end
            if state == 1 then rows[3] = {label = "Pair Mac for Install", onPress = begin_pair}
            elseif state == 2 then rows[3] = {label = "Forget paired Mac", onPress = untrust}
            else rows[3] = {label = "USB Install unavailable", value = "Off"} end
        end''')


def entry(raw):
    return replace(raw, "    require_touch = true,\n})", """    require_touch = true,
    -- IDEA/Loom only: preserve the status title and its layout, not the color strip.
    system_bar_background = not owner,
    bg_color = owner and "#000000" or nil,
})""")


def runtime(raw):
    raw=replace(raw,'        bg_color = options.system_bar_color or "#182028",',
        '''        bg_color = options.system_bar_color or "#182028",
        bg_opa = options.system_bar_background == false and 0 or 255,''')
    raw=replace(raw,'        system_bar = system_bar,',
        '''        system_bar = system_bar,
        system_bar_background = options.system_bar_background ~= false,
        fixed_background = options.system_bar_background == false and options.bg_color or nil,''')
    raw=replace(raw,'bg_color = light and "#f5f7fa" or "#101418"',
        'bg_color = state.fixed_background or (light and "#f5f7fa" or "#101418")')
    return replace(raw,'text_color = light and "#142638" or "#ffffff"',
        'text_color = light and not state.fixed_background and "#142638" or "#ffffff"')
