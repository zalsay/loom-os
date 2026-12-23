/* Private DATA read path. No producer or authorization channel is introduced
 * here. Normal boots without an approved file leave HTTPS closed. */
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>
#include "esp_hmac.h"

#define L618_GRANT_FILE "/nand/loom-os/state/model-browser-grant-v1"

static bool l618_native_hmac(const uint8_t *p,size_t n,uint8_t out[L618_TAG_LEN]) {
    const int slot=m575_key_id();   /* Validates exact approved factory HMAC block. */
    return slot>=0 && esp_hmac_calculate((hmac_key_id_t)slot,p,n,out)==ESP_OK;
}
static bool l618_read_grant(l618_grant *g) {
    if(!g) return false;
    m575_wipe(g,sizeof *g);
    int flags=O_RDONLY;
#ifdef O_NOFOLLOW
    flags|=O_NOFOLLOW;
#endif
#ifdef O_NONBLOCK
    flags|=O_NONBLOCK;
#endif
    const int fd=open(L618_GRANT_FILE,flags);
    if(fd<0) return false;
    struct stat st;
    uint8_t record[L618_GRANT_LEN]={0},tail;
    bool ok=fstat(fd,&st)==0 && S_ISREG(st.st_mode) && st.st_size==sizeof record &&
        read(fd,record,sizeof record)==sizeof record && read(fd,&tail,1)==0;
    if(close(fd)!=0) ok=false;
    if(ok) ok=l618_load_authenticated(g,l618_native_hmac,record,sizeof record) && g->has_account;
    m575_wipe(record,sizeof record);
    if(!ok) m575_wipe(g,sizeof *g);
    return ok;
}
