#include "diagnostic_path.h"

#ifdef LOOM_IDEA_DIAG_TEST_PROFILE
#error "compile this profile instead of the standalone mailbox"
#endif
#define LOOM_IDEA_DIAG_TEST_PROFILE LOOM_IDEA_DIAG_PATH_PROFILE
#include "../display_diagnostic_mailbox/diagnostic_mailbox.c"

#if LOOM_IDEA_DIAG_PATH_PROFILE
/* Only the bound task may write while the mailbox is RUNNING. This makes
 * samples immutable before COMPLETE releases both records to passive readers. */
static loom_diag_path_sample_t points[LOOM_PATH_COUNT];

void loom_diag_path_mark(loom_diag_path_point_t point, uintptr_t sp)
{
    if ((unsigned)point >= LOOM_PATH_COUNT || !sp ||
        atomic_load_explicit(&phase, memory_order_acquire) != RUNNING ||
        (uintptr_t)xTaskGetCurrentTaskHandle() != owner)
        return;

    loom_diag_path_sample_t *sample = &points[point];
    if (!sample->hits || sp < sample->lowest_sp)
        sample->lowest_sp = sp;
    if (sample->hits != UINT32_MAX)
        ++sample->hits;
}
#endif

int loom_diag_path_read(uint32_t request_id, loom_diag_path_record_t *out)
{
    if (out) *out = (loom_diag_path_record_t){0};
#if LOOM_IDEA_DIAG_PATH_PROFILE
    if (!out || !request_id) return LOOM_INVALID;
    if (atomic_load_explicit(&phase, memory_order_acquire) != COMPLETE)
        return LOOM_NOT_READY;
    if (request_id != result.request_id) return LOOM_INVALID;
    out->request_id = request_id;
    for (unsigned i = 0; i < LOOM_PATH_COUNT; ++i)
        out->points[i] = points[i];
    return LOOM_OK;
#else
    (void)request_id;
    return LOOM_UNSUPPORTED;
#endif
}
