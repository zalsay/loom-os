enum { V641_RATE=16000, V641_MAX=V641_RATE*2*8, V641_WAV=44 };
#define V641_BOUNDARY "----LoomASR641_3ea70ba6d117"
static const char v641_end[]="\r\n--" V641_BOUNDARY "--\r\n";

static int v641_form(char *head,size_t capacity,const char *model,uint8_t *wav,size_t pcm) {
    if(!pcm || pcm>V641_MAX || pcm%2) return 0;
    static const uint8_t header[V641_WAV]={
        'R','I','F','F',0,0,0,0,'W','A','V','E','f','m','t',' ',16,0,0,0,
        1,0,1,0,0x80,0x3e,0,0,0,0x7d,0,0,2,0,16,0,'d','a','t','a',0,0,0,0};
    memcpy(wav,header,sizeof header);
    for(int i=0;i<4;i++) {
        wav[4+i]=(uint8_t)((pcm+36)>>(8*i));
        wav[40+i]=(uint8_t)(pcm>>(8*i));
    }
    int n=snprintf(head,capacity,
        "--" V641_BOUNDARY "\r\nContent-Disposition: form-data; name=\"model\"\r\n\r\n%s\r\n"
        "--" V641_BOUNDARY "\r\nContent-Disposition: form-data; name=\"response_format\"\r\n\r\njson\r\n"
        "--" V641_BOUNDARY "\r\nContent-Disposition: form-data; name=\"file\"; filename=\"speech.wav\"\r\n"
        "Content-Type: audio/wav\r\n\r\n",model);
    return n>0 && (size_t)n<capacity?n:0;
}
/* Use the same UTF-8 and control-character rules as USB Ask. */
static bool q634_text(const uint8_t *s,size_t n);
static const char *v641_parse(char *body,size_t len,char *out,size_t cap) {
    /* cJSON strings are NUL terminated. Reject hidden suffixes and ambiguous fields. */
    if(memchr(body,0,len) || strstr(body,"\\u0000")) return "Invalid ASR response.";
    unsigned depth=0;
    bool quoted=false;
    for(size_t i=0;i<len;i++) {
        char c=body[i];
        if(quoted && c=='\\') { i++; continue; }
        if(c=='"') quoted=!quoted;
        else if(!quoted && (c=='[' || c=='{') && ++depth>12) return "Invalid ASR response.";
        else if(!quoted && (c==']' || c=='}') && !depth--) return "Invalid ASR response.";
    }
    cJSON *obj=cJSON_ParseWithOpts(body,NULL,true);
    cJSON *field=cJSON_GetObjectItemCaseSensitive(obj,"text");
    const char *error="Invalid ASR response.";
    if(cJSON_IsObject(obj) && cJSON_IsString(field) && !cJSON_GetObjectItemCaseSensitive(obj,"error")) {
        for(cJSON *q=field->next;q;q=q->next) if(q->string && !strcmp(q->string,"text")) goto done;
        const char *s=field->valuestring;
        if(strlen(s)>=cap) error="Speech too long. Try a shorter question.";
        else if(!q634_text((const uint8_t *)s,strlen(s))) error="No speech recognized. Try again.";
        else { strcpy(out,s); error=NULL; }
    }
done:
    cJSON_Delete(obj);
    return error;
}

static char *v641_synthesis(const v641_profile *p,const char *reply) {
    cJSON *obj=cJSON_CreateObject();
    char *body=NULL;
    if(obj && cJSON_AddStringToObject(obj,"model",p->tts) &&
       cJSON_AddStringToObject(obj,"voice",p->voice) &&
       cJSON_AddStringToObject(obj,"input",reply) &&
       cJSON_AddStringToObject(obj,"response_format","pcm"))
        body=cJSON_PrintUnformatted(obj);
    cJSON_Delete(obj);
    return body;
}
