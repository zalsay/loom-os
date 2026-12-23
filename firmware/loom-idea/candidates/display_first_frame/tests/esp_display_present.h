#pragma once
#include "esp_err.h"
#include "esp_display_present_types.h"

/* Test declarations only. Target compilation uses the SDK public header. */
typedef struct esp_display_presenter esp_display_presenter_t;
typedef enum { ESP_DISPLAY_PRESENT_CONTRACT_PARTITION, ESP_DISPLAY_PRESENT_CONTRACT_DIRECT,
               ESP_DISPLAY_PRESENT_CONTRACT_FULL } esp_display_present_contract_t;
typedef enum { ESP_DISPLAY_PRESENT_COVERAGE_FULL, ESP_DISPLAY_PRESENT_COVERAGE_AREAS }
    esp_display_present_coverage_t;
enum { ESP_DISPLAY_PRESENT_MODE_TE_SYNC = 2 };
typedef struct {
    esp_display_present_contract_t contract;
    uint16_t width, height;
    esp_display_present_pixel_format_t pixel_format;
    size_t drawbuf_bytes;
} esp_display_presenter_caps_t;
typedef struct {
    void *pixels;
    size_t stride_bytes;
    uint16_t width, height;
    esp_display_present_pixel_format_t pixel_format;
} esp_display_presenter_surface_t;
typedef struct {
    esp_display_presenter_surface_t surface;
    size_t capacity_bytes;
    uint32_t lease_id;
    esp_err_t (*resolve_rows)(void *, uint32_t, size_t, size_t, size_t *);
    void *resolve_rows_ctx;
} esp_display_presenter_buffer_t;
typedef struct {
    esp_display_present_coverage_t coverage;
    const esp_display_present_area_t *areas;
    size_t area_count;
} esp_display_presenter_submit_t;
esp_err_t esp_display_presenter_get_caps(esp_display_presenter_t *, esp_display_presenter_caps_t *);
esp_err_t esp_display_presenter_rebind_producer(esp_display_presenter_t *);
esp_err_t esp_display_presenter_begin_next_frame(esp_display_presenter_t *,
    const esp_display_present_surface_request_t *, esp_display_present_area_t *, size_t, size_t *, bool *);
esp_err_t esp_display_presenter_acquire_buffer(esp_display_presenter_t *, esp_display_presenter_buffer_t *);
esp_err_t esp_display_presenter_submit_buffer(esp_display_presenter_t *, const esp_display_presenter_buffer_t *,
    const esp_display_present_area_t *, size_t);
esp_err_t esp_display_presenter_commit_frame(esp_display_presenter_t *, const esp_display_presenter_submit_t *);
void esp_display_presenter_cancel_frame(esp_display_presenter_t *);
