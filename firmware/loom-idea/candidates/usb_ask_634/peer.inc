/* Test-only RPC transport. Exercises the actual asynchronous C handler and Claw
 * with deterministic task dispatch and the host's synthetic provider. */
static uint32_t session634=123;
bool loom634_connected(uint64_t boot,uint32_t session) {
    return boot==987654321 && session==session634;
}
static void peer634(void) {
    a627_history original=*a627_cache;
    scenario=APP;
    unsigned char p[1024],out[1024];
    puts("LQ1 ready"); fflush(stdout);
    for(;;) {
        uint16_t len;
        assert(fread(&len,2,1,stdin)==1);
        if(!len) break;
        assert(len<=sizeof p && fread(p,1,len,stdin)==len);
        size_t used=0;
        int rc=0;
        if(len==1) {
            switch(*p) {
            case 'r': assert(worker); run(); break;
            case 'e': scenario=999; break;
            case 's': scenario=APP; break;
            case 'd': ++session634; loom634_reap(); break;
            case 't': clock631+=121000000; loom634_reap(); break;
            case 'l': {
                assert(q634.job && atomic_load(&q634.job->done));
                strcpy(q634.job->reply,"a");
                for(int i=0;i<900;++i) strcat(q634.job->reply,"好");
                break;
            }
            case 'x': assert(!q634.job); break;
            case 'b': assert(!q634.job); assert(!atomic_flag_test_and_set(&a627_busy)); break;
            case 'u': atomic_flag_clear(&a627_busy); break;
            default: assert(false);
            }
        } else {
            rc=loom634_rpc(987654321,session634,p,len,out,sizeof out,&used);
            assert(used<=796 && (!rc || !used));
            if(q634.job) assert(!q634.job->local && !q634.job->clear);
        }
        uint16_t count=rc?65535:used;
        assert(fwrite(&count,2,1,stdout)==1);
        if(used) assert(fwrite(out,1,used,stdout)==used);
        fflush(stdout);
    }
    assert(!q634.job && !worker);
    assert(!memcmp(&original,a627_cache,sizeof original));
    puts("PASS no screen history read into USB prompts or updated");
}
