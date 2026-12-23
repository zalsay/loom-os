"""Generate isolated, pinned overlays. Never edit the vendor or 415 trees."""

from hashlib import sha256


def splice(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"ambiguous 416 splice: {old[:96]!r}")
    return text.replace(old, new)


def presenter(text):
    old = """esp_err_t esp_display_presenter_commit_frame(
    esp_display_presenter_t *presenter,
    const esp_display_presenter_submit_t *submit)
{
"""
    new = """esp_err_t esp_display_presenter_commit_frame(
    esp_display_presenter_t *presenter,
    const esp_display_presenter_submit_t *submit)
{
    return loom416_commit_observed(presenter, submit, NULL);
}

esp_err_t loom416_commit_observed(
    esp_display_presenter_t *presenter,
    const esp_display_presenter_submit_t *submit, uint64_t *out_ticket)
{
    if (out_ticket != NULL) {
        *out_ticket = 0;
    }
"""
    text = splice(text, old, new)
    call = "    ret = presenter->mode_ops->commit_frame(&ctx, submit);\n"
    text = splice(text, call, """    const bool watch_te = out_ticket != NULL &&
                          presenter->endpoint_ops != NULL &&
                          strcmp(presenter->endpoint_ops->name, "te_compose") == 0;
    const uint64_t before = watch_te ? presenter->endpoint_ops->completed_transfer(
                                          presenter->mode_ctx) : 0;
""" + call)
    return splice(text, """    if (ret == ESP_OK) {
        presenter->frame.presented = true;
    }
    frame_reset(presenter);
""", """    if (ret == ESP_OK) {
        presenter->frame.presented = true;
        if (watch_te && ctx.frame_id > before) {
            /* TE pipeline may return early. No next frame may start while
             * this LVGL producer is committing. Do not use quiesce's >=,
             * cancellation counters, or any non-TE endpoint. */
            const TickType_t start = xTaskGetTickCount();
            const TickType_t budget = pdMS_TO_TICKS(150) + 1;
            do {
                const uint64_t submitted = presenter->endpoint_ops->last_submitted(presenter->mode_ctx);
                const uint64_t completed = presenter->endpoint_ops->completed_transfer(presenter->mode_ctx);
                const bool healthy = !esp_display_present_tracker_is_faulted(presenter->tracker);
                if (loom416_exact_transfer(ctx.frame_id, before, submitted, completed, healthy)) {
                    *out_ticket = ctx.frame_id;
                    break;
                }
                if (!healthy || submitted != ctx.frame_id || completed > ctx.frame_id ||
                        (TickType_t)(xTaskGetTickCount() - start) >= budget) {
                    break;
                }
                vTaskDelay(1);
            } while (true);
        }
    }
    frame_reset(presenter);
""")


def adapter(text):
    where = "static esp_err_t present_commit_frame("
    text = splice(text, where, """static loom416_owner_t loom416_node_owner(const esp_lv_adapter_display_node_t *node)
{
    return (loom416_owner_t) {
        .session = node->cfg.validation_user_ctx,
        .display = node->lv_disp,
        .root = lv_display_get_screen_active(node->lv_disp),
        .generation = node->cfg.producer_generation,
    };
}

""" + where)
    text = splice(text, "    return esp_display_presenter_commit_frame(node->cfg.presenter, &submit);",
                  """    const uint64_t epoch = loom416_native_rendering(loom416_node_owner(node));
    if (!epoch) {
        return esp_display_presenter_commit_frame(node->cfg.presenter, &submit);
    }
    uint64_t ticket = 0;
    const esp_err_t ret = loom416_commit_observed(node->cfg.presenter, &submit, &ticket);
    loom416_native_finish(epoch, ret == ESP_OK ? ticket : 0);
    return ret;""")
    text = splice(text, """    esp_err_t ret = on_refresh_start(node, disp);
    if (ret != ESP_OK) {""", """    const uint64_t epoch = loom416_native_begin(loom416_node_owner(node));
    esp_err_t ret = on_refresh_start(node, disp);
    if (ret != ESP_OK) {
        loom416_native_cancel(epoch);""")
    text = splice(text, """        on_refresh_finish(node);
""", """        loom416_native_cancel(loom416_native_rendering(loom416_node_owner(node)));
        on_refresh_finish(node);
""")
    return splice(text, """        ESP_LOGE(TAG, "flush failed: %s", esp_err_to_name(ret));""",
                  """        loom416_native_drop(node->cfg.validation_user_ctx);
        ESP_LOGE(TAG, "flush failed: %s", esp_err_to_name(ret));""")


def service(text):
    text = splice(text, """        display_service_lvgl_access_stop(session);
    }
    session->closing = true;""", """        loom416_native_drop(session);
        display_service_lvgl_access_stop(session);
    }
    session->closing = true;""")
    text = splice(text, """    callback = session->exit_request_cb;
    user_ctx = session->cleanup_user_ctx;""", """    if (session->mode == DISPLAY_SERVICE_MODE_EXCLUSIVE_LVGL) {
        loom416_native_end(session);
    }
    callback = session->exit_request_cb;
    user_ctx = session->cleanup_user_ctx;""")
    key = "bool display_service_is_started(void)"
    return splice(text, key, """uint64_t loom416_active_witness(const void *identity, const void *display,
                                const void *root, uint64_t epoch)
{
    struct display_service_session_t *session = &s_display.sessions[0];
    if (identity != session || !display || !root ||
            !s_display.present_handoff_mutex ||
            xSemaphoreTake(s_display.present_handoff_mutex, 0) != pdTRUE) {
        return 0;
    }
    const display_present_lease_t *lease = &s_display.present_lease;
    esp_display_present_fault_reason_t fault;
    esp_display_presenter_state_t state;
    uint64_t result = 0;
    if (session->active && !session->closing &&
            session->mode == DISPLAY_SERVICE_MODE_EXCLUSIVE_LVGL &&
            session->lvgl_display == display && lease->state == DISPLAY_PRESENT_LEASE_ACTIVE &&
            lease->active_producer == session && lease->generation == session->producer_generation &&
            esp_display_presenter_get_state(s_display.presenter, &state) == ESP_OK &&
            state == ESP_DISPLAY_PRESENTER_STATE_OPEN &&
            esp_display_presenter_get_fault_reason(s_display.presenter, &fault) == ESP_OK &&
            fault == ESP_DISPLAY_PRESENT_FAULT_NONE) {
        const loom416_owner_t owner = {session, display, root, lease->generation};
        result = epoch ? loom416_native_take(owner, epoch) : loom416_native_arm(owner);
    }
    xSemaphoreGive(s_display.present_handoff_mutex);
    return result;
}

""" + key)


def lease(text):
    text = splice(text, "    lease->pending_producer = next_producer;",
                  "    loom416_native_drop(current_producer);\n    lease->pending_producer = next_producer;")
    return splice(text, """    if (lease != NULL) {
        lease->pending_producer = NULL;""", """    if (lease != NULL) {
        loom416_native_drop(lease->active_producer);
        lease->pending_producer = NULL;""")


def lua(text):
    text = splice(text, """    (void)session;
    (void)user_ctx;

    if (s_lvgl_exit_stop_pending)""", """    loom416_native_end(session);
    (void)user_ctx;

    if (s_lvgl_exit_stop_pending)""")
    text = splice(text, """    s_loom_close_attempted = true;
    err = lua_lvgl_quiesce_runtime();""", """    s_loom_close_attempted = true;
    loom416_native_end(session);
    err = lua_lvgl_quiesce_runtime();""")
    key = "int lua_lvgl_error_esp(lua_State *L, const char *what, esp_err_t err)"
    return splice(text, key, """static uint64_t loom416_lua_active(lua_State *L, uint64_t epoch)
{
    uint64_t result = 0;
    if (lua_lvgl_lock() != ESP_OK) {
        return 0;
    }
    if (s_lvgl.runtime_initialized && s_lvgl.runtime_owner == L &&
            s_lvgl.display_session && !cap_lua_runtime_stop_requested(L)) {
        lv_display_t *display = display_service_session_display(s_lvgl.display_session);
        lv_obj_t *root = s_lvgl.root_screen;
        if (display != NULL && display == s_lvgl.display && root != NULL &&
                root == lv_display_get_screen_active(display)) {
            result = loom416_active_witness(s_lvgl.display_session, display, root, epoch);
            if (!epoch && result) {
                lv_obj_invalidate(root);
            }
        }
    }
    lua_lvgl_unlock();
    return result;
}

uint64_t loom416_launcher_witness(lua_State *L)
{
    const uint64_t epoch = loom416_lua_active(L, 0);
    if (!epoch) {
        return 0;
    }
    /* The embedded Launcher has not entered its navigation loop yet.
     * The adapter task, not this Lua job, owns the physical refresh. */
    const TickType_t start = xTaskGetTickCount();
    const TickType_t budget = pdMS_TO_TICKS(750) + 1;
    while (loom416_native_pending(epoch) && !cap_lua_runtime_stop_requested(L) &&
            (TickType_t)(xTaskGetTickCount() - start) < budget) {
        vTaskDelay(1);
    }
    uint64_t ticket = 0;
    if ((TickType_t)(xTaskGetTickCount() - start) < budget) {
        ticket = loom416_lua_active(L, epoch);
        if ((TickType_t)(xTaskGetTickCount() - start) >= budget) {
            ticket = 0;
        }
    }
    loom416_native_cancel(epoch);
    return ticket;
}

""" + key)


def launcher(text):
    return splice(text, '    ESP_LOGI(TAG, "local_stage=%s", stages[stage]);', """    if (stage == 0) {
        const uint64_t ticket = loom416_launcher_witness(L);
        if (ticket) {
            ESP_LOGI(TAG, "launcher transfer ticket=%" PRIu64, ticket);
        } else {
            ESP_LOGW(TAG, "launcher transfer not witnessed");
        }
    }
    ESP_LOGI(TAG, "local_stage=%s", stages[stage]);""")


def generate(path, pin, change, *, launcher_source=False):
    data = path.read_bytes()
    if sha256(data).hexdigest() != pin:
        raise ValueError(f"416 base source drift: {path}")
    return ("#include <inttypes.h>\n" * launcher_source + '#include "native.h"\n' +
            change(data.decode("utf-8"))).encode("utf-8")
