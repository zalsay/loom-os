#include "lvgl.h"
#include "src/font/fmt_txt/lv_font_fmt_txt.h"
#include <CommonCrypto/CommonDigest.h>
#include <assert.h>
#include <string.h>
#include <stdio.h>

extern const lv_font_t baseline_14;
extern const lv_font_t baseline_36;

bool loom_system_sha256(const unsigned char *body, size_t len, unsigned char digest[32])
{
    assert(len < 65536);
    return CC_SHA256(body, (CC_LONG)len, digest)==digest;
}

bool lv_font_get_glyph_dsc_fmt_txt(const lv_font_t *f, lv_font_glyph_dsc_t *d, uint32_t a, uint32_t b)
{
    (void)f; (void)d; (void)a; (void)b;
    return false;
}

const void *lv_font_get_bitmap_fmt_txt(lv_font_glyph_dsc_t *gd, lv_draw_buf_t *buf)
{
    (void)buf;
    const lv_font_fmt_txt_dsc_t *f = gd->resolved_font->dsc;
    return f->glyph_bitmap;  /* Test byte-exact handoff to the stock bitmap renderer. */
}

static void expect(const lv_font_t *plain, const lv_font_t *packed, size_t bytes)
{
    const lv_font_fmt_txt_dsc_t *a=plain->dsc, *b=packed->dsc;
    assert(plain->line_height==packed->line_height && plain->base_line==packed->base_line);
    assert(plain->fallback==packed->fallback);
    assert(plain->get_glyph_dsc==packed->get_glyph_dsc);
    assert(a->bpp==b->bpp && a->stride==b->stride && a->bitmap_format==b->bitmap_format &&
           a->cmap_num==b->cmap_num && a->kern_scale==b->kern_scale);
    assert(b->glyph_bitmap==NULL);
    lv_font_glyph_dsc_t g={.resolved_font=packed,.req_raw_bitmap=1};
    const uint8_t *loaded = packed->get_glyph_bitmap(&g,NULL);
    assert(g.resolved_font==packed && g.req_raw_bitmap==1);
    assert(loaded && !memcmp(loaded,a->glyph_bitmap,bytes));
    g.req_raw_bitmap=0;
    assert(packed->get_glyph_bitmap(&g,NULL)==loaded);
    assert(g.resolved_font==packed && g.req_raw_bitmap==0);
}

int main(void)
{
    expect(&baseline_14,&lv_font_montserrat_14,8832);
    expect(&baseline_36,&lv_font_montserrat_36,52589);
    puts("PASS complete 14px/36px glyph planes byte-for-byte through the wrapper; original caller descriptor unchanged.");
    return 0;
}
