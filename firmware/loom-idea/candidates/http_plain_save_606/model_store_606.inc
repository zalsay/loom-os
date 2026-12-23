/* Plain-text model profile store for HTTP save candidate.
 * No encryption. Record = magic(4) + profile + crc32(4).
 * Atomic write via .new + fsync + rename, same as 575/605 pattern. */
#include "model_profile_606.h"
#include <string.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <sys/stat.h>
#include <unistd.h>

#include <stdatomic.h>

/* One owner for the full read/modify/write, including local UI saves. */
static atomic_flag m606_busy=ATOMIC_FLAG_INIT;
static uint32_t m606_crc32(const void *data,size_t len) {
    const unsigned char *p=data;
    uint32_t crc=0xffffffffu;
    while(len--) {
        crc^=*p++;
        for(unsigned i=0;i<8;i++) crc=(crc>>1)^((crc&1)?0xedb88320u:0);
    }
    return ~crc;
}

#ifdef LOOM606_HOST
#define M606_FILE "model-profile-dev-606"
#else
#define M606_FILE "/nand/loom-os/model-profile-dev-606"
#endif

static int m575_load(m575_profile_t *p) {
    m575_wipe(p,sizeof *p);
    int fd=open(M606_FILE,O_RDONLY|O_NONBLOCK|O_NOFOLLOW);
    if(fd<0) return errno==ENOENT ? M575_EMPTY : M575_BAD;
    uint8_t buf[M606_RECORD_SIZE],tail;
    struct stat st;
    bool ok=fstat(fd,&st)==0 && S_ISREG(st.st_mode) && st.st_size==sizeof buf &&
        read(fd,buf,sizeof buf)==sizeof buf && read(fd,&tail,1)==0;
    int closed=close(fd);
    if(ok && closed==0) {
        uint32_t magic,crc;
        memcpy(&magic,buf,4);
        memcpy(&crc,buf+sizeof buf-4,4);
        uint32_t expect=m606_crc32(buf+4,sizeof(m575_profile_t));
        if(magic==M606_MAGIC && crc==expect) {
            memcpy(p,buf+4,sizeof *p);
            ok=m575_profile_valid(p);
        } else ok=false;
    }
    m575_wipe(buf,sizeof buf);
    if(ok && !closed) return M575_OK;
    m575_wipe(p,sizeof *p);
    return M575_BAD;
}

static bool m606_write(const m575_profile_t *p) {
    uint8_t buf[M606_RECORD_SIZE];
    if(!m575_profile_valid(p)) return false;
    memcpy(buf,&(uint32_t){M606_MAGIC},4);
    memcpy(buf+4,p,sizeof *p);
    uint32_t crc=m606_crc32(buf+4,sizeof *p);
    memcpy(buf+sizeof buf-4,&crc,4);
    static const char tmp[]=M606_FILE ".new";
    bool ok=false;
    if(unlink(tmp)!=0 && errno!=ENOENT) goto out;
    int fd=open(tmp,O_CREAT|O_EXCL|O_WRONLY|O_NOFOLLOW,0600);
    if(fd<0) goto out;
    ok=write(fd,buf,sizeof buf)==sizeof buf && fsync(fd)==0;
    if(close(fd)!=0) ok=false;
    if(ok) {
        int rd=open(tmp,O_RDONLY|O_NONBLOCK|O_NOFOLLOW);
        uint8_t verify[M606_RECORD_SIZE],tail;
        ok=rd>=0 && read(rd,verify,sizeof verify)==sizeof verify &&
            read(rd,&tail,1)==0 && memcmp(verify,buf,sizeof buf)==0;
        if(rd>=0 && close(rd)!=0) ok=false;
        m575_wipe(verify,sizeof verify);
    }
    if(!ok || rename(tmp,M606_FILE)!=0) {
        (void)unlink(tmp);
        ok=false;
    }
out:
    m575_wipe(buf,sizeof buf);
    return ok;
}

static bool m575_save(const m575_profile_t *p) {
    if(atomic_flag_test_and_set(&m606_busy)) return false;
    bool ok=m606_write(p);
    atomic_flag_clear(&m606_busy);
    return ok;
}
