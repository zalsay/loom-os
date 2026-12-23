/* Included only by the resident owner. No USB method, network handler, or boot call. */
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <sys/stat.h>
#include <unistd.h>
#ifndef LOOM575_HOST
#include "esp_heap_caps.h"
#include "esp_efuse.h"
#include "esp_hmac.h"
#include "aes/esp_aes_gcm.h"
#include "mbedtls/private/cipher.h"
#define M575_FILE "/nand/loom-os/model-profile-v1"
static void *m575_private(size_t n) { return heap_caps_calloc(1,n,MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT); }
static int m575_key_id(void) {
    /* Factory ESP-Mosaico device key only; never use a customer's own slot
       or provision/burn any eFuse. The key bytes are not readable in software. */
    const esp_efuse_block_t block=EFUSE_BLK_KEY1;
    return esp_efuse_get_key_purpose(block)==ESP_EFUSE_KEY_PURPOSE_HMAC_UP &&
        esp_efuse_get_key_dis_read(block) && esp_efuse_get_key_dis_write(block) ? HMAC_KEY1:-1;
}
typedef struct { esp_gcm_context ctx; uint8_t digest[32]; struct {
    char domain[24]; m575_profile_t p;
} nonce_msg; } m575_secret_workspace;
static bool m575_crypto(bool seal,const m575_profile_t *in,m575_profile_t *out,uint8_t box[M575_BOX]) {
    static const uint8_t domain[]="loom/settings/model/v1/key";
    static const uint8_t aad[]="loom/settings/model/v1/record";
    int slot=m575_key_id();
    m575_secret_workspace *w=slot>=0 ? m575_private(sizeof *w):NULL;
    if(!w) return false;
    esp_aes_gcm_init(&w->ctx);
    bool ok=esp_hmac_calculate((hmac_key_id_t)slot,domain,sizeof domain,w->digest)==ESP_OK &&
        esp_aes_gcm_setkey(&w->ctx,MBEDTLS_CIPHER_ID_AES,w->digest,256)==0;
    if(ok && seal) {
        /* Domain-separated content-derived nonce: repeat of identical fixed
           plaintext may reveal equality, but does not require fresh boot entropy. */
        memcpy(w->nonce_msg.domain,"loom/model/v1/nonce",20);
        w->nonce_msg.p=*in;
        ok=esp_hmac_calculate((hmac_key_id_t)slot,&w->nonce_msg,sizeof w->nonce_msg,w->digest)==ESP_OK;
        if(ok) {
            memcpy(box,w->digest,M575_NONCE);
            ok=esp_aes_gcm_crypt_and_tag(&w->ctx,ESP_AES_ENCRYPT,sizeof *in,box,M575_NONCE,
                 aad,sizeof aad,(const uint8_t *)in,box+M575_NONCE,M575_TAG,
                 box+M575_NONCE+sizeof *in)==0;
        }
    } else if(ok) {
        ok=esp_aes_gcm_auth_decrypt(&w->ctx,sizeof *out,box,M575_NONCE,aad,sizeof aad,
            box+M575_NONCE+sizeof *out,M575_TAG,box+M575_NONCE,(uint8_t *)out)==0;
    }
    esp_aes_gcm_free(&w->ctx);
    m575_wipe(w,sizeof *w);
    free(w);
    return ok;
}
#endif

/* The owner can see only one bit of hardware capability on the screen.
   Temporary synthetic input; intentionally does not open or write a file. */
static bool m575_probe_crypto(void) {
    if(m575_key_id()<0) return false;
    struct m575_probe_work { m575_profile_t sample,roundtrip; uint8_t box[M575_BOX]; };
    struct m575_probe_work *w=m575_private(sizeof *w);
    if(!w) return false;
    memcpy(w->sample.model,"self-test/loom-575",19);
    bool ok=m575_crypto(true,&w->sample,NULL,w->box) &&
        m575_crypto(false,NULL,&w->roundtrip,w->box) &&
        !memcmp(&w->sample,&w->roundtrip,sizeof w->sample);
    m575_wipe(w,sizeof *w);
    free(w);
    return ok;
}

static int m575_load(m575_profile_t *p) {
    m575_wipe(p,sizeof *p);
    if(m575_key_id()<0) return M575_UNAVAILABLE;
    int fd=open(M575_FILE,O_RDONLY|O_NONBLOCK|O_NOFOLLOW);
    if(fd<0) return errno==ENOENT ? M575_EMPTY : M575_BAD;
    uint8_t box[M575_BOX],tail;
    struct stat st;
    bool ok=fstat(fd,&st)==0 && S_ISREG(st.st_mode) && st.st_size==sizeof box &&
        read(fd,box,sizeof box)==sizeof box && read(fd,&tail,1)==0;
    int closed=close(fd);
    if(!ok || closed || !m575_crypto(false,NULL,p,box) || !m575_profile_valid(p)) {
        m575_wipe(p,sizeof *p);
        return M575_BAD;
    }
    return M575_OK;
}

static bool m575_save(const m575_profile_t *p) {
    uint8_t box[M575_BOX];
    if(!m575_profile_valid(p) || !m575_crypto(true,p,NULL,box)) return false;
    /* Exclusive model-profile owner; never touches pairing, app records, or
       directory structure. A prior incomplete write is safely replaced only on
       a fresh explicit Save action. Same-directory LittleFS rename is atomic. */
    static const char tmp[]=M575_FILE ".new";
    if(unlink(tmp)!=0 && errno!=ENOENT) return false;
    int fd=open(tmp,O_CREAT|O_EXCL|O_WRONLY|O_NOFOLLOW,0600);
    if(fd<0) return false;
    bool ok=write(fd,box,sizeof box)==sizeof box && fsync(fd)==0;
    if(close(fd)!=0) ok=false;
    if(ok) {
        int rd=open(tmp,O_RDONLY|O_NONBLOCK|O_NOFOLLOW);
        uint8_t verify[M575_BOX],tail;
        ok=rd>=0 && read(rd,verify,sizeof verify)==sizeof verify &&
            read(rd,&tail,1)==0 && !memcmp(verify,box,sizeof box);
        if(rd>=0 && close(rd)!=0) ok=false;
    }
    if(ok && rename(tmp,M575_FILE)==0) return true;
    (void)unlink(tmp);
    return false;
}
