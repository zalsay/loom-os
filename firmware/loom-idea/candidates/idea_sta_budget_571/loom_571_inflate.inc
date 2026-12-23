#include <stdatomic.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>

#ifndef LOOM_571_HOST
#include "esp_heap_caps.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "miniz.h"
static unsigned char *loom_571_alloc(size_t size)
{
    return heap_caps_malloc(size, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
}
static void loom_571_wait(void) { vTaskDelay(1); }
static size_t loom_571_inflate(unsigned char *data, size_t size,
                               const unsigned char *in, size_t in_size)
{
    /* Low-level ROM decoder: its ~11 KiB workspace must not sit on the
     * 8 KiB main-task stack. Only fixed linked data may enter this function. */
    tinfl_decompressor *decoder = (void *)loom_571_alloc(sizeof(*decoder));
    if (!decoder) return 0;
    tinfl_init(decoder);
    size_t n_in = in_size, n_out = size;
    tinfl_status ok = tinfl_decompress(decoder, in, &n_in, data, data, &n_out,
                                      TINFL_FLAG_USING_NON_WRAPPING_OUTPUT_BUF);
    free(decoder);
    return ok == TINFL_STATUS_DONE && n_in == in_size ? n_out : 0;
}
#endif
