/* Optional precursor firmware, compiled only when a specifically authorized
 * physical local action is wired. No startup write, status-triggered write,
 * USB method, browser or Lua entry, and no external caller-supplied content. */
#include <errno.h>
#include <fcntl.h>
#include <stdatomic.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
#include "stage_release.inc"

extern bool loom_system_sha256(const unsigned char *,size_t,unsigned char [32]);
static atomic_flag l617_staging_owner=ATOMIC_FLAG_INIT;
static bool l617_verify_seal(const uint8_t *p,size_t n,const uint8_t want[32]) {
    uint8_t real[32];
    return loom_system_sha256(p,n,real) && !memcmp(want,real,sizeof real);
}
static l617_kind l617_vfs_entry(const char *p) {
    struct stat st;
    /* Only the already-mounted private LittleFS DATA namespace may supply
       this backend. Its VFS has stat and no symbolic-link facility. */
    if(stat(p,&st)!=0) return errno==ENOENT ? L617_MISSING : L617_IO_ERROR;
    return S_ISDIR(st.st_mode) ? L617_DIR : S_ISREG(st.st_mode) ? L617_REGULAR : L617_OTHER;
}
static int l617_no_follow(void) {
    int flags=0;
#ifdef O_NOFOLLOW
    flags|=O_NOFOLLOW;
#endif
#ifdef O_NONBLOCK
    flags|=O_NONBLOCK;
#endif
    return flags;
}
static bool l617_vfs_exact(const char *path,const uint8_t *expected,size_t n) {
    const int fd=open(path,O_RDONLY|l617_no_follow());
    if(fd<0) return false;
    struct stat st;
    bool ok=fstat(fd,&st)==0 && S_ISREG(st.st_mode) && st.st_size==(off_t)n;
    uint8_t bytes[384];
    for(size_t at=0;ok && at<n;) {
        const size_t count=n-at<sizeof bytes ? n-at : sizeof bytes;
        ok=read(fd,bytes,count)==(ssize_t)count && !memcmp(bytes,expected+at,count);
        at+=count;
    }
    uint8_t tail;
    if(ok) ok=read(fd,&tail,1)==0;
    return close(fd)==0 && ok;
}
static bool l617_vfs_create(const char *path,const uint8_t *bytes,size_t n) {
    const int fd=open(path,O_WRONLY|O_CREAT|O_EXCL|l617_no_follow(),0600);
    if(fd<0) return false;
    bool ok=true;
    for(size_t at=0;ok && at<n;) {
        const size_t count=n-at<4096 ? n-at : 4096;
        ok=write(fd,bytes+at,count)==(ssize_t)count;
        at+=count;
    }
    if(ok) ok=fsync(fd)==0;
    return close(fd)==0 && ok;
}
static bool l617_vfs_dir(const char *p) { return mkdir(p,0700)==0; }
static bool l617_vfs_promote(const char *from,const char *to) {
    /* LittleFS has atomic rename, not rename-if-absent. The local worker lock
       covers all access to this private role's fixed names. Integration must
       establish that no other producer can write this reserved namespace. */
    return l617_vfs_entry(to)==L617_MISSING && rename(from,to)==0;
}
static const l617_stage_fs l617_vfs={
    l617_verify_seal,l617_vfs_entry,l617_vfs_exact,l617_vfs_dir,l617_vfs_create,l617_vfs_promote
};
/* The caller supplies only the linked release artifact, not a disk or network
   buffer. This private seam is not an externally available privilege. */
static l617_result l617_from_confirmed_local_worker(const uint8_t (*const embedded)[L617_BYTES]) {
    if(!embedded || atomic_flag_test_and_set_explicit(&l617_staging_owner,memory_order_acq_rel))
        return L617_NOT_AUTHORIZED;
    const l617_result result=l617_prepare(&l617_vfs,*embedded,true);
    atomic_flag_clear_explicit(&l617_staging_owner,memory_order_release);
    return result;
}
