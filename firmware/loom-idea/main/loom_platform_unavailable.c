#include "loom_platform.h"

/* Deliberately fail closed until a real Lua/LVGL/storage/BSP provider is linked.
 * This image can expose Iris diagnostics but cannot claim to run Loom yet. */
uint32_t loom_platform_init(void) { return 0; }
bool loom_platform_start_allowed(void) { return false; }
int loom_platform_start(uint64_t deadline_ms)
{ (void)deadline_ms; return LOOM_UNSUPPORTED; }
int loom_platform_test(uint16_t test_id, uint64_t deadline_ms)
{ (void)test_id; (void)deadline_ms; return LOOM_UNSUPPORTED; }
bool loom_platform_runtime_verified(void) { return false; }
