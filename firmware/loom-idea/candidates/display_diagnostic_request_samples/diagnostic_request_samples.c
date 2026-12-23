#include "diagnostic_request_samples.h"

#if LOOM_IDEA_DIAG_PATH_PROFILE
static loom_diagnostic_output_t observe_boundaries(uintptr_t, loom_cycle_budget_t, char *, size_t);
#define loom_baseline_diagnose_with_summary observe_boundaries
#endif

/* Instantiate precisely one mailbox and reuse the path sink and its owner
 * guard. Neither the standalone path nor the stack object is linked here. */
#include "../display_diagnostic_path/diagnostic_path.c"

#if LOOM_IDEA_DIAG_PATH_PROFILE
#undef loom_baseline_diagnose_with_summary
static loom_diag_stack_point_t before, after;

#if defined(__riscv) && !defined(LOOM_IDEA_DIAG_PATH_HOST_TEST)
_Static_assert(sizeof(StackType_t) == 1, "stack watermark units must be bytes");
_Static_assert(sizeof(UBaseType_t) <= sizeof(uint32_t), "watermark would truncate");
#if INCLUDE_uxTaskGetStackHighWaterMark != 1
#error "the S31 FreeRTOS watermark API must be enabled"
#endif
#define CAPTURE_SP(out) __asm__ volatile ("mv %0, sp" : "=r"(out) : : "memory")
#define MIN_FREE() ((uint32_t)uxTaskGetStackHighWaterMark(NULL))
#elif defined(LOOM_IDEA_DIAG_PATH_HOST_TEST) && !defined(__riscv)
uintptr_t loom_diag_request_fake_sp(void);
uint32_t loom_diag_request_fake_min_free(void);
#define CAPTURE_SP(out) ((out) = loom_diag_request_fake_sp())
#define MIN_FREE() loom_diag_request_fake_min_free()
#else
#error "request boundary sampling requires the S31 target or the isolated host fixture"
#endif

static __attribute__((noinline)) loom_diagnostic_output_t observe_boundaries(
    uintptr_t task, loom_cycle_budget_t budget, char *line, size_t cap)
{
    CAPTURE_SP(before.sp);
    before.lifetime_min_free_bytes = MIN_FREE();
    const loom_diagnostic_output_t diagnostic =
        loom_baseline_diagnose_with_summary(task, budget, line, cap);
    CAPTURE_SP(after.sp);
    after.lifetime_min_free_bytes = MIN_FREE();
    return diagnostic;
}
#endif

int loom_diag_request_samples_read(uint32_t request_id, loom_diag_request_samples_t *out)
{
    if (out) *out = (loom_diag_request_samples_t){0};
#if LOOM_IDEA_DIAG_PATH_PROFILE
    if (!out || !request_id) return LOOM_INVALID;
    /* This acquire publishes the diagnostic result and both sample sets.
     * The mailbox cannot go back to RUNNING, so the snapshot is immutable. */
    if (atomic_load_explicit(&phase, memory_order_acquire) != COMPLETE) return LOOM_NOT_READY;
    if (request_id != result.request_id) return LOOM_INVALID;
    out->request_id = result.request_id;
    out->before = before;
    out->after = after;
    for (unsigned i = 0; i < LOOM_PATH_COUNT; ++i)
        out->points[i] = points[i];
    return LOOM_OK;
#else
    (void)request_id;
    return LOOM_UNSUPPORTED;
#endif
}
