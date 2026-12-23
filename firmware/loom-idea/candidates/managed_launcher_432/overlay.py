"""Generate private 432 translation units from exact frozen input."""


def edit(text, before, after, count=1):
    if text.count(before) != count:
        raise ValueError(f"432 anchor drift: {before[:95]!r}")
    return text.replace(before, after)


def cut(text, start, end, after=""):
    if text.count(start) != 1 or text.count(end) != 1:
        raise ValueError(f"432 region drift: {start[:95]!r}")
    a = text.index(start)
    b = text.index(end, a)
    return text[:a] + after + text[b:]


def header(text):
    return '#include "wiring.h"\n' + text


def launcher(text):
    text = header(text)
    text = cut(text, "        const uint64_t ticket = loom416_launcher_witness(L);",
               '    }\n    ESP_LOGI(TAG, "local_stage=%s", stages[stage]);',
               '        ESP_LOGI(TAG, "health trial phase=%u", (unsigned)loom432_status());\n')
    text = cut(text, "    if (!loom418_trial_expected())", "    return err;\n}",
               "    err = loom432_submit_embedded();\n")
    return edit(text, "    esp_err_t err = start_trial();",
                "    esp_err_t err = loom432_boot_init() ? start_trial() : ESP_ERR_INVALID_STATE;")


def scheduler(text):
    text = '#include "rom.h"\n' + header(text)
    text = edit(text, "    bool used;\n    cap_lua_job_status_t status;",
                "    bool used;\n    uint32_t loom_generation;\n    cap_lua_job_status_t status;")
    text = edit(text, "    int slot;\n    char job_id[", "    int slot;\n    loom431_job_t loom_job;\n    char job_id[")
    text = edit(text, "static size_t s_running_jobs;", "static size_t s_running_jobs;\nstatic uint32_t loom_generation;")
    text = edit(text, "bool *out_recheck_lost_race)", "bool *out_recheck_lost_race, bool embedded)", 2)
    text = edit(text, "err_out, err_out_size, &retry);", "err_out, err_out_size, &retry, false);")
    text = edit(text, "err_out, err_out_size, NULL);", "err_out, err_out_size, NULL, false);")
    text = edit(text, "static esp_err_t cap_lua_async_copy_terminal_result_locked(",
                """esp_err_t loom432_submit_embedded(void)
{
    const cap_lua_async_job_t job = {
        .path = LOOM_ROM_ROOT LOOM_ROM_FILE,
        .name = "loom_launcher_trial", .exclusive = "local_display", .timeout_ms = 120000,
    };
    return cap_lua_async_submit_once(&job, NULL, 0, NULL, 0, NULL, true);
}

static esp_err_t cap_lua_async_copy_terminal_result_locked(""")
    text = edit(text, "    ctx->slot = slot;\n    ctx->stop_requested", """    ctx->slot = slot;
    if (embedded) {
        const loom431_job_t identity = {&s_jobs[slot], loom_generation + 1u};
        if (!identity.generation || !loom432_reserve(identity)) {
            cap_lua_clear_slot(&s_jobs[slot]);
            xSemaphoreGive(s_job_lock);
            free(ctx->args_json);
            free(ctx);
            return ESP_ERR_INVALID_STATE;
        }
        loom_generation = identity.generation;
        s_jobs[slot].loom_generation = identity.generation;
        ctx->loom_job = identity;
    }
    ctx->stop_requested""")
    text = edit(text, "        s_jobs[slot].stop_requested = true;",
                """        loom432_job_end((loom431_job_t){&s_jobs[slot], s_jobs[slot].loom_generation});
        s_jobs[slot].stop_requested = true;""")
    text = edit(text, "    err = cap_lua_runtime_execute_file(ctx->path,",
                "    loom432_worker_enter(ctx->loom_job);\n    err = cap_lua_runtime_execute_file(ctx->path,")
    text = edit(text, "    bool became_terminal = false;\n    cap_lua_job_event_t event = {0};\n\n",
                "    bool became_terminal = false;\n    cap_lua_job_event_t event = {0};\n\n"
                "    loom432_job_end(ctx->loom_job);\n")
    return edit(text, "if (claw_task_create(&task_config, cap_lua_job_task, ctx, &s_jobs[slot].task_handle) != pdPASS) {",
                """if (claw_task_create(&task_config, cap_lua_job_task, ctx, &s_jobs[slot].task_handle) != pdPASS) {
            loom432_job_end(ctx->loom_job);""")


def cap_runtime(text):
    text = '#include "rom.h"\n' + header(text)
    text = edit(text, "loom418_file_loaded(L, path, job_id);",
                "loom432_loaded(L, strcmp(path, LOOM_ROM_ROOT LOOM_ROM_FILE) == 0);")
    return edit(text, "loom418_file_leaving(L);", "loom432_leaving(L);")


def service(text):
    text = '#include "esp_timer.h"\n' + header(text)
    text = edit(text, "loom416_native_drop(session);", "loom432_lease_end(session, session->producer_generation);")
    text = edit(text, "loom416_native_end(session);", "loom432_lease_end(session, session->producer_generation);")
    text = edit(text, "    if (ok) {\n        *generation = session->producer_generation;\n        *touch = session->lvgl_touch_indev;\n    }",
                """    if (ok) {
        *generation = session->producer_generation;
        *touch = session->lvgl_touch_indev;
    } else {
        loom432_lease_end(session, session->producer_generation);
    }""")
    return cut(text, "uint64_t loom416_active_witness(", "bool display_service_is_started(void)",
               """bool loom432_service_renderable(const void *vm, const void *identity,
                                 const void *display, const void *root)
{
    struct display_service_session_t *session = &s_display.sessions[0];
    if (identity != session || !vm || !display || !root || !s_display.present_handoff_mutex ||
            xSemaphoreTake(s_display.present_handoff_mutex, 0) != pdTRUE) return false;
    bool ok = false;
    if (loom418_session_live_locked(session, display)) {
        const loom418_owner_t owner = {vm, session, display, root, session->lvgl_touch_indev,
                                      session->producer_generation};
        const int64_t now = esp_timer_get_time();
        ok = now >= 0 && loom432_render(owner, (uint64_t)now / 1000u);
    } else {
        loom432_lease_end(session, session->producer_generation);
    }
    xSemaphoreGive(s_display.present_handoff_mutex);
    return ok;
}

""")


def lvgl_runtime(text):
    text = edit(text, "    loom416_native_end(session);\n    (void)user_ctx;",
                "    (void)session;\n    (void)user_ctx;")
    text = edit(text, "    loom416_native_end(session);\n    err = lua_lvgl_quiesce_runtime();",
                "    err = lua_lvgl_quiesce_runtime();")
    return cut(text, "static uint64_t loom416_lua_active(", "int lua_lvgl_error_esp(")


def event_witness(text):
    text = header(text)
    text = cut(text, "static loom418_proof_t proof;", "static loom418_owner_t live_locked(",
               """static const char *const tag = "loom432";
bool loom432_service_renderable(const void *vm, const void *session,
                                 const void *display, const void *root);

""")
    text = cut(text, "    const loom418_owner_t o = live_locked(L);", "uint32_t loom418_latch_locked(",
               """    lv_obj_t *root = s_lvgl.root_screen;
    lv_display_t *display = s_lvgl.display;
    bool bound = false;
    if (L && s_lvgl.runtime_owner == L && s_lvgl.runtime_initialized && root && display &&
            lv_display_get_screen_active(display) == root && !cap_lua_runtime_stop_requested(L)) {
        bound = loom432_service_renderable(L, s_lvgl.display_session, display, root);
        if (bound) lv_obj_invalidate(root);
    }
    lua_lvgl_unlock();
    if (bound) ESP_LOGI(tag, "launcher first frame armed");
}

""")
    text = edit(text, """    portENTER_CRITICAL(&mux);
    const uint32_t result = loom418_enqueue(&proof, o, source, true, owned_target);
    portEXIT_CRITICAL(&mux);
    return result;""", "    return owned_target ? loom432_click(o, source) : 0;")
    return edit(text, """    portENTER_CRITICAL(&mux);
    const bool dispatched = loom418_dispatch(&proof, t, o, callback_ok && locked);
    portEXIT_CRITICAL(&mux);""", "    const bool dispatched = loom432_callback(o, t, callback_ok && locked);")


def lease(text):
    text = edit(header(text), "loom416_native_drop(current_producer);",
                "loom432_lease_end(current_producer, current_generation);")
    return edit(text, "loom416_native_drop(lease->active_producer);",
                "loom432_lease_end(lease->active_producer, lease->generation);")


def adapter(text):
    text = edit(header(text), "loom416_native_drop(node->cfg.validation_user_ctx);",
                "loom432_lease_end(node->cfg.validation_user_ctx, node->cfg.producer_generation);")
    return edit(text, "loom416_native_cancel(", "loom432_frame_fault(", 2)
