enum { A627_OPEN=40,A627_NEW,A627_BACK,A627_CLEAR,A627_CONFIRM,A627_INPUT };
static void a627_screen(m575_ui_t *u,bool confirm) {
    m603_clear(u);
    u->edit=0;
    m575_wipe(u->value,sizeof u->value);
    m603_header(u->box,"Agent");
    m603_action(u->box,308,10,140,L603_TARGET,confirm?"Cancel":"Clear",
                confirm?A627_OPEN:A627_CLEAR,false);
    lv_obj_t *o=m603_fields(u);
    u->fields=NULL; /* Independent transcript scroll, keep settings offset. */
    const char *body=confirm?"Delete the last four turns from this device?":
        u->agent_text[0]?u->agent_text:"Ask DeepSeek a question. Try:\nHow much memory is free?\n\nYour last four turns are kept on this device.";
    m603_label(o,16,10,374,&lv_font_montserrat_24,L603_INK,body);
    m603_action(u->box,32,L603_FOOT,202,L603_FOOTER,"Back",A627_BACK,false);
    m603_action(u->box,246,L603_FOOT,202,L603_FOOTER,confirm?"Delete":"Ask",
                confirm?A627_CONFIRM:A627_NEW,true);
    u->status=m603_label(u->box,32,304,416,LV_FONT_DEFAULT,L603_MUTED,
                        u->agent_note?u->agent_note:"Uses saved DeepSeek settings.");
}

static void a627_drop(m575_ui_t *u) {
    if(u->agent_timer) lv_timer_delete(u->agent_timer);
    u->agent_timer=NULL;
    a627_detach(&u->agent);
}
static void a627_poll(lv_timer_t *timer) {
    m575_ui_t *u=m575_ui;
    if(!u || u->agent_timer!=timer || !u->agent || !atomic_load(&u->agent->done)) return;
    a627_job *j=u->agent;
    u->agent_note=j->note;
    if(j->error) a627_copy(u->agent_text,sizeof u->agent_text,j->error);
    else if(j->clear) m575_wipe(u->agent_text,sizeof u->agent_text);
    else snprintf(u->agent_text,sizeof u->agent_text,"%s\n\n%s",j->prompt,j->reply);
    a627_drop(u);
    a627_screen(u,false);
}
static bool a627_action(m575_ui_t *u,int op) {
    if(op==A627_BACK) { a627_drop(u); m575_page(NULL); return true; }
    if(u->agent) return true;
    if(op==A627_OPEN || op==A627_CLEAR || (u->edit==A627_INPUT && op==M575_EDIT_BACK)) {
        a627_screen(u,op==A627_CLEAR);
        return true;
    }
    if(op==A627_NEW) {
        u->edit=A627_INPUT;
        m575_entry();
        return true;
    }
    if(op!=A627_CONFIRM && !(u->edit==A627_INPUT && op==M575_EDIT_BACK+1)) return false;
    bool clear=op==A627_CONFIRM;
    if(!clear && !u->value[0]) return true;
    u->agent_timer=lv_timer_create(a627_poll,150,NULL);
    if(u->agent_timer) u->agent=a627_submit(u->value,true,clear);
    if(!u->agent) a627_drop(u);
    u->agent_note=u->agent?NULL:"Please try again.";
    strcpy(u->agent_text,!u->agent?"Agent busy.":clear?"Clearing history...":"Thinking...");
    a627_screen(u,false);
    return true;
}
