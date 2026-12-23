#pragma once

#include "display_service.h"

typedef struct {
    uint32_t released_generation;
    uint32_t baseline_generation;
} display_service_lease_return_t;

/* Isolated candidate. The resident owner supplies the generation bound to its
 * exclusive open, not a later read of the reusable session slot. Both fields
 * are zero unless this close directly commits a return and frees the slot.
 * This is historical proof of the lease transition, not proof that the
 * baseline is still active or that touch/app cleanup finished successfully. */
esp_err_t display_service_close_with_lease_receipt(
    display_service_session_handle_t session, uint32_t expected_generation,
    display_service_lease_return_t *out);
