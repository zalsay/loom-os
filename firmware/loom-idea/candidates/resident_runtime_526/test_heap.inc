/* Host-only IDF heap substitute. Real Lua is linked with sanitizers. */
static bool fail_heap;
static unsigned heap_calls, heap_frees;
void *heap_caps_realloc(void *ptr, size_t bytes, uint32_t caps)
{
    assert(caps == (MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    ++heap_calls;
    return fail_heap ? NULL : realloc(ptr, bytes);
}
void heap_caps_free(void *ptr)
{
    ++heap_frees;
    free(ptr);
}
void heap_caps_get_info(multi_heap_info_t *out, uint32_t caps)
{
    assert(caps == (MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT) ||
           caps == (MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    *out = (caps & MALLOC_CAP_SPIRAM) ? (multi_heap_info_t){100000, 45000} :
                                       (multi_heap_info_t){25000, 2048};
}

static void check_contract(void)
{
    unsigned char *p = malloc(32);   /* Lua bootstrap block originates in libc. */
    assert(p);
    memset(p, 0xab, 32);
    unsigned char *grown = loom_launcher_psram(NULL, p, 32, 128);
    assert(grown && grown[31] == 0xab && heap_calls == 1);
    unsigned char *shrunk = loom_launcher_psram(NULL, grown, 128, 16);
    assert(shrunk && shrunk[15] == 0xab);
    fail_heap = true;
    assert(loom_launcher_psram(NULL, shrunk, 16, 8) == shrunk && !launcher_failed_bytes);
    assert(loom_launcher_psram(NULL, shrunk, 8, 512) == NULL && launcher_failed_bytes == 512);
    assert(shrunk[7] == 0xab);
    assert(loom_launcher_psram(NULL, NULL, LUA_TSTRING, 2) == NULL && launcher_failed_bytes == 2);
    assert(loom_launcher_psram(NULL, shrunk, 8, 0) == NULL && heap_frees == 1);
    fail_heap = false;
    launcher_failed_bytes = 0;
}
