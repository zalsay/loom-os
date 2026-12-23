#include "diagnostic_stack.h"

#ifndef LOOM_IDEA_DIAG_STACK_PROFILE
#define LOOM_IDEA_DIAG_STACK_PROFILE 0
#endif
#ifdef LOOM_IDEA_DIAG_TEST_PROFILE
#error "build the stack profile instead of the standalone mailbox profile"
#endif
#define LOOM_IDEA_DIAG_TEST_PROFILE LOOM_IDEA_DIAG_STACK_PROFILE

/* Instantiate the isolated mailbox in this translation unit, not alongside
 * its original object. Redirect only the diagnostic call, already protected
 * by the verified-owner PENDING -> RUNNING transition. */
#if LOOM_IDEA_DIAG_STACK_PROFILE
static loom_diagnostic_output_t observe_diagnostic(uintptr_t, loom_cycle_budget_t, char *, size_t);
#define loom_baseline_diagnose_with_summary observe_diagnostic
#endif
#include "../display_diagnostic_mailbox/diagnostic_mailbox.c"

#if LOOM_IDEA_DIAG_STACK_PROFILE
#undef loom_baseline_diagnose_with_summary
static loom_diag_stack_record_t stack_record;

#if defined(LOOM_IDEA_DIAG_STACK_HOST_TEST) && !defined(__riscv)
extern uintptr_t loom_diag_stack_fake_sp(void);
extern uint32_t loom_diag_stack_fake_min_free(void);
#define CAPTURE_SP(value) ((value) = loom_diag_stack_fake_sp())
#define MIN_FREE() loom_diag_stack_fake_min_free()
#elif defined(__riscv) && !defined(LOOM_IDEA_DIAG_STACK_HOST_TEST)
/* ESP-IDF FreeRTOS on this port reports bytes, not 32-bit words. */
_Static_assert(sizeof(StackType_t) == 1, "stack watermark units must be bytes");
_Static_assert(sizeof(UBaseType_t) <= sizeof(uint32_t), "watermark would truncate");
#if INCLUDE_uxTaskGetStackHighWaterMark != 1
#error "the S31 FreeRTOS watermark API must be enabled"
#endif
#define CAPTURE_SP(value) __asm__ volatile ("mv %0, sp" : "=r"(value) : : "memory")
#define MIN_FREE() ((uint32_t)uxTaskGetStackHighWaterMark(NULL))
#else
#error "stack measurement only supports the S31 target or the isolated host fixture"
#endif

static __attribute__((noinline)) loom_diagnostic_output_t observe_diagnostic(
    uintptr_t task, loom_cycle_budget_t budget, char *line, size_t cap)
{
    stack_record.request_id = result.request_id;
    CAPTURE_SP(stack_record.before.sp);
    stack_record.before.lifetime_min_free_bytes = MIN_FREE();
    const loom_diagnostic_output_t diagnostic =
        loom_baseline_diagnose_with_summary(task, budget, line, cap);
    CAPTURE_SP(stack_record.after.sp);
    stack_record.after.lifetime_min_free_bytes = MIN_FREE();
    /* The outer mailbox publishes both records together at COMPLETE. */
    return diagnostic;
}
#endif

int loom_diag_stack_read(uint32_t request_id, loom_diag_stack_record_t *out)
{
    if (out) *out = (loom_diag_stack_record_t){0};
#if LOOM_IDEA_DIAG_STACK_PROFILE
    if (!out || !request_id) return LOOM_INVALID;
    if (atomic_load_explicit(&phase, memory_order_acquire) != COMPLETE) return LOOM_NOT_READY;
    if (stack_record.request_id != request_id) return LOOM_INVALID;
    *out = stack_record;
    return LOOM_OK;
#else
    (void)request_id;
    return LOOM_UNSUPPORTED;
#endif
}
