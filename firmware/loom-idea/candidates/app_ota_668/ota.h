#pragma once
#include <stdint.h>
#include <stdbool.h>
typedef struct {
    uint32_t revision;
    int status;                 /* 0 empty, 1 pending, 2 running, else HTTP-style result */
    unsigned bytes;
    char source[96];            /* scheme and authority only */
    char id[81];
} ota668_view;
void ota668_snapshot(ota668_view *view, uint32_t start_revision);
