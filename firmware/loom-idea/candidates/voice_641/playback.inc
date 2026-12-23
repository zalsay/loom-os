/* 24 kHz mono signed PCM16 little endian. Keep the text reply even on failure. */
static bool v641_play(a627_job *j,const v641_profile *p) {
    atomic_store(&j->phase,V641_TTS);
    v641_request r={.job=j};
    char *body=v641_synthesis(p,j->reply);
    char *buf=heap_caps_malloc(1922,MALLOC_CAP_INTERNAL|MALLOC_CAP_8BIT);
    bool ok=false;
    if(!body || !buf || !v641_open(&r,&p->asr,true,strlen(body)) ||
       !v641_send(&r,body,strlen(body)) || !v641_live(&r) ||
       esp_http_client_fetch_headers(r.client)<0 ||
       esp_http_client_get_status_code(r.client)!=200 || !r.audio || !v641_live(&r)) goto out;
    esp_codec_dev_handle_t speaker=bsp_audio_codec_speaker_init();
    esp_codec_dev_sample_info_t fmt={.bits_per_sample=16,.channel=1,.channel_mask=1,.sample_rate=24000};
    if(!speaker || esp_codec_dev_open(speaker,&fmt)!=ESP_CODEC_DEV_OK) goto out;
    size_t total=0;
    int carry=0;
    if(esp_codec_dev_set_out_vol(speaker,40)==ESP_CODEC_DEV_OK) {
        while(v641_live(&r)) {
            int n=esp_http_client_read(r.client,buf+carry,1920);
            if(n<0 || !v641_live(&r)) break;
            if(!n) {
                ok=total && !carry && esp_http_client_is_complete_data_received(r.client);
                break;
            }
            n+=carry;
            carry=n%2;
            n-=carry;
            total+=n;
            if(total>48000*45 || (n && esp_codec_dev_write(speaker,buf,n)!=ESP_CODEC_DEV_OK)) break;
            if(carry) buf[0]=buf[n];
        }
    }
    ok=esp_codec_dev_close(speaker)==ESP_CODEC_DEV_OK && ok;
out:
    if(r.client) __real_esp_http_client_cleanup(r.client);
    if(body) { m575_wipe(body,strlen(body)); cJSON_free(body); }
    if(buf) { m575_wipe(buf,1922); free(buf); }
    return ok;
}
