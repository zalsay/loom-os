/* The exact verified 4bpp glyph plane is materialized, not re-rasterized or
 * resized. All descriptor/kerning/cmap/fallback data remain stock bytes. */
extern bool loom_system_sha256(const unsigned char *, size_t, unsigned char [32]);
#include <string.h>

static _Atomic(unsigned char *) loom_571_font_cache;
static atomic_flag loom_571_font_claim = ATOMIC_FLAG_INIT;

static const unsigned char *loom_571_font_data(void)
{
    unsigned char *p = atomic_load_explicit(&loom_571_font_cache, memory_order_acquire);
    if (p) return p;
    for (unsigned i = 0;; ++i) {
        if (!atomic_flag_test_and_set_explicit(&loom_571_font_claim, memory_order_acquire)) break;
        p = atomic_load_explicit(&loom_571_font_cache, memory_order_acquire);
        if (p || i == 100) return p;
        loom_571_wait();
    }
    p = atomic_load_explicit(&loom_571_font_cache, memory_order_acquire);
    if (!p) {
        unsigned char *fresh = loom_571_alloc(LOOM_571_FONT_RAW_BYTES);
        if (fresh) {
            size_t n = loom_571_inflate(fresh, LOOM_571_FONT_RAW_BYTES,
                loom_571_font_deflate, sizeof(loom_571_font_deflate));
            unsigned char digest[32];
            if (n == LOOM_571_FONT_RAW_BYTES && loom_system_sha256(fresh, n, digest)
                && !memcmp(digest, loom_571_font_sha, sizeof(digest))) {
                p = fresh;
                atomic_store_explicit(&loom_571_font_cache, p, memory_order_release);
            } else free(fresh);
        }
    }
    atomic_flag_clear_explicit(&loom_571_font_claim, memory_order_release);
    return p;
}

static const void *loom_571_font_get_bitmap(lv_font_glyph_dsc_t *glyph, lv_draw_buf_t *target)
{
    const uint8_t *bytes = loom_571_font_data();
    if (!bytes) return NULL;
    lv_font_fmt_txt_dsc_t descriptor = font_dsc;
    lv_font_t face = *glyph->resolved_font;
    lv_font_glyph_dsc_t view = *glyph;
    descriptor.glyph_bitmap = bytes;
    face.dsc = &descriptor;
    view.resolved_font = &face;
    return lv_font_get_bitmap_fmt_txt(&view, target);
}
