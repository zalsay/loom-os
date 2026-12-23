/* One release-specific resource, no runtime names or user payloads. This
 * engine is shared with the power-loss fixture. The production caller must be
 * the exclusive trusted SYSTEM resource owner on the existing DATA mount. */
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define L617_BYTES 69937u
#define L617_RELEASE_ID "6k3uifom2sps5dbgnguislabmu4g7yjk7ogfnufn52bm3jlluzzq"
#define L617_DIRECTORY "/nand/loom-os/system-bundles"
#define L617_OWNER_ROOT "/nand/loom-os"
#define L617_FINAL L617_DIRECTORY "/system-" L617_RELEASE_ID ".bin"
#define L617_PART_A L617_DIRECTORY "/.a-" L617_RELEASE_ID
#define L617_PART_B L617_DIRECTORY "/.b-" L617_RELEASE_ID

static const uint8_t l617_pack_sha[32]={
    0xf2,0xb7,0x44,0x15,0xcc,0xd4,0x9f,0x2e,0x8c,0x26,0x69,0xa8,0x89,0x2c,0x01,0x65,
    0x38,0x6f,0xe1,0x2a,0xfb,0x8c,0x56,0xd0,0xad,0xee,0x82,0xcd,0xa5,0x6b,0xa6,0x73
};
_Static_assert(sizeof("system-" L617_RELEASE_ID ".bin")-1==63,"LittleFS final name");
_Static_assert(sizeof(".a-" L617_RELEASE_ID)-1<64,"LittleFS temporary name");

typedef enum { L617_MISSING,L617_DIR,L617_REGULAR,L617_OTHER,L617_IO_ERROR } l617_kind;
typedef enum {
    L617_PREPARED=0,L617_ALREADY_READY,L617_NOT_AUTHORIZED,L617_SEAL_ERROR,
    L617_CONFLICT,L617_NO_TEMPORARY_SLOT,L617_STORAGE_ERROR
} l617_result;

typedef struct {
    bool (*sha_matches)(const uint8_t *,size_t,const uint8_t sha[32]);
    l617_kind (*entry)(const char *);
    bool (*exact)(const char *,const uint8_t *,size_t);
    bool (*create_dir)(const char *);
    bool (*create_exclusive_sync)(const char *,const uint8_t *,size_t);
    /* Atomic same-directory promotion; the namespace must be held exclusively.
       Any existing destination is a hard failure and must never be replaced. */
    bool (*promote_new)(const char *,const char *);
} l617_stage_fs;

static bool l617_confirmed(const l617_stage_fs *fs,const uint8_t *built_resource) {
    return fs->entry(L617_FINAL)==L617_REGULAR && fs->exact(L617_FINAL,built_resource,L617_BYTES);
}

static l617_result l617_prepare(const l617_stage_fs *fs,const uint8_t *built_resource,bool from_local_owner) {
    if(!from_local_owner) return L617_NOT_AUTHORIZED;
    if(!built_resource || !fs->sha_matches(built_resource,L617_BYTES,l617_pack_sha))
        return L617_SEAL_ERROR;
    const l617_kind final=fs->entry(L617_FINAL);
    if(final==L617_REGULAR)
        return fs->exact(L617_FINAL,built_resource,L617_BYTES) ? L617_ALREADY_READY : L617_CONFLICT;
    if(final!=L617_MISSING) return final==L617_IO_ERROR ? L617_STORAGE_ERROR : L617_CONFLICT;
    if(fs->entry(L617_OWNER_ROOT)!=L617_DIR) return L617_STORAGE_ERROR;
    const l617_kind parent=fs->entry(L617_DIRECTORY);
    if(parent==L617_MISSING) {
        if(!fs->create_dir(L617_DIRECTORY) || fs->entry(L617_DIRECTORY)!=L617_DIR)
            return L617_STORAGE_ERROR;
    } else if(parent!=L617_DIR) return L617_CONFLICT;

    static const char *const slots[]={L617_PART_A,L617_PART_B};
    const char *usable=NULL,*empty=NULL;
    for(size_t i=0;i<sizeof slots/sizeof *slots;i++) {
        const l617_kind k=fs->entry(slots[i]);
        if(k==L617_REGULAR && fs->exact(slots[i],built_resource,L617_BYTES)) {
            usable=slots[i];
            break;
        }
        if(k==L617_MISSING && !empty) empty=slots[i];
        else if(k==L617_IO_ERROR) return L617_STORAGE_ERROR;
        /* No deletion of interrupted or unexpected files, even in reserved
           staging space. The other exact reserved slot can be tried on an
           explicit later attempt. */
    }
    if(!usable) {
        if(!empty) return L617_NO_TEMPORARY_SLOT;
        if(!fs->create_exclusive_sync(empty,built_resource,L617_BYTES) ||
           !fs->exact(empty,built_resource,L617_BYTES)) return L617_STORAGE_ERROR;
        usable=empty;
    }
    if(fs->entry(L617_FINAL)!=L617_MISSING) return L617_CONFLICT;
    if(!fs->promote_new(usable,L617_FINAL) || !l617_confirmed(fs,built_resource))
        return L617_STORAGE_ERROR;
    return L617_PREPARED;
}
