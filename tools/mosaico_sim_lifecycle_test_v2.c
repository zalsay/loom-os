/* Real LVGL + actual simulator compatibility layer, compiled to WASM/Node.
 * No mock lv_obj, skipped deinit, log suppression, production storage or board.
 * Include the implementation only to inspect service-owned static state. */
#include <assert.h>
#include <malloc.h>
#include <lauxlib.h>
#include <lualib.h>
#include SIM_COMPAT_SOURCE

extern int luaopen_lvgl(lua_State *L);
extern void lua_lvgl_exit_cleanup(lua_State *L);

static int cleaned;
static lv_obj_t *root;
static lv_obj_t *expected_active;

static void cleanup(display_service_session_handle_t session, void *ctx)
{
    assert(display_service_session_is_valid(session));
    assert(ctx == &cleaned);
    if (expected_active) {
        assert(lv_display_get_screen_active(display_service_session_display(session)) == expected_active);
    }
    if (root) {
        lv_obj_delete(root);
        root = NULL;
    }
    cleaned++;
}

static display_service_session_handle_t open_session(display_service_mode_t mode, uint32_t flags)
{
    display_service_session_handle_t session = NULL;
    display_service_session_config_t cfg = {
        .owner_name = "lifecycle-test", .mode = mode, .flags = flags,
        .cleanup_cb = cleanup, .user_ctx = &cleaned,
    };
    assert(display_service_open(&cfg, &session) == ESP_OK);
    assert(display_service_session_is_valid(session));
    return session;
}

static void one_cycle(void)
{
    display_service_session_handle_t session = open_session(DISPLAY_SERVICE_MODE_EXCLUSIVE_LVGL,
        DISPLAY_SERVICE_SESSION_FLAG_RESTORE_DEFAULT_ON_RELEASE);
    lv_display_t *display = display_service_session_display(session);
    expected_active = lv_display_get_screen_active(display);
    assert(expected_active && lv_obj_is_valid(expected_active));
    root = lv_obj_create(NULL);
    assert(display_service_session_load_screen(session, root) == ESP_OK);
    assert(lv_display_get_screen_active(display) == root);
    assert(display_service_close(session) == ESP_OK);
    assert(!display_service_session_is_valid(session));
    assert(!root && lv_obj_is_valid(expected_active));
    assert(lv_display_get_screen_active(display) == expected_active);
    assert(display_service_close(session) == ESP_ERR_INVALID_ARG);
    display_service_stop();
    assert(!display_service_is_started() && !s_display_service_display && !s_display_service_input);
#ifndef BASELINE
    assert(!s_display_service_default_screen);
#endif
    expected_active = NULL;
}

#ifndef BASELINE
static void lua_cycle(int fail)
{
    lua_State *L = luaL_newstate();
    assert(L);
    luaL_openlibs(L);
    luaL_requiref(L, "lvgl", luaopen_lvgl, 1);
    lua_pop(L, 1);
    const char *script = fail ?
        "local lv=require('lvgl'); assert(lv.init()); local s=lv.create_screen(); s:load(); error('EXPECTED_EXIT')" :
        "local lv=require('lvgl'); for i=1,3 do assert(lv.init()); local s=lv.create_screen(); "
        "lv.label(s,{text='cycle'}); lv.button(s,{text='test'}):on('clicked',function() end); "
        "s:load(); assert(lv.deinit()); assert(lv.deinit()); end; assert(lv.init()); "
        "local s=lv.create_screen(); lv.label(s,{text='exit cleanup'}); s:load()";
    /* luaL_dostring uses logical OR, so it collapses all errors to 1.
     * Preserve the actual Lua status; do not weaken the error assertion. */
    int rc = luaL_loadstring(L, script);
    if (rc == LUA_OK) rc = lua_pcall(L, 0, LUA_MULTRET, 0);
    if (fail) {
        assert(rc == LUA_ERRRUN && strstr(lua_tostring(L, -1), "EXPECTED_EXIT"));
    } else {
        if (rc != LUA_OK) fprintf(stderr, "unexpected Lua error: %s\n", lua_tostring(L, -1));
        assert(rc == LUA_OK);
    }
    assert(s_display_session.active);
    lua_lvgl_exit_cleanup(L);
    assert(!s_display_session.active);
    assert(lv_display_get_screen_active(s_display_service_display) == s_display_service_default_screen);
    lua_close(L);
    display_service_stop();
}
#endif

int main(void)
{
    assert(display_service_close(NULL) == ESP_ERR_INVALID_ARG);
    assert(display_service_open(NULL, NULL) == ESP_ERR_INVALID_ARG);
#ifdef BASELINE
    /* A/B negative control: unpatched upstream must fail the same restore
     * assertion, before cleanup can conceal the faulty active-screen state. */
    one_cycle();
    return 99;
#else
    for (int i = 0; i < 5; ++i) one_cycle();
    size_t before = mallinfo().uordblks;
    for (int i = 0; i < 100; ++i) one_cycle();
    size_t after = mallinfo().uordblks;
    assert(before == after); /* Warm-up done; no live allocation growth. */
    printf("LIFECYCLE_REPEAT_105_PASS heap=%zu/%zu cleanup=%d\n", before, after, cleaned);

    display_service_session_handle_t session = open_session(DISPLAY_SERVICE_MODE_EXCLUSIVE_RAW,
        DISPLAY_SERVICE_SESSION_FLAG_RESTORE_DEFAULT_ON_RELEASE);
    assert(!display_service_is_started() && !display_service_session_display(session));
    assert(display_service_close(session) == ESP_OK);
    assert(!display_service_is_started() && !s_display_service_display);
    puts("LIFECYCLE_RAW_PASS");

    session = open_session(DISPLAY_SERVICE_MODE_SHARED_LVGL, 0);
    lv_display_t *display = display_service_session_display(session);
    lv_obj_t *original = lv_display_get_screen_active(display);
    lv_obj_t *other = lv_obj_create(NULL);
    assert(display_service_session_load_screen(session, other) == ESP_OK);
    expected_active = other;
    assert(display_service_close(session) == ESP_OK);
    assert(lv_display_get_screen_active(display) == other); /* Flag respected. */
    lv_screen_load(original); lv_obj_delete(other); display_service_stop();
    expected_active = NULL;
    puts("LIFECYCLE_NO_RESTORE_FLAG_PASS");

    /* Absent/deleted service-owned default is not a license to create a
     * leaked fallback. Keep a valid client screen for an orderly stop. */
    for (int deleted = 0; deleted < 2; ++deleted) {
        session = open_session(DISPLAY_SERVICE_MODE_EXCLUSIVE_LVGL,
            DISPLAY_SERVICE_SESSION_FLAG_RESTORE_DEFAULT_ON_RELEASE);
        display = display_service_session_display(session);
        original = lv_display_get_screen_active(display);
        other = lv_obj_create(NULL);
        assert(display_service_session_load_screen(session, other) == ESP_OK);
        if (deleted) lv_obj_delete(original);
        else s_display_service_default_screen = NULL;
        expected_active = other;
        assert(display_service_close(session) == ESP_OK);
        assert(lv_display_get_screen_active(display) == other);
        display_service_stop();
        assert(!s_display_service_default_screen);
        expected_active = NULL;
    }
    puts("LIFECYCLE_MISSING_DEFAULT_PASS");

    session = open_session(DISPLAY_SERVICE_MODE_EXCLUSIVE_LVGL,
        DISPLAY_SERVICE_SESSION_FLAG_RESTORE_DEFAULT_ON_RELEASE);
    expected_active = lv_display_get_screen_active(display_service_session_display(session));
    root = lv_obj_create(NULL);
    assert(display_service_session_load_screen(session, root) == ESP_OK);
    int previous = cleaned;
    display_service_stop(); /* Active session must close before display delete. */
    assert(cleaned == previous + 1 && !root && !s_display_service_default_screen);
    expected_active = NULL;
    display_service_stop();
    assert(cleaned == previous + 1);
    puts("LIFECYCLE_ACTIVE_STOP_AND_DOUBLE_STOP_PASS");
    one_cycle();
    for (int i = 0; i < 5; ++i) { lua_cycle(0); lua_cycle(1); }
    before = mallinfo().uordblks;
    for (int i = 0; i < 25; ++i) { lua_cycle(0); lua_cycle(1); }
    after = mallinfo().uordblks;
    assert(before == after);
    printf("LIFECYCLE_REAL_LUA_REPEAT_PASS normal=30 error=30 heap=%zu/%zu\n", before, after);
    puts("LIFECYCLE_ALL_PASS");
    return 0;
#endif
}
