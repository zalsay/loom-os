#include "loom_platform.h"
#include "loom_display.h"

#include "display_service.h"
#include "cap_lua.h"
#include "claw_cap.h"
#include "lua_module_json.h"
#include "lua_module_storage.h"
#include "esp_board_manager.h"
#include "esp_err.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "mosaico_bsp_bmgr_bridge.h"
#include "loom_storage.h"
#include "loom_system_assets.h"
#include "loom_system_vfs.h"

/*
 * This IDEA diagnostic owns the board/display/storage path and runs a fixed
 * cap_lua smoke on demand. Neither that smoke nor the LVGL session proves
 * Launcher execution or Runtime health.
 */

static const char *TAG = "loom_idea_display";
static const char s_baseline_identity;
static bool s_init_attempted;
static bool s_board_manager_ready;
static bool s_baseline_ready;
static bool s_cap_lua_ready;

static esp_err_t baseline_quiesce(void *ctx, uint32_t timeout_ms)
{
    (void)ctx;
    (void)timeout_ms;
    /* There is no baseline renderer in this standalone candidate. */
    return ESP_OK;
}

static esp_err_t baseline_activate(void *ctx, esp_display_presenter_t *presenter,
                                   uint32_t generation)
{
    (void)ctx;
    (void)presenter;
    (void)generation;
    /* The Loom LVGL session is the only renderer in this candidate. */
    return ESP_OK;
}

static const display_service_present_producer_ops_t s_baseline_ops = {
    .quiesce = baseline_quiesce,
    .activate = baseline_activate,
};

static int start_board_display(void)
{
    if (s_init_attempted) {
        return s_baseline_ready ? LOOM_OK : LOOM_NOT_READY;
    }
    s_init_attempted = true;

    /* The BSP bridge must run before Board Manager so it can install the
     * Mosaico-specific I2C provider and variant-dependent LCD pins. */
    esp_err_t err = mosaico_bsp_bmgr_init();
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "Mosaico BSP bridge init failed: %s", esp_err_to_name(err));
        return LOOM_FAILED;
    }
    err = esp_board_manager_init();
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "Board Manager init failed: %s", esp_err_to_name(err));
        return LOOM_FAILED;
    }
    s_board_manager_ready = true;

    /* Board Manager initializes nand_flash as part of init_all().  Resolve
     * that existing handle; do not call init_device_by_name a second time. */
    err = loom_storage_init();
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "Loom storage owner init failed: %s", esp_err_to_name(err));
        return LOOM_FAILED;
    }
    loom_storage_report_t storage = {0};
    (void)loom_storage_status(&storage);
    ESP_LOGI(TAG, "Loom DATA=%s free=%llu/%llu; SYSTEM=%s (not mounted)",
             storage.data_path ? storage.data_path : "?",
             (unsigned long long)storage.free_bytes,
             (unsigned long long)storage.total_bytes,
             storage.system_path ? storage.system_path : "?");

    /* Verify a fixed read through the embedded provider before mounting VFS. */
    static const char launcher[] = "/system/ui/launcher.lua";
    loom_system_view_t asset;
    loom_system_result_t result = loom_system_read(launcher, sizeof(launcher) - 1, &asset);
    if (result == LOOM_SYSTEM_OK) {
        ESP_LOGI(TAG, "Fixed SYSTEM Launcher resource readable: %u bytes (not executed)",
                 (unsigned)asset.size);
    } else {
        ESP_LOGW(TAG, "Fixed SYSTEM resource not readable: %d", (int)result);
    }

    err = loom_system_vfs_init();
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "SYSTEM VFS init failed: %s", esp_err_to_name(err));
        return LOOM_FAILED;
    }
    err = claw_cap_init();
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "Capability runtime init failed: %s", esp_err_to_name(err));
        return LOOM_FAILED;
    }
    err = lua_module_json_register();
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "JSON Lua module registration failed: %s", esp_err_to_name(err));
        return LOOM_FAILED;
    }
    err = lua_module_storage_register();
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "Storage Lua module registration failed: %s", esp_err_to_name(err));
        return LOOM_FAILED;
    }
    err = cap_lua_register_group();
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "Lua capability registration failed: %s", esp_err_to_name(err));
        return LOOM_FAILED;
    }
    err = claw_cap_start_all();
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "Capability runtime start failed: %s", esp_err_to_name(err));
        return LOOM_FAILED;
    }
    err = cap_lua_add_package_path_dir("/system");
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "SYSTEM Lua package path registration failed: %s", esp_err_to_name(err));
        return LOOM_FAILED;
    }
    s_cap_lua_ready = true;

    esp_display_presenter_t *presenter = NULL;
    esp_lcd_touch_handle_t touch = NULL;
    uint32_t generation = 0;
    const display_service_present_producer_t baseline = {
        .identity = &s_baseline_identity,
        .ops = &s_baseline_ops,
        .ctx = NULL,
    };
    err = display_service_presenter_start_baseline(
        &baseline, &presenter, &touch, &generation);
    if (err != ESP_OK || presenter == NULL || generation == 0) {
        ESP_LOGE(TAG, "display presenter baseline failed: %s",
                 esp_err_to_name(err));
        return LOOM_FAILED;
    }
    if (touch == NULL) {
        /* This profile promises the Mosaico LCD touch device. Do not expose a
         * display-only capability as if it were the required UI path. */
        ESP_LOGE(TAG, "Mosaico LCD touch handle is unavailable");
        return LOOM_UNSUPPORTED;
    }
    s_baseline_ready = true;
    ESP_LOGI(TAG, "Mosaico display baseline ready: %ux%u",
             (unsigned)display_service_width(),
             (unsigned)display_service_height());
    return LOOM_OK;
}

uint32_t loom_platform_init(void)
{
    if (start_board_display() != LOOM_OK) {
        return 0;
    }

    int result = loom_display_init(8000);
    loom_display_report_t report = {0};
    if (loom_display_status(&report) != LOOM_OK || result != LOOM_OK) {
        ESP_LOGE(TAG, "Loom display owner init failed: result=%d stage=%s",
                 result, report.last_stage ? report.last_stage : "unknown");
        return 0;
    }
    result = loom_display_render_diagnostic(8000);
    if (result != LOOM_OK) {
        ESP_LOGE(TAG, "Loom diagnostic screen failed: result=%d", result);
        return 0;
    }
    ESP_LOGI(TAG, "Loom LVGL display session ready: %ux%u; Runtime NOT verified",
             (unsigned)report.width, (unsigned)report.height);
    return report.capabilities;
}

bool loom_platform_start_allowed(void)
{
    /* This admits only the fixed manifest smoke. It is not a Lua/storage
     * capability and never makes the control layer report Runtime-ready. */
    return s_cap_lua_ready && s_baseline_ready && loom_system_vfs_mounted();
}

int loom_platform_start(uint64_t deadline_ms)
{
    if (!loom_platform_start_allowed()) {
        return LOOM_NOT_READY;
    }
    uint64_t now_ms = (uint64_t)esp_timer_get_time() / 1000;
    if (deadline_ms <= now_ms) {
        return LOOM_INVALID;
    }
    uint64_t remaining_ms = deadline_ms - now_ms;
    if (remaining_ms > 8000) {
        remaining_ms = 8000;
    }
    char output[256] = {0};
    esp_err_t err = cap_lua_run_script("/system/core/manifest.lua", "{}",
                                       (uint32_t)remaining_ms, output, sizeof(output));
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "SYSTEM Lua owner smoke failed: %s%s",
                 esp_err_to_name(err), output[0] ? output : "");
        return LOOM_FAILED;
    }
    ESP_LOGI(TAG, "SYSTEM Lua owner smoke passed: cap_lua loaded storage/json");
    /* Loading a read-only module is not Launcher execution or Runtime
     * verification. The full entry remains intentionally gated. */
    return LOOM_OK;
}

int loom_platform_test(uint16_t test_id, uint64_t deadline_ms)
{
    if (!s_board_manager_ready || !s_baseline_ready) {
        return LOOM_NOT_READY;
    }
    const uint64_t now_ms = (uint64_t)esp_timer_get_time() / 1000;
    if (deadline_ms <= now_ms) {
        return LOOM_INVALID;
    }
    uint64_t remaining_ms = deadline_ms - now_ms;
    if (remaining_ms > LOOM_OWNER_MAX_BUDGET_MS) {
        remaining_ms = LOOM_OWNER_MAX_BUDGET_MS;
    }
    return loom_display_probe(test_id, (uint32_t)remaining_ms);
}

bool loom_platform_runtime_verified(void)
{
    /* A registered LVGL touch input and a geometry/snapshot probe are not a
     * rendered Launcher, a fixed bootstrap, or a verified Loom Runtime. */
    return false;
}
