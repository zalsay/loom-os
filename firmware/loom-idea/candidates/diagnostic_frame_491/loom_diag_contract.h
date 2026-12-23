#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

enum {
    LOOM_DIAG_INITIALIZING = 1,
    LOOM_DIAG_COMPLETE,
    LOOM_DIAG_FAILED,
    LOOM_DIAG_TIMEOUT,
    LOOM_DIAG_PENDING, /* Internal to the LVGL owner. */
};

typedef struct {
    uint64_t ticket;
    uint32_t generation;
    uint8_t state;
    uint8_t result;
} loom_diag_status_t;

typedef struct {
    uint16_t width, height, next_row;
    bool rejected;
} loom_diag_raster_t;

/* Require contiguous, full-width stripes. A merged bounding box is not proof
 * that every pixel was submitted (it can hide holes or overlapping tiles). */
static inline void loom_diag_accept_tile(loom_diag_raster_t *r,
    int32_t x1, int32_t y1, int32_t x2, int32_t y2)
{
    if (r->rejected || !r->width || !r->height || x1 != 0 ||
            x2 != (int32_t)r->width - 1 || y1 != r->next_row ||
            y2 < y1 || y2 >= r->height) {
        r->rejected = true;
        return;
    }
    r->next_row = (uint16_t)(y2 + 1);
}

static inline bool loom_diag_full(const loom_diag_raster_t *r)
{
    return !r->rejected && r->width && r->height && r->next_row == r->height;
}

static inline bool loom_diag_ticket_done(uint64_t ticket, uint64_t prior,
    uint64_t submitted, uint64_t transferred, uint64_t presented)
{
    return ticket > prior && ticket == submitted &&
           ticket == transferred && ticket == presented;
}

enum { LOOM_DIAG_WIRE_SIZE = 16 };

static inline bool loom_diag_has_receipt(const loom_diag_status_t *s)
{
    return s->state == LOOM_DIAG_COMPLETE && !s->result && s->generation && s->ticket;
}

/* Successful read (byte 0) is distinct from a successful diagnostic (2–3).
 * This method never carries a boot-health or Runtime-ready flag. */
static inline void loom_diag_encode(const loom_diag_status_t *s,
    uint8_t out[LOOM_DIAG_WIRE_SIZE])
{
    const bool complete = loom_diag_has_receipt(s);
    out[0] = 0;
    out[1] = 1;
    out[2] = !complete && s->state == LOOM_DIAG_COMPLETE ?
             LOOM_DIAG_FAILED : s->state;
    out[3] = !complete && s->state == LOOM_DIAG_COMPLETE ? 6 : s->result;
    for (size_t i = 0; i < 4; ++i)
        out[4 + i] = complete ? (uint8_t)(s->generation >> (8 * i)) : 0;
    for (size_t i = 0; i < 8; ++i)
        out[8 + i] = complete ? (uint8_t)(s->ticket >> (8 * i)) : 0;
}
