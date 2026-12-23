"""566 deliberately removes the 565 load-time NVS startup and all NVS storage calls."""
from pathlib import Path
CAND=Path(__file__).resolve().parent
TRUST="main/loom_install_trust.inc"
STORE="main/loom_install_storage.inc"


def edit(s,a,b):
    if s.count(a)!=1: raise ValueError("565 native anchor changed: "+a[:50])
    return s.replace(a,b,1)


def native(old):
    files=dict(old)
    s=files[TRUST].decode()
    s=edit(s,'#include "nvs.h"\n#include "nvs_flash.h"\n','')
    s=edit(s,'bool enabled, paired, editing, offered;','bool enabled, paired, editing, offered, checked;')
    start=s.index('static bool l565_store(')
    stop=s.index('static bool l565_link',start)
    s=s[:start]+'''static void __attribute__((noinline)) l565_init(void)
{
    /* Before any device ADC/radio use; only boot-local entropy, no persistent I/O. */
    bootloader_random_enable();
    esp_fill_random(l565.seed,sizeof(l565.seed));
    bootloader_random_disable();
    uint8_t z[sizeof(l565.seed)]={0};
    l565.enabled=memcmp(z,l565.seed,sizeof(z))!=0;
}
#endif

#include "loom_install_storage.inc"

static bool __attribute__((noinline)) l566_prepare(void)
{
    portENTER_CRITICAL(&loom506_lock);
    if (!l565.enabled || l565.editing || l565.checked) {
        bool ready=l565.enabled && !l565.editing && l565.checked;
        portEXIT_CRITICAL(&loom506_lock);
        return ready;
    }
    l565.editing=true;
    portEXIT_CRITICAL(&loom506_lock);

#ifndef LOOM565_HOST_TEST
    const bool crypto=psa_crypto_init()==PSA_SUCCESS;
#else
    const bool crypto=true;
#endif
    uint8_t key[L565_KEY], mark[L565_MARK];
    enum l566_read state=crypto ? l566_read_record(key) : L566_FAILED;
    if (state==L566_VALID && !l565_fingerprint(key,mark)) state=L566_FAILED;
    portENTER_CRITICAL(&loom506_lock);
    if (state==L566_VALID) {
        memcpy(l565.key,key,L565_KEY);
        memcpy(l565.mark,mark,L565_MARK);
        l565.paired=true;
    }
    l565.checked=true;
    l565.enabled=l565.enabled && state!=L566_FAILED;
    l565.editing=false;
    const bool enabled=l565.enabled;
    portEXIT_CRITICAL(&loom506_lock);
    return enabled;
}

'''+s[stop:]
    s=edit(s,'''unsigned l565_pair_state(void)
{
    portENTER_CRITICAL''','''unsigned l565_pair_state(void)
{
    if (!l566_prepare()) return 0;
    portENTER_CRITICAL''')
    s=edit(s,'''bool l565_pair_begin(void)
{
    esp_iris_status_t i;
    if (!l565_link(&i)) return false;''','''bool l565_pair_begin(void)
{
    esp_iris_status_t i;
    if (!l565_link(&i) || !l566_prepare()) return false;''')
    s=edit(s,'''    if (!l565_link(&i)) return ESP_ERR_INVALID_STATE;
    uint64_t now=(uint64_t)esp_timer_get_time();
    if (p[1]==1 && n==2+L565_KEY && cap>=1) {''','''    if (!l565_link(&i)) return ESP_ERR_INVALID_STATE;
    /* A valid paired-Install command is the only non-UI path allowed to read
     * the record. Generic boot health, owner status, trace and OTA do not. */
    if (!((p[1]==1 && n==2+L565_KEY && cap>=1) ||
          (p[1]==2 && n==2+L565_MARK && cap>=1) ||
          (p[1]==3 && n==2 && cap>=L565_TOKEN) ||
          (p[1]==4 && n==2+L565_TOKEN+L565_SIG && cap>=LOOM506_REPLY_BYTES)))
        return ESP_ERR_INVALID_ARG;
    if (!l566_prepare()) return ESP_ERR_INVALID_STATE;
    uint64_t now=(uint64_t)esp_timer_get_time();
    if (p[1]==1 && n==2+L565_KEY && cap>=1) {''')
    if 'nvs_' in s.lower() or '#include "nvs' in s.lower():
        raise ValueError("paired-Install code must not retain NVS symbols")
    files[TRUST]=s.encode()
    files[STORE]=(CAND/"loom_install_storage.inc").read_bytes()
    return files
