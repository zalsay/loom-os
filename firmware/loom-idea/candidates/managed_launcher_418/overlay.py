"""Generate isolated sources only; anchors must match the pinned predecessor."""


def change(src, old, new):
    if src.count(old) != 1:
        raise ValueError(f"non-unique overlay anchor: {old[:100]!r}")
    return src.replace(old, new, 1)


def cap_runtime(src):
    src = '#include "event_witness.h"\n' + src
    src = change(src, "    status = luaL_dofile(L, path);", """    status = luaL_loadfile(L, path);
    if (status == LUA_OK) {
        loom418_file_loaded(L, path, job_id);
        status = lua_pcall(L, 0, LUA_MULTRET, 0);
    }""")
    return change(src, "cleanup_full:\n", "cleanup_full:\n    loom418_file_leaving(L);\n")


def launcher(src):
    src = '#include "event_witness.h"\n' + src
    src = change(src, "    if (stage == 0) {", """    if (stage == 0) {
        loom418_launcher_renderable(L);""")
    src = change(src, "    char response[384] = {0};", """    if (!loom418_trial_expected()) return ESP_ERR_INVALID_STATE;
    char response[384] = {0};""")
    return change(src, '    ESP_LOGI(TAG, "startup job:', """    if (err != ESP_OK) loom418_trial_aborted();
    ESP_LOGI(TAG, "startup job:""")


def display_native(src):
    src = '#include "event_witness.h"\n' + src
    for fn, closing in (("drop", "false"), ("end", "true")):
        before = f"void loom416_native_{fn}(const void *session)\n{{\n"
        src = change(src, before, before + f"    loom418_session_revoked(session, {closing});\n")
    return src


def lvgl_runtime(src):
    src = '#include "event_witness.h"\n' + src
    return change(src, "    lua_lvgl_drain_event_queue_locked();",
                  "    loom418_lvgl_events_reset_locked();\n    lua_lvgl_drain_event_queue_locked();")


def service(src):
    src = '#include "event_witness.h"\n' + src
    # Share the already audited session/fault predicates with 416; the new
    # reader takes the same lock and neither arms nor samples a frame.
    start = src.index("    if (session->active && !session->closing &&", src.index("uint64_t loom416_active_witness"))
    end = src.index(") {\n        const loom416_owner_t", start)
    predicate = src[start:end].removeprefix("    if (")
    helper = """static bool loom418_session_live_locked(const struct display_service_session_t *session,
                                             const void *display)
{
    const display_present_lease_t *lease = &s_display.present_lease;
    esp_display_present_fault_reason_t fault;
    esp_display_presenter_state_t state;
    return """ + predicate + """;
}

bool loom418_live_lease(const void *identity, const void *display,
                       uint32_t *generation, const void **touch)
{
    struct display_service_session_t *session = &s_display.sessions[0];
    if (identity != session || !display || !s_display.present_handoff_mutex ||
            xSemaphoreTake(s_display.present_handoff_mutex, 0) != pdTRUE) return false;
    const bool ok = loom418_session_live_locked(session, display);
    if (ok) {
        *generation = session->producer_generation;
        *touch = session->lvgl_touch_indev;
    }
    xSemaphoreGive(s_display.present_handoff_mutex);
    return ok;
}

"""
    old = src[src.index("    const display_present_lease_t *lease", src.index("uint64_t loom416_active_witness")):end + len(") {")]
    src = change(src, old, """    const display_present_lease_t *lease = &s_display.present_lease;
    uint64_t result = 0;
    if (loom418_session_live_locked(session, display)) {""")
    key = "uint64_t loom416_active_witness"
    return change(src, key, helper + key)


def events(src):
    src = '#include "event_witness.h"\n' + src
    src = change(src, 'static const char *TAG = "lua_lvgl_evt";', """static const char *TAG = "lua_lvgl_evt";
/* All accesses are serialized by the existing LVGL lock. One pending proof
 * per trial; unrelated/coalesced events don't alter this sidecar. */
static lua_lvgl_event_sub_t *s_loom418_click;
static uint32_t s_loom418_ticket;

void loom418_lvgl_events_reset_locked(void)
{
    loom418_callback_done(NULL, s_loom418_ticket, false);
    s_loom418_click = NULL;
    s_loom418_ticket = 0;
}""")
    src = change(src, "    lua_lvgl_enqueue_sub_locked(sub);", """    lua_lvgl_enqueue_sub_locked(sub);
    if (!s_loom418_click && sub->record && sub->code == LV_EVENT_CLICKED) {
        const uint32_t ticket = loom418_latch_locked(e, sub->record->obj);
        if (ticket) {
            s_loom418_click = sub;
            s_loom418_ticket = ticket;
        }
    }""")
    a = src.index("/* Drain one queued event under the lock;")
    b = src.index("/* Drain events for up to timeout_ms", a)
    src = src[:a] + """/* Take the ref and proof ticket BEFORE unlocking. A dequeued subscription
 * may be freed by LVGL before pcall; do not touch the pointer afterwards. */
static bool lua_lvgl_pop_event_with_drain(lua_State *L, int *callback_ref, uint32_t *ticket)
{
    if (lua_lvgl_lock() != ESP_OK) return false;
    if (s_lvgl.runtime_owner != L) {
        lua_lvgl_unlock();
        return false;
    }
    lua_lvgl_event_sub_t *sub = lua_lvgl_dequeue_sub_locked();
    const bool found = sub != NULL;
    if (sub && sub == s_loom418_click) {
        *ticket = s_loom418_ticket;
        s_loom418_click = NULL;
        s_loom418_ticket = 0;
    }
    if (sub && sub->dead) lua_lvgl_destroy_unqueued_sub_locked(sub);
    else if (sub) *callback_ref = sub->callback_ref;
    lua_lvgl_drain_pending_unrefs_locked(L);
    lua_lvgl_unlock();
    return found;
}

""" + src[b:]
    src = change(src, """        lua_lvgl_event_sub_t *sub;
        int callback_ref;""", """        uint32_t ticket = 0;
        int callback_ref = LUA_NOREF;""")
    src = change(src, """        sub = lua_lvgl_pop_event_with_drain(L);
        if (!sub) {""", """        if (!lua_lvgl_pop_event_with_drain(L, &callback_ref, &ticket)) {""")
    a = src.index("        if (sub->dead) {", src.index("static int lua_lvgl_drain_events_for"))
    b = src.index("            const char *msg = lua_tostring(L, -1);", a)
    src = src[:a] + """        if (callback_ref == LUA_NOREF || cap_lua_runtime_stop_requested(L)) {
            loom418_callback_done(L, ticket, false);
            continue;
        }
        lua_rawgeti(L, LUA_REGISTRYINDEX, callback_ref);
        const int status = lua_pcall(L, 0, 0, 0);
        loom418_callback_done(L, ticket, status == LUA_OK);
        if (status != LUA_OK) {
""" + src[b:]
    return src
