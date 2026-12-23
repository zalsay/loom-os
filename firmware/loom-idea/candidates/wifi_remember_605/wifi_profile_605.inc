/* Host-verified Wi-Fi record and transaction primitives, pending native integration.
 * A record has a separate storage path and crypto domain from the AI Model profile.
 */
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#include <errno.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>

enum { L605_EMPTY=0,L605_LOADED=1,L605_INVALID=-1,L605_NO_PROTECTION=-2 };
typedef struct { char ssid[33],password[64]; } l605_network;
enum { L605_NONCE=12,L605_TAG=16,L605_BOX=sizeof(l605_network)+L605_NONCE+L605_TAG };

#ifndef L605_STORE_PATH
#define L605_STORE_PATH "/nand/loom-os/wifi-sta-v1"
#endif
#define L605_STAGE_PATH L605_STORE_PATH ".new"

static bool l605_valid(const l605_network *v) {
    const size_t n=strnlen(v->ssid,sizeof v->ssid);
    const size_t k=strnlen(v->password,sizeof v->password);
    return n && n<sizeof v->ssid && (k==0 || (k>=8 && k<sizeof v->password));
}

/* These use the native protected storage provider or only a synthetic test adapter. */
static int l605_storage_ready(void);
static bool l605_crypt(bool seal,const l605_network *in,l605_network *out,uint8_t *box);
static void l605_wipe(void *p,size_t n);

static int l605_load(l605_network *v) {
    l605_wipe(v,sizeof *v);
    if(!l605_storage_ready()) return L605_NO_PROTECTION;
    int f=open(L605_STORE_PATH,O_RDONLY|O_NONBLOCK|O_NOFOLLOW);
    if(f<0) return errno==ENOENT ? L605_EMPTY:L605_INVALID;
    uint8_t box[L605_BOX],tail;
    struct stat st;
    bool ok=fstat(f,&st)==0 && S_ISREG(st.st_mode) && st.st_size==sizeof box &&
            read(f,box,sizeof box)==sizeof box && read(f,&tail,1)==0;
    if(close(f)!=0) ok=false;
    if(ok && l605_crypt(false,NULL,v,box) && l605_valid(v)) return L605_LOADED;
    l605_wipe(v,sizeof *v);
    return L605_INVALID;
}

static bool l605_save(const l605_network *v) {
    uint8_t box[L605_BOX];
    if(!l605_storage_ready() || !l605_valid(v) || !l605_crypt(true,v,NULL,box)) return false;
    /* File work is requested only after explicit Connect and verified association.
     * The previous record remains readable if an intermediate write fails. */
    if(unlink(L605_STAGE_PATH)!=0 && errno!=ENOENT) return false;
    int f=open(L605_STAGE_PATH,O_CREAT|O_EXCL|O_WRONLY|O_NOFOLLOW,0600);
    if(f<0) return false;
    bool ok=write(f,box,sizeof box)==sizeof box && fsync(f)==0;
    if(close(f)!=0) ok=false;
    if(ok) {
        int r=open(L605_STAGE_PATH,O_RDONLY|O_NONBLOCK|O_NOFOLLOW);
        uint8_t verify[L605_BOX],tail;
        ok=r>=0 && read(r,verify,sizeof verify)==sizeof verify &&
            read(r,&tail,1)==0 && memcmp(verify,box,sizeof box)==0;
        if(r>=0 && close(r)!=0) ok=false;
    }
    if(ok && rename(L605_STAGE_PATH,L605_STORE_PATH)==0) return true;
    (void)unlink(L605_STAGE_PATH);
    return false;
}
