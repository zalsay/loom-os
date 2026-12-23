#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <zlib.h>
#include <CommonCrypto/CommonDigest.h>

bool loom_system_sha256(const unsigned char *p, size_t n, unsigned char digest[32])
{
    assert(n <= 512*1024);
    return CC_SHA256(p, (CC_LONG)n, digest) == digest;
}

#define LOOM_571_HOST 1
static unsigned fault, allocs;
static unsigned char *loom_571_alloc(size_t size)
{
    allocs++;
    return fault == 1 ? NULL : malloc(size);
}
static void loom_571_wait(void) { assert(!"single-thread fixture should not wait"); }
static size_t loom_571_inflate(unsigned char *data, size_t size,
                               const unsigned char *in, size_t in_size)
{
    if (fault == 2) return size - 1;
    z_stream z = {.next_in = (Bytef *)(uintptr_t)in, .avail_in = (uInt)in_size,
                  .next_out = data, .avail_out = (uInt)size};
    assert(inflateInit2(&z, -15)==Z_OK);
    assert(inflate(&z, Z_FINISH)==Z_STREAM_END);
    assert(z.total_out==size && z.total_in==in_size);
    assert(inflateEnd(&z)==Z_OK);
    if (fault == 3) data[size/2] ^= 1;
    return size;
}

#include "loom_system_assets.c"

int main(int argc, char **argv)
{
    assert(argc == 2);
    loom_system_view_t view={0};
    const char *path="/system/main.lua";
    for (fault=1; fault<=3; fault++) {
        assert(loom_system_read(path,strlen(path), &view) == LOOM_SYSTEM_INTEGRITY_ERROR);
        assert(!view.data && view.size==0);
        assert(!atomic_load(&loom_571_cache));
    }
    fault=0;
    assert(loom_system_read("/system/../unknown",18,&view) == LOOM_SYSTEM_INVALID_PATH && !view.data);
    assert(loom_system_asset_count()==74);
    for (size_t i=0; i<loom_system_asset_count(); i++) {
        const char *name=loom_system_asset_name(i);
        char from[1024], bound[192];
        assert(snprintf(from,sizeof(from),"%s/%s",argv[1],name)<(int)sizeof(from));
        assert(snprintf(bound,sizeof(bound),"/system/%s",name)<(int)sizeof(bound));
        FILE *actual = fopen(from,"rb");
        assert(actual);
        assert(loom_system_read(bound,strlen(bound),&view)==LOOM_SYSTEM_OK);
        assert(view.data && view.size);
        for (size_t j=0; j<view.size; j++) assert(fgetc(actual)==(int)view.data[j]);
        assert(fgetc(actual)==EOF && fclose(actual)==0);
        loom_system_view_t again;
        assert(loom_system_read(bound,strlen(bound),&again)==LOOM_SYSTEM_OK);
        assert(again.data==view.data && again.size==view.size);
    }
    assert(allocs==4);
    assert(loom_system_read("/system/missing.lua",19,&view)==LOOM_SYSTEM_NOT_FOUND && !view.data);
    puts("PASS 74 exact files; OOM, short decode and corrupt digest fail closed; one stable immutable cache.");
}
