/* One physically approved P-256 public key. Only the owner UI mutates NVS. */
#ifndef LOOM565_HOST_TEST
#include "bootloader_random.h"
#include "esp_random.h"
#include "nvs.h"
#include "nvs_flash.h"
#include "psa/crypto.h"
#endif

enum { L565_KEY=65, L565_MARK=12, L565_TOKEN=48, L565_SIG=64 };
static const char l565_domain[]="Loom USB Install v1";
static struct {
    uint8_t seed[32], key[L565_KEY], mark[L565_MARK];
    uint8_t offer[L565_KEY], offer_mark[L565_MARK], token[L565_TOKEN];
    uint64_t offer_boot, offer_until, token_until, seq;
    uint32_t offer_session;
    bool enabled, paired, editing, offered;
} l565;

#ifndef LOOM565_HOST_TEST
static bool l565_fingerprint(const uint8_t *key, uint8_t *mark)
{
    psa_key_attributes_t at=PSA_KEY_ATTRIBUTES_INIT;
    mbedtls_svc_key_id_t slot=MBEDTLS_SVC_KEY_ID_INIT;
    psa_set_key_type(&at, PSA_KEY_TYPE_ECC_PUBLIC_KEY(PSA_ECC_FAMILY_SECP_R1));
    psa_set_key_bits(&at,256);
    psa_set_key_usage_flags(&at,PSA_KEY_USAGE_VERIFY_MESSAGE);
    psa_set_key_algorithm(&at,PSA_ALG_ECDSA(PSA_ALG_SHA_256));
    if (key[0]!=4 || psa_import_key(&at,key,L565_KEY,&slot)!=PSA_SUCCESS) return false;
    if (psa_destroy_key(slot)!=PSA_SUCCESS) return false;
    uint8_t digest[32];
    size_t n=0;
    if (psa_hash_compute(PSA_ALG_SHA_256,key,L565_KEY,digest,sizeof(digest),&n)!=PSA_SUCCESS ||
        n!=sizeof(digest)) return false;
    memcpy(mark,digest,L565_MARK);
    return true;
}

static bool l565_signer_verified(const uint8_t *key, const uint8_t *token, const uint8_t *sig)
{
    psa_key_attributes_t at=PSA_KEY_ATTRIBUTES_INIT;
    mbedtls_svc_key_id_t slot=MBEDTLS_SVC_KEY_ID_INIT;
    const psa_algorithm_t alg=PSA_ALG_ECDSA(PSA_ALG_SHA_256);
    psa_set_key_type(&at,PSA_KEY_TYPE_ECC_PUBLIC_KEY(PSA_ECC_FAMILY_SECP_R1));
    psa_set_key_bits(&at,256);
    psa_set_key_usage_flags(&at,PSA_KEY_USAGE_VERIFY_MESSAGE);
    psa_set_key_algorithm(&at,alg);
    if (psa_import_key(&at,key,L565_KEY,&slot)!=PSA_SUCCESS) return false;
    uint8_t message[sizeof(l565_domain)+L565_TOKEN];
    memcpy(message,l565_domain,sizeof(l565_domain));
    memcpy(message+sizeof(l565_domain),token,L565_TOKEN);
    const bool valid=psa_verify_message(slot,alg,message,sizeof(message),sig,L565_SIG)==PSA_SUCCESS;
    const bool cleaned=psa_destroy_key(slot)==PSA_SUCCESS;
    return valid && cleaned;
}

static bool l565_nonce(uint64_t count, uint8_t *out)
{
    uint8_t input[8];
    loom506_write(input,count,sizeof(input));
    psa_key_attributes_t at=PSA_KEY_ATTRIBUTES_INIT;
    mbedtls_svc_key_id_t slot=MBEDTLS_SVC_KEY_ID_INIT;
    const psa_algorithm_t alg=PSA_ALG_HMAC(PSA_ALG_SHA_256);
    psa_set_key_type(&at,PSA_KEY_TYPE_HMAC);
    psa_set_key_bits(&at,256);
    psa_set_key_usage_flags(&at,PSA_KEY_USAGE_SIGN_MESSAGE);
    psa_set_key_algorithm(&at,alg);
    if (psa_import_key(&at,l565.seed,sizeof(l565.seed),&slot)!=PSA_SUCCESS) return false;
    size_t n=0;
    const bool ok=psa_mac_compute(slot,alg,input,sizeof(input),out,32,&n)==PSA_SUCCESS && n==32;
    const bool cleaned=psa_destroy_key(slot)==PSA_SUCCESS;
    return ok && cleaned;
}

static bool l565_store(const uint8_t *key)
{
    nvs_handle_t h;
    if (nvs_open("loom_usb",NVS_READWRITE,&h)!=ESP_OK) return false;
    /* Key absent is already revoked. No partition or namespace erase. */
    esp_err_t rc=key ? nvs_set_blob(h,"install_key1",key,L565_KEY) : nvs_erase_key(h,"install_key1");
    if (!key && rc==ESP_ERR_NVS_NOT_FOUND) rc=ESP_OK;
    if (rc==ESP_OK) rc=nvs_commit(h);
    nvs_close(h);
    return rc==ESP_OK;
}

static void l565_init(void)
{
    /* At the beginning of app_main, before board ADC/radio/peripherals start.
     * The pinned IDF requires enabling its SAR source for true entropy. */
    bootloader_random_enable();
    esp_fill_random(l565.seed,sizeof(l565.seed));
    const bool crypto_ready=psa_crypto_init()==PSA_SUCCESS;
    bootloader_random_disable();
    uint8_t z[sizeof(l565.seed)]={0};
    if (!memcmp(z,l565.seed,sizeof(z)) || !crypto_ready || nvs_flash_init()!=ESP_OK)
        return;
    nvs_handle_t h;
    esp_err_t err=nvs_open("loom_usb",NVS_READONLY,&h);
    if (err==ESP_ERR_NVS_NOT_FOUND) { l565.enabled=true; return; }
    if (err!=ESP_OK) return;
    size_t cap=L565_KEY;
    err=nvs_get_blob(h,"install_key1",l565.key,&cap);
    nvs_close(h);
    if (err==ESP_ERR_NVS_NOT_FOUND) { l565.enabled=true; return; }
    if (err!=ESP_OK || cap!=L565_KEY || !l565_fingerprint(l565.key,l565.mark)) return;
    l565.enabled=l565.paired=true;
}
#endif

static bool l565_link(esp_iris_status_t *s)
{
    return esp_iris_get_status(s)==ESP_OK && s->started && s->session_ready && s->boot_id
        && s->session_id && s->transport==ESP_IRIS_TRANSPORT_KIND_USB;
}

static bool l565_match_link(const esp_iris_status_t *s, const uint8_t *t)
{
    return loom506_read(t,8)==s->boot_id && loom506_read(t+8,4)==s->session_id;
}

/* Stop both a displayed/unapproved enrollment and any outstanding challenge.
 * Called only by the local owner, under its normal navigation priority. */
void l565_cancel(void)
{
    portENTER_CRITICAL(&loom506_lock);
    l565.offered=false;
    l565.offer_until=0;
    l565.token_until=0;
    if (l565.seq==UINT64_MAX) l565.enabled=false;
    else l565.seq++;
    if (loom506.action==LOOM560_OPEN_INSTALL && loom506.outcome==LOOM506_QUEUED)
        loom506.outcome=LOOM506_VIEW_CHANGED;
    portEXIT_CRITICAL(&loom506_lock);
}

unsigned l565_pair_state(void)
{
    portENTER_CRITICAL(&loom506_lock);
    unsigned state=!l565.enabled || l565.editing ? 0 : l565.paired ? 2 : 1;
    portEXIT_CRITICAL(&loom506_lock);
    return state;
}

bool l565_pair_begin(void)
{
    esp_iris_status_t i;
    if (!l565_link(&i)) return false;
    uint64_t now=(uint64_t)esp_timer_get_time();
    portENTER_CRITICAL(&loom506_lock);
    const bool ok=l565.enabled && !l565.paired && !l565.editing &&
        loom506.view==LOOM506_LAUNCHER && !loom506_active();
    if (ok) {
        l565.offer_boot=i.boot_id;
        l565.offer_session=i.session_id;
        l565.offer_until=now+UINT64_C(120000000);
        l565.offered=false;
    }
    portEXIT_CRITICAL(&loom506_lock);
    return ok;
}

static bool l565_offer_open(const esp_iris_status_t *s, uint64_t now)
{
    return l565.enabled && !l565.paired && !l565.editing && l565.offer_until>now &&
        s->boot_id==l565.offer_boot && s->session_id==l565.offer_session &&
        loom506.view==LOOM506_LAUNCHER && !loom506_active();
}

bool l565_pair_peek(uint8_t *mark)
{
    esp_iris_status_t i;
    if (!l565_link(&i)) return false;
    uint64_t now=(uint64_t)esp_timer_get_time();
    portENTER_CRITICAL(&loom506_lock);
    bool ok=l565_offer_open(&i,now) && l565.offered;
    if (ok) memcpy(mark,l565.offer_mark,L565_MARK);
    portEXIT_CRITICAL(&loom506_lock);
    return ok;
}

bool l565_pair_accept(const uint8_t *mark)
{
    esp_iris_status_t i;
    if (!l565_link(&i)) return false;
    uint8_t key[L565_KEY];
    uint64_t now=(uint64_t)esp_timer_get_time();
    portENTER_CRITICAL(&loom506_lock);
    bool ok=l565_offer_open(&i,now) && l565.offered && !memcmp(mark,l565.offer_mark,L565_MARK);
    if (ok) {
        memcpy(key,l565.offer,L565_KEY);
        l565.editing=true;
        l565.offered=false;
        l565.offer_until=0;
    }
    portEXIT_CRITICAL(&loom506_lock);
    if (!ok) return false;
    bool saved=l565_store(key);
    portENTER_CRITICAL(&loom506_lock);
    if (saved) {
        memcpy(l565.key,key,L565_KEY);
        memcpy(l565.mark,mark,L565_MARK);
        l565.paired=true;
    } else l565.enabled=false;
    l565.editing=false;
    portEXIT_CRITICAL(&loom506_lock);
    return saved;
}

bool l565_revoke(void)
{
    l565_cancel();
    portENTER_CRITICAL(&loom506_lock);
    const bool was_paired=l565.paired && !l565.editing;
    if (was_paired) {
        l565.editing=true;
        l565.paired=false;
        /* Close a challenge a USB thread may have made after cancellation. */
        l565.token_until=0;
        if (loom506.action==LOOM560_OPEN_INSTALL && loom506.outcome==LOOM506_QUEUED)
            loom506.outcome=LOOM506_VIEW_CHANGED;
    }
    portEXIT_CRITICAL(&loom506_lock);
    if (!was_paired) return false;
    bool saved=l565_store(NULL);
    portENTER_CRITICAL(&loom506_lock);
    memset(l565.key,0,L565_KEY);
    memset(l565.mark,0,L565_MARK);
    if (!saved) l565.enabled=false;
    l565.editing=false;
    portEXIT_CRITICAL(&loom506_lock);
    return saved;
}

static bool l565_home(void)
{
    return l565.enabled && l565.paired && !l565.editing && !l565.offer_until &&
        loom506.view==LOOM506_LAUNCHER && !loom506_active() &&
        loom506.ticket<UINT32_MAX && loom506.revision<UINT32_MAX;
}

/* Called from the existing USB-only control RPC, not a new server. */
static esp_err_t l565_rpc(const uint8_t *p, size_t n, uint8_t *out, size_t cap, size_t *used)
{
    if (n<2) return ESP_ERR_INVALID_SIZE;
    esp_iris_status_t i;
    if (!l565_link(&i)) return ESP_ERR_INVALID_STATE;
    uint64_t now=(uint64_t)esp_timer_get_time();
    if (p[1]==1 && n==2+L565_KEY && cap>=1) {
        portENTER_CRITICAL(&loom506_lock);
        bool open=l565_offer_open(&i,now) && !l565.offered;
        portEXIT_CRITICAL(&loom506_lock);
        uint8_t mark[L565_MARK];
        if (!open || !l565_fingerprint(p+2,mark)) return ESP_ERR_INVALID_STATE;
        esp_iris_status_t fresh;
        if (!l565_link(&fresh) || fresh.boot_id!=i.boot_id || fresh.session_id!=i.session_id)
            return ESP_ERR_INVALID_STATE;
        now=(uint64_t)esp_timer_get_time();
        portENTER_CRITICAL(&loom506_lock);
        open=l565_offer_open(&fresh,now) && !l565.offered;
        if (open) {
            memcpy(l565.offer,p+2,L565_KEY);
            memcpy(l565.offer_mark,mark,L565_MARK);
            l565.offered=true;
        }
        portEXIT_CRITICAL(&loom506_lock);
        if (!open) return ESP_ERR_INVALID_STATE;
        *used=1; out[0]=1; return ESP_OK;
    }
    if (p[1]==2 && n==2+L565_MARK && cap>=1) {
        portENTER_CRITICAL(&loom506_lock);
        out[0]=l565.enabled && !l565.editing && l565.paired && !memcmp(l565.mark,p+2,L565_MARK) ? 2 :
            l565_offer_open(&i,now) && l565.offered && !memcmp(l565.offer_mark,p+2,L565_MARK) ? 1 : 0;
        portEXIT_CRITICAL(&loom506_lock);
        *used=1; return ESP_OK;
    }
    if (p[1]==3 && n==2 && cap>=L565_TOKEN) {
        uint8_t token[L565_TOKEN];
        uint32_t rev;
        uint64_t seq=0;
        portENTER_CRITICAL(&loom506_lock);
        if (l565_home()) {
            if (l565.token_until>now && l565_match_link(&i,l565.token) &&
                loom506_read(l565.token+12,4)==loom506.revision) {
                memcpy(out,l565.token,L565_TOKEN);
                *used=L565_TOKEN;
            } else if (l565.seq<UINT64_MAX) {
                l565.token_until=0;
                seq=++l565.seq;
                rev=loom506.revision;
            }
        }
        portEXIT_CRITICAL(&loom506_lock);
        if (*used) return ESP_OK;
        if (!seq || !l565_nonce(seq,token+16)) return ESP_ERR_INVALID_STATE;
        loom506_write(token,i.boot_id,8);
        loom506_write(token+8,i.session_id,4);
        loom506_write(token+12,rev,4);
        esp_iris_status_t fresh;
        if (!l565_link(&fresh) || !l565_match_link(&fresh,token)) return ESP_ERR_INVALID_STATE;
        now=(uint64_t)esp_timer_get_time();
        portENTER_CRITICAL(&loom506_lock);
        if (l565_home() && !l565.token_until && l565.seq==seq && loom506.revision==rev) {
            memcpy(l565.token,token,L565_TOKEN);
            l565.token_until=now+UINT64_C(8000000);
            memcpy(out,token,L565_TOKEN);
            *used=L565_TOKEN;
        }
        portEXIT_CRITICAL(&loom506_lock);
        return *used ? ESP_OK : ESP_ERR_INVALID_STATE;
    }
    if (p[1]==4 && n==2+L565_TOKEN+L565_SIG && cap>=LOOM506_REPLY_BYTES) {
        const uint8_t *token=p+2, *sig=token+L565_TOKEN;
        uint8_t key[L565_KEY];
        uint64_t seq=0, expiry=0;
        uint32_t rev=(uint32_t)loom506_read(token+12,4);
        portENTER_CRITICAL(&loom506_lock);
        if (l565_home() && now<l565.token_until && l565_match_link(&i,token) &&
            loom506.revision==rev && !memcmp(token,l565.token,L565_TOKEN)) {
            memcpy(key,l565.key,L565_KEY);
            seq=l565.seq;
            expiry=l565.token_until;
            l565.token_until=0;
        }
        portEXIT_CRITICAL(&loom506_lock);
        if (!seq || !l565_signer_verified(key,token,sig)) return ESP_ERR_INVALID_STATE;
        esp_iris_status_t fresh;
        if (!l565_link(&fresh) || !l565_match_link(&fresh,token)) return ESP_ERR_INVALID_STATE;
        now=(uint64_t)esp_timer_get_time();
        portENTER_CRITICAL(&loom506_lock);
        if (l565_home() && l565.seq==seq && !l565.token_until && now<expiry &&
            loom506.revision==rev && !memcmp(key,l565.key,L565_KEY)) {
            loom506.ticket++;
            loom506.action=LOOM560_OPEN_INSTALL;
            loom506.outcome=LOOM506_QUEUED;
            loom506.queued_session=fresh.session_id;
            loom506.queued_at=now;
            loom506.queued_revision=++loom506.revision;
            memset(out,0,LOOM506_REPLY_BYTES);
            out[0]=LOOM506_SCHEMA;
            out[1]=loom506.view;
            out[2]=loom506.outcome;
            out[3]=loom506.action;
            loom506_write(out+4,fresh.boot_id,8);
            loom506_write(out+12,loom506.revision,4);
            loom506_write(out+16,loom506.ticket,4);
            *used=LOOM506_REPLY_BYTES;
        }
        portEXIT_CRITICAL(&loom506_lock);
        return *used ? ESP_OK : ESP_ERR_INVALID_STATE;
    }
    return ESP_ERR_INVALID_ARG;
}
