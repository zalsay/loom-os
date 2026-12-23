/* SPDX-License-Identifier: Apache-2.0 */
#pragma once

#include <stdint.h>

/* Bounded single tap. Callbacks return zero on success. A failed begin must
 * never cancel another producer's session. Only cancel after we own it. */
typedef struct {
    void *ctx;
    int (*begin)(void *ctx);
    int (*press)(void *ctx, uint16_t x, uint16_t y);
    void (*wait)(void *ctx, uint32_t ms);
    int (*end)(void *ctx);
    int (*cancel)(void *ctx);
} loom_touch_tap_ops_t;

static inline int loom_touch_tap_run(const loom_touch_tap_ops_t *ops,
                                     uint16_t x, uint16_t y, uint32_t hold_ms)
{
    int err = ops->begin(ops->ctx);
    if (err != 0) return err;
    err = ops->press(ops->ctx, x, y);
    if (err == 0) {
        ops->wait(ops->ctx, hold_ms);
        err = ops->end(ops->ctx);
    }
    if (err != 0) {
        int release_err = ops->cancel(ops->ctx);
        if (release_err != 0) return release_err;
    }
    return err;
}
