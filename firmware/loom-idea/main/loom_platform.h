#pragma once
#include <stdint.h>
#include "loom_control.h"

/* Product integration seam. Called ONLY from app_main's owner task.
 * Return actual available capabilities; never fabricate a display/touch provider.
 * start submits only the fixed platform diagnostic, not user-supplied code or paths.
 * Tests are finite, cooperative, and must honor deadline_ms (monotonic clock).
 * A submitted Lua job is NOT a verified Launcher. */
uint32_t loom_platform_init(void);
/* Diagnostic-only admission for the fixed platform smoke. This is separate
 * from the published capability bits and is always one-shot at the control
 * layer. */
bool loom_platform_start_allowed(void);
int loom_platform_start(uint64_t deadline_ms);
int loom_platform_test(uint16_t test_id, uint64_t deadline_ms);
bool loom_platform_runtime_verified(void);
