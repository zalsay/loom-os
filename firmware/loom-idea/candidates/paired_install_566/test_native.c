/* Exact 566 overlay against real temporary host storage and an instrumented
 * transport signer. The target PSA build and Mac key are verified separately. */
#include <assert.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <sys/stat.h>
#include <unistd.h>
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
static bool l566_hash(const uint8_t *, size_t, uint8_t *);
static unsigned loads,creates,saves,removes;
static bool fail_short_write,fail_unlink,cancel_in_verify;
static int tracked_open(const char *path,int flags,...)
{
    assert(!strcmp(path,L566_PATH));
    if (flags&O_CREAT) {
        assert(flags==(O_WRONLY|O_CREAT|O_EXCL));
        va_list args; va_start(args,flags);
        int mode=va_arg(args,int); va_end(args);
        assert(mode==0600);
        creates++;
        return open(path,flags,mode);
    }
    assert(flags==O_RDONLY);
    loads++;
    return open(path,flags);
}
static ssize_t tracked_write(int fd,const void *p,size_t s)
{
    saves++;
    return write(fd,p,fail_short_write?s/2:s);
}
static int tracked_unlink(const char *path)
{
    assert(!strcmp(path,L566_PATH));
    removes++;
    if (fail_unlink) {errno=EIO; return -1;}
    return unlink(path);
}
#define open tracked_open
#define write tracked_write
#define unlink tracked_unlink
#define LOOM565_HOST_TEST 1
enum { LOOM_IRIS_SERVICE=0x4c4f,LOOM_RPC_STATUS=1 };
#include "loom_launcher_control.inc"
#undef open
#undef write
#undef unlink
static struct { lua_State *vm; bool returned, admitted; } s_resident_launcher;
#include "loom_launcher_control_lua.inc"

static const uint8_t key[L565_KEY]={4,23},other[L565_KEY]={4,42};
static bool l566_hash(const uint8_t *p,size_t n,uint8_t *out)
{
    assert(!loom506_lock);
    CC_SHA256(p,(CC_LONG)n,out);
    return true;
}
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
static void boot(uint64_t id)
{
    memset(&l565,0,sizeof(l565)); memset(&loom506,0,sizeof(loom506));
    // Mirrors actual disassembled startup output (boot-local randomness only).
    l565.enabled=true; l565.seed[0]=(uint8_t)id;
    status.boot_id=id; status.session_id++;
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
static void staged_tap(const uint8_t *key)
{
    uint8_t mark[L565_MARK];
    assert(l565_pair_begin() && offer(key)==ESP_OK && l565_pair_peek(mark));
    assert(l565_pair_accept(mark));
}
int main(void)
{
    uint8_t mark[L565_MARK],wrong[L565_MARK],token[L565_TOKEN],old[L565_TOKEN];
    const uint8_t legacy[LOOM506_QUERY_BYTES]={1,5},status_query=1,bad[2]={2,0xff};
    boot(77);
    assert(rpc(&status_query,1)==ESP_OK && rpc(legacy,sizeof(legacy))==ESP_ERR_INVALID_ARG
        && rpc(bad,sizeof(bad))==ESP_ERR_INVALID_ARG);
    assert(!l565.checked && loads==0 && creates==0 && saves==0 && removes==0);
    status.transport=ESP_IRIS_TRANSPORT_KIND_TCP;
    assert(challenge(token)==ESP_ERR_INVALID_STATE && !l565_pair_begin() && loads==0);
    status.transport=ESP_IRIS_TRANSPORT_KIND_USB;
    assert(challenge(token)==ESP_ERR_INVALID_STATE && l565_pair_state()==1 && loads==1);
    assert(offer(key)==ESP_ERR_INVALID_STATE && creates==0);
    assert(l565_pair_begin()); status.session_id++; assert(offer(key)==ESP_ERR_INVALID_STATE);
    assert(l565_pair_begin() && offer(key)==ESP_OK && offer(other)==ESP_ERR_INVALID_STATE);
    assert(l565_pair_peek(mark) && l565_fingerprint(other,wrong) && !l565_pair_accept(wrong) && creates==0);
    assert(l565_pair_accept(mark) && creates==1 && saves==1 && l565_pair_state()==2);
    assert(!l565_pair_begin() && removes==0);

    assert(challenge(token)==ESP_OK && proof(token,other)==ESP_ERR_INVALID_STATE
           && proof(token,key)==ESP_ERR_INVALID_STATE);
    assert(challenge(token)==ESP_OK);
    status.session_id++; assert(proof(token,key)==ESP_ERR_INVALID_STATE);
    assert(challenge(token)==ESP_OK);
    clock_us+=8000000; assert(proof(token,key)==ESP_ERR_INVALID_STATE);
    assert(challenge(token)==ESP_OK && proof(token,key)==ESP_OK && used==LOOM506_REPLY_BYTES);
    assert(proof(token,key)==ESP_ERR_INVALID_STATE && loom506_take()==LOOM560_OPEN_INSTALL);
    loom560_finish_install(true);

    assert(challenge(old)==ESP_OK);
    const unsigned after_pair=loads;
    boot(78);
    assert(rpc(&status_query,1)==ESP_OK && !l565.checked && loads==after_pair);
    assert(l565_pair_state()==2 && proof(old,key)==ESP_ERR_INVALID_STATE);
    assert(challenge(token)==ESP_OK && proof(token,key)==ESP_OK && loom506_take()==LOOM560_OPEN_INSTALL);
    loom560_finish_install(true);
    cancel_in_verify=true;
    assert(challenge(token)==ESP_OK && proof(token,key)==ESP_ERR_INVALID_STATE);
    cancel_in_verify=false;
    assert(challenge(token)==ESP_OK && proof(token,key)==ESP_OK);
    assert(l565_revoke() && !loom506_take() && challenge(token)==ESP_ERR_INVALID_STATE && removes==1);
    boot(79);
    assert(l565_pair_state()==1 && challenge(token)==ESP_ERR_INVALID_STATE);

    // Recreate a valid record, then model a cut during an unfinished revoke.
    staged_tap(key);
    fail_unlink=true;
    assert(!l565_revoke() && l565_pair_state()==0 && challenge(token)==ESP_ERR_INVALID_STATE);
    fail_unlink=false;
    boot(80);
    assert(l565_pair_state()==2 && l565_revoke());
    boot(81);

    // Explicit consent followed by a short write must not authorize.
    assert(l565_pair_begin() && offer(key)==ESP_OK && l565_pair_peek(mark));
    fail_short_write=true;
    assert(!l565_pair_accept(mark) && l565_pair_state()==0 && challenge(token)==ESP_ERR_INVALID_STATE);
    fail_short_write=false;
    boot(82);
    assert(l565_pair_state()==1);

    // Simulate a truncated or corrupted record left by interruption.
    int fd=open(L566_PATH,O_WRONLY|O_CREAT|O_EXCL,0600);
    assert(fd>=0 && write(fd,l566_header,L566_HEADER)==L566_HEADER && close(fd)==0);
    boot(83);
    const unsigned written=saves,deleted=removes;
    assert(l565_pair_state()==0 && challenge(token)==ESP_ERR_INVALID_STATE && saves==written && removes==deleted);
    assert(unlink(L566_PATH)==0);
    boot(84);
    staged_tap(key);
    fd=open(L566_PATH,O_WRONLY);
    const uint8_t byte=0xff;
    assert(fd>=0 && lseek(fd,L566_HEADER,SEEK_SET)==L566_HEADER && write(fd,&byte,1)==1 && close(fd)==0);
    boot(85);
    assert(challenge(token)==ESP_ERR_INVALID_STATE && l565_pair_state()==0);
    assert(unlink(L566_PATH)==0);

    lua_State *vm=luaL_newstate(); assert(vm); luaL_openlibs(vm);
    luaL_requiref(vm,"control",loom506_lua_open,1); lua_pop(vm,1);
    assert(luaL_dostring(vm,"assert(not pcall(control.pair_install_begin)); assert(not pcall(control.pair_install_revoke))")==LUA_OK);
    s_resident_launcher.vm=vm;
    assert(luaL_dostring(vm,"assert(not pcall(control.pair_install_begin))")==LUA_OK);
    lua_close(vm);
    puts("PASS actual 566 C: boot/status without file I/O, scoped open/create/remove, unknown host denied, replay/expiry denied, persistent reconnect/revoke, truncated/corrupted/power-loss-model fail closed");
}
