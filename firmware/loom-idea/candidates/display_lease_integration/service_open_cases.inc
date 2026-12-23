/* The included service functions originate verbatim in the generated overlay.
 * Mock producer hooks provide deterministic host-only hardware outcomes. */
static int test_open(const char *name)
{
    static const display_service_present_producer_ops_t home_ops = {
        .quiesce = home_quiesce, .activate = home_activate,
    };
    const bool wrap = strcmp(name, "open_wrap") == 0;
    const bool legacy = strcmp(name, "open_legacy") == 0;
    s_display.present_handoff_mutex = &s_display;
    s_display.presenter = &presenter;
    s_display.baseline_producer = (display_service_present_producer_t){&home, &home_ops, (void *)&home};
    display_present_lease_init(&s_display.present_lease);
    if (wrap) s_display.present_lease.generation = UINT32_MAX - 2u;
    uint32_t initial = 0;
    assert(display_present_lease_activate(&s_display.present_lease, &home, &initial) == ESP_OK);
    display_service_session_config_t config = {
        .owner_name = "loom-display", .mode = DISPLAY_SERVICE_MODE_EXCLUSIVE_LVGL,
        .display_config = {.buffer_lines = 37},
    };
    display_service_session_handle_t handle = slot;
    uint32_t generation = 111;
    if (!strcmp(name, "open_invalid")) {
        config.mode = DISPLAY_SERVICE_MODE_EXCLUSIVE_RAW;
        assert(display_service_open_lvgl_with_generation(&config, &handle, &generation) == ESP_ERR_INVALID_ARG);
        assert(!handle && !generation && !take_count && !publish_calls);
        generation = 111;
        assert(display_service_open_lvgl_with_generation(NULL, NULL, &generation) == ESP_ERR_INVALID_ARG);
        assert(!generation && !take_count);
        handle = slot;
        assert(display_service_open_lvgl_with_generation(&config, &handle, NULL) == ESP_ERR_INVALID_ARG);
        assert(!handle && !take_count);
    } else {
        if (!strcmp(name, "open_alloc_busy")) deny_take = 1;
        else if (!strcmp(name, "open_handoff_busy")) deny_take = 2;
        else assert(legacy || wrap || !strcmp(name, "open_roundtrip"));
        open_output = legacy ? NULL : &generation;
        const esp_err_t error = legacy ? display_service_open(&config, &handle) :
            display_service_open_lvgl_with_generation(&config, &handle, &generation);
        open_output = NULL;
        if (deny_take) {
            assert(error == ESP_ERR_TIMEOUT && !handle && !generation && !slot->active && !publish_calls);
            assert(s_display.present_lease.active_producer == &home);
        } else {
            const uint32_t expected = wrap ? UINT32_MAX : 2u;
            assert(error == ESP_OK && handle == slot && generation == (legacy ? 111u : expected));
            assert(slot->producer_generation == expected && publish_calls == 1 && !locked);
            assert(slot->lvgl_config.buffer_lines == 37u);
            assert(s_display.present_lease.state == DISPLAY_PRESENT_LEASE_ACTIVE);
            assert(s_display.present_lease.active_producer == slot && s_display.present_lease.generation == expected);
            slot->lvgl_activation_owned = true; /* Mock backend has an acquired display. */
            if (legacy) {
                assert(display_service_close(handle) == ESP_OK);
            } else {
                assert(display_service_close_with_lease_receipt(handle, generation, &receipt) == ESP_OK);
                assert(receipt.released_generation == expected && receipt.baseline_generation == (wrap ? 1u : 3u));
            }
            assert(!slot->active && s_display.present_lease.active_producer == &home && lvgl_stop_calls == 1);
        }
    }
    printf("PASS lease-return %s\n", name);
    return 0;
}
