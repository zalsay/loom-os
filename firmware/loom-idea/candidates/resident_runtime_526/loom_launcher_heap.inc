/* The Lua auxiliary library still owns the small bootstrap and its standard
 * panic/warning setup. ESP-IDF can move a libc heap block to another heap
 * through heap_caps_realloc, and heap_caps_free accepts either origin. */
#include "esp_heap_caps.h"
#include "loom_launcher_trace.h"

#define LOOM_LUA_PSRAM (MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT)
#define LOOM_LUA_INTERNAL (MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT)
static size_t launcher_failed_bytes;

static void *loom_launcher_psram(void *ud, void *ptr, size_t old_size, size_t size)
{
    (void)ud;
    if (!size) {
        heap_caps_free(ptr);
        return NULL;
    }
    void *next = heap_caps_realloc(ptr, size, LOOM_LUA_PSRAM);
    if (next) return next;
    /* Lua can treat a retained, larger allocation as a successful shrink.
     * For new allocations old_size may be a Lua type tag, not a size. */
    if (ptr && size <= old_size) return ptr;
    launcher_failed_bytes = size;
    return NULL;
}

static lua_State *loom_launcher_bootstrap(void)
{
    launcher_failed_bytes = 0;
    lua_State *vm = luaL_newstate();
    if (vm) lua_setallocf(vm, loom_launcher_psram, NULL);
    return vm;
}

static void loom_launcher_heap_sample(loom_trace_t *sample)
{
    multi_heap_info_t intr, ext;
    heap_caps_get_info(&intr, LOOM_LUA_INTERNAL);
    heap_caps_get_info(&ext, LOOM_LUA_PSRAM);
    sample->has_heap = true;
    sample->failed_bytes = launcher_failed_bytes;
    sample->internal_free = intr.total_free_bytes;
    sample->internal_largest = intr.largest_free_block;
    sample->psram_free = ext.total_free_bytes;
    sample->psram_largest = ext.largest_free_block;
}

static void loom_launcher_trace_no_vm(uint64_t job)
{
    if (job != 1) return;
    loom_trace_t sample = {.stage = TRACE_NO_VM, .type = -1};
    loom_launcher_heap_sample(&sample);
    loom_trace_record(job, sample);
}
