/* Exact candidate definitions; real pthread mutexes, fake RTOS/backend only.
 * Close success here is NOT a real producer quiesce/join/destroy proof. */
#include <assert.h>
#include <errno.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include "display_service_internal.h"
#define DISPLAY_SERVICE_MAX_SESSIONS 1
#define ESP_LOGI(...) ((void)0)
#define ESP_LOGW(...) ((void)0)
#define ESP_LOGE(...) ((void)0)
#define ESP_RETURN_ON_FALSE(c,e,...) do {if (!(c)) return (e);} while (0)
#define ESP_RETURN_ON_ERROR(c,...) do {esp_err_t e_=(c);if(e_!=ESP_OK)return e_;} while (0)
static struct {struct display_service_session_t sessions[1];SemaphoreHandle_t present_handoff_mutex;} s_display;
static pthread_mutex_t mutex=PTHREAD_MUTEX_INITIALIZER,gate_mutex=PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t gate_cond=PTHREAD_COND_INITIALIZER;
static int reached,released;
static _Thread_local int fail_next_take,pause_after_give;
static atomic_int calls,prepare_calls,release_calls,delete_calls;
static int behavior,context_value=353;
static struct display_service_session_t *session(void){return &s_display.sessions[0];}
static void wait_for(int count){
    struct timespec until;assert(clock_gettime(CLOCK_REALTIME,&until)==0);until.tv_sec+=5;
    assert(pthread_mutex_lock(&gate_mutex)==0);
    while(reached<count)assert(pthread_cond_timedwait(&gate_cond,&gate_mutex,&until)==0);
    assert(pthread_mutex_unlock(&gate_mutex)==0);
}
static void gate(void){
    struct timespec until;assert(clock_gettime(CLOCK_REALTIME,&until)==0);until.tv_sec+=5;
    assert(pthread_mutex_lock(&gate_mutex)==0);++reached;assert(pthread_cond_broadcast(&gate_cond)==0);
    while(!released)assert(pthread_cond_timedwait(&gate_cond,&gate_mutex,&until)==0);
    assert(pthread_mutex_unlock(&gate_mutex)==0);
}
static void release_gate(void){assert(pthread_mutex_lock(&gate_mutex)==0);released=1;assert(pthread_cond_broadcast(&gate_cond)==0);assert(pthread_mutex_unlock(&gate_mutex)==0);}
int xSemaphoreTake(SemaphoreHandle_t h,TickType_t timeout){
    assert(h==&mutex);if(fail_next_take){fail_next_take=0;return 0;}
    struct timespec start,now,pause={0,1000000};assert(clock_gettime(CLOCK_MONOTONIC,&start)==0);
    for(;;){int r=pthread_mutex_trylock(h);if(r==0)return pdTRUE;assert(r==EBUSY);
        assert(clock_gettime(CLOCK_MONOTONIC,&now)==0);
        if((now.tv_sec-start.tv_sec)*1000+(now.tv_nsec-start.tv_nsec)/1000000>=(long)timeout)return 0;
        nanosleep(&pause,NULL);
    }
}
int xSemaphoreGive(SemaphoreHandle_t h){assert(h==&mutex);assert(pthread_mutex_unlock(h)==0);if(pause_after_give){pause_after_give=0;gate();}return pdTRUE;}
void vSemaphoreDelete(SemaphoreHandle_t h){(void)h;atomic_fetch_add(&delete_calls,1);}
esp_err_t display_service_lvgl_prepare_close_internal(display_service_session_handle_t s){assert(s==session());atomic_fetch_add(&prepare_calls,1);return ESP_OK;}
static esp_err_t display_service_presenter_release(const void *s,uint32_t g,uint32_t t,uint32_t *b){(void)g;(void)t;(void)b;assert(s==session());atomic_fetch_add(&release_calls,1);return ESP_OK;}
display_service_session_cleanup_cb_t display_service_session_take_cleanup_internal(struct display_service_session_t *s,void **c){(void)s;*c=NULL;return NULL;}
#include FUNCTIONS_INCLUDE
static void callback(display_service_session_handle_t s,void *ctx){
    assert(s==session()&&ctx==&context_value&&*(int *)ctx==353);atomic_fetch_add(&calls,1);
    if(behavior==1)gate();
    if(behavior==2){assert(display_service_close(s)==ESP_ERR_TIMEOUT);assert(!atomic_load(&prepare_calls)&&!atomic_load(&release_calls));}
    if(behavior==3)fail_next_take=1;
}
static void setup(void){
    s_display.present_handoff_mutex=&mutex;
    display_service_session_config_t c={.exit_request_cb=callback,.user_ctx=&context_value};
    struct display_service_session_t *s=NULL;
    assert(display_service_session_alloc_internal(DISPLAY_SERVICE_MODE_EXCLUSIVE_LVGL,&c,"dispatch353",&s)==ESP_OK&&s==session());
}
static uint32_t pins(void){assert(pthread_mutex_lock(&mutex)==0);uint32_t n=session()->exit_in_flight;assert(pthread_mutex_unlock(&mutex)==0);return n;}
static void rejected(void){
    assert(display_service_close(session())==ESP_ERR_TIMEOUT);
    assert(display_service_session_free_internal(session())==ESP_ERR_TIMEOUT);
    assert(session()->active&&!session()->closing&&!session()->failure.quarantined);
    assert(!atomic_load(&prepare_calls)&&!atomic_load(&release_calls)&&!atomic_load(&delete_calls));
}
static void closed(void){
    assert(pins()==0);assert(display_service_close(session())==ESP_OK);
    assert(!session()->active&&atomic_load(&prepare_calls)==1&&atomic_load(&release_calls)==1);
}
struct job {int pause;esp_err_t result;};
static void *request(void *arg){struct job *j=arg;pause_after_give=j->pause;j->result=display_service_request_exit();return NULL;}
static void *stress(void *arg){(void)arg;for(int i=0;i<2000;++i)assert(display_service_request_exit()==ESP_OK);return NULL;}
int main(int argc,char **argv){
    assert(argc==2);const char *name=argv[1];setup();
    if(!strcmp(name,"explicit_success")){
        assert(display_service_request_exit()==ESP_OK&&atomic_load(&calls)==1);closed();
    }else if(!strcmp(name,"gesture_once")){
        display_service_touch_snapshot_t p={0};p.count=1;p.points[0].y=470;
        assert(!display_service_process_exit_gesture_internal(session(),&p,480));p.points[0].y=350;
        assert(display_service_process_exit_gesture_internal(session(),&p,480));
        assert(display_service_process_exit_gesture_internal(session(),&p,480));p.count=0;
        assert(display_service_process_exit_gesture_internal(session(),&p,480));
        assert(!display_service_process_exit_gesture_internal(session(),&p,480));assert(atomic_load(&calls)==1);closed();
    }else if(!strcmp(name,"invalid_and_closed")){
        assert(!display_service_process_exit_gesture_internal(NULL,NULL,0));
        assert(!display_service_process_exit_gesture_internal((void *)&context_value,NULL,480));
        session()->exit_request_cb=NULL;assert(display_service_request_exit()==ESP_ERR_NOT_SUPPORTED);
        session()->failure.quarantined=true;assert(display_service_request_exit()==ESP_ERR_INVALID_STATE);
        session()->failure.quarantined=false;closed();assert(display_service_request_exit()==ESP_ERR_NOT_FOUND&&!atomic_load(&calls));
    }else if(!strcmp(name,"copied_before_callback")||!strcmp(name,"callback_inflight")){
        struct job j={.pause=!strcmp(name,"copied_before_callback")};behavior=j.pause?0:1;
        pthread_t t;assert(pthread_create(&t,NULL,request,&j)==0);wait_for(1);
        assert(atomic_load(&calls)==(j.pause?0:1)&&pins()==1);rejected();release_gate();
        assert(pthread_join(t,NULL)==0&&j.result==ESP_OK&&atomic_load(&calls)==1);closed();
    }else if(!strcmp(name,"self_close_rejected")){
        behavior=2;assert(display_service_request_exit()==ESP_OK&&atomic_load(&calls)==1);closed();
    }else if(!strcmp(name,"capacity_reject")){
        behavior=1;pthread_t threads[8];struct job jobs[8]={0};
        for(int i=0;i<8;++i)assert(pthread_create(&threads[i],NULL,request,&jobs[i])==0);
        wait_for(8);assert(pins()==8&&atomic_load(&calls)==8);
        assert(display_service_request_exit()==ESP_ERR_TIMEOUT&&atomic_load(&calls)==8);rejected();release_gate();
        for(int i=0;i<8;++i)assert(pthread_join(threads[i],NULL)==0&&jobs[i].result==ESP_OK);closed();
    }else if(!strcmp(name,"return_lock_failure")){
        behavior=3;assert(display_service_request_exit()==ESP_ERR_TIMEOUT&&atomic_load(&calls)==1&&pins()==1);rejected();
        /* Deliberately no repair/reset/free/replay of the retained reference. */
    }else if(!strcmp(name,"dispatcher_lock_failure")){
        fail_next_take=1;assert(display_service_request_exit()==ESP_ERR_TIMEOUT&&!atomic_load(&calls)&&pins()==0);closed();
    }else if(!strcmp(name,"close_wins")){
        assert(display_service_session_begin_close_internal(session())==ESP_OK);
        assert(display_service_request_exit()==ESP_ERR_INVALID_STATE&&!atomic_load(&calls));
        assert(display_service_session_free_internal(session())==ESP_OK&&!session()->active);
    }else if(!strcmp(name,"concurrent_requests")){
        pthread_t threads[4];for(int i=0;i<4;++i)assert(pthread_create(&threads[i],NULL,stress,NULL)==0);
        for(int i=0;i<4;++i)assert(pthread_join(threads[i],NULL)==0);
        assert(atomic_load(&calls)==8000);closed(); /* join BEFORE owner close */
    }else assert(!"unknown scenario");
    printf("PASS %s\n",name);return 0;
}
