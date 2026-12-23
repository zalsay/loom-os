/* Capacity experiment only: a single immutable release artifact from the
 * already-mounted SYSTEM resource path. No write, fallback or installation. */
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>

#ifndef LOOM_PACK_HOST
static int loom_pack_open(void) {
    int flags=O_RDONLY;
#ifdef O_NOFOLLOW
    flags|=O_NOFOLLOW;
#endif
#ifdef O_NONBLOCK
    flags|=O_NONBLOCK;
#endif
    return open(LOOM_PACK_FILE,flags);
}
#endif

static unsigned char *loom_pack_load(void) {
    const int fd=loom_pack_open();
    if(fd<0) return NULL;
    unsigned char *content=NULL;
    struct stat st;
    bool ready=false;
    if(fstat(fd,&st)==0 && S_ISREG(st.st_mode) && st.st_size==LOOM_SYSTEM_COMPRESSED_BYTES) {
        content=loom_571_alloc(LOOM_SYSTEM_COMPRESSED_BYTES);
        if(content) {
            size_t seen=0;
            while(seen<LOOM_SYSTEM_COMPRESSED_BYTES) {
                size_t left=LOOM_SYSTEM_COMPRESSED_BYTES-seen;
                const ssize_t got=read(fd,content+seen,left>8192 ? 8192 : left);
                if(got<=0 || (size_t)got>left) break;
                seen+=(size_t)got;
            }
            unsigned char tail,digest[32];
            ready=seen==LOOM_SYSTEM_COMPRESSED_BYTES && read(fd,&tail,1)==0 &&
                  loom_system_sha256(content,seen,digest) &&
                  !memcmp(digest,loom_pack_sha,sizeof digest);
        }
    }
    if(close(fd)!=0) ready=false;
    if(ready) return content;
    free(content);
    return NULL;
}
