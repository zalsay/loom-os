/* Host-only harness. This program has no USB, device-node or network support. */
#include "lfs.h"
#include <assert.h>
#include <setjmp.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { BLOCK_MAX=4096, BLOCKS=352, BUNDLE_SIZE=341517, COPY_SIZE=4096 };
static unsigned char disk[BLOCK_MAX * BLOCKS], origin[sizeof disk], bundle[BUNDLE_SIZE];
static unsigned char rcache[BLOCK_MAX], wcache[BLOCK_MAX], fcache[BLOCK_MAX];
static unsigned char ahead[128];
static lfs_t fs;
static struct lfs_config cfg;
static lfs_size_t page;
static unsigned step, cut, pattern;
static jmp_buf stop;
static char dst[124];
static const char dir[]="/loom-os/system-bundles";
static const char pending[]="/loom-os/system-bundles/.recipe-573-incomplete";
static const char *const legacy[] = {
    "/loom-os/apps/hello-a", "/loom-os/apps/hello-b",
    "/loom-os/packages/hello-a", "/loom-os/packages/hello-b",
    "/loom-os/state/paired-fixture", "/loom-os/system-bundles/system-previous"
};

/* Logical overwrite-capable NAND pages. A cut can preserve the prior page,
 * commit its prefix only, or commit the page, and there is no cleanup callback.
 * This exercises LittleFS recovery, not the physical NAND/WL fault model. */
static int read_page(const struct lfs_config *c, lfs_block_t b,lfs_off_t o,
                     void *p,lfs_size_t n) {
    assert(b<BLOCKS && o+n<=c->block_size);
    memcpy(p,disk+b*c->block_size+o,n);
    return 0;
}
static int program(const struct lfs_config *c,lfs_block_t b,lfs_off_t o,
                   const void *p,lfs_size_t n) {
    assert(b<BLOCKS && o+n<=c->block_size);
    unsigned char *dest=disk+b*c->block_size+o;
    bool chop=++step==cut;
    if (chop) {
        size_t commit=(pattern==0 ? 0 : pattern==1 ? n/2 : n);
        memcpy(dest,p,commit);
        longjmp(stop,1);
    }
    memcpy(dest,p,n);
    return 0;
}
static int erase_page(const struct lfs_config *c,lfs_block_t b) {
    /* The reviewed BDL is logical; LittleFS erase is not a raw NAND erase. */
    assert(c->block_size==page && b<BLOCKS);
    return 0;
}
static int sync_media(const struct lfs_config *c) {
    assert(c==&cfg);
    if (++step==cut) longjmp(stop,1);
    return 0;
}
static void geometry(lfs_size_t pagesize, lfs_size_t max_name) {
    page=pagesize;
    assert(page<=BLOCK_MAX);
    cfg=(struct lfs_config){
        .read=read_page,.prog=program,.erase=erase_page,.sync=sync_media,
        .read_size=page,.prog_size=page,.block_size=page,.block_count=BLOCKS,
        .block_cycles=512,.cache_size=page,.lookahead_size=sizeof ahead,
        .read_buffer=rcache,.prog_buffer=wcache,.lookahead_buffer=ahead,.name_max=max_name,
    };
}
static bool exact(const char *path,const unsigned char *bytes,lfs_size_t len) {
    struct lfs_info i;
    if (lfs_stat(&fs,path,&i) || i.type!=LFS_TYPE_REG || i.size!=len) return false;
    const struct lfs_file_config fc={.buffer=fcache};
    lfs_file_t f={0};
    if (lfs_file_opencfg(&fs,&f,path,LFS_O_RDONLY,&fc)) return false;
    unsigned char data[COPY_SIZE];
    bool good=true;
    for (lfs_size_t off=0;off<len;) {
        lfs_size_t n=len-off<sizeof data ? len-off : sizeof data;
        if (lfs_file_read(&fs,&f,data,n)!=(lfs_ssize_t)n || memcmp(data,bytes+off,n)) {
            good=false;
            break;
        }
        off+=n;
    }
    if (good) good=lfs_file_read(&fs,&f,data,1)==0;
    return lfs_file_close(&fs,&f)==0 && good;
}
static int allocate(const char *name,const unsigned char *bytes,lfs_size_t len) {
    const struct lfs_file_config fc={.buffer=fcache};
    lfs_file_t f={0};
    int rc=lfs_file_opencfg(&fs,&f,name,LFS_O_WRONLY|LFS_O_CREAT|LFS_O_EXCL,&fc);
    if (rc) return rc;
    for (lfs_size_t off=0;off<len;) {
        lfs_size_t n=len-off<COPY_SIZE ? len-off : COPY_SIZE;
        lfs_ssize_t written=lfs_file_write(&fs,&f,bytes+off,n);
        if (written!=(lfs_ssize_t)n) {
            lfs_file_close(&fs,&f);
            return written<0 ? written : LFS_ERR_IO;
        }
        off+=n;
    }
    rc=lfs_file_sync(&fs,&f);
    int closed=lfs_file_close(&fs,&f);
    return rc ? rc : closed;
}
/* Offline proof algorithm for a future approved exclusive updater.
 * Never pointed at /nand or integrated in shipping transport. */
static int stage(void) {
    struct lfs_fsinfo info;
    int rc=lfs_fs_stat(&fs,&info);
    if (rc || strlen(strrchr(dst,'/')+1)>info.name_max) return LFS_ERR_INVAL;
    struct lfs_info item;
    rc=lfs_stat(&fs,dst,&item);
    if (!rc) return exact(dst,bundle,sizeof bundle) ? 0 : LFS_ERR_EXIST;
    if (rc!=LFS_ERR_NOENT) return rc;
    rc=lfs_mkdir(&fs,dir);
    if (rc && rc!=LFS_ERR_EXIST) return rc;
    if (lfs_stat(&fs,dir,&item) || item.type!=LFS_TYPE_DIR) return LFS_ERR_INVAL;
    rc=allocate(pending,bundle,sizeof bundle);
    if (rc) return rc; /* Never remove another update's file, including after a cut. */
    if (!exact(pending,bundle,sizeof bundle)) return LFS_ERR_CORRUPT;
    if (lfs_stat(&fs,dst,&item)!=LFS_ERR_NOENT) return LFS_ERR_EXIST;
    rc=lfs_rename(&fs,pending,dst);
    if (rc) return rc;
    return exact(dst,bundle,sizeof bundle) ? 0 : LFS_ERR_CORRUPT;
}
static void keep_legacy(unsigned n) {
    for (unsigned i=0;i<n;i++) {
        const unsigned char *p=(const unsigned char *)legacy[i];
        assert(exact(legacy[i],p,(lfs_size_t)strlen(legacy[i])));
    }
}
static void initialize(bool old_bundle) {
    cut=step=0;
    memset(disk,0xff,sizeof disk);
    assert(!lfs_format(&fs,&cfg) && !lfs_mount(&fs,&cfg));
    assert(!lfs_mkdir(&fs,"/loom-os") && !lfs_mkdir(&fs,"/loom-os/apps"));
    assert(!lfs_mkdir(&fs,"/loom-os/packages") && !lfs_mkdir(&fs,"/loom-os/state"));
    if (old_bundle) assert(!lfs_mkdir(&fs,dir));
    for (unsigned i=0;i<(old_bundle ? 6U : 5U);i++)
        assert(!allocate(legacy[i],(const unsigned char *)legacy[i],(lfs_size_t)strlen(legacy[i])));
    assert(!lfs_unmount(&fs));
    memcpy(origin,disk,sizeof disk);
}
static unsigned check_cuts(bool old_bundle) {
    initialize(old_bundle);
    assert(!lfs_mount(&fs,&cfg));
    step=0;
    assert(!stage());
    unsigned success_steps=step;
    assert(success_steps>65);
    assert(exact(dst,bundle,sizeof bundle));
    unsigned saved=step;
    assert(!stage() && step==saved);
    assert(!lfs_unmount(&fs));

    unsigned visible=0;
    for (unsigned i=1;i<=success_steps;i++) {
        for (unsigned p=0;p<3;p++) {
            memcpy(disk,origin,sizeof disk);
            memset(&fs,0,sizeof fs);
            assert(!lfs_mount(&fs,&cfg));
            step=0;
            pattern=p;
            cut=i;
            if (!setjmp(stop)) { (void)stage(); assert(!"expected injected loss"); }
            cut=0;
            memset(&fs,0,sizeof fs);
            assert(!lfs_mount(&fs,&cfg));
            keep_legacy(old_bundle ? 6U : 5U);
            struct lfs_info listing;
            int target=lfs_stat(&fs,dst,&listing);
            if (target==0) {
                assert(exact(dst,bundle,sizeof bundle));
                visible++;
            } else assert(target==LFS_ERR_NOENT);
            assert(!lfs_unmount(&fs));
        }
    }
    assert(visible>0 && visible<3*success_steps);
    printf("{\"page_bytes\":%u,\"name_max\":%u,\"older_package_present\":%s,\"fault_cases\":%u,\"new_visible_only_after_commit\":%u}\n",
           (unsigned)page,(unsigned)cfg.name_max,old_bundle?"true":"false",3*success_steps,visible);
    return 3*success_steps;
}
int main(int argc,char **argv) {
    assert(argc==3 && strlen(argv[2])==63 && !strchr(argv[2],'/'));
    assert(snprintf(dst,sizeof dst,"%s/%s",dir,argv[2])<(int)sizeof dst);
    FILE *in=fopen(argv[1],"rb");
    assert(in && fread(bundle,1,sizeof bundle,in)==sizeof bundle && fgetc(in)==EOF && !fclose(in));
    unsigned cases=0;
    geometry(2048,64);
    cases+=check_cuts(false);
    cases+=check_cuts(true);
    geometry(4096,255);
    cases+=check_cuts(false);
    cases+=check_cuts(true);
    initialize(true);
    assert(!lfs_mount(&fs,&cfg));
    assert(!allocate(dst,(const unsigned char *)"bad",3));
    unsigned before=step;
    assert(stage()==LFS_ERR_EXIST && step==before && exact(dst,(const unsigned char *)"bad",3));
    keep_legacy(6);
    assert(!lfs_unmount(&fs));

    initialize(true);
    assert(!lfs_mount(&fs,&cfg));
    assert(!allocate(pending,bundle,128));
    before=step;
    assert(stage()==LFS_ERR_EXIST && step==before && exact(pending,bundle,128));
    keep_legacy(6);
    assert(!lfs_unmount(&fs));

    geometry(2048,62);
    initialize(true);
    assert(!lfs_mount(&fs,&cfg));
    before=step;
    assert(stage()==LFS_ERR_INVAL && step==before);
    keep_legacy(6);
    assert(!lfs_unmount(&fs));
    printf("{\"fault_cases_total\":%u,\"existing_different_bundle_untouched\":true,\"stale_temp_untouched\":true,\"short_filesystem_limit_blocks\":true}\n",cases);
    return 0;
}
