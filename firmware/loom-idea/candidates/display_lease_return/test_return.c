#include "close_lease_receipt.h"
#include "display_present_lease.h"
#include <assert.h>
#include <inttypes.h>
#include <stdatomic.h>
#include <stdio.h>
#include <string.h>

/* The original service/state functions below are extracted verbatim from the
 * generated candidate. This fixture substitutes only their hardware/RTOS
 * leaves and the unused fields of these two private structs. */
typedef void *SemaphoreHandle_t;
struct esp_display_presenter { int mock; };
typedef enum {
    ESP_DISPLAY_PRESENTER_STATE_OPEN, ESP_DISPLAY_PRESENTER_STATE_FAULTED,
} esp_display_presenter_state_t;
typedef enum { ESP_DISPLAY_PRESENT_FAULT_NONE } esp_display_present_fault_reason_t;
struct display_service_session_t {
    bool active, closing, lvgl_activation_owned;
    display_service_mode_t mode;
    char owner_name[DISPLAY_SERVICE_OWNER_NAME_LEN];
    uint32_t producer_generation;
    display_service_session_cleanup_cb_t cleanup_cb;
    void *cleanup_user_ctx;
    SemaphoreHandle_t raw_io_mutex, raw_render_mutex;
};

#define DISPLAY_SERVICE_MAX_SESSIONS 1
#define DISPLAY_SERVICE_PRESENT_HANDOFF_TIMEOUT_MS 5000
#define pdTRUE 1
#define pdMS_TO_TICKS(ms) (ms)
static const char *const TAG = "fixture";
static _Atomic bool s_lvgl_close_retained;
static struct {
    struct display_service_session_t sessions[DISPLAY_SERVICE_MAX_SESSIONS];
    struct display_service_session_t *quarantined_close;
    SemaphoreHandle_t present_handoff_mutex;
    esp_display_presenter_t *presenter;
    display_present_lease_t present_lease;
    display_service_present_producer_t baseline_producer, exclusive_producer;
} s_display;

static struct display_service_session_t *const slot = &s_display.sessions[0];
static struct esp_display_presenter presenter;
static display_service_lease_return_t receipt;
static unsigned take_count, deny_take, base_calls, exclusive_calls, cleanup_calls, lvgl_stop_calls;
static bool locked, base_activation_fails, exclusive_quiesce_fails, lvgl_prepare_fails, terminal;
static bool saw_pending_validation;
static const unsigned char home;

static void fake_log(const char *tag, const char *message, ...)
{
    (void)tag;
    (void)message;
}
#define ESP_LOGE(...) fake_log(__VA_ARGS__)
#define ESP_LOGI(...) fake_log(__VA_ARGS__)
#define ESP_LOGW(...) fake_log(__VA_ARGS__)
#define ESP_RETURN_ON_FALSE(test, err, ...) do { \
    if (!(test)) { fake_log(__VA_ARGS__); return (err); } \
} while (0)
#define ESP_RETURN_ON_ERROR(expr, ...) do { \
    esp_err_t macro_err = (expr); \
    if (macro_err != ESP_OK) { fake_log(__VA_ARGS__); return macro_err; } \
} while (0)

static int xSemaphoreTake(SemaphoreHandle_t lock, uint32_t ticks)
{
    assert(lock == s_display.present_handoff_mutex && ticks > 0 && !locked);
    if (++take_count == deny_take) return 0;
    locked = true;
    return pdTRUE;
}
static void xSemaphoreGive(SemaphoreHandle_t lock)
{
    assert(lock == s_display.present_handoff_mutex && locked);
    locked = false;
}
static void vSemaphoreDelete(SemaphoreHandle_t handle)
{
    assert(handle && !locked);
}
static void display_service_lvgl_access_stop(display_service_session_handle_t session)
{
    assert(locked && session == slot);
    ++lvgl_stop_calls;
}
static esp_err_t display_service_lvgl_prepare_close_internal(display_service_session_handle_t session)
{
    assert(!locked && session == slot && session->closing);
    return lvgl_prepare_fails ? ESP_ERR_TIMEOUT : ESP_OK;
}
static esp_err_t esp_display_presenter_get_state(esp_display_presenter_t *p,
                                                 esp_display_presenter_state_t *out)
{
    assert(locked && p == &presenter);
    *out = terminal ? ESP_DISPLAY_PRESENTER_STATE_FAULTED : ESP_DISPLAY_PRESENTER_STATE_OPEN;
    return ESP_OK;
}
static esp_err_t esp_display_presenter_get_fault_reason(esp_display_presenter_t *p,
    esp_display_present_fault_reason_t *out)
{
    assert(locked && p == &presenter);
    *out = ESP_DISPLAY_PRESENT_FAULT_NONE;
    return ESP_OK;
}
static esp_err_t esp_display_presenter_quiesce(esp_display_presenter_t *p, uint32_t budget)
{
    assert(locked && p == &presenter && budget > 0);
    return ESP_OK;
}
const char *esp_err_to_name(esp_err_t e) { (void)e; return "fixture"; }

#include "service_paths.inc"

static esp_err_t home_quiesce(void *ctx, uint32_t ms)
{
    assert(locked && ctx == &home && ms > 0);
    return ESP_OK;
}
static esp_err_t home_activate(void *ctx, esp_display_presenter_t *p, uint32_t gen)
{
    assert(locked && (const void *)ctx == &home && p == &presenter);
    assert(s_display.present_lease.state == DISPLAY_PRESENT_LEASE_HANDOFF);
    assert(display_present_lease_validate(&s_display.present_lease, &home, gen));
    assert(s_display.present_lease.active_producer == slot);
    assert(!receipt.released_generation && !receipt.baseline_generation);
    saw_pending_validation = true;
    ++base_calls;
    return base_activation_fails ? ESP_ERR_TIMEOUT : ESP_OK;
}
static esp_err_t exclusive_quiesce(void *ctx, uint32_t ms)
{
    assert(locked && ctx == slot && ms > 0);
    ++exclusive_calls;
    if (exclusive_quiesce_fails) return ESP_ERR_TIMEOUT;
    slot->lvgl_activation_owned = false;
    return ESP_OK;
}
static esp_err_t exclusive_activate(void *ctx, esp_display_presenter_t *p, uint32_t gen)
{
    assert(locked && ctx == slot && p == &presenter);
    assert(display_present_lease_validate(&s_display.present_lease, slot, gen));
    return ESP_OK;
}
static void cleanup(display_service_session_handle_t session, void *ctx)
{
    assert(!locked && session == slot && ctx == slot && slot->active && slot->closing);
    assert(s_display.present_lease.state == DISPLAY_PRESENT_LEASE_ACTIVE);
    assert(s_display.present_lease.active_producer == &home);
    assert(!receipt.released_generation && !receipt.baseline_generation); /* Not published before free. */
    ++cleanup_calls;
}

static void start(bool lvgl, bool wrap)
{
    static const display_service_present_producer_ops_t home_ops = {
        .quiesce = home_quiesce, .activate = home_activate,
    };
    static const display_service_present_producer_ops_t exclusive_ops = {
        .quiesce = exclusive_quiesce, .activate = exclusive_activate,
    };
    s_display.present_handoff_mutex = &s_display;
    s_display.presenter = &presenter;
    s_display.baseline_producer = (display_service_present_producer_t){&home, &home_ops, (void *)&home};
    const display_service_present_producer_t exclusive = {slot, &exclusive_ops, slot};
    uint32_t initial = 0;
    display_present_lease_init(&s_display.present_lease);
    if (wrap) s_display.present_lease.generation = UINT32_MAX - 2;
    assert(display_present_lease_activate(&s_display.present_lease, &home, &initial) == ESP_OK);
    *slot = (struct display_service_session_t){
        .active = true, .mode = lvgl ? DISPLAY_SERVICE_MODE_EXCLUSIVE_LVGL : DISPLAY_SERVICE_MODE_EXCLUSIVE_RAW,
        .owner_name = "fixture", .lvgl_activation_owned = lvgl,
        .cleanup_cb = cleanup, .cleanup_user_ctx = slot,
    };
    assert(xSemaphoreTake(s_display.present_handoff_mutex, 1) == pdTRUE);
    assert(display_service_handoff(&exclusive, 10, &slot->producer_generation) == ESP_OK);
    xSemaphoreGive(s_display.present_handoff_mutex);
    take_count = 0;
    assert(slot->producer_generation == (wrap ? UINT32_MAX : 2u));
    receipt = (display_service_lease_return_t){77, 88};
}

int main(int argc, char **argv)
{
    assert(argc == 2);
    const char *name = argv[1];
#define CASE(s) (!strcmp(name, (s)))
    start(CASE("lvgl_return") || CASE("lvgl_prepare_fail") || CASE("lvgl_retained"), CASE("wrap"));
    const uint32_t generation = slot->producer_generation;
    uint32_t expected = generation;
    esp_err_t want = ESP_OK;
    if (CASE("already_home")) {
        display_present_lease_fault(&s_display.present_lease);
        assert(display_present_lease_recover(&s_display.present_lease, &home, &expected) == ESP_OK);
        display_service_clear_exclusive_producer();
        expected = generation;
    } else if (CASE("recovery_only") || CASE("terminal_fault")) {
        terminal = CASE("terminal_fault");
        display_present_lease_fault(&s_display.present_lease);
        if (terminal) want = ESP_ERR_INVALID_STATE;
    } else if (CASE("activate_fail") || CASE("quiesce_fail") || CASE("lvgl_retained")) {
        base_activation_fails = CASE("activate_fail");
        exclusive_quiesce_fails = !base_activation_fails;
        want = ESP_ERR_TIMEOUT;
    } else if (CASE("begin_busy") || CASE("release_busy") || CASE("free_busy")) {
        deny_take = CASE("begin_busy") ? 1u : CASE("release_busy") ? 2u : 4u;
        want = ESP_ERR_TIMEOUT;
    } else if (CASE("cleanup_busy")) {
        /* The legacy RAW close is best-effort about obtaining the callback. */
        deny_take = 3;
    } else if (CASE("lvgl_prepare_fail")) {
        lvgl_prepare_fails = true;
        want = ESP_ERR_TIMEOUT;
    } else if (CASE("stale") || CASE("zero")) {
        expected = CASE("zero") ? 0u : generation + 1u;
        want = CASE("zero") ? ESP_ERR_INVALID_ARG : ESP_ERR_INVALID_STATE;
    } else {
        assert(CASE("raw_return") || CASE("lvgl_return") || CASE("wrap") || CASE("legacy"));
    }
    if (CASE("legacy")) {
        receipt = (display_service_lease_return_t){0};
        assert(display_service_close(slot) == ESP_OK && !slot->active && cleanup_calls == 1 && base_calls == 1);
    } else {
        assert(display_service_close_with_lease_receipt(slot, expected, &receipt) == want && !locked);
        if (CASE("raw_return") || CASE("lvgl_return") || CASE("wrap") || CASE("cleanup_busy")) {
            assert(!slot->active && saw_pending_validation && base_calls == 1);
            assert(receipt.released_generation == generation);
            assert(receipt.baseline_generation == (CASE("wrap") ? 1u : generation + 1u));
        } else {
            assert(!receipt.released_generation && !receipt.baseline_generation);
        }
    }
    if (CASE("stale") || CASE("zero") || CASE("begin_busy") || CASE("release_busy"))
        assert(slot->active && !slot->closing && !base_calls && !exclusive_calls && !cleanup_calls);
    if (CASE("free_busy"))
        assert(slot->active && slot->closing && base_calls == 1 && cleanup_calls == 1 &&
               s_display.present_lease.active_producer == &home);
    if (CASE("cleanup_busy"))
        assert(!slot->active && !cleanup_calls && s_display.present_lease.active_producer == &home);
    if (CASE("already_home") || CASE("recovery_only"))
        assert(!slot->active && base_calls == (unsigned)CASE("recovery_only"));
    if (CASE("lvgl_retained") || CASE("lvgl_prepare_fail"))
        assert(lvgl_stop_calls == 1 && slot->active && slot->closing && atomic_load(&s_lvgl_close_retained));
    if (CASE("activate_fail") || CASE("quiesce_fail"))
        assert(slot->active && !slot->closing && s_display.present_lease.state == DISPLAY_PRESENT_LEASE_ACTIVE &&
               s_display.present_lease.active_producer == slot && s_display.present_lease.generation == generation);
    printf("PASS lease-return %s\n", name);
}
