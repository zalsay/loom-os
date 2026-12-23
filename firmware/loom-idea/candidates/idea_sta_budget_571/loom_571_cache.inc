/*
 * One fixed, immutable process-lifetime PSRAM cache, lazily materialized.
 * Never serves partial decode, never reads external files, never falls back
 * to internal RAM. Other callers yield instead of duplicating the allocation.
 */
static _Atomic(unsigned char *) loom_571_cache;
static atomic_flag loom_571_claim = ATOMIC_FLAG_INIT;

static const unsigned char *loom_571_asset_bytes(void)
{
    unsigned char *published = atomic_load_explicit(&loom_571_cache, memory_order_acquire);
    if (published) return published;
    for (unsigned i = 0;; ++i) {
        if (!atomic_flag_test_and_set_explicit(&loom_571_claim, memory_order_acquire)) break;
        published = atomic_load_explicit(&loom_571_cache, memory_order_acquire);
        if (published || i == 100) return published;
        loom_571_wait();
    }
    published = atomic_load_explicit(&loom_571_cache, memory_order_acquire);
    if (!published) {
        unsigned char *piece = loom_571_alloc(LOOM_SYSTEM_UNCOMPRESSED_BYTES);
        if (piece) {
            size_t n = loom_571_inflate(piece, LOOM_SYSTEM_UNCOMPRESSED_BYTES,
                                         loom_system_deflate, sizeof(loom_system_deflate));
            unsigned char digest[32];
            if (n == LOOM_SYSTEM_UNCOMPRESSED_BYTES && loom_system_sha256(piece, n, digest) &&
                !memcmp(digest, loom_system_whole_sha, sizeof(digest))) {
                published = piece;
                atomic_store_explicit(&loom_571_cache, piece, memory_order_release);
            } else {
                free(piece);
            }
        }
    }
    atomic_flag_clear_explicit(&loom_571_claim, memory_order_release);
    return published;
}
