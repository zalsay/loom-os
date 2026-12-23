#pragma once

#include <inttypes.h>
#include <stddef.h>
#include <stdint.h>
#include "esp_heap_caps.h"
#include "esp_log.h"

/* ESP-IDF's aligned allocator uses these flags to compute alignment,
 * then strips them before querying the heap. Query that same heap here.
 * Largest block is a snapshot, not a promise of aligned capacity. */
static inline uint32_t loom_present_heap_caps(uint32_t caps)
{
    return (caps & ~MALLOC_CAP_CACHE_ALIGNED) &
           ~((caps & MALLOC_CAP_SPIRAM) ? MALLOC_CAP_DMA : 0u);
}

static inline void loom_present_alloc_failed(const char *stage, unsigned slot,
                                             size_t bytes, size_t alignment,
                                             uint32_t caps)
{
    uint32_t heap = loom_present_heap_caps(caps);
    ESP_LOGE("loom_present_mem",
             "stage=%s slot=%u bytes=%zu align=%zu caps=0x%" PRIx32
             " heap=0x%" PRIx32 " largest=%zu",
             stage, slot, bytes, alignment, caps, heap,
             heap_caps_get_largest_free_block(heap));
}
