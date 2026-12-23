#define MIMO "s=1&u=https%3A%2F%2Fapi.xiaomimimo.com%2Fv1&m=mimo-v2.5-asr&r=1&k=mock-speech&t=mimo-v2.5-tts&v="
#define EVENT(data) "data: {\"choices\":[{\"delta\":{\"audio\":{\"data\":\"" data "\"}}}]}\r\n\r\n"
static void check_mimo(void) {
    assert(a627_clear());
    v641_profile p;
    #define SAVE_MIMO(input,name) do {assert(SUBMIT(MIMO input)==675); \
        assert(v641_load(&p)==M575_OK && !strcmp(p.voice,name));} while(0)
    SAVE_MIMO("","mimo_default");
    SAVE_MIMO("Mia","Mia");
    SAVE_MIMO("%E8%8C%89%E8%8E%89","茉莉");
    SAVE_MIMO("%E8%8B%8F%E6%89%93","苏打");
    SAVE_MIMO("%E7%99%BD%E6%A1%A6","白桦");
    SAVE_MIMO("%E5%86%B0%E7%B3%96","冰糖");
    assert(SUBMIT(MIMO "%00abc")==-675 && v641_load(&p)==M575_OK && !strcmp(p.voice,"冰糖"));
    puts("PASS MiMo Chinese voices, English, default, invalid submission preserves prior speech record");
    voice675="冰糖"; stop_at=0; fail_tts=0; played=0;
    response="{\"choices\":[{\"message\":{\"content\":\"first question\"}}]}";
    stream675=": keepalive\n\ndata: {\"choices\":[{\"delta\":{\"role\":\"assistant\"}}]}\n\n"
        EVENT("YWJj") EVENT("ZGVmZ2g=") "data: {\"choices\":[]}\n\ndata: [DONE]\n\n";
    a627_job *j=voice(SIMPLE,true);
    assert(!j->note && !strcmp(j->prompt,"first question") && played==8 && asr675==1 && tts675==1);
    a627_detach(&j);
    puts("PASS MiMo 8s WAV ASR, local Agent reply, fragmented SSE and PCM sample split across events");
    stop_at=15;
    const char *bad[]={EVENT("YWJj") "data: [DONE]\n",EVENT("YWJjZA=="),EVENT("####") "data: [DONE]\n","data: {\"error\":{}}\n"};
    for(int i=0;i<4;i++) {
        played=0;stream675=bad[i];j=voice(SIMPLE,true);
        assert(j->note && strstr(j->note,"Playback") && !strcmp(j->reply,"first answer"));a627_detach(&j);
    }
    int count=tts675;
    response="{\"choices\":[{\"message\":{\"content\":\"  \"}}]}";
    j=voice(SIMPLE,false);assert(!calls && tts675==count);a627_detach(&j);
    status641=401;j=voice(SIMPLE,false);assert(strstr(j->error,"key") && tts675==count);a627_detach(&j);
    status641=200;
    assert(a627_clear());
    puts("PASS MiMo odd PCM, truncated stream, bad Base64, error event, ASR blank and access denied");
}
