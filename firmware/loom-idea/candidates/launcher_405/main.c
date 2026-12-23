/* Launcher trial only; not selected by the production project. */
#include "bootstrap.h"
#include "renderer.h"
#include "cap_lua_internal.h"
#include "lua_module_lvgl.h"
#include "esp_board_manager.h"
#include "esp_board_manager_includes.h"
#include "esp_board_manager_defs.h"
#include "esp_log.h"
#include "lauxlib.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "rom.h"
#include <stdatomic.h>

static const char *const TAG = "loom_launcher405";
static loom_baseline_binding_t baseline;
static esp_lcd_touch_handle_t attached_touch;
static SemaphoreHandle_t restore_work, restore_done;
enum { NO_RESTORE, RESTORE_WAITING, RESTORE_PAINTING, RESTORE_CANCELLED, RESTORE_SPENT };
static atomic_int restore_state;
static uint32_t restore_generation;
static esp_err_t restore_result;

static esp_err_t initial_frame(void *ctx, const loom_baseline_binding_t *b,
                              esp_lcd_touch_handle_t touch, uint32_t ms,
                              loom_first_frame_t *out)
{
    esp_err_t result = loom_render_start_frame(ctx, b, touch, ms, out);
    if (result == ESP_OK) {
        baseline = *b;
        attached_touch = touch;
    }
    return result;
}

/* There is no background baseline painter. The service serializes these
 * callbacks; they may run on the Lua job task during the lease transaction. */
static esp_err_t quiesce(void *ctx, uint32_t ms)
{
    (void)ctx;
    return baseline.presenter ? esp_display_presenter_quiesce(baseline.presenter, ms)
                              : ESP_ERR_INVALID_STATE;
}

static esp_err_t restore(void *ctx, esp_display_presenter_t *presenter, uint32_t generation)
{
    (void)ctx;
    if (!baseline.producer || presenter != baseline.presenter || !generation)
        return ESP_ERR_INVALID_STATE;
    /* Do not rebind presenter notifications to the transient cap_lua task.
     * The resident task repaints and acknowledges before the lease commits. */
    int expected = NO_RESTORE;
    if (!atomic_compare_exchange_strong(&restore_state, &expected, RESTORE_WAITING))
        return ESP_ERR_INVALID_STATE;
    restore_generation = generation;
    xSemaphoreGive(restore_work);
    if (xSemaphoreTake(restore_done, pdMS_TO_TICKS(4000)) == pdTRUE)
        return restore_result;
    expected = RESTORE_WAITING;
    if (atomic_compare_exchange_strong(&restore_state, &expected, RESTORE_CANCELLED))
        return ESP_ERR_TIMEOUT;
    /* Once painting starts, returning early would let DisplayService revoke
     * the generation mid-render. Keep the transaction isolated until the
     * already-started renderer finishes, then report timeout. */
    ESP_LOGE(TAG, "restore deadline exceeded; waiting for renderer to leave the lease");
    while (xSemaphoreTake(restore_done, pdMS_TO_TICKS(1000)) != pdTRUE) {}
    return ESP_ERR_TIMEOUT;
}

static esp_lcd_touch_handle_t board_touch(void)
{
    void *handle = NULL;
    if (esp_board_manager_get_device_handle(ESP_BOARD_DEVICE_NAME_LCD_TOUCH, &handle) != ESP_OK || !handle)
        return NULL;
    return ((const dev_lcd_touch_handles_t *)handle)->touch_handle;
}

static int touch_available(lua_State *L)
{
    lua_pushboolean(L, attached_touch && attached_touch == board_touch());
    return 1;
}

static int touch_registered(lua_State *L)
{
    bool registered = false;
    esp_err_t err = display_service_lvgl_touch_registered(&registered);
    if (err != ESP_OK) return luaL_error(L, "touch query: %s", esp_err_to_name(err));
    lua_pushboolean(L, registered);
    return 1;
}

static int open_touch(lua_State *L)
{
    static const luaL_Reg functions[] = {
        {"is_available", touch_available}, {"is_registered", touch_registered}, {NULL, NULL},
    };
    luaL_newlib(L, functions);
    return 1;
}

static int active(lua_State *L)
{
    lua_pushboolean(L, !cap_lua_runtime_stop_requested(L));
    return 1;
}

static int mark(lua_State *L)
{
    static const char *const stages[] = {"launcher_tree", "demo", "launcher_return", "closed", NULL};
    int stage = luaL_checkoption(L, 1, NULL, stages);
    ESP_LOGI(TAG, "local_stage=%s", stages[stage]);
    return 0;
}

static int open_session(lua_State *L)
{
    static const luaL_Reg functions[] = {{"active", active}, {"mark", mark}, {NULL, NULL}};
    luaL_newlib(L, functions);
    return 1;
}

static esp_err_t start_trial(void)
{
    restore_work = xSemaphoreCreateBinary();
    restore_done = xSemaphoreCreateBinary();
    if (!restore_work || !restore_done) return ESP_ERR_NO_MEM;
    static const char *const devices[] = {"lcd_power_ctrl", ESP_BOARD_DEVICE_NAME_DISPLAY_LCD,
                                         ESP_BOARD_DEVICE_NAME_LCD_TOUCH};
    for (size_t i = 0; i < sizeof(devices) / sizeof(*devices); ++i) {
        esp_err_t result = esp_board_manager_init_device_by_name(devices[i]);
        if (result != ESP_OK) return result;
    }
    if (!board_touch()) return ESP_ERR_NOT_FOUND;
    static const display_service_present_producer_ops_t handoff = {
        .quiesce = quiesce, .activate = restore,
    };
    static const loom_baseline_renderer_t renderer = {
        .handoff_ops = &handoff, .start_and_wait = initial_frame,
    };
    loom_baseline_start_receipt_t receipt = {0};
    if (loom_baseline_start((uintptr_t)xTaskGetCurrentTaskHandle(), 2500, &renderer, &receipt) != LOOM_OK ||
        receipt.stage != LOOM_BASELINE_FIRST_FRAME_ACK || !attached_touch || attached_touch != board_touch())
        return ESP_ERR_INVALID_STATE;
    ESP_LOGI(TAG, "baseline acknowledged; not a Launcher frame");

    /* Start only the embedded worker, without registering dispatchable Claw
     * capabilities or global autostart. No NAND or writable filesystem. */
    esp_err_t err;
    if ((err = loom_rom_mount()) != ESP_OK ||
        (err = lua_module_lvgl_register_with_data_root(LOOM_ROM_ROOT)) != ESP_OK ||
        (err = cap_lua_register_module("loom_touch", open_touch)) != ESP_OK ||
        (err = cap_lua_register_module("loom_session", open_session)) != ESP_OK ||
        (err = cap_lua_runtime_init()) != ESP_OK ||
        (err = cap_lua_async_init()) != ESP_OK ||
        (err = cap_lua_async_start()) != ESP_OK) return err;

    char response[384] = {0};
    err = cap_lua_run_script_async(LOOM_ROM_ROOT LOOM_ROM_FILE, NULL, 120000,
                                   "loom_launcher_trial", "local_display", false,
                                   response, sizeof(response));
    ESP_LOGI(TAG, "startup job: %s", response);
    return err;
}

void app_main(void)
{
    esp_err_t err = start_trial();
    ESP_LOGI(TAG, "single trial start: %s; no retry or readiness claim", esp_err_to_name(err));
    for (;;) {
        if (!restore_work) {
            vTaskDelay(pdMS_TO_TICKS(1000));
            continue;
        }
        if (xSemaphoreTake(restore_work, pdMS_TO_TICKS(1000)) != pdTRUE) continue;
        int expected = RESTORE_WAITING;
        if (!atomic_compare_exchange_strong(&restore_state, &expected, RESTORE_PAINTING))
            continue;
        loom_baseline_binding_t b = baseline;
        b.generation = restore_generation;
        loom_first_frame_t frame = {0};
        restore_result = loom_render_start_frame(NULL, &b, attached_touch, 2000, &frame);
        atomic_store(&restore_state, RESTORE_SPENT);
        xSemaphoreGive(restore_done);
    }
}
