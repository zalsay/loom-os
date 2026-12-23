#include "loom_platform.h"
#include "loom_lua.h"
#include "esp_log.h"
#include "esp_timer.h"

static uint64_t clock_ms(void *context)
{
    (void)context;
    return (uint64_t)esp_timer_get_time() / 1000;
}

uint32_t loom_platform_init(void)
{
    /* app_main owns these isolated states, not the Iris RPC worker.
     * Read-only core assets are not a storage provider or a Launcher. */
    loom_lua_report_t report;
    loom_lua_status_t result = loom_lua_smoke(clock_ms, NULL, clock_ms(NULL)+100,
        LOOM_LUA_MAX_MEMORY, &report);
    ESP_LOGI("loom_lua", "bare engine probe=%d peak=%u remaining=%u; Runtime NOT ready",
        (int)result, (unsigned)report.peak_bytes, (unsigned)report.remaining_bytes);
    if (result != LOOM_LUA_OK) return 0;
    result = loom_lua_core_smoke(clock_ms, NULL, clock_ms(NULL)+100,
        LOOM_LUA_MAX_MEMORY, &report);
    ESP_LOGI("loom_lua", "fixed Loom core=%d modules=%u peak=%u remaining=%u; UI NOT ready",
        (int)result, report.loaded_modules, (unsigned)report.peak_bytes,
        (unsigned)report.remaining_bytes);
    return result == LOOM_LUA_OK && report.loaded_modules == 3 ? LOOM_CAP_LUA : 0;
}

bool loom_platform_start_allowed(void) { return false; }
int loom_platform_start(uint64_t deadline_ms)
{ (void)deadline_ms; return LOOM_UNSUPPORTED; }
int loom_platform_test(uint16_t test_id, uint64_t deadline_ms)
{ (void)test_id; (void)deadline_ms; return LOOM_UNSUPPORTED; }
bool loom_platform_runtime_verified(void) { return false; }
