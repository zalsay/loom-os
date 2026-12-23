static int stop_at;
static void capture_step(int i) {
    a627_job *j=work;
    if(i==cancel_at) atomic_store(&j->cancel,true);
    if(i==stop_at) atomic_store(&j->stop,true);
}
static a627_job *voice(int mode,bool ok) {
    calls=0; scenario=mode;
    a627_job *j=v641_submit_job("",true,false,true);
    assert(j && !a627_submit("busy",true,false));
    run();
    assert(j->done && !codec && ok==(!j->error && !j->cancel));
    if(!ok) assert(!calls);
    return j;
}
#define SUBMIT(s) loom_form_submit(s,sizeof(s)-1)
#define SPEECH "s=1&u=https%3A%2F%2Fspeech.example.org%2Fv1&m=test-asr"
static void check_voice(void) {
    assert(a627_clear());
    a627_job *j=voice(SIMPLE,false);
    assert(strstr(j->error,"ASR") && !opens && !requests);
    a627_detach(&j);
    assert(SUBMIT(SPEECH "&r=0&k=&t=&v=")==L606_KEY_REQUIRED);
    assert(SUBMIT(SPEECH "&r=1&k=mock-speech&t=&v=")==L606_SAVED);
    assert(SUBMIT(SPEECH "&r=0&k=&t=&v=")==L606_UNCHANGED);
    assert(SUBMIT(SPEECH "&r=0&k=&t=&v=&m=again")==L606_INVALID);
    assert(SUBMIT(SPEECH "&r=0&k=&t=demo&v=")==L606_INVALID);
    assert(SUBMIT("s=1&u=https://other.example.org/v1&m=a&r=0&k=&t=&v=")==L606_KEY_REQUIRED);
    assert(SUBMIT("s=1&u=http://speech.example.org/v1&m=a&r=1&k=x&t=&v=")==L606_INVALID);
    m575_profile_t old;
    assert(m575_load(&old)==M575_OK && !memcmp(&old,&profile,sizeof old));
    cancel_at=25;
    j=voice(SIMPLE,false);assert(j->cancel && !requests);a627_detach(&j);
    cancel_at=0;stop_at=3;
    j=voice(SIMPLE,false);assert(!requests);a627_detach(&j);
    stop_at=22;
    status641=401;
    j=voice(SIMPLE,false);assert(strstr(j->error,"key") && requests==1);a627_detach(&j);
    status641=200;cut=1;
    j=voice(SIMPLE,false);a627_detach(&j);cut=0;
    const char *bad[]={"","{}","{\"text\":\"   \"}","{\"text\":\"a\\u0000b\"}",
        "{\"text\":\"x\",\"text\":\"y\"}","{\"text\":\"\xc0\xaf\"}","{\"text\":\"x\"}junk"};
    for(int i=0;i<sizeof bad/sizeof *bad;i++) {
        response=bad[i];j=voice(SIMPLE,false);a627_detach(&j);
    }
    char big[530];snprintf(big,sizeof big,"{\"text\":\"%0513d\"}",1);response=big;
    j=voice(SIMPLE,false);assert(strstr(j->error,"long"));a627_detach(&j);
    response="{\"text\":\"first question\"}";
    j=voice(TOOL,true);
    assert(calls==2 && !strcmp(j->prompt,"first question") && !strcmp(j->reply,"first answer") && !played);
    assert(recorded==22*640 && a627_cache->count==1);
    a627_detach(&j);
    ask(HISTORY,true);
    assert(a627_cache->count==2);
    assert(SUBMIT(SPEECH "&r=0&k=&t=tts-demo&v=sample")==L606_SAVED);
    stop_at=0;
    j=voice(SIMPLE,true);
    assert(played==8 && !j->note && atomic_load(&j->phase)==V641_TTS);a627_detach(&j);
    fail_tts=1;
    j=voice(SIMPLE,true);
    assert(played==8 && j->note && strstr(j->note,"Playback") && !strcmp(j->reply,"first answer"));
    a627_detach(&j);
    assert(SUBMIT(SPEECH "&r=0&k=&t=&v=")==L606_SAVED);
    response="{\"text\":\"帮我写一个 Loom App\"}";
    j=voice(SKILL,true);
    assert(calls==2 && !strcmp(j->reply,"skill read") && !strcmp(j->prompt,"帮我写一个 Loom App"));
    a627_detach(&j);
    assert(a627_clear());
    assert(!truncate(V641_FILE,12));
    int before=opens;
    j=voice(SIMPLE,false); assert(opens==before); a627_detach(&j);
    puts("PASS separate saved speech profile, original model intact, no cross-address key reuse, torn record");
    puts("PASS Send/auto/cancel, multipart WAV, partial I/O, ASR failures and invalid text blocked");
    puts("PASS ASR -> Claw tool -> shared Ask history, Chinese NAND Skill, PCM playback and text fallback");
}
