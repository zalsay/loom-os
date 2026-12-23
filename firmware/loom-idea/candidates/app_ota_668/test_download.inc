#include "owner.inc"
static void link_post(const char *url,unsigned expected) {
    httpd_req_t r={.uri="/loom/ota",.method=HTTP_POST,.content_type="text/uri-list",
                   .body=url,.content_len=strlen(url)};
    status=0;
    regs[6].handler(&r);
    assert(status==expected && !strstr(sent,"token="));
}
static void check_downloads(void) {
    assert(count==7 && regs[6].method==HTTP_POST && !strcmp(regs[6].uri,"/loom/ota"));
    lua_register(vm,"ota",ota668_lua);
    assert(!luaL_dostring(vm,"local r,c=ota();assert(r==0 and c==0)"));
    link_post("file:///nand/bad",400);
    link_post("http://name:pass@example.org/a",400);
    link_post("https://example.org/a\r\nHost: test",400);
    link_post("https://example.org/app?token=private",200);
    assert(!luaL_dostring(vm,"local r,c,k,s=ota();assert(c==1 and s=='https://example.org')"));
    const char *routes[]={"redirect","oversize","oversize-chunked","short","bad","busy","chunked","valid","valid"};
    const int results[]={302,413,413,502,422,503,200,200,409};
    const char *dest=U647_DIR "/org.loom-os.reef.json";
    for (unsigned i=0;i<sizeof results/sizeof results[0];i++) {
        char url[150];
        snprintf(url,sizeof url,"%s/%s",getenv("TEST_ORIGIN"),routes[i]);
        link_post(url,200);
        ota668_view view;
        ota668_snapshot(&view,ota668.revision-1);
        assert(!scheduled && view.status==1);
        assert(!luaL_dostring(vm,"local r=ota();local _,c=ota(r);assert(c==2)"));
        assert(scheduled);
        link_post("https://example.org/new",409);
        if (i==5) assert(!atomic_flag_test_and_set(&publishing668));
        scheduled(NULL);
        scheduled=NULL;
        if (i==5) atomic_flag_clear(&publishing668);
        ota668_snapshot(&view,0);
        if(view.status!=results[i]) fprintf(stderr,"%s: %d\n",url,view.status);
        assert(view.status==results[i]);
        assert(access(U647_DIR "/.pending",F_OK)!=0);
        if (results[i]==200) {
            assert(!strcmp(view.id,"org.loom-os.reef") && view.bytes==received);
            if (i==6) {
                assert(view.bytes==65536);
                assert(unlink(dest)==0);
            }
        } else if (results[i]!=409) assert(access(dest,F_OK)!=0);
    }
    puts("PASS OTA: URL handoff, source privacy, stale tap, busy upload, redirect, limits, partial response, invalid JSON, 64 KiB chunked, real HTTP package, duplicate");
}
