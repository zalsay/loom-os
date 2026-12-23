#pragma once

#include "close_lease_receipt.h"

/* This extension is for the exclusive LVGL owner. The output comes from the
 * same presenter handoff as the opened session, not a later lookup of a
 * reusable slot. Zero on failure. Serialize ownership and lifecycle calls. */
esp_err_t display_service_open_lvgl_with_generation(
    const display_service_session_config_t *config,
    display_service_session_handle_t *out_session, uint32_t *out_generation);
