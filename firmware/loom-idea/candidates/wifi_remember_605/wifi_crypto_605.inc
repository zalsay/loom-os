/* Uses the existing factory-device HMAC permission and audited AEAD API.
 * Production code only: never opens or provisions a private/factory key slot. */
#include "esp_random.h"
static int l605_storage_ready(void) { return m575_key_id()>=0; }
static void l605_wipe(void *p,size_t n) { m575_wipe(p,n); }

static bool l605_crypt(bool seal,const l605_network *in,l605_network *out,uint8_t *box) {
    static const uint8_t domain[]="loom/settings/wifi-sta/v1/key";
    static const uint8_t aad[]="loom/settings/wifi-sta/v1/record";
    int slot=m575_key_id();
    if(slot<0) return false;
    typedef struct { esp_gcm_context context; uint8_t secret[32]; } l605_crypto_context;
    l605_crypto_context *w=m575_private(sizeof *w);
    if(!w) return false;
    esp_aes_gcm_init(&w->context);
    bool ok=esp_hmac_calculate((hmac_key_id_t)slot,domain,sizeof domain,w->secret)==ESP_OK &&
            esp_aes_gcm_setkey(&w->context,MBEDTLS_CIPHER_ID_AES,w->secret,256)==0;
    if(ok && seal) {
        /* Called only after a successful current STA association with the radio on. */
        esp_fill_random(box,L605_NONCE);
        ok=esp_aes_gcm_crypt_and_tag(&w->context,ESP_AES_ENCRYPT,sizeof *in,box,L605_NONCE,
                aad,sizeof aad,(const uint8_t *)in,box+L605_NONCE,L605_TAG,
                box+L605_NONCE+sizeof *in)==0;
    } else if(ok) {
        ok=esp_aes_gcm_auth_decrypt(&w->context,sizeof *out,box,L605_NONCE,aad,sizeof aad,
                box+L605_NONCE+sizeof *out,L605_TAG,box+L605_NONCE,(uint8_t *)out)==0;
    }
    esp_aes_gcm_free(&w->context);
    l605_wipe(w,sizeof *w);
    free(w);
    return ok;
}
