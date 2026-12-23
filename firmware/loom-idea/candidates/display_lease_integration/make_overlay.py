"""390 overlays the sealed 389 service and current pinned IDEA adapter sources."""


def once(text, before, after):
    if text.count(before) != 1:
        raise ValueError(f"expected exactly one splice: {before[:100]!r}")
    return text.replace(before, after, 1)


def service_open(service, lvgl, internal, function):
    service = once(service, '#include "close_lease_receipt.h"', '#include "open_lease_generation.h"')
    old = function(service, "display_service_session_acquire_producer_internal")
    new = once(old, "display_service_session_acquire_producer_internal(",
               "display_service_session_acquire_producer_bound_internal(")
    new = once(new, "display_service_session_handle_t *ret_session)",
               "display_service_session_handle_t *ret_session, uint32_t *ret_generation)")
    new = once(new, "    *ret_session = session;",
               """    if (ret_generation != NULL) {
        /* Copy the value committed by this call, not the reusable slot. */
        *ret_generation = generation;
    }
    *ret_session = session;""")
    service = once(service, old, new + """

esp_err_t display_service_session_acquire_producer_internal(
    struct display_service_session_t *session,
    const display_service_present_producer_ops_t *ops,
    display_service_session_handle_t *ret_session)
{
    return display_service_session_acquire_producer_bound_internal(
        session, ops, ret_session, NULL);
}""")

    old = function(service, "display_service_open")
    new = once(old, "esp_err_t display_service_open(", "static esp_err_t display_service_open_impl(")
    new = once(new, "display_service_session_handle_t *ret_session)",
               "display_service_session_handle_t *ret_session, uint32_t *ret_generation)")
    new = once(new, "err = display_service_lvgl_open_internal(\n            config, owner_name, ret_session);",
               "err = display_service_lvgl_open_internal(\n            config, owner_name, ret_session, ret_generation);")
    service = once(service, old, new + """

esp_err_t display_service_open(const display_service_session_config_t *config,
                               display_service_session_handle_t *ret_session)
{
    return display_service_open_impl(config, ret_session, NULL);
}

esp_err_t display_service_open_lvgl_with_generation(
    const display_service_session_config_t *config,
    display_service_session_handle_t *out_session, uint32_t *out_generation)
{
    if (out_session != NULL) {
        *out_session = NULL;
    }
    if (out_generation != NULL) {
        *out_generation = 0;
    }
    if (out_session == NULL || out_generation == NULL || config == NULL ||
            config->mode != DISPLAY_SERVICE_MODE_EXCLUSIVE_LVGL) {
        return ESP_ERR_INVALID_ARG;
    }
    return display_service_open_impl(config, out_session, out_generation);
}""")
    old = function(lvgl, "display_service_lvgl_open_internal")
    new = once(old, "display_service_session_handle_t *ret_session)",
               "display_service_session_handle_t *ret_session, uint32_t *ret_generation)")
    new = once(new, "display_service_session_acquire_producer_internal(\n        session, &s_lvgl_present_ops, ret_session);",
               "display_service_session_acquire_producer_bound_internal(\n        session, &s_lvgl_present_ops, ret_session, ret_generation);")
    lvgl = once(lvgl, old, new)
    raw_decl = "esp_err_t display_service_raw_open_internal("
    internal = once(internal, raw_decl, """esp_err_t display_service_session_acquire_producer_bound_internal(
    struct display_service_session_t *session,
    const display_service_present_producer_ops_t *ops,
    display_service_session_handle_t *ret_session, uint32_t *ret_generation);

""" + raw_decl)
    internal = once(internal, """esp_err_t display_service_lvgl_open_internal(
    const display_service_session_config_t *config, const char *owner_name,
    display_service_session_handle_t *ret_session);""", """esp_err_t display_service_lvgl_open_internal(
    const display_service_session_config_t *config, const char *owner_name,
    display_service_session_handle_t *ret_session, uint32_t *ret_generation);""")
    return service, lvgl, internal


def caller(source, header):
    source = once(source, '#include "display_service.h"', '#include "open_lease_generation.h"')
    source = once(source, 'static display_service_session_handle_t session;',
                  'static display_service_session_handle_t session;\nstatic uint32_t opened_generation;')
    source = once(source, """    esp_err_t error = display_service_open(&config, &session);
    acquired = error == ESP_OK && session != NULL;
    if (error != ESP_OK || !session) {""", """    uint32_t generation = 0;
    esp_err_t error = display_service_open_lvgl_with_generation(&config, &session, &generation);
    acquired = error == ESP_OK && session != NULL && generation != 0;
    if (!acquired) {""")
    source = once(source, "    result = checked(error);\n    if (result == LOOM_OK) result = inspect_info();",
                  "    opened_generation = generation;\n    result = checked(error);\n    if (result == LOOM_OK) result = inspect_info();")
    source = once(source, """    esp_err_t error = display_service_close(session);
    report.close_backend_error = error;
    report.service_close_ok = error == ESP_OK;
    if (error == ESP_OK) { session = NULL; acquired = false; }""", """    display_service_lease_return_t receipt = {0};
    const uint32_t expected_generation = opened_generation;
    esp_err_t error = display_service_close_with_lease_receipt(session, expected_generation, &receipt);
    report.close_backend_error = error;
    report.service_close_ok = error == ESP_OK;
    if (error == ESP_OK) {
        const uint32_t next_generation = expected_generation == UINT32_MAX ? 1u : expected_generation + 1u;
        if (receipt.released_generation == expected_generation &&
                expected_generation != 0 && receipt.baseline_generation == next_generation) {
            report.display_lease_returned = true;
            report.released_display_generation = receipt.released_generation;
            report.baseline_display_generation = receipt.baseline_generation;
        }
        session = NULL;
        acquired = false;
        opened_generation = 0;
    }""")
    source = once(source, "errors, and even ESP_OK does not supply a full resource-release receipt.",
                  "errors; the historical display receipt does not attest full resource release.")
    header = once(header, "    const char *last_stage;", """    const char *last_stage;
    /* Historical direct return, not current ownership or full resource release.
     * Both generations are zero without a matching successful receipt. */
    bool display_lease_returned;
    uint32_t released_display_generation, baseline_display_generation;""")
    header = once(header, """/* At most one close call. After touching open(), even ESP_OK only acknowledges
 * the upstream API: teardown errors are hidden upstream, so quarantine remains
 * and this returns NOT_READY, not a complete-release success receipt. */""",
                  """/* At most one close call. A direct display lease return may be reported, but
 * does not verify touch/app cleanup. After touching open(), quarantine is
 * retained and an in-budget ESP_OK maps to NOT_READY, not full release. */""")
    return source, header


def caller_fixture(test):
    test = once(test, '#include "display_service.h"', '#include "open_lease_generation.h"')
    test = once(test, "    return is(\"open_error_null\") || is(\"open_error_handle\") ? ESP_FAIL : ESP_OK;",
                """    *generation = is("open_zero_generation") ? 0 : is("close_wrap") ? UINT32_MAX : 73u;
    return is("open_error_null") || is("open_error_handle") ? ESP_FAIL : ESP_OK;""")
    test = once(test, """esp_err_t display_service_open(const display_service_session_config_t *c,
                               display_service_session_handle_t *out)""", """esp_err_t display_service_open_lvgl_with_generation(const display_service_session_config_t *c,
                               display_service_session_handle_t *out, uint32_t *generation)""")
    test = once(test, """esp_err_t display_service_close(display_service_session_handle_t s)
{
    assert(s == &slot && !held); ++closes;
    if (is("late_close")) microseconds += 100000;
    return is("close_error") ? ESP_FAIL : ESP_OK;
}""", """static bool has_return_receipt(void)
{
    return is("close_receipt") || is("close_wrap") || is("late_close_receipt") || is("rollback_close_receipt");
}
esp_err_t display_service_close_with_lease_receipt(display_service_session_handle_t s,
    uint32_t generation, display_service_lease_return_t *out)
{
    assert(s == &slot && !held && out && !out->released_generation && !out->baseline_generation);
    assert(generation == (is("close_wrap") ? UINT32_MAX : 73u)); ++closes;
    if (is("late_close") || is("late_close_receipt")) microseconds += 100000;
    if (is("rollback_close_receipt")) --microseconds;
    if (has_return_receipt() || is("close_error_receipt")) {
        *out = (display_service_lease_return_t){generation, generation == UINT32_MAX ? 1u : generation + 1u};
    } else if (is("close_wrong_generation")) {
        *out = (display_service_lease_return_t){generation + 1u, generation + 2u};
    } else if (is("close_wrong_successor")) {
        *out = (display_service_lease_return_t){generation, generation + 2u};
    } else if (is("close_partial_receipt")) {
        *out = (display_service_lease_return_t){generation, 0};
    }
    return is("close_error") || is("close_error_receipt") ? ESP_FAIL : ESP_OK;
}""")
    test = once(test, "    assert(!r.runtime_verified && !r.resources_released_verified);",
                """    assert(!r.runtime_verified && !r.resources_released_verified);
    const bool returned = closes && has_return_receipt();
    assert(r.display_lease_returned == returned);
    assert(r.released_display_generation == (returned ? (is("close_wrap") ? UINT32_MAX : 73u) : 0));
    assert(r.baseline_display_generation == (returned ? (is("close_wrap") ? 1u : 74u) : 0));""")
    test = once(test, 'is("open_error_null") || is("open_error_handle") || is("open_success_null")) {',
                'is("open_error_null") || is("open_error_handle") || is("open_success_null") || is("open_zero_generation")) {')
    test = once(test, 'r.uncertain_handle == is("open_error_handle")',
                'r.uncertain_handle == (is("open_error_handle") || is("open_zero_generation"))')
    test = once(test, """        } else if (is("close_error") || is("late_close")) {
            int expected = is("close_error") ? LOOM_FAILED : LOOM_EXPIRED;""", """        } else if (is("close_error") || is("late_close") || is("close_error_receipt") ||
                   is("late_close_receipt") || is("rollback_close_receipt")) {
            const bool backend_error = is("close_error") || is("close_error_receipt");
            int expected = backend_error || is("rollback_close_receipt") ? LOOM_FAILED : LOOM_EXPIRED;""")
    test = once(test, 'assert(r.session_owned == is("close_error"));\n            assert(r.service_close_ok == is("late_close"));',
                'assert(r.session_owned == backend_error);\n            assert(r.service_close_ok == !backend_error);')
    return test


def service_fixture(test):
    test = once(test, '#include "close_lease_receipt.h"', '#include "open_lease_generation.h"')
    test = once(test, "    uint32_t producer_generation;", """    uint32_t producer_generation, flags;
    display_service_config_t lvgl_config;
    display_service_session_exit_request_cb_t exit_request_cb;""")
    test = once(test, '#include "service_paths.inc"', """static unsigned publish_calls;
static uint32_t *open_output;

static esp_display_presenter_t *display_service_presenter_internal(void)
{
    return s_display.presenter;
}

static void display_service_lvgl_access_publish(display_service_session_handle_t session)
{
    assert(!locked && session == slot && session->active && session->producer_generation != 0);
    /* Activation and access publication precede publishing the open receipt. */
    assert(!open_output || *open_output == 0);
    ++publish_calls;
}

static esp_err_t display_service_raw_open_internal(const display_service_session_config_t *cfg,
    const char *owner, display_service_session_handle_t *out)
{
    (void)cfg; (void)owner; (void)out;
    assert(!"unexpected RAW leaf");
    return ESP_ERR_NOT_SUPPORTED;
}

static esp_err_t exclusive_quiesce(void *ctx, uint32_t ms);
static esp_err_t exclusive_activate(void *ctx, esp_display_presenter_t *presenter_, uint32_t generation);
static const display_service_present_producer_ops_t s_lvgl_present_ops = {
    .quiesce = exclusive_quiesce, .activate = exclusive_activate,
};

#include "service_paths.inc" """.rstrip())
    test = once(test, "    assert(display_present_lease_validate(&s_display.present_lease, slot, gen));",
                "    assert(display_present_lease_validate(&s_display.present_lease, slot, gen));\n"
                "    assert(!open_output || *open_output == 0);")
    test = once(test, "int main(int argc, char **argv)", '#include "service_open_cases.inc"\n\nint main(int argc, char **argv)')
    return once(test, "    const char *name = argv[1];",
                '    const char *name = argv[1];\n    if (!strncmp(name, "open_", 5)) return test_open(name);')
