    if(mimo675) {
        cJSON *obj=cJSON_ParseWithOpts(payload,NULL,true);
        assert(obj);
        #define GET(o,k) cJSON_GetObjectItemCaseSensitive(o,k)
        #define VAL(o,k) cJSON_GetStringValue(GET(o,k))
        cJSON *msg=cJSON_GetArrayItem(GET(obj,"messages"),0);
        playback=cJSON_IsTrue(GET(obj,"stream"));
        if(playback) {
            tts675++;
            assert(!strcmp(VAL(obj,"model"),"mimo-v2.5-tts"));
            assert(!strcmp(VAL(msg,"role"),"assistant") && !strcmp(VAL(msg,"content"),"first answer"));
            assert(!strcmp(VAL(GET(obj,"audio"),"voice"),voice675));
            assert(!strcmp(VAL(GET(obj,"audio"),"format"),"pcm16"));
            esp_http_client_event_t event={1,"Content-Type","text/event-stream; charset=utf-8",h->user_data};
            h->event_handler(&event);
        } else {
            asr675++;
            assert(!strcmp(VAL(obj,"model"),"mimo-v2.5-asr") && !strcmp(VAL(msg,"role"),"user"));
            cJSON *entry=cJSON_GetArrayItem(GET(msg,"content"),0);
            assert(!strcmp(VAL(entry,"type"),"input_audio"));
            const char *data=VAL(GET(entry,"input_audio"),"data");
            assert(!strncmp(data,"data:audio/wav;base64,",22));
            data+=22;
            unsigned char *pcm=malloc(256044); size_t n=0;
            assert(!mbedtls_base64_decode(pcm,256044,&n,(const unsigned char *)data,strlen(data)));
            assert(n==recorded+44 && !memcmp(pcm,"RIFF",4) && !memcmp(pcm+8,"WAVE",4));
            assert(pcm[22]==1 && pcm[24]==128 && pcm[25]==62 && pcm[34]==16);
            for(size_t i=44;i<n;i++) assert(pcm[i]==0x5a);
            free(pcm);
        }
        cJSON_Delete(obj);
        #undef GET
        #undef VAL
        return 0;
    }
