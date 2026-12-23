"""Exact overlay on the sealed 386 display service; never edit the source tree."""


def once(text, before, after):
    if text.count(before) != 1:
        raise ValueError(f"expected exactly one splice: {before[:110]!r}")
    return text.replace(before, after, 1)


def overlay(text, function):
    text = once(text, '#include "display_present_lease.h"',
                '#include "display_present_lease.h"\n#include "close_lease_receipt.h"')

    begin = function(text, "display_service_session_begin_close_internal")
    new_begin = once(begin, "esp_err_t display_service_session_begin_close_internal(\n"
                     "    struct display_service_session_t *session)",
                     "static esp_err_t begin_close_for_generation(\n"
                     "    struct display_service_session_t *session, uint32_t expected_generation)")
    new_begin = once(new_begin, "if (!session->active || session->closing) {",
                     "if (!session->active || session->closing ||\n"
                     "            (expected_generation != 0 && session->producer_generation != expected_generation)) {")
    text = once(text, begin, new_begin + """

esp_err_t display_service_session_begin_close_internal(
    struct display_service_session_t *session)
{
    return begin_close_for_generation(session, 0);
}""")

    release = function(text, "display_service_presenter_release")
    new_release = once(release, "uint32_t *out_baseline_generation)",
                       "uint32_t *out_baseline_generation,\n    display_service_lease_return_t *lease_return)")
    new_release = once(new_release, """    esp_err_t ret = display_service_handoff(
        &s_display.baseline_producer, timeout_ms,
        out_baseline_generation);
    xSemaphoreGive(s_display.present_handoff_mutex);""", """    /*
     * Only the direct return path is eligible. In particular, the earlier
     * already-baseline and FAULT recovery paths must not mint a receipt.
     * Certify the transition here, under the same lock as the commit.
     */
    const display_present_lease_t *lease = &s_display.present_lease;
    const void *baseline = s_display.baseline_producer.identity;
    const bool direct_return = lease_return &&
        lease->state == DISPLAY_PRESENT_LEASE_ACTIVE &&
        lease->active_producer == producer && lease->generation == generation &&
        generation != 0 && producer != baseline && baseline != NULL &&
        lease->pending_producer == NULL && lease->pending_generation == 0;
    const uint32_t next = generation == UINT32_MAX ? 1u : generation + 1u;
    esp_err_t ret = display_service_handoff(
        &s_display.baseline_producer, timeout_ms,
        out_baseline_generation);
    if (ret == ESP_OK && direct_return && lease->state == DISPLAY_PRESENT_LEASE_ACTIVE &&
            lease->active_producer == baseline && lease->generation == next &&
            *out_baseline_generation == next && lease->pending_producer == NULL &&
            lease->pending_generation == 0) {
        *lease_return = (display_service_lease_return_t){
            .released_generation = generation, .baseline_generation = next,
        };
    }
    xSemaphoreGive(s_display.present_handoff_mutex);""")
    text = once(text, release, new_release)

    close = function(text, "display_service_close")
    new_close = once(close, "esp_err_t display_service_close(display_service_session_handle_t session)",
                     "static esp_err_t display_service_close_impl(display_service_session_handle_t session,\n"
                     "    uint32_t expected_generation, display_service_lease_return_t *out)")
    new_close = once(new_close, "    esp_err_t err = ESP_OK;",
                     "    esp_err_t err = ESP_OK;\n    display_service_lease_return_t returned = {0};")
    new_close = once(new_close, "        display_service_session_begin_close_internal(session),",
                     "        begin_close_for_generation(session, expected_generation),")
    call = "            DISPLAY_SERVICE_PRESENT_HANDOFF_TIMEOUT_MS, &baseline_generation);"
    if new_close.count(call) != 2:
        raise ValueError("expected both RAW and LVGL release paths")
    new_close = new_close.replace(call, "            DISPLAY_SERVICE_PRESENT_HANDOFF_TIMEOUT_MS, &baseline_generation,\n"
                                        "            out ? &returned : NULL);")
    new_close = once(new_close, '    ESP_LOGI(TAG, "display session closed: owner=%s", owner_name);',
                     '    if (out != NULL) {\n        *out = returned;\n    }\n'
                     '    ESP_LOGI(TAG, "display session closed: owner=%s", owner_name);')
    return once(text, close, new_close + """

esp_err_t display_service_close(display_service_session_handle_t session)
{
    return display_service_close_impl(session, 0, NULL);
}

esp_err_t display_service_close_with_lease_receipt(
    display_service_session_handle_t session, uint32_t expected_generation,
    display_service_lease_return_t *out)
{
    if (out == NULL) {
        return ESP_ERR_INVALID_ARG;
    }
    *out = (display_service_lease_return_t){0};
    if (expected_generation == 0) {
        return ESP_ERR_INVALID_ARG;
    }
    return display_service_close_impl(session, expected_generation, out);
}""")
