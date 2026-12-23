#pragma once
#include "esp_display_present.h"

/* The isolated presenter overlay supplies these, not the stock library. */
esp_err_t loom_presenter_require_te(esp_display_presenter_t *p);
esp_err_t loom_presenter_commit_exact(esp_display_presenter_t *p,
    const esp_display_presenter_submit_t *submit, uint32_t budget_ms,
    uint64_t *completed_ticket);

static inline bool loom_exact_frame(uint64_t ticket, uint64_t before,
    uint64_t submitted, uint64_t transferred, uint64_t presented)
{
    return ticket > before && submitted == ticket &&
           transferred == ticket && presented == ticket;
}
