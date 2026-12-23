enum { V641_PAGE=2, V641_SEND=60, V641_AGAIN, V641_SWITCH };
static void v641_draw(m575_ui_t *u,unsigned phase) {
    m603_clear(u);
    u->voice_shown=phase;
    m603_header(u->box,"Voice");
    lv_obj_t *o=m603_fields(u);
    u->fields=NULL;
    const char *msg=u->agent_text;
    if(phase==V641_INIT) msg="Preparing microphone...";
    if(phase==V641_RECORD) msg="Listening...\n\nTap Send when finished.\nAuto-send after 8 seconds.";
    if(phase==V641_ASR) msg="Transcribing...";
    if(phase==V641_THINK) msg=u->agent->prompt;
    if(phase==V641_TTS) snprintf(u->agent_text,sizeof u->agent_text,"%s\n\n%s",u->agent->prompt,u->agent->reply);
    m603_label(o,16,10,374,v641_font(),L603_INK,msg);
    m603_action(u->box,32,L603_FOOT,202,L603_FOOTER,u->agent?"Cancel":"Back",M575_EXIT,false);
    if(phase==V641_RECORD) m603_action(u->box,246,L603_FOOT,202,L603_FOOTER,"Send",V641_SEND,true);
    if(!u->agent) m603_action(u->box,246,L603_FOOT,202,L603_FOOTER,"Try again",V641_AGAIN,true);
    u->status=m603_label(u->box,32,304,416,LV_FONT_DEFAULT,L603_MUTED,
        phase==V641_THINK?"Agent is thinking...":phase==V641_TTS?"Reading reply...":
        phase==V641_ASR?"Waiting for ASR":!u->agent && u->agent_note?u->agent_note:"");
    lv_label_set_long_mode(u->status,LV_LABEL_LONG_DOT);
}

static void v641_poll(lv_timer_t *timer) {
    m575_ui_t *u=m575_ui;
    if(!u || u->agent_timer!=timer || !u->agent) return;
    a627_job *j=u->agent;
    if(atomic_load(&j->done)) {
        u->agent_note=j->note;
        if(j->error) snprintf(u->agent_text,sizeof u->agent_text,"%s%s%s",j->prompt,*j->prompt?"\n\n":"",j->error);
        else snprintf(u->agent_text,sizeof u->agent_text,"%s\n\n%s",j->prompt,j->reply);
        a627_drop(u);
        v641_draw(u,V641_END);
        return;
    }
    unsigned phase=atomic_load(&j->phase);
    if(phase!=u->voice_shown) {
        u->agent_started=lv_tick_get();
        v641_draw(u,phase);
    }
    unsigned seconds=lv_tick_elaps(u->agent_started)/1000;
    unsigned deadline=phase==V641_THINK?100:phase==V641_TTS?65:phase==V641_ASR?35:12;
    if(seconds>=deadline) {
        a627_drop(u);
        if(phase==V641_TTS) u->agent_note="Playback timed out.";
        else strcpy(u->agent_text,"Request timed out.");
        v641_draw(u,V641_END);
    } else if(phase==V641_RECORD) {
        lv_label_set_text_fmt(u->status,"Recording  %us / 8s",seconds);
    } else if(phase==V641_THINK || phase==V641_ASR) {
        lv_label_set_text_fmt(u->status,"%s  %us",phase==V641_THINK?"Agent is thinking":"Waiting for ASR",seconds);
    }
}

static void v641_start(m575_ui_t *u) {
    u->agent_started=lv_tick_get();
    u->agent_note=NULL;
    u->agent_timer=lv_timer_create(v641_poll,120,NULL);
    if(u->agent_timer) u->agent=v641_submit_job("",true,false,true);
    if(!u->agent) { a627_drop(u); strcpy(u->agent_text,"Agent busy. Try again."); }
    v641_draw(u,u->agent?V641_INIT:V641_END);
}

static void v641_switch(m575_ui_t *u) {
    m575_profile_t tmp=u->form;
    u->form=u->speech.asr;
    u->speech.asr=tmp;
    m575_wipe(&tmp,sizeof tmp);
    int state=u->loaded;
    u->loaded=u->other_state;
    u->other_state=state;
    u->asr=!u->asr;
    m603_clear(u);
    u->form_scroll=0;
    m575_page(m584_load_message(u->loaded));
}
