#include "owner.inc"
#include <CommonCrypto/CommonDigest.h>
bool loom_system_sha256(const unsigned char *p,size_t n,unsigned char out[32]) {
    return CC_SHA256(p,(CC_LONG)n,out)!=NULL;
}
static int run_worker(lua_State *L) {
    assert(scheduled);
    scheduled(NULL);
    scheduled=NULL;
    return 0;
}
static void check_store(void) {
    const char *url=getenv("TEST_ORIGIN");
    httpd_req_t r={.uri="/loom/store",.method=HTTP_POST,.content_type="text/uri-list",
                   .body=url,.content_len=strlen(url)};
    status=0;
    regs[6].handler(&r);
    assert(status==200 && !scheduled);
    lua_register(vm,"store",store_lua);
    lua_register(vm,"worker",run_worker);
    if(luaL_dofile(vm,"store_test.lua")) {fprintf(stderr,"%s\n",lua_tostring(vm,-1));abort();}
}
