#include <assert.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <CommonCrypto/CommonDigest.h>
#include <CommonCrypto/CommonHMAC.h>
#include "esp_iris.h"
#include "lauxlib.h"
#include "lualib.h"
typedef int portMUX_TYPE;
#define portMUX_INITIALIZER_UNLOCKED 0
#define portENTER_CRITICAL(p) do { assert(*(p)==0); *(p)=1; } while(0)
#define portEXIT_CRITICAL(p) do { assert(*(p)==1); *(p)=0; } while(0)
static int64_t clock_us=1000;
static int64_t esp_timer_get_time(void) { return clock_us; }
static esp_iris_status_t status={.started=true,.session_ready=true,.transport=ESP_IRIS_TRANSPORT_KIND_USB,
    .boot_id=77,.session_id=18};
esp_err_t esp_iris_get_status(esp_iris_status_t *out) {*out=status; return ESP_OK;}
static bool l565_fingerprint(const uint8_t *, uint8_t *);
static bool l565_signer_verified(const uint8_t *, const uint8_t *, const uint8_t *);
static bool l565_nonce(uint64_t, uint8_t *);
static bool l565_store(const uint8_t *);
#define LOOM565_HOST_TEST 1
enum { LOOM_IRIS_SERVICE=0x4c4f,LOOM_RPC_STATUS=1 };
#include "loom_launcher_control.inc"
static struct { lua_State *vm; bool returned, admitted; } s_resident_launcher;
#include "loom_launcher_control_lua.inc"

static uint8_t disk[L565_KEY];
static unsigned stores;
static bool fail_store;
static bool cancel_in_verify;
static const uint8_t key[L565_KEY]={4,23}, other[L565_KEY]={4,42};
static bool l565_fingerprint(const uint8_t *p,uint8_t *m)
{
    uint8_t digest[32];
    assert(!loom506_lock);
    if (p[0]!=4) return false;
    CC_SHA256(p,L565_KEY,digest);
    memcpy(m,digest,L565_MARK); return true;
}
static void test_signature(const uint8_t *k,const uint8_t *token,uint8_t *sig)
{
    /* Deliberately a deterministic transport test double, NOT device cryptography. */
    CCHmac(kCCHmacAlgSHA256,k,L565_KEY,token,L565_TOKEN,sig);
    memset(sig+32,7,32);
}
static bool l565_signer_verified(const uint8_t *k,const uint8_t *t,const uint8_t *sig)
{
    assert(!loom506_lock);
    uint8_t expect[L565_SIG];
    test_signature(k,t,expect);
    if (cancel_in_verify) l565_cancel();
    return !memcmp(expect,sig,L565_SIG);
}
static bool l565_nonce(uint64_t cnt,uint8_t *out)
{
    assert(!loom506_lock);
    CCHmac(kCCHmacAlgSHA256,l565.seed,sizeof(l565.seed),&cnt,sizeof(cnt),out);
    return true;
}
static bool l565_store(const uint8_t *k)
{
    assert(!loom506_lock);
    stores++;
    if (fail_store) return false;
    if (k) memcpy(disk,k,L565_KEY); else memset(disk,0,L565_KEY);
    return true;
}
static void boot(uint64_t id)
{
    memset(&l565,0,sizeof(l565));
    memset(&loom506,0,sizeof(loom506));
    l565.enabled=true;
    l565.seed[0]=(uint8_t)id; /* deterministic, unique for isolated tests */
    l565.paired=disk[0]==4;
    if (l565.paired) {
        memcpy(l565.key,disk,L565_KEY);
        assert(l565_fingerprint(disk,l565.mark));
    }
    status.boot_id=id;
    status.session_id++;
    loom506_publish(LOOM506_LAUNCHER);
}
static size_t used;
static uint8_t out[160];
static esp_err_t rpc(const uint8_t *p,size_t n)
{
    const esp_iris_rpc_request_t r={.service_id=LOOM_IRIS_SERVICE,.method_id=LOOM_RPC_STATUS,
                                   .payload=p,.payload_size=n};
    return loom506_rpc(&r,out,sizeof(out),&used);
}
static esp_err_t offer(const uint8_t *p)
{
    uint8_t packet[2+L565_KEY]={2,1};
    memcpy(packet+2,p,L565_KEY);
    return rpc(packet,sizeof(packet));
}
static esp_err_t challenge(uint8_t *p)
{
    uint8_t packet[]={2,3};
    esp_err_t rc=rpc(packet,sizeof(packet));
    if (rc==ESP_OK) {assert(used==L565_TOKEN); memcpy(p,out,used);}
    return rc;
}
static esp_err_t proof(const uint8_t *t,const uint8_t *k)
{
    uint8_t packet[2+L565_TOKEN+L565_SIG]={2,4};
    memcpy(packet+2,t,L565_TOKEN);
    test_signature(k,t,packet+2+L565_TOKEN);
    return rpc(packet,sizeof(packet));
}
int main(void)
{
    uint8_t mark[L565_MARK], wrong[L565_MARK], token[L565_TOKEN], old[L565_TOKEN];
    const uint8_t legacy[LOOM506_QUERY_BYTES]={1,5};
    boot(77);
    assert(rpc(legacy,sizeof(legacy))==ESP_ERR_INVALID_ARG);
    assert(l565_pair_state()==1 && challenge(token)==ESP_ERR_INVALID_STATE);
    assert(offer(key)==ESP_ERR_INVALID_STATE && stores==0);
    status.transport=ESP_IRIS_TRANSPORT_KIND_TCP;
    assert(!l565_pair_begin() && offer(key)==ESP_ERR_INVALID_STATE);
    status.transport=ESP_IRIS_TRANSPORT_KIND_USB;
    assert(l565_pair_begin());
    status.session_id++;
    assert(offer(key)==ESP_ERR_INVALID_STATE);
    assert(l565_pair_begin() && offer(key)==ESP_OK && offer(other)==ESP_ERR_INVALID_STATE);
    assert(l565_pair_peek(mark) && l565_fingerprint(other,wrong) &&
           !l565_pair_accept(wrong) && stores==0 && l565_pair_accept(mark));
    assert(stores==1 && l565_pair_state()==2 && !l565_pair_begin());

    assert(challenge(token)==ESP_OK);
    assert(proof(token,other)==ESP_ERR_INVALID_STATE && proof(token,key)==ESP_ERR_INVALID_STATE);
    assert(challenge(token)==ESP_OK);
    assert(challenge(old)==ESP_OK && !memcmp(old,token,L565_TOKEN));
    status.session_id++;
    assert(proof(token,key)==ESP_ERR_INVALID_STATE);
    assert(challenge(token)==ESP_OK);
    clock_us+=8000000;
    assert(proof(token,key)==ESP_ERR_INVALID_STATE);

    assert(challenge(token)==ESP_OK && proof(token,key)==ESP_OK && used==LOOM506_REPLY_BYTES);
    assert(proof(token,key)==ESP_ERR_INVALID_STATE);
    assert(loom506_take()==LOOM560_OPEN_INSTALL);
    loom560_finish_install(true);
    assert(loom506.outcome==LOOM506_APPLIED);
    assert(rpc(legacy,sizeof(legacy))==ESP_ERR_INVALID_ARG);
    assert(challenge(old)==ESP_OK);
    boot(78);
    assert(l565_pair_state()==2 && proof(old,key)==ESP_ERR_INVALID_STATE);
    assert(challenge(token)==ESP_OK && proof(token,key)==ESP_OK && loom506_take()==LOOM560_OPEN_INSTALL);
    loom560_finish_install(true);
    assert(challenge(token)==ESP_OK);
    cancel_in_verify=true;
    assert(proof(token,key)==ESP_ERR_INVALID_STATE);
    cancel_in_verify=false;
    assert(challenge(token)==ESP_OK && proof(token,key)==ESP_OK);
    assert(l565_revoke() && stores==2);
    assert(!loom506_take() && challenge(token)==ESP_ERR_INVALID_STATE);
    boot(79);
    assert(l565_pair_state()==1 && challenge(token)==ESP_ERR_INVALID_STATE);

    lua_State *vm=luaL_newstate();
    assert(vm);
    luaL_openlibs(vm);
    luaL_requiref(vm,"control",loom506_lua_open,1);
    lua_pop(vm,1);
    assert(luaL_dostring(vm,"assert(not pcall(control.pair_install_begin)); assert(not pcall(control.pair_install_revoke))")==LUA_OK);
    s_resident_launcher.vm=vm;
    assert(luaL_dostring(vm,"assert(not pcall(control.pair_install_begin))")==LUA_OK);
    s_resident_launcher.admitted=true;
    assert(luaL_dostring(vm,"assert(control.pair_install_begin())")==LUA_OK);
    assert(offer(key)==ESP_OK && l565_pair_peek(mark));
    fail_store=true;
    assert(!l565_pair_accept(mark) && l565_pair_state()==0 && challenge(token)==ESP_ERR_INVALID_STATE);
    lua_close(vm);
    puts("PASS native 565 overlay: physical pairing, wrong code/key, USB restriction, stale boot/session, expiry, replay, concurrent cancel, modeled reboot/revoke and save failure");
}
