/* Exact upstream function bodies are included below; dependencies are fakes.
 * No real scheduler, LVGL adapter internals or hardware executes here. */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "display_service_internal.h"
#include "display_present_lease.h"
#define DISPLAY_SERVICE_MAX_SESSIONS 1
#define ESP_LOGI(...) ((void)0)
#define ESP_LOGW(...) ((void)0)
#define ESP_LOGE(...) ((void)0)
#define ESP_RETURN_ON_FALSE(c,e,...) do {if (!(c)) return (e);} while (0)
#define ESP_RETURN_ON_ERROR(c,...) do {esp_err_t v_=(c);if (v_!=ESP_OK) return v_;} while (0)

struct host_obj {int value;};
struct host_display {int value;};
struct host_indev {int value;};
struct esp_display_presenter {int value;};
static struct {
    struct display_service_session_t sessions[1];
    SemaphoreHandle_t present_handoff_mutex;
    esp_display_presenter_t *presenter;
    display_present_lease_t present_lease;
    display_service_present_producer_t baseline_producer,exclusive_producer;
} s_display;
static bool s_adapter_initialized,s_adapter_started;
static struct host_obj obj;
static struct host_display display;
static struct host_indev indev;
static struct esp_display_presenter presenter;
static int semaphore;
static int take_calls,fail_take,free_calls,lock_calls,touch_calls,display_calls,deinit_calls,unlock_calls,delete_calls;
static int stop_calls,pause_calls,quiesce_calls,resume_calls,previous_activate,next_activate,next_quiesce;
static esp_err_t lock_ret,touch_ret,display_ret,deinit_ret,pause_ret,presenter_ret;
static esp_err_t acquire_ret,prepare_ret,restore_ret,activate_ret,next_quiesce_ret;
static bool acquire_cleanup,release_cleanup;
static char order[64];
static void event(char c){size_t n=strlen(order);assert(n+1<sizeof(order));order[n]=c;order[n+1]=0;}
int xSemaphoreTake(SemaphoreHandle_t h,TickType_t t){(void)h;(void)t;return ++take_calls==fail_take?0:pdTRUE;}
int xSemaphoreGive(SemaphoreHandle_t h){(void)h;return pdTRUE;}
void vSemaphoreDelete(SemaphoreHandle_t h){(void)h;++free_calls;}
static esp_err_t esp_lv_adapter_lock(int t){(void)t;++lock_calls;event('L');return lock_ret;}
static void esp_lv_adapter_unlock(void){++unlock_calls;event('U');}
bool lv_obj_is_valid(const lv_obj_t *o){return o==&obj;}
void lv_obj_delete(lv_obj_t *o){assert(o==&obj);++delete_calls;event('O');}
static esp_err_t esp_lv_adapter_unregister_touch(lv_indev_t *i){assert(i==&indev);++touch_calls;event('T');return touch_ret;}
static esp_err_t esp_lv_adapter_unregister_display(lv_display_t *d){assert(d==&display);++display_calls;event('D');return display_ret;}
static esp_err_t esp_lv_adapter_deinit(void){++deinit_calls;event('X');return deinit_ret;}
void display_service_touch_forward_stop_internal(struct display_service_session_t *s){++stop_calls;s->touch_irq_active=false;event('S');}
static esp_err_t esp_lv_adapter_pause(int32_t t){(void)t;++pause_calls;return pause_ret;}
static esp_err_t esp_lv_adapter_resume(void){++resume_calls;return ESP_OK;}
static esp_err_t esp_display_presenter_quiesce(esp_display_presenter_t *p,uint32_t t){(void)p;(void)t;++quiesce_calls;return presenter_ret;}
esp_display_presenter_t *display_service_presenter_internal(void){return s_display.presenter;}
static esp_err_t display_service_lvgl_present_teardown(struct display_service_session_t *s);
static esp_err_t display_service_lvgl_present_quiesce(void *ctx,uint32_t timeout);
esp_err_t display_service_presenter_acquire_internal(const display_service_present_producer_t *p,uint32_t t,uint32_t *g){
    (void)t;if(acquire_cleanup)(void)display_service_lvgl_present_teardown(p->ctx);*g=19;return acquire_ret;
}
esp_err_t display_service_lvgl_prepare_close_internal(display_service_session_handle_t s){(void)s;return prepare_ret;}
static esp_err_t display_service_presenter_release(const void *p,uint32_t g,uint32_t t,uint32_t *b){
    (void)g;(void)b;return release_cleanup?display_service_lvgl_present_quiesce((void *)p,t):ESP_OK;
}
display_service_session_cleanup_cb_t display_service_session_take_cleanup_internal(struct display_service_session_t *s,void **c){(void)s;*c=NULL;return NULL;}
static const display_service_present_producer_t *display_service_active_producer(void){
    if(s_display.present_lease.active_producer==s_display.baseline_producer.identity)return &s_display.baseline_producer;
    if(s_display.present_lease.active_producer==s_display.exclusive_producer.identity)return &s_display.exclusive_producer;
    return NULL;
}
static void display_service_clear_exclusive_producer(void){memset(&s_display.exclusive_producer,0,sizeof(s_display.exclusive_producer));}
/* All 13 definitions below are byte-for-byte extracted from the overlay.
 * The lease C is linked separately, not faked. */
#include FUNCTIONS_INCLUDE

static esp_err_t previous_q(void *p,uint32_t t){(void)p;(void)t;return ESP_OK;}
static esp_err_t previous_a(void *p,esp_display_presenter_t *v,uint32_t g){(void)p;(void)v;(void)g;++previous_activate;return restore_ret;}
static esp_err_t next_q(void *p,uint32_t t){(void)p;(void)t;++next_quiesce;return next_quiesce_ret;}
static esp_err_t next_a(void *p,esp_display_presenter_t *v,uint32_t g){(void)p;(void)v;(void)g;++next_activate;return activate_ret;}
static const display_service_present_producer_ops_t previous_ops={previous_q,previous_a},next_ops={next_q,next_a};
static struct display_service_session_t *setup(void){
    s_display.present_handoff_mutex=&semaphore;s_display.presenter=&presenter;
    struct display_service_session_t *s=&s_display.sessions[0];
    s->active=true;s->mode=DISPLAY_SERVICE_MODE_EXCLUSIVE_LVGL;s->producer_generation=7;
    s->lvgl_home_indicator=&obj;s->lvgl_touch_indev=&indev;s->lvgl_display=&display;s->touch_irq_active=true;
    s_adapter_initialized=s_adapter_started=true;
    s_display.baseline_producer=(display_service_present_producer_t){&semaphore,&previous_ops,NULL};
    display_present_lease_init(&s_display.present_lease);
    uint32_t generation=0;assert(display_present_lease_activate(&s_display.present_lease,&semaphore,&generation)==ESP_OK);
    return s;
}
static void sticky(struct display_service_session_t *s,display_service_cleanup_step_t step,esp_err_t err){
    assert(s->failure.quarantined&&s->closing&&s->active);
    assert(s->failure.cleanup_error==err&&s->failure.failed_step==step);
    assert(!s->failure.teardown_reported_ok);
    int calls=stop_calls+lock_calls+touch_calls+display_calls+deinit_calls;
    assert(display_service_lvgl_present_teardown(s)==err);
    assert(calls==stop_calls+lock_calls+touch_calls+display_calls+deinit_calls);
}
int main(int argc,char **argv){
    assert(argc==2);const char *n=argv[1];struct display_service_session_t *s=setup();
    if(!strcmp(n,"teardown_ok")){
        assert(display_service_lvgl_present_teardown(s)==ESP_OK);assert(!strcmp(order,"SLOUTDX"));
        assert(!s->lvgl_home_indicator&&!s->lvgl_touch_indev&&!s->lvgl_display&&!s_adapter_initialized&&!s_adapter_started);
        assert(s->failure.teardown_reported_ok&&!s->failure.quarantined&&s->producer_generation==0);
    }else if(!strcmp(n,"teardown_empty")){
        s->lvgl_home_indicator=NULL;s->lvgl_touch_indev=NULL;s->lvgl_display=NULL;s_adapter_initialized=s_adapter_started=false;
        assert(display_service_lvgl_present_teardown(s)==ESP_OK);assert(!strcmp(order,"S"));
    }else if(!strcmp(n,"home_lock_error")){
        lock_ret=ESP_ERR_TIMEOUT;assert(display_service_lvgl_present_teardown(s)==lock_ret);
        sticky(s,DISPLAY_SERVICE_CLEANUP_HOME_LOCK,lock_ret);assert(!strcmp(order,"SL"));assert(s->lvgl_home_indicator==&obj&&s->lvgl_touch_indev==&indev&&s->lvgl_display==&display&&s_adapter_initialized);
    }else if(!strcmp(n,"touch_error")){
        touch_ret=ESP_FAIL;assert(display_service_lvgl_present_teardown(s)==touch_ret);
        sticky(s,DISPLAY_SERVICE_CLEANUP_TOUCH,touch_ret);assert(!strcmp(order,"SLOUT"));assert(!s->lvgl_home_indicator&&s->lvgl_touch_indev==&indev&&s->lvgl_display==&display&&s_adapter_initialized);
    }else if(!strcmp(n,"display_error")){
        display_ret=ESP_FAIL;assert(display_service_lvgl_present_teardown(s)==display_ret);
        sticky(s,DISPLAY_SERVICE_CLEANUP_DISPLAY,display_ret);assert(!strcmp(order,"SLOUTD"));assert(!s->lvgl_touch_indev&&s->lvgl_display==&display&&s_adapter_initialized);
    }else if(!strcmp(n,"deinit_error")||!strcmp(n,"sticky_no_retry")){
        deinit_ret=ESP_ERR_TIMEOUT;assert(display_service_lvgl_present_teardown(s)==deinit_ret);
        sticky(s,DISPLAY_SERVICE_CLEANUP_ADAPTER,deinit_ret);assert(!strcmp(order,"SLOUTDX"));assert(!s->lvgl_display&&s_adapter_initialized&&s_adapter_started&&s->producer_generation==7);
    }else if(!strcmp(n,"quiesce_teardown_error")){
        touch_ret=ESP_FAIL;assert(display_service_lvgl_present_quiesce(s,9)==touch_ret);assert(pause_calls==1&&quiesce_calls==1&&resume_calls==0);sticky(s,DISPLAY_SERVICE_CLEANUP_TOUCH,touch_ret);
    }else if(!strcmp(n,"pause_error")){
        pause_ret=ESP_ERR_TIMEOUT;assert(display_service_lvgl_present_quiesce(s,9)==pause_ret);assert(stop_calls==0&&quiesce_calls==0&&s_adapter_started);
    }else if(!strcmp(n,"presenter_error")){
        presenter_ret=ESP_FAIL;assert(display_service_lvgl_present_quiesce(s,9)==presenter_ret);assert(stop_calls==0&&resume_calls==1&&!s->lvgl_paused);
    }else if(!strcmp(n,"failed_open_retains_slot")||!strcmp(n,"failed_open_dual_errors")){
        acquire_ret=ESP_ERR_TIMEOUT;acquire_cleanup=!strcmp(n,"failed_open_dual_errors");touch_ret=ESP_FAIL;
        display_service_session_handle_t out=NULL;assert(display_service_session_acquire_producer_internal(s,&next_ops,&out)==acquire_ret);
        assert(out==s&&s->active&&s->closing&&s->failure.quarantined&&free_calls==0&&s->producer_generation==7);
        display_service_failure_receipt_t receipt;assert(display_service_session_get_failure(out,&receipt)==ESP_OK);
        assert(receipt.operation_error==acquire_ret&&receipt.cleanup_error==(acquire_cleanup?ESP_FAIL:ESP_OK));
    }else if(!strcmp(n,"successful_acquire")){
        display_service_session_handle_t out=NULL;assert(display_service_session_acquire_producer_internal(s,&next_ops,&out)==ESP_OK);assert(out==s&&s->producer_generation==19&&!s->failure.quarantined);
    }else if(!strcmp(n,"receipt_bad_handle")){
        display_service_failure_receipt_t r;memset(&r,1,sizeof(r));assert(display_service_session_get_failure((void *)&obj,&r)==ESP_ERR_INVALID_ARG);assert(r.operation_error==0&&!r.quarantined);
    }else if(!strcmp(n,"receipt_null")){
        assert(display_service_session_get_failure(s,NULL)==ESP_ERR_INVALID_ARG&&take_calls==0);
    }else if(!strcmp(n,"receipt_busy")){
        fail_take=1;display_service_failure_receipt_t r;assert(display_service_session_get_failure(s,&r)==ESP_ERR_TIMEOUT&&s->active);
    }else if(!strcmp(n,"quarantine_not_valid")){
        s->failure.quarantined=true;assert(!display_service_session_valid_internal(s));assert(display_service_session_begin_close_internal(s)==ESP_ERR_INVALID_STATE&&!s->closing);
    }else if(!strcmp(n,"quarantine_not_free")){
        s->failure.quarantined=true;assert(display_service_session_free_internal(s)==ESP_ERR_INVALID_STATE&&s->active&&free_calls==0);
    }else if(!strcmp(n,"quarantine_not_reallocated")){
        s->failure.quarantined=true;struct display_service_session_t *out=NULL;display_service_session_config_t c={0};
        assert(display_service_session_alloc_internal(DISPLAY_SERVICE_MODE_EXCLUSIVE_LVGL,&c,"new",&out)==ESP_ERR_INVALID_STATE&&out==NULL&&s->lvgl_display==&display);
    }else if(!strcmp(n,"quarantine_abort_no_reopen")){
        s->failure.quarantined=true;s->closing=true;display_service_session_abort_close_internal(s);assert(s->closing);
    }else if(!strncmp(n,"handoff_",8)){
        display_service_present_producer_t next={s,&next_ops,s};uint32_t g=0;
        if(!strcmp(n,"handoff_success")){
            assert(display_service_handoff(&next,9,&g)==ESP_OK);assert(s_display.present_lease.active_producer==s&&next_activate==1&&previous_activate==0&&next_quiesce==0);
        }else{
            activate_ret=ESP_FAIL;
            if(!strcmp(n,"handoff_cleanup_error"))next_quiesce_ret=ESP_ERR_TIMEOUT;
            if(!strcmp(n,"handoff_restore_error"))restore_ret=ESP_ERR_INVALID_STATE;
            assert(display_service_handoff(&next,9,&g)==ESP_FAIL);assert(next_activate==1&&next_quiesce==1);
            if(next_quiesce_ret){assert(previous_activate==0&&s_display.present_lease.state==DISPLAY_PRESENT_LEASE_FAULT&&s->failure.cleanup_error==next_quiesce_ret&&s->failure.quarantined);}
            else if(restore_ret){assert(previous_activate==1&&s_display.present_lease.state==DISPLAY_PRESENT_LEASE_FAULT&&s->failure.restore_error==restore_ret&&s->failure.quarantined);}
            else{assert(previous_activate==1&&s_display.present_lease.state==DISPLAY_PRESENT_LEASE_ACTIVE);}
        }
    }else if(!strcmp(n,"quarantined_validation")){
        uint32_t g=s_display.present_lease.generation;assert(display_service_presenter_validate(&semaphore,g));s->failure.quarantined=true;assert(!display_service_presenter_validate(&semaphore,g));
    }else if(!strcmp(n,"close_cleanup_error")){
        release_cleanup=true;touch_ret=ESP_ERR_TIMEOUT;assert(display_service_close(s)==touch_ret);assert(s->active&&s->failure.operation_error==touch_ret);sticky(s,DISPLAY_SERVICE_CLEANUP_TOUCH,touch_ret);
        int calls=take_calls;assert(display_service_close(s)==ESP_ERR_INVALID_ARG&&take_calls==calls);
    }else if(!strcmp(n,"close_slot_error")){
        fail_take=2;assert(display_service_close(s)==ESP_ERR_TIMEOUT);assert(s->active&&s->closing&&s->failure.quarantined&&s->failure.operation_error==ESP_ERR_TIMEOUT);
    }else if(!strcmp(n,"close_success")){
        release_cleanup=true;assert(display_service_close(s)==ESP_OK&&!s->active&&s->lvgl_display==NULL&&!s_adapter_initialized);
    }else assert(!"unknown scenario");
    printf("PASS %s\n",n);return 0;
}
