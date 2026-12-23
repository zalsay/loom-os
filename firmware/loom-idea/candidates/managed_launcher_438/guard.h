#pragma once

#include <stdbool.h>
#include <stdint.h>
#include "esp_display_present.h"

/* Internal task-context operation. The caller owns the display handoff
 * mutex and pins the presenter. The callback may only mutate owner state:
 * no display or LVGL reentry, scheduling, or blocking operations. */
typedef uint32_t (*loom438_commit_t)(void *ctx, bool healthy);
uint32_t loom438_presenter_commit(esp_display_presenter_t *presenter,
                                  loom438_commit_t commit, void *ctx);

uint32_t loom438_service_touch(const void *vm, const void *identity,
                               const void *display, const void *root,
                               const void *source);
