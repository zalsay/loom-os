"""560 product delta over the exact sealed 556 C overlays and Lua snapshot."""

H = "main/loom_launcher_control.h"
C = "main/loom_launcher_control.inc"
BIND = "main/loom_launcher_control_lua.inc"


def replace(raw, a, b):
    a, b = a.encode(), b.encode()
    if raw.count(a) != 1:
        raise ValueError("missing or ambiguous baseline anchor: " + repr(a))
    return raw.replace(a,b,1)


def native(files):
    files = dict(files)
    def edit(name, a, b):
        files[name] = replace(files[name], a, b)

    edit(H, "LOOM507_REOPEN };", "LOOM507_REOPEN, LOOM560_OPEN_INSTALL };")
    files[H] += b"\nbool loom560_arm_install(void);\nvoid loom560_disarm_install(void);\nvoid loom560_finish_install(bool opened);\n"
    edit(C, "static enum loom506_view loom506_source(unsigned action)", """/* This opt-in is made by the resident owner, never by an Iris request.
 * It is in RAM, single-use, bound to the active physical USB session. */
static uint64_t loom560_arm_until;
static uint32_t loom560_arm_session;

bool loom560_arm_install(void)
{
    esp_iris_status_t status;
    if (esp_iris_get_status(&status) != ESP_OK || !status.started ||
        !status.session_ready || !status.session_id ||
        status.transport != ESP_IRIS_TRANSPORT_KIND_USB) return false;
    const int64_t now = esp_timer_get_time();
    if (now < 0 || now > INT64_MAX - 45000000) return false;
    portENTER_CRITICAL(&loom506_lock);
    const bool allowed = loom506.view == LOOM506_LAUNCHER &&
        loom506.outcome != LOOM506_QUEUED && loom506.outcome != LOOM506_RUNNING;
    if (allowed) {
        loom560_arm_session = status.session_id;
        loom560_arm_until = (uint64_t)now + 45000000;
    }
    portEXIT_CRITICAL(&loom506_lock);
    return allowed;
}

void loom560_disarm_install(void)
{
    portENTER_CRITICAL(&loom506_lock);
    loom560_arm_until = 0;
    loom560_arm_session = 0;
    if (loom506.action == LOOM560_OPEN_INSTALL && loom506.outcome == LOOM506_QUEUED)
        loom506.outcome = LOOM506_VIEW_CHANGED;
    portEXIT_CRITICAL(&loom506_lock);
}

void loom560_finish_install(bool opened)
{
    portENTER_CRITICAL(&loom506_lock);
    if (loom506.action == LOOM560_OPEN_INSTALL && loom506.outcome == LOOM506_RUNNING)
        loom506.outcome = opened ? LOOM506_APPLIED : LOOM506_ACTION_FAILED;
    portEXIT_CRITICAL(&loom506_lock);
}

static enum loom506_view loom506_source(unsigned action)""")
    edit(C, "if (action == LOOM506_EXIT) return LOOM506_LAUNCHER;",
         "if (action == LOOM506_EXIT || action == LOOM560_OPEN_INSTALL) return LOOM506_LAUNCHER;")
    edit(C, "if (loom506.view != view) {", """if (loom506.view != view) {
        loom560_arm_until = 0;
        loom560_arm_session = 0;""")
    edit(C, """if (submit) {
        loom506.ticket++;""", """if (submit && p[1] == LOOM560_OPEN_INSTALL &&
        (!loom560_arm_until || now >= loom560_arm_until || iris.session_id != loom560_arm_session)) {
        portEXIT_CRITICAL(&loom506_lock);
        return ESP_ERR_INVALID_STATE;
    }
    if (submit) {
        /* Successful admission consumes the physical opt-in for any action. */
        loom560_arm_until = 0;
        loom560_arm_session = 0;
        loom506.ticket++;""")
    edit(BIND, "static int loom506_lua_open(lua_State *vm)", """static int loom560_lua_arm(lua_State *vm)
{
    if (!loom506_lua_owner(vm) || !s_resident_launcher.admitted)
        return luaL_error(vm, "Launcher not admitted");
    lua_pushboolean(vm, loom560_arm_install());
    return 1;
}

static int loom560_lua_disarm(lua_State *vm)
{
    if (!loom506_lua_owner(vm) || !s_resident_launcher.admitted)
        return luaL_error(vm, "Launcher not admitted");
    loom560_disarm_install();
    return 0;
}

static int loom560_lua_finish(lua_State *vm)
{
    if (!loom506_lua_owner(vm) || !s_resident_launcher.admitted)
        return luaL_error(vm, "Launcher not admitted");
    luaL_checktype(vm, 1, LUA_TBOOLEAN);
    loom560_finish_install(lua_toboolean(vm, 1));
    return 0;
}

static int loom506_lua_open(lua_State *vm)""")
    edit(BIND, '{"publish_demo", loom508_lua_publish_demo},',
         '{"publish_demo", loom508_lua_publish_demo},\n'
         '        {"arm_install", loom560_lua_arm}, {"disarm_install", loom560_lua_disarm},\n'
         '        {"finish_install", loom560_lua_finish},')
    edit(BIND, "#undef LOOM506_LUA_CONST", """    lua_pushinteger(vm, LOOM560_OPEN_INSTALL);
    lua_setfield(vm, -2, "OPEN_INSTALL");
#undef LOOM506_LUA_CONST""")
    return files


def main_lua(raw):
    raw = replace(raw, "launcher_view = launcher.show(ui, apps.list(), nav, apps, owner and exit_to_idea, voice)",
                  "launcher_view = launcher.show(ui, apps.list(), nav, apps, owner and exit_to_idea, voice, owner)")
    raw = replace(raw, "        if owner and owner.take() == owner.EXIT then", 
                  "        local owner_action = owner and owner.take()\n        if owner and owner_action == owner.EXIT then")
    return replace(raw, "        if launcher_view then launcher_view.step(20) end",
        """        if launcher_view then launcher_view.step(20) end
        if owner and owner.OPEN_INSTALL and owner_action == owner.OPEN_INSTALL then
            -- Local queued navigation wins. No remote install, touch or App launch.
            local opened = not navigation.has_pending() and not app_runtime.current()
                and launcher_view and launcher_view.open_install()
            owner.finish_install(opened == true)
        end""")


def launcher_lua(raw):
    raw = replace(raw, "local function library(ui, nav, apps, exit_to_idea, voice)",
                  "local function library(ui, nav, apps, exit_to_idea, voice, owner)")
    raw = replace(raw, "    local home, details, catalog", """    local home, details, catalog
    local at_home = false
    local show = view.show
    function view.show(spec)
        at_home = false
        return show(spec)
    end""")
    raw = replace(raw, "    catalog = function()\n        local items, err = apps.available()",
        """    catalog = function()
        at_home = false
        if owner and owner.disarm_install then owner.disarm_install() end
        local items, err = apps.available()""")
    raw = replace(raw, 'return view.dialog {title = "Local apps", detail = "No new apps available."}',
                  'view.dialog {title = "Local apps", detail = "No new apps available."}\n            return true')
    raw = replace(raw, """        end, home)
    end
    local function idea_settings()""", """        end, home)
        return true
    end
    function view.open_install()
        if not at_home then return false end
        return catalog() == true
    end
    local function idea_settings()""")
    raw = replace(raw, """        view.show {title = "Settings", rows = {
            {label = "Page motion", enabled = view.motion(), onChange = view.motion},
            {label = "Exit to IDEA Home", onPress = exit_to_idea},
        }, actions = {action("Back", home)}}""", """        if owner and owner.disarm_install then owner.disarm_install() end
        local rows = {
            {label = "Page motion", enabled = view.motion(), onChange = view.motion},
            {label = "Exit to IDEA Home", onPress = exit_to_idea},
        }
        if owner and owner.arm_install then
            rows[3] = {label = "Allow USB Install (45s)", onPress = function()
                if owner.arm_install() then
                    home()
                else
                    view.dialog {title = "USB not ready", detail = "Start the local bridge first."}
                end
            end}
        end
        view.show {title = "Settings", rows = rows, actions = {action("Back", home)}}""")
    raw = replace(raw, """    local function start_voice()
        if not voice""", """    local function start_voice()
        if owner and owner.disarm_install then owner.disarm_install() end
        if not voice""")
    raw = replace(raw, """            card = card, actions = actions}
    end
    local step""", """            card = card, actions = actions}
        at_home = true
    end
    local step""")
    raw = replace(raw, """    function view.close()
        if observing""", """    function view.close()
        if owner and owner.disarm_install then owner.disarm_install() end
        at_home = false
        if observing""")
    raw = replace(raw, "function M.show(ui_state, app_records, nav, apps, exit_to_idea, voice)",
                  "function M.show(ui_state, app_records, nav, apps, exit_to_idea, voice, owner)")
    return replace(raw, "return library(ui_state, nav, apps, exit_to_idea, voice)",
                   "return library(ui_state, nav, apps, exit_to_idea, voice, owner)")
