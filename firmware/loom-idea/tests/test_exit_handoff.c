/* 354: exact extracted production FUNCTIONS, fake types/RTOS/backend/release.
 * Sequential branch probes only. PASS can mean an expected unsafe outcome.
 * No real Lua VM, resources, task join, interrupts, hardware, or concurrency.
 */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "esp_err.h"
#define pdTRUE 1
#define pdMS_TO_TICKS(ms) ((TickType_t)(ms))
#define portMAX_DELAY UINT32_MAX
#define CAP_LUA_ASYNC_MAX_JOBS 1
#define CAP_LUA_JOB_EVENT_STOP_REQUESTED 1
#define DISPLAY_SERVICE_PRESENT_HANDOFF_TIMEOUT_MS 10
#define ESP_LOGE(...) ((void)0)
#define ESP_LOGW(...) ((void)0)
#define ESP_LOGI(...) ((void)0)
#define ESP_RETURN_ON_FALSE(test, error, ...) do { if (!(test)) return (error); } while (0)
#define ESP_RETURN_ON_ERROR(expr, ...) do { esp_err_t e_ = (expr); if (e_ != ESP_OK) return e_; } while (0)
typedef uint32_t TickType_t;
typedef void *SemaphoreHandle_t;
typedef void *TaskHandle_t;
typedef struct { int unused; } lua_State;
typedef struct display_service_session_t *display_service_session_handle_t;
typedef void (*display_service_session_cleanup_cb_t)(display_service_session_handle_t, void *);
typedef void (*cap_lua_exit_cleanup_fn_t)(lua_State *);
typedef enum { CAP_LUA_JOB_QUEUED, CAP_LUA_JOB_RUNNING, CAP_LUA_JOB_DONE,
    CAP_LUA_JOB_FAILED, CAP_LUA_JOB_TIMEOUT, CAP_LUA_JOB_STOPPED } cap_lua_job_status_t;
typedef struct { int marker; } cap_lua_job_event_t;
typedef struct { bool used, stop_requested; cap_lua_job_status_t status;
    char job_id[32], name[32]; } fake_job_t;
struct display_service_session_t {
    bool lvgl_paused, raw_touch_stop, touch_irq_active;
    TaskHandle_t raw_touch_task;
};
static struct { bool runtime_initialized; lua_State *runtime_owner;
    display_service_session_handle_t display_session; SemaphoreHandle_t mutex; } s_lvgl;
static struct { bool inited, paused, pause_ack; TaskHandle_t task;
    SemaphoreHandle_t pause_done_sem; } s_ctx;
static char s_lvgl_job_id[32];
static int lua_mutex_id, job_mutex_id, pause_sem_id, terminal_sem_id, worker_id, caller_id;
static SemaphoreHandle_t s_job_lock = &job_mutex_id;
static SemaphoreHandle_t s_slot_terminal_sem[1] = { &terminal_sem_id };
static fake_job_t s_jobs[1];
static lua_State owner;
static struct display_service_session_t session;
static bool fail_cleanup_lock, pause_signal, terminal_signal, raw_ack, same_worker;
static bool resources_retained, cleanup_pending, outer_callback_active, worker_deleted;
static int releases, close_calls, cleanups_taken, tick_stops, stop_events, forward_stops;
static esp_err_t close_error;
static TickType_t ticks;

static int xSemaphoreTake(SemaphoreHandle_t sem, TickType_t wait)
{
    if (sem == &lua_mutex_id) return !fail_cleanup_lock;
    if (sem == &pause_sem_id) {
        if (!wait) return 0; /* drain; fake producer ack only on timed wait */
        if (pause_signal) { s_ctx.pause_ack = true; return pdTRUE; }
        return 0;
    }
    if (sem == &terminal_sem_id) {
        if (terminal_signal) { s_jobs[0].status = CAP_LUA_JOB_STOPPED; return pdTRUE; }
        return 0;
    }
    assert(sem == &job_mutex_id);
    return pdTRUE;
}
static void xSemaphoreGive(SemaphoreHandle_t sem) { assert(sem); }
static TaskHandle_t xTaskGetCurrentTaskHandle(void) { return same_worker ? &worker_id : &caller_id; }
static void xTaskNotifyGive(TaskHandle_t task) { assert(task); }
static TickType_t xTaskGetTickCount(void) { return ticks; }
static void vTaskDelay(TickType_t delay)
{
    ticks += delay;
    if (raw_ack) session.raw_touch_task = NULL;
    /* Clearing a task field deliberately does NOT model task/ISR termination. */
}
static esp_err_t adapter_stop_tick_timer(void) { tick_stops++; return ESP_OK; }
static esp_err_t lua_lvgl_lock(void) { return ESP_OK; } /* fake, NOT real locks */
static void lua_lvgl_unlock(void) { }
static void lua_lvgl_release_runtime_locked(void)
{
    /* Fake ownership marker, not real LVGL deletion/Lua unref execution. */
    releases++; resources_retained = false;
    s_lvgl.runtime_owner = NULL; s_lvgl.runtime_initialized = false;
}
static void display_service_touch_forward_stop_internal(display_service_session_handle_t s)
{ s->touch_irq_active = false; forward_stops++; }
static void cap_lua_build_job_event_locked(cap_lua_job_event_t *event, int kind, fake_job_t *job)
{ assert(kind == CAP_LUA_JOB_EVENT_STOP_REQUESTED && job == &s_jobs[0]); event->marker = kind; }
static void cap_lua_publish_job_event(const cap_lua_job_event_t *event)
{ assert(event->marker == CAP_LUA_JOB_EVENT_STOP_REQUESTED); stop_events++; }
void lua_lvgl_exit_cleanup(lua_State *L);
static size_t cap_lua_get_exit_cleanup_count(void) { return 1; }
static cap_lua_exit_cleanup_fn_t cap_lua_get_exit_cleanup(size_t index)
{ assert(index == 0); return lua_lvgl_exit_cleanup; }
static void lua_lvgl_session_cleanup_cb(display_service_session_handle_t s, void *ctx);
static display_service_session_cleanup_cb_t display_service_session_take_cleanup_internal(
    display_service_session_handle_t s, void **context)
{
    assert(s == &session); *context = NULL; cleanups_taken++;
    if (!cleanup_pending) return NULL;
    cleanup_pending = false;
    return lua_lvgl_session_cleanup_cb;
}
static esp_err_t display_service_close(display_service_session_handle_t s);
#include "extracted.inc"
static esp_err_t display_service_close(display_service_session_handle_t s)
{
    close_calls++;
    if (close_error != ESP_OK) return close_error; /* model 353 in-flight refusal */
    return display_service_lvgl_prepare_close_internal(s);
}
static void reset(void)
{
    memset(&s_lvgl, 0, sizeof(s_lvgl)); memset(&s_ctx, 0, sizeof(s_ctx));
    memset(&session, 0, sizeof(session)); memset(s_jobs, 0, sizeof(s_jobs));
    fail_cleanup_lock = false; pause_signal = true; terminal_signal = false;
    raw_ack = false; same_worker = false; resources_retained = true;
    cleanup_pending = true; outer_callback_active = true; worker_deleted = false;
    releases = close_calls = cleanups_taken = tick_stops = stop_events = forward_stops = 0;
    close_error = ESP_OK; ticks = 0;
    s_lvgl.runtime_initialized = true; s_lvgl.runtime_owner = &owner;
    s_lvgl.display_session = &session; s_lvgl.mutex = &lua_mutex_id;
    s_ctx.inited = true; s_ctx.task = &worker_id; s_ctx.pause_done_sem = &pause_sem_id;
    session.touch_irq_active = true; session.raw_touch_task = &worker_id;
    s_jobs[0].used = true; s_jobs[0].status = CAP_LUA_JOB_RUNNING;
    strcpy(s_jobs[0].job_id, "job354"); strcpy(s_lvgl_job_id, "job354");
}
static void retained(void)
{ assert(resources_retained && s_lvgl.runtime_owner == &owner && releases == 0); }
int main(int argc, char **argv)
{
    assert(argc == 2); const char *name = argv[1]; reset();
    if (!strcmp(name, "clean_exit")) {
        cap_lua_run_exit_cleanups(&owner);
        assert(!resources_retained && !s_lvgl.runtime_owner && !s_lvgl.display_session);
        assert(releases == 1 && close_calls == 1);
    } else if (!strcmp(name, "close_busy_exit")) {
        close_error = ESP_ERR_TIMEOUT; cap_lua_run_exit_cleanups(&owner);
        retained(); assert(close_calls == 1 && !s_lvgl.runtime_initialized && s_lvgl.display_session);
    } else if (!strcmp(name, "quiesce_then_skipped_cleanup")) {
        close_error = ESP_ERR_TIMEOUT;
        assert(lua_lvgl_deinit_runtime() == ESP_ERR_TIMEOUT);
        assert(close_calls == 1); cap_lua_run_exit_cleanups(&owner);
        retained(); assert(close_calls == 1 && !s_lvgl.runtime_initialized);
    } else if (!strcmp(name, "cleanup_lock_failure")) {
        fail_cleanup_lock = true;
        assert(display_service_lvgl_prepare_close_internal(&session) == ESP_OK);
        retained(); assert(cleanups_taken == 1 && !cleanup_pending && session.lvgl_paused);
    } else if (!strcmp(name, "cleanup_success")) {
        assert(display_service_lvgl_prepare_close_internal(&session) == ESP_OK);
        assert(!resources_retained && !s_lvgl.runtime_owner && releases == 1 && cleanups_taken == 1);
    } else if (!strcmp(name, "adapter_pending_ack")) {
        s_ctx.paused = true; s_ctx.pause_ack = false;
        assert(esp_lv_adapter_pause(10) == ESP_OK);
        assert(!s_ctx.pause_ack && outer_callback_active && tick_stops == 0);
    } else if (!strcmp(name, "adapter_self_pause")) {
        same_worker = true;
        assert(esp_lv_adapter_pause(10) == ESP_OK);
        assert(s_ctx.pause_ack && outer_callback_active && tick_stops == 1);
    } else if (!strcmp(name, "adapter_external_ack")) {
        outer_callback_active = false;
        assert(esp_lv_adapter_pause(10) == ESP_OK);
        assert(s_ctx.pause_ack && !outer_callback_active && tick_stops == 1);
    } else if (!strcmp(name, "adapter_timeout")) {
        pause_signal = false;
        assert(esp_lv_adapter_pause(10) == ESP_ERR_TIMEOUT);
        assert(!s_ctx.paused && !s_ctx.pause_ack && tick_stops == 0);
    } else if (!strcmp(name, "raw_stop_timeout")) {
        assert(display_service_raw_touch_stop(&session, 3) == ESP_ERR_TIMEOUT);
        assert(session.raw_touch_stop && session.raw_touch_task && forward_stops == 0 && ticks == 3);
    } else if (!strcmp(name, "raw_stop_ack")) {
        raw_ack = true;
        assert(display_service_raw_touch_stop(&session, 3) == ESP_OK);
        assert(!session.raw_touch_task && !session.touch_irq_active && forward_stops == 1);
        assert(!worker_deleted); /* ACK field, not proof of task join */
    } else if (!strcmp(name, "job_already_terminal_retained")) {
        bool running = true; s_jobs[0].status = CAP_LUA_JOB_STOPPED;
        assert(cap_lua_stop_slot_and_wait(0, "job354", 3, &running) == ESP_OK);
        retained(); assert(!running && stop_events == 0 && !s_jobs[0].stop_requested);
    } else if (!strcmp(name, "job_becomes_terminal_retained")) {
        bool running = false; terminal_signal = true;
        assert(cap_lua_stop_slot_and_wait(0, "job354", 3, &running) == ESP_OK);
        retained(); assert(running && stop_events == 1 && s_jobs[0].status == CAP_LUA_JOB_STOPPED);
    } else if (!strcmp(name, "job_wait_timeout")) {
        bool running = false;
        assert(cap_lua_stop_slot_and_wait(0, "job354", 3, &running) == ESP_ERR_TIMEOUT);
        retained(); assert(running && stop_events == 1 && s_jobs[0].stop_requested);
    } else if (!strcmp(name, "job_identity_reject")) {
        bool running = false;
        assert(cap_lua_stop_slot_and_wait(0, "other", 3, &running) == ESP_ERR_NOT_FOUND);
        retained(); assert(!running && !s_jobs[0].stop_requested && stop_events == 0);
    } else { assert(!"unknown scenario"); }
    printf("OBS retained=%d owner=%d initialized=%d session=%d releases=%d close=%d cleanup_taken=%d pending=%d paused=%d ack=%d outer_active=%d raw_task=%d worker_deleted=%d events=%d\n",
        resources_retained, s_lvgl.runtime_owner != NULL, s_lvgl.runtime_initialized,
        s_lvgl.display_session != NULL, releases, close_calls, cleanups_taken, cleanup_pending,
        s_ctx.paused, s_ctx.pause_ack, outer_callback_active, session.raw_touch_task != NULL,
        worker_deleted, stop_events);
    printf("PASS %s\n", name); return 0;
}
