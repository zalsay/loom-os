#ifndef LOOM473_ACTIVATION_H
#define LOOM473_ACTIVATION_H

#include "../managed_launcher_472/handoff.h"

typedef struct {
    uint8_t operation[16];
    uint8_t device[16];
    uint64_t writer_boot;
} loom473_install_t;

typedef enum {
    LOOM473_NOT_VERIFIED = 0,
    LOOM473_VERIFIED_INSTALL,
} loom473_verdict_code_t;

typedef struct {
    loom473_install_t install;
    uint8_t record_sha256[32];
    loom473_verdict_code_t code;
} loom473_verdict_t;

typedef struct {
    loom473_install_t install;
    uint64_t exact_new_boot;
} loom473_boot_grant_t;

typedef struct {
    bool consumed;
} loom473_task_t;

/* Internal native task entry. The verdict must already be authenticated by
 * the installer adapter, and the grant must already be authorized by the
 * boot-control adapter for that same install. Neither is a wire format.
 *
 * Use a zero-initialized context owned by one native task per install, and
 * never reinitialize it to retry. Run after the frame/touch proof, with
 * no owner or UI locks held. Inputs and scratch/output must be disjoint
 * and exclusively borrowed through the call. Any result consumes the
 * context; 471 independently owns the actual read attempt.
 */
bool loom473_task_run(loom473_task_t *, const loom473_verdict_t *,
                      const loom473_boot_grant_t *, const uint8_t *record,
                      size_t size, uint8_t scratch[LOOM452_PAGE_SIZE],
                      loom470_readback_t *);

#endif
