/* Included inside the frozen lua_lvgl_runtime.c. Reuse its real widget,
 * event, font and unref teardown without going through DisplayService close. */
#include "loom_borrow_lvgl.h"

static struct {
    lua_State *vm;
    display_service_session_handle_t session;
    TaskHandle_t task;
    bool mounted;
} s_loom_borrow;

static bool borrowed_here(lua_State *vm)
{
    return vm && s_loom_borrow.vm == vm && s_loom_borrow.task == xTaskGetCurrentTaskHandle();
}

esp_err_t loom_borrow_lvgl_bind(lua_State *vm, display_service_session_handle_t session)
{
    TaskHandle_t task = xTaskGetCurrentTaskHandle();
    if (!vm || !session || !task) return ESP_ERR_INVALID_ARG;
    if (s_loom_borrow.vm) return ESP_ERR_INVALID_STATE;
    s_loom_borrow.vm = vm;
    s_loom_borrow.session = session;
    s_loom_borrow.task = task;
    return ESP_OK;
}

static int borrowed_init(lua_State *vm)
{
    if (!borrowed_here(vm) || s_loom_borrow.mounted)
        return luaL_error(vm, "invalid Launcher display borrow");
    esp_err_t error = lua_lvgl_lock();
    if (error != ESP_OK) return lua_lvgl_error_esp(vm, "borrow lock", error);

    display_service_session_handle_t session = s_loom_borrow.session;
    lv_display_t *display = display_service_session_display(session);
    if (!display || s_lvgl.runtime_initialized || s_lvgl.runtime_owner ||
            s_lvgl.display_session || s_lvgl.root_screen || s_lvgl.records ||
            s_lvgl.event_queue_head || s_lvgl.event_queue_tail ||
            s_lvgl.pending_unrefs || s_lvgl.fonts || s_lvgl.draw_buf) {
        lua_lvgl_unlock();
        return luaL_error(vm, "borrowed display or Lua owner unavailable");
    }

    lv_display_t *previous = lv_display_get_default();
    lv_display_set_default(display);
    lv_obj_t *root = lv_obj_create(NULL);
    lv_display_set_default(previous);
    error = root ? display_service_session_load_screen_locked(session, root) : ESP_ERR_NO_MEM;
    if (error != ESP_OK) {
        if (root) lv_obj_delete(root);
        lua_lvgl_unlock();
        return lua_lvgl_error_esp(vm, "borrow load", error);
    }
    s_lvgl.display_session = session;
    s_lvgl.width = lv_display_get_horizontal_resolution(display);
    s_lvgl.height = lv_display_get_vertical_resolution(display);
    s_lvgl.display = display;
    s_lvgl.root_screen = root;
    s_lvgl.runtime_owner = vm;
    s_lvgl.runtime_initialized = true;
    s_lvgl.task_stop = false;
    s_loom_borrow.mounted = true;
    lua_lvgl_unlock();
    lua_pushboolean(vm, 1);
    return 1;
}

static int borrowed_screen(lua_State *vm)
{
    if (!borrowed_here(vm) || !s_loom_borrow.mounted)
        return luaL_error(vm, "Launcher screen is not mounted");
    esp_err_t error = lua_lvgl_lock();
    if (error != ESP_OK) return lua_lvgl_error_esp(vm, "borrow screen lock", error);
    lv_obj_t *root = s_lvgl.root_screen;
    const bool pushed = s_lvgl.runtime_initialized && s_lvgl.runtime_owner == vm &&
        s_lvgl.display && lv_display_get_screen_active(s_lvgl.display) == root &&
        root && lua_lvgl_push_obj_ex(vm, root, LUA_LVGL_OBJ_SCREEN, false);
    lua_lvgl_unlock();
    if (!pushed) return luaL_error(vm, "borrowed root unavailable");
    return 1;
}

static int borrowed_deinit(lua_State *vm)
{
    /* A partial Lua init may ask for deinit. Only the outer native frame
     * may perform it, after every Lua callback has returned. */
    return luaL_error(vm, "Launcher cleanup deferred to native owner");
}

int loom_borrow_lvgl_open(lua_State *vm)
{
    if (!borrowed_here(vm)) return luaL_error(vm, "Launcher display not bound");
    luaopen_lvgl(vm);
    lua_newtable(vm);
    static const char *const functions[] = {"container", "label", "button", "process_events"};
    for (size_t i = 0; i < sizeof(functions) / sizeof(functions[0]); ++i) {
        lua_getfield(vm, -2, functions[i]);
        if (!lua_iscfunction(vm, -1)) return luaL_error(vm, "missing Launcher LVGL function");
        lua_setfield(vm, -2, functions[i]);
    }
    lua_pushcfunction(vm, borrowed_init);
    lua_setfield(vm, -2, "init");
    lua_pushcfunction(vm, borrowed_screen);
    lua_setfield(vm, -2, "screen");
    lua_pushcfunction(vm, borrowed_deinit);
    lua_setfield(vm, -2, "deinit");
    return 1;
}

esp_err_t loom_borrow_lvgl_release_locked(lua_State *vm,
    display_service_session_handle_t session, lv_obj_t *parking)
{
    if (!borrowed_here(vm) || !session || session != s_loom_borrow.session || !parking)
        return ESP_ERR_INVALID_STATE;
    if (s_lvgl.mutex && xSemaphoreTake(s_lvgl.mutex, 0) != pdTRUE)
        return ESP_ERR_TIMEOUT;

    esp_err_t result = ESP_ERR_INVALID_STATE;
    lv_display_t *display = display_service_session_display(session);
    if (display && lv_obj_get_display(parking) == display) {
        lv_obj_t *active = lv_display_get_screen_active(display);
        if (!s_loom_borrow.mounted) {
            if (active == parking && !s_lvgl.runtime_owner && !s_lvgl.runtime_initialized &&
                    !s_lvgl.display_session && !s_lvgl.root_screen && !s_lvgl.records &&
                    !s_lvgl.event_queue_head && !s_lvgl.event_queue_tail &&
                    !s_lvgl.pending_unrefs && !s_lvgl.fonts && !s_lvgl.draw_buf)
                result = ESP_OK;
        } else if (s_lvgl.mutex && s_lvgl.display == display &&
                s_lvgl.display_session == session && s_lvgl.runtime_owner == vm &&
                s_lvgl.root_screen && s_lvgl.root_screen != parking &&
                (active == s_lvgl.root_screen || active == parking)) {
            result = display_service_session_load_screen_locked(session, parking);
            if (result == ESP_OK && lv_display_get_screen_active(display) == parking) {
                /* Delete the old root off-screen, while vm and both locks
                 * are still alive. The real release drains queued callbacks. */
                lua_lvgl_release_runtime_locked();
                s_lvgl.display_session = NULL;
                if (s_lvgl.runtime_owner || s_lvgl.root_screen || s_lvgl.records ||
                        s_lvgl.event_queue_head || s_lvgl.event_queue_tail ||
                        s_lvgl.pending_unrefs || s_lvgl.fonts || s_lvgl.draw_buf)
                    result = ESP_ERR_INVALID_STATE;
            } else if (result == ESP_OK) {
                result = ESP_ERR_INVALID_STATE;
            }
        }
    }
    if (s_lvgl.mutex) xSemaphoreGive(s_lvgl.mutex);
    if (result == ESP_OK) {
        s_loom_borrow.vm = NULL;
        s_loom_borrow.session = NULL;
        s_loom_borrow.task = NULL;
        s_loom_borrow.mounted = false;
    }
    return result;
}
