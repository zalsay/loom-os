#include "../renderer.h"

#define main legacy_adapter_test
#include "../../../tests/test_display_adapter.c"
#undef main

typedef uint32_t TickType_t;
#define pdMS_TO_TICKS(ms) (ms)

typedef struct { bool tracks; TaskHandle_t owner; } fake_tracker_t;
typedef struct {
    const char *name;
    unsigned quiesce_present_tail;
    uint64_t (*last_submitted)(void *);
    uint64_t (*completed_transfer)(void *);
    uint64_t (*completed_present)(void *);
} fake_endpoint_t;

struct esp_display_presenter {
    struct { struct { struct { int mode; } fb; } target; } config;
    struct { bool active, region_held; uint64_t id; } frame;
    fake_endpoint_t *endpoint_ops;
    fake_tracker_t *tracker;
    void *mode_ctx;
    unsigned entered;
};

static uint64_t submitted = 18, transfer = 18, presented = 18;
static uint64_t get_submitted(void *p) { (void)p; return submitted; }
static uint64_t get_transfer(void *p) { (void)p; return transfer; }
static uint64_t get_presented(void *p) { (void)p; return presented; }
static fake_endpoint_t endpoint = {"te_compose", 0, get_submitted, get_transfer, get_presented};
static fake_tracker_t tracker = {.tracks=true};
static esp_display_presenter_t presenter = {
    .config.target.fb.mode = ESP_DISPLAY_PRESENT_MODE_TE_SYNC,
    .endpoint_ops = &endpoint, .tracker = &tracker,
};
static const void *producer;
static uint8_t tile[37*960];
static unsigned registered, binds, begins, acquisitions, committed, cancelled, waits, y;

static esp_err_t presenter_enter(esp_display_presenter_t *p, bool allow_closing)
{ assert(p == &presenter && !allow_closing); ++p->entered; return ESP_OK; }
static void presenter_leave(esp_display_presenter_t *p) { assert(p->entered); --p->entered; }
static TaskHandle_t esp_display_present_tracker_get_producer_task(fake_tracker_t *t) { return t->owner; }
static bool esp_display_present_tracker_tracks_transfer(fake_tracker_t *t) { return t->tracks; }
static TickType_t xTaskGetTickCount(void) { return (TickType_t)(microseconds / 1000); }
static bool esp_display_present_tracker_wait_completion(fake_tracker_t *t, TickType_t n)
{
    assert(t == &tracker && n && n <= 100 && presenter.entered == 1);
    ++waits;
    if (is("async_exact") && waits <= 2) {
        microseconds += 1000;
        if (waits == 1) transfer = 19;
        else presented = 19;
        return true;
    }
    microseconds += (int64_t)n * 1000;
    return false;
}

#include "../fence_impl.inc"

static esp_err_t no_quiesce(void *ctx, uint32_t ms)
{ (void)ctx; (void)ms; assert(!"handoff was not wired"); return ESP_FAIL; }
static esp_err_t no_activate(void *ctx, esp_display_presenter_t *p, uint32_t gen)
{ (void)ctx; (void)p; (void)gen; assert(!"handoff was not wired"); return ESP_FAIL; }

esp_err_t display_service_presenter_start_baseline(const display_service_present_producer_t *p,
    esp_display_presenter_t **out, esp_lcd_touch_handle_t *touch, uint32_t *gen)
{
    ++registered;
    producer = p->identity;
    *out = &presenter; *touch = NULL; *gen = 7;
    return ESP_OK;
}

bool display_service_presenter_validate(const void *id, uint32_t gen)
{
    assert(id == producer && gen == 7);
    return !is("bad_lease") && !(is("lost_lease") && committed);
}

esp_err_t esp_display_presenter_get_caps(esp_display_presenter_t *p, esp_display_presenter_caps_t *caps)
{
    assert(p == &presenter);
    *caps = (esp_display_presenter_caps_t){ESP_DISPLAY_PRESENT_CONTRACT_PARTITION,
        is("bad_geometry") ? 479 : 480, 480, ESP_DISPLAY_PRESENT_PIXEL_FORMAT_RGB565, sizeof(tile)};
    return ESP_OK;
}
esp_err_t esp_display_presenter_rebind_producer(esp_display_presenter_t *p)
{ assert(p == &presenter); ++binds; tracker.owner = xTaskGetCurrentTaskHandle(); return ESP_OK; }

esp_err_t esp_display_presenter_begin_next_frame(esp_display_presenter_t *p,
    const esp_display_present_surface_request_t *r, esp_display_present_area_t *a, size_t n,
    size_t *count, bool *full)
{
    assert(p == &presenter && binds == 1 && !r->dirty_area_count && !a && !n);
    ++begins;
    if (is("begin_error")) return ESP_FAIL;
    p->frame.active = true;
    p->frame.id = is("stale_ticket") ? 18 : 19;
    *count = 0; *full = !is("partial_plan");
    if (is("late_begin")) microseconds += 100000;
    return ESP_OK;
}
static esp_err_t rows(void *p, uint32_t id, size_t stride, size_t remaining, size_t *out)
{
    assert(p == &presenter && id == acquisitions && stride == 960 && remaining == 480-y);
    *out = is("zero_rows") ? 0 : is("too_many_rows") ? remaining + 1 : remaining < 37 ? remaining : 37;
    return ESP_OK;
}
esp_err_t esp_display_presenter_acquire_buffer(esp_display_presenter_t *p, esp_display_presenter_buffer_t *b)
{
    assert(p == &presenter && p->frame.active && !p->frame.region_held && y < 480);
    ++acquisitions;
    if (is("acquire_error")) return ESP_FAIL;
    p->frame.region_held = true;
    memset(tile, 0xcd, sizeof(tile));
    *b = (esp_display_presenter_buffer_t){
        .surface={tile,960,480,37,ESP_DISPLAY_PRESENT_PIXEL_FORMAT_RGB565},
        .capacity_bytes=is("short_buffer") ? 960 : sizeof(tile), .lease_id=acquisitions,
        .resolve_rows=rows,.resolve_rows_ctx=p,
    };
    if (is("clock_rollback")) --microseconds;
    return ESP_OK;
}
esp_err_t esp_display_presenter_submit_buffer(esp_display_presenter_t *p,
    const esp_display_presenter_buffer_t *b, const esp_display_present_area_t *a, size_t stride)
{
    assert(p == &presenter && p->frame.active && p->frame.region_held);
    assert(b->surface.pixels == tile && b->lease_id == acquisitions && stride == 960);
    assert(a->x1 == 0 && a->x2 == 479 && (unsigned)a->y1 == y && a->y2 < 480 && a->y2 >= a->y1);
    for (unsigned row = y; row <= (unsigned)a->y2; ++row)
        for (unsigned col = 0; col < stride; ++col)
            assert(tile[(row-y)*stride+col] == (uint8_t)(0x21 + row/60*8));
    y = (unsigned)a->y2 + 1;
    p->frame.region_held = false;
    if (is("submit_error")) return ESP_FAIL;
    if (is("late_submit")) microseconds += 100000;
    if (is("wrong_tracker")) tracker.owner = (TaskHandle_t)2;
    return ESP_OK;
}
esp_err_t esp_display_presenter_commit_frame(esp_display_presenter_t *p, const esp_display_presenter_submit_t *s)
{
    assert(p == &presenter && p->frame.active && !p->frame.region_held && p->entered == 1);
    assert(s->coverage == ESP_DISPLAY_PRESENT_COVERAGE_FULL && !s->area_count && !s->areas && y == 480);
    ++committed;
    p->frame.active = false;
    if (is("commit_error")) return ESP_FAIL;
    if (!is("no_submission")) submitted = 19;
    if (!is("async_exact") && !is("no_transfer")) transfer = 19;
    if (!is("async_exact") && !is("only_transfer")) presented = is("future_present") ? 20 : 19;
    if (is("late_commit")) microseconds += 100000;
    return ESP_OK;
}
void esp_display_presenter_cancel_frame(esp_display_presenter_t *p)
{
    assert(p == &presenter && !p->entered);
    ++cancelled;
    p->frame.active = p->frame.region_held = false;
}

int main(int argc, char **argv)
{
    assert(argc == 2);
    scenario = argv[1];
    if (is("wrong_endpoint")) endpoint.name = "fb";
    if (is("allowed_tail")) endpoint.quiesce_present_tail = 1;
    if (is("untracked_dma")) tracker.tracks = false;
    if (is("wrong_actor")) {
        loom_first_frame_t rejected = { .full_frame_completed = true };
        assert(loom_render_start_frame(NULL, &(loom_baseline_binding_t){2,&tracker,&presenter,7},
                                      NULL,100,&rejected) == ESP_ERR_INVALID_ARG);
        assert(!rejected.full_frame_completed && !registered && !binds);
    }
    const display_service_present_producer_ops_t test_ops = {no_quiesce, no_activate};
    const loom_baseline_renderer_t renderer = {&test_ops, NULL, loom_render_start_frame};
    loom_baseline_start_receipt_t report = {0};
    int result = loom_baseline_start(1, 100, &renderer, &report);
    assert(registered == 1 && report.registration_result == ESP_OK && report.renderer_called);
    assert(loom_baseline_start(1, 100, &renderer, &report) == LOOM_DUPLICATE);
    if (is("happy") || is("async_exact") || is("wrong_actor")) {
        assert(result == LOOM_OK && report.stage == LOOM_BASELINE_FIRST_FRAME_ACK);
        assert(report.renderer_result == ESP_OK && committed == 1 && !cancelled && y == 480 && acquisitions == 13);
        assert(waits == (is("async_exact") ? 2u : 0u));
    } else {
        assert(result == LOOM_NOT_READY && report.stage == LOOM_BASELINE_ISOLATED);
        const bool timeout = is("late_commit") || is("late_begin") || is("late_submit") ||
                             is("only_transfer") || is("no_transfer");
        assert((report.renderer_result == ESP_ERR_TIMEOUT) == timeout);
        assert(report.renderer_result != ESP_OK);
        assert(committed == (unsigned)(is("no_submission") || is("no_transfer") ||
               is("only_transfer") || is("future_present") || is("commit_error") ||
               is("late_commit") || is("lost_lease")));
        assert(cancelled == (begins && !is("begin_error") && !is("lost_lease")));
        loom_baseline_close_receipt_t close = {0};
        assert(loom_baseline_diagnose(1, (loom_cycle_budget_t){100,100,100}, &close) == LOOM_NOT_READY);
    }
    assert(!presenter.entered && !presenter.frame.active && !presenter.frame.region_held && !opens && !closes);
    printf("PASS first-frame %s\n", scenario);
    return 0;
}
