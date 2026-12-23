/* Local test adapter; no firmware or network runtime. */
#define LOOM_571_HOST 1
#include <assert.h>
#include <stddef.h>
#include <stdlib.h>
#include <zlib.h>
static unsigned char *loom_571_alloc(size_t bytes) { return malloc(bytes); }
static void loom_571_wait(void) { assert(!"single-thread host font test"); }
static size_t loom_571_inflate(unsigned char *p, size_t size, const unsigned char *in, size_t len)
{
    z_stream s = { .next_in = (Bytef *)(const void *)in, .avail_in = (uInt)len,
                   .next_out = p, .avail_out = (uInt)size };
    assert(inflateInit2(&s,-15)==Z_OK);
    const int state=inflate(&s,Z_FINISH);
    const size_t n=s.total_out;
    assert(inflateEnd(&s)==Z_OK);
    return state==Z_STREAM_END ? n : 0;
}
