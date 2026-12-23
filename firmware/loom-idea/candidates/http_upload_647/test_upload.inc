#include "validator.inc"
int luaopen_json(lua_State *L);

static void check_uploads(void) {
    assert(count == 6 && regs[5].method == HTTP_POST && !strcmp(regs[5].uri, "/loom/upload"));
    vm = luaL_newstate();
    luaL_openlibs(vm);
    luaL_requiref(vm, "json", luaopen_json, 1);
    lua_pop(vm, 1);
    lua_register(vm, "upload_poll", upload647_poll);
    if (luaL_dofile(vm, "inbox_test.lua")) { fprintf(stderr, "%s\n", lua_tostring(vm,-1)); abort(); }
    FILE *fp = fopen("counter.json","rb");
    char buf[65537] = {0};
    size_t n = fread(buf, 1, sizeof buf, fp);
    fclose(fp);
    assert(n > 0 && n < 65536);
    httpd_req_t r={.uri="/loom/upload",.method=HTTP_POST,.content_type="application/json"};
    mode = "validate";
    #define SEND(raw,bytes,want) do { \
        r.body=(raw); r.content_len=(bytes); status=0; sent=NULL; \
        regs[5].handler(&r); \
        if(status!=(want)) fprintf(stderr,"line %d: got %u, want %u\n",__LINE__,status,want); \
        assert(status==(want) && sent && !strstr(sent,"12345678") && !offer647); \
    } while(0)
    #define UP(raw,want) SEND(raw,strlen(raw),want)
    UP(buf,403);
    r.code="12345679";
    for(int i=0;i<4;i++) UP(buf,403);
    r.code="12345678";
    UP(buf,429);
    now+=30000001;
    r.has_encoding=1;
    UP(buf,400);
    r.has_encoding=0;
    r.content_type="text/plain";
    UP(buf,400);
    r.content_type="application/json";
    SEND(buf,65537,413);
    SEND(buf,0,400);
    SEND(buf,n+1,400);
    UP("{",422);
    UP("{\"files\":[],\"files\":[]}",422);
    UP("{\"files\":[],\"name\":\"\\u0000\"}",422);
    UP("{\"files\":[[[[[[[[[]]]]]]]]]}",422);
    UP("{\"files\":[]}trailing",422);
    UP("{\"files\":[]}",422);
    char invalid[4096];
    for (int i=0; i<5; i++) {
        snprintf(invalid,sizeof invalid,"{\"manifest\":{\"id\":\"%s\",\"schema\":1,\"api\":\"0.1\",\"name\":\"test\",\"version\":\"1.0.0\",\"min_loom_os\":\"0.1.0\",\"entry\":\"main.lua\"%s},\"files\":[{\"path\":\"%s\",\"content\":\"test\"}]}",
          i==0?"../agent-a":i==3?"org.usb":"org.test",i==1?",\"services\":{}":i==4?",\"icon\":\"../icon\"":"",i==2?"../main.lua":"main.lua");
        UP(invalid,i==3?409:422);
    }
    mode="timeout";
    UP(buf,503);
    mode="late";
    UP(buf,503);
    assert(late647);
    upload647_finish(late647,200);
    late647=NULL;
    mode="validate";
    assert(access(U647_DIR "/org.example.counter.json",F_OK)!=0);
    assert(mkdir(U647_DIR,0700)==0);
    assert(mkdir(U647_DIR "/.pending",0700)==0);
    UP(buf,503);
    assert(rmdir(U647_DIR "/.pending")==0);
    memset(buf+n,' ',65536-n);
    UP(buf,200);
    buf[n]=0;
    UP(buf,409);
    assert(!access(U647_DIR "/org.example.counter.json",F_OK));
    assert(access(U647_DIR "/.pending",F_OK)!=0);
    if(luaL_dostring(vm,"verify_install()")) {fprintf(stderr,"%s\n",lua_tostring(vm,-1));abort();}
    lua_close(vm);
    puts("PASS upload: device code, lockout, truncated and oversized bodies, invalid packages, permissions, conflict, timeout, late reply, storage failure, 64 KiB and readback");
}
