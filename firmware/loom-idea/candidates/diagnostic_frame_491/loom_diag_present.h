#pragma once

#include "esp_display_present.h"

/* Only the active producer may call this, for a proved complete raster. */
esp_err_t loom_diag_present_commit_exact(esp_display_presenter_t *presenter,
    uint32_t budget_ms, uint64_t *completed_ticket);
