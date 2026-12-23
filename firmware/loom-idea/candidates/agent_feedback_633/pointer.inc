static lv_indev_t *touch;
static lv_point_t pos;
static bool down;
static void pointer(lv_indev_t *d,lv_indev_data_t *data) {
    data->point=pos;
    data->state=down?LV_INDEV_STATE_PRESSED:LV_INDEV_STATE_RELEASED;
}
static void tap(int x,int y) {
    assert(x>=0&&x<480&&y>=0&&y<480);
    pos=(lv_point_t){x,y};
    down=true; tick(75); down=false; tick(100);
}
static void button(const char *name) {
    lv_obj_update_layout(m575_ui->box);
    lv_obj_t *label=label_with(m575_ui->box,name);
    assert(label && !strcmp(name,lv_label_get_text(label)));
    lv_area_t a; lv_obj_get_coords(label,&a);
    tap((a.x1+a.x2)/2,(a.y1+a.y2)/2);
}
static void key(const char *name) {
    lv_obj_t *box=m575_ui->box;
    lv_obj_update_layout(box);
    lv_obj_t *kb=lv_obj_get_child(box,-1);
    assert(lv_obj_has_class(kb,&lv_keyboard_class));
    lv_buttonmatrix_t *m=(lv_buttonmatrix_t*)kb;
    lv_area_t a; lv_obj_get_coords(kb,&a);
    for(unsigned i=0;i<m->btn_cnt;++i) {
        if(strcmp(lv_buttonmatrix_get_button_text(kb,i),name)) continue;
        lv_area_t b=m->button_areas[i];
        return tap(a.x1+(b.x1+b.x2)/2,a.y1+(b.y1+b.y2)/2);
    }
    assert(false);
}
int main(void) {
    lv_init();
    lv_display_t *d=lv_display_create(480,480);
    lv_display_set_color_format(d,LV_COLOR_FORMAT_RGB565);
    lv_display_set_buffers(d,pixels,NULL,sizeof pixels,LV_DISPLAY_RENDER_MODE_FULL);
    lv_display_set_flush_cb(d,flush);
    touch=lv_indev_create();
    lv_indev_set_type(touch,LV_INDEV_TYPE_POINTER);
    lv_indev_set_read_cb(touch,pointer);
    tick(100);
    assert(m594_open_locked(lv_display_get_layer_top(d),M575_MODEL));
    work(); tick(250);
    button("Agent");
    for(unsigned i=0;i<3;i++) {
        button("Ask");
#if !BEFORE
        if(!i) {
            button("Send");
            assert(!sent && label_with(m575_ui->box,"Type a message first."));
        }
#endif
        key("h"); key("i");
        assert(!strcmp(m575_ui->value,"hi"));
        if(i==0) {
            key(LV_SYMBOL_NEW_LINE);
#if BEFORE
            assert(!sent && m575_ui->edit==A627_INPUT);
            puts("631: Return ignored, hi still in editor");
            button("Send");
#endif
        } else if(i==1) button("Send"); else key(LV_SYMBOL_OK);
        assert(sent==i+1 && m575_ui->agent && !m575_ui->edit);
        assert(label_with(m575_ui->box,"Thinking..."));
#if !BEFORE
        f633_begin();
        f633_step(F633_MODEL);
#endif
        tick(1400);
        assert(sent==i+1);
#if !BEFORE
        assert(label_with(m575_ui->box,"Waiting for model  1s"));
        assert(!label_with(m575_ui->box,"Ask") && !label_with(m575_ui->box,"Clear"));
#endif
        if(i==1) job.error="Model rejected the request.";
        atomic_store(&job.done,true);
        tick(225);
        assert(!m575_ui->agent && label_with(m575_ui->box,i==1?job.error:"hi\n\nHello!"));
    }
    puts(BEFORE?"631: Send and checkmark work with simulated worker":"633: Return, Send and checkmark submit once; success and error visible");
#if !BEFORE
    button("Ask");
    key("h"); key("i"); button("Send");
    lv_tick_inc(100100); tick(200);
    assert(sent==4 && !m575_ui->agent && label_with(m575_ui->box,"Request timed out."));
#endif
    button("Back");
    button("Back");
    assert(!m575_ui && !saves);
    return 0;
}
