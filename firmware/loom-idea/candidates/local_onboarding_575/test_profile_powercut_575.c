/* Same pinned LittleFS logic as 573, now verify replacement of an existing record. */
#define main inert_573_main
#include "../retained_update_573/test_littlefs_stage.c"
#undef main
#include "model_profile_575.h"
static const char profile_path[]="/loom-os/model-profile-v1";
static const char new_path[]="/loom-os/model-profile-v1.new";
static uint8_t before[M575_BOX],after[M575_BOX];

static int update_fixture(void) {
    int rc=lfs_remove(&fs,new_path);
    if(rc && rc!=LFS_ERR_NOENT) return rc;
    rc=allocate(new_path,after,sizeof after);
    if(rc) return rc;
    if(!exact(new_path,after,sizeof after)) return LFS_ERR_CORRUPT;
    return lfs_rename(&fs,new_path,profile_path);
}
static unsigned verify(unsigned page_size,unsigned name_size) {
    geometry(page_size,name_size);
    initialize(true);
    assert(!lfs_mount(&fs,&cfg));
    assert(!allocate(profile_path,before,sizeof before));
    assert(!lfs_unmount(&fs));
    memcpy(origin,disk,sizeof disk);
    assert(!lfs_mount(&fs,&cfg));
    step=0;
    assert(!update_fixture());
    unsigned size=step;
    assert(size>3 && exact(profile_path,after,sizeof after));
    assert(!lfs_unmount(&fs));
    unsigned old_count=0,new_count=0;
    for(unsigned i=1;i<=size;i++) {
        for(unsigned phase=0;phase<3;phase++) {
            memcpy(disk,origin,sizeof disk);
            memset(&fs,0,sizeof fs);
            assert(!lfs_mount(&fs,&cfg));
            step=0;
            cut=i;
            pattern=phase;
            if(!setjmp(stop)) { (void)update_fixture(); assert(!"power loss did not trigger"); }
            cut=0;
            memset(&fs,0,sizeof fs);
            assert(!lfs_mount(&fs,&cfg));
            keep_legacy(6);
            if(exact(profile_path,before,sizeof before)) old_count++;
            else { assert(exact(profile_path,after,sizeof after)); new_count++; }
            assert(!lfs_unmount(&fs));
        }
    }
    assert(old_count && new_count);
    printf("{\"page_bytes\":%u,\"cases\":%u,\"old_valid\":%u,\"new_valid\":%u}\n",
           page_size,size*3,old_count,new_count);
    return size*3;
}
int main(void) {
    for(unsigned i=0;i<sizeof before;i++) {
        before[i]=(uint8_t)(i*37+71);
        after[i]=(uint8_t)(i*19+23);
    }
    unsigned n=verify(2048,64);
    n+=verify(4096,255);
    printf("{\"total_fault_cases\":%u,\"partial_profile_visible\":false,\"other_records_unchanged\":true,\"real_board_power_cut\":false}\n",n);
    return 0;
}
